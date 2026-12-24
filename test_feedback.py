import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from werkzeug.security import generate_password_hash

import feedback
from app import app

send_email_request = feedback._send_email


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_config = app.config.copy()
        app.config.update(
            TESTING=True, SECRET_KEY="test-secret-" * 4,
            FEEDBACK_DATABASE_URL="sqlite:///" + os.path.join(self.temp.name, "feedback.db"),
            FEEDBACK_RESEND_API_KEY="test-key", FEEDBACK_FROM_EMAIL="from@example.com",
            FEEDBACK_TO_EMAIL="to@example.com",
            FEEDBACK_ADMIN_PASSWORD_HASH=generate_password_hash("test password", method="pbkdf2:sha256:1000"),
            SESSION_COOKIE_SECURE=False, FEEDBACK_TRUST_ONE_PROXY=False,
        )
        self.client = app.test_client()
        self.email = patch("feedback._send_email")
        self.send_email = self.email.start()

    def tearDown(self):
        self.email.stop()
        engine = app.extensions.pop("feedback_engine", None)
        if engine is not None:
            engine.dispose()
        app.config.clear()
        app.config.update(self.original_config)
        self.temp.cleanup()

    def token(self, path="/feedback"):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        with self.client.session_transaction() as session:
            return session["feedback_csrf"]

    def submit(self, message="A message", visibility="private", category="feedback", token=None):
        if token is None:
            token = self.token()
        return self.client.post("/feedback", data={
            "csrf_token": token, "category": category, "message": message,
            "visibility": visibility,
        })

    def login(self):
        token = self.token("/feedback/admin")
        return self.client.post("/feedback/admin", data={"csrf_token": token, "password": "test password"})

    def rows(self):
        with app.app_context(), feedback._engine().connect() as connection:
            return connection.execute(select(feedback.messages)).mappings().all()

    def test_private_is_emailed_but_never_stored(self):
        response = self.submit("Private request")
        self.assertEqual(response.status_code, 302)
        self.send_email.assert_called_once_with("feedback", "private", "Private request")
        self.assertEqual(self.rows(), [])
        self.assertNotIn(b"Private request", self.client.get("/feedback").data)

    def test_public_requires_approval_and_escapes_html(self):
        self.assertEqual(self.submit("<script>hello</script>", "public").status_code, 302)
        self.assertEqual(self.rows()[0]["status"], "pending")
        self.assertNotIn(b"hello", self.client.get("/feedback").data)
        self.assertEqual(self.client.post("/feedback/admin/1/approve").status_code, 403)
        self.assertEqual(self.login().status_code, 302)
        token = self.token("/feedback/admin")
        self.assertEqual(self.client.post("/feedback/admin/1/approve", data={"csrf_token": token}).status_code, 302)
        page = self.client.get("/feedback").data
        self.assertIn(b"&lt;script&gt;hello&lt;/script&gt;", page)
        self.assertNotIn(b"<script>hello</script>", page)
        self.assertEqual(self.client.post("/feedback/admin/1/hide", data={"csrf_token": token}).status_code, 302)
        self.assertNotIn(b"hello", self.client.get("/feedback").data)

    def test_invalid_input_and_csrf_do_not_send_or_save(self):
        token = self.token()
        self.assertEqual(self.submit(token="invalid").status_code, 400)
        self.assertEqual(self.submit(token="אב").status_code, 400)
        for data in (
            {"message": " "}, {"message": "x" * 4001},
            {"category": "wrong"}, {"visibility": "wrong"},
        ):
            with self.subTest(data=data):
                self.assertEqual(self.submit(token=token, **data).status_code, 400)
        self.assertEqual(self.submit(message="א" * 4000, token=token).status_code, 302)
        self.assertEqual(self.send_email.call_count, 1)
        self.assertEqual(self.rows(), [])

    def test_email_failure_is_explicit_and_keeps_public_pending(self):
        self.send_email.side_effect = feedback.FeedbackDeliveryError()
        response = self.submit("private failure", token=self.token())
        self.assertEqual(response.status_code, 503)
        self.assertIn(b"may already have been sent", response.data)
        self.assertEqual(self.rows(), [])
        response = self.submit("public failure", "public", token=self.token())
        self.assertEqual(response.status_code, 302)
        self.assertIn(b"notification could not be confirmed", self.client.get(response.location).data)
        self.assertEqual(self.rows()[0]["status"], "pending")

    def test_missing_config_and_database_failure_are_explicit(self):
        app.config["FEEDBACK_RESEND_API_KEY"] = None
        self.assertEqual(self.client.get("/feedback").status_code, 503)
        self.assertEqual(self.client.post("/feedback").status_code, 413)
        self.assertEqual(self.client.get("/feedback/admin").status_code, 503)
        app.config["FEEDBACK_RESEND_API_KEY"] = "test-key"
        with patch("feedback._engine", side_effect=OperationalError("connection", {}, Exception())):
            response = self.client.get("/feedback")
            self.assertEqual(response.status_code, 503)
            self.assertIn(b"temporarily unavailable", response.data)
        self.send_email.assert_not_called()

    def test_database_failure_during_submission_does_not_send(self):
        token = self.token()
        with patch("feedback._engine", side_effect=OperationalError("connection", {}, Exception())):
            response = self.submit("unsaved", "public", token=token)
        self.assertEqual(response.status_code, 503)
        self.assertIn(b"temporarily unavailable", response.data)
        self.send_email.assert_not_called()
        self.assertEqual(self.rows(), [])

    def test_admin_auth_csrf_logout_and_throttle(self):
        token = self.token("/feedback/admin")
        with patch("feedback.time.time", return_value=time.time()):
            for _ in range(10):
                response = self.client.post("/feedback/admin", data={"csrf_token": token, "password": "wrong"})
                self.assertEqual(response.status_code, 401)
            self.assertEqual(self.client.post(
                "/feedback/admin", data={"csrf_token": token, "password": "wrong"}
            ).status_code, 429)
        self.client.environ_base["REMOTE_ADDR"] = "127.0.0.2"
        self.assertEqual(self.login().status_code, 302)
        self.assertEqual(self.client.post("/feedback/admin/1/approve", data={"csrf_token": "bad"}).status_code, 400)
        token = self.token("/feedback/admin")
        self.assertEqual(self.client.post("/feedback/admin/logout", data={"csrf_token": token}).status_code, 302)
        self.assertEqual(self.client.post("/feedback/admin/1/approve").status_code, 403)

    def test_submission_rate_limit_and_trusted_proxy(self):
        app.config["FEEDBACK_TRUST_ONE_PROXY"] = True
        token = self.token()
        headers = {"X-Forwarded-For": "203.0.113.1, 198.51.100.1"}
        data = {"csrf_token": token, "category": "feedback", "visibility": "private", "message": "hello"}
        with patch("feedback.time.time", return_value=time.time()):
            for _ in range(20):
                self.assertEqual(self.client.post("/feedback", data=data, headers=headers).status_code, 302)
            self.assertEqual(self.client.post("/feedback", data=data, headers=headers).status_code, 429)
            headers["X-Forwarded-For"] = "203.0.113.2, 198.51.100.1"
            self.assertEqual(self.client.post("/feedback", data=data, headers=headers).status_code, 429)
            headers["X-Forwarded-For"] = "198.51.100.2"
            self.assertEqual(self.client.post("/feedback", data=data, headers=headers).status_code, 302)
            headers["X-Forwarded-For"] = "not-an-address"
            self.assertEqual(self.client.post("/feedback", data=data, headers=headers).status_code, 400)

    def test_public_and_admin_pagination(self):
        with app.app_context(), feedback._engine().begin() as connection:
            connection.execute(feedback.messages.insert(), [
                {"category": "feedback", "message": f"entry {i}", "status": "approved"} for i in range(21)
            ])
        first = self.client.get("/feedback").data
        self.assertIn(b"Next", first)
        self.assertNotIn(b"entry 0<", first)
        self.assertIn(b"entry 0<", self.client.get("/feedback?page=2").data)
        self.assertEqual(self.client.get("/feedback?page=-1").status_code, 400)
        self.login()
        self.assertIn(b"entry 0<", self.client.get("/feedback/admin?page=2").data)

    def test_resend_request_contains_expected_payload(self):
        with app.app_context(), patch("feedback.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = b'{"id":"accepted"}'
            send_email_request("bug", "private", "hello")
            request = urlopen.call_args.args[0]
            body = json.loads(request.data)
            self.assertEqual(body["to"], ["to@example.com"])
            self.assertIn("hello", body["text"])
            self.assertEqual(request.full_url, "https://api.resend.com/emails")
            self.assertEqual(request.get_header("User-agent"), "LabProtocol/1.0")
            urlopen.assert_called_once()


if __name__ == "__main__":
    unittest.main()

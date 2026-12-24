"""Feedback submission, email notifications, and public moderation."""

import hashlib
import hmac
import ipaddress
import json
import secrets
import time
from threading import Lock
from urllib.error import URLError
from urllib.request import Request, urlopen

from flask import (
    Blueprint, abort, current_app, flash, redirect, render_template, request,
    session, url_for,
)
from sqlalchemy import (
    Column, DateTime, Integer, MetaData, String, Table, Text, create_engine,
    func, select, text, update,
)
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import check_password_hash


feedback = Blueprint("feedback", __name__, url_prefix="/feedback")
metadata = MetaData()
messages = Table(
    "feedback_messages", metadata,
    Column("id", Integer, primary_key=True),
    Column("category", String(40), nullable=False),
    Column("message", Text, nullable=False),
    Column("status", String(20), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
throttles = Table(
    "feedback_throttles", metadata,
    Column("bucket", String(64), primary_key=True),
    Column("window_start", Integer, primary_key=True),
    Column("attempts", Integer, nullable=False),
)
CATEGORIES = {
    "feedback": "General feedback",
    "bug": "Bug report",
    "change": "Change request",
    "protocol": "Protocol request",
}
_engine_lock = Lock()


class FeedbackConfigurationError(Exception):
    pass


class FeedbackDeliveryError(Exception):
    pass


def _check_config():
    required = (
        "FEEDBACK_DATABASE_URL", "FEEDBACK_RESEND_API_KEY", "FEEDBACK_FROM_EMAIL",
        "FEEDBACK_TO_EMAIL", "FEEDBACK_ADMIN_PASSWORD_HASH", "SECRET_KEY",
    )
    if any(not current_app.config.get(key) for key in required):
        raise FeedbackConfigurationError("Feedback is not configured.")
    if len(current_app.config["SECRET_KEY"]) < 32:
        raise FeedbackConfigurationError("Feedback session secret is too short.")


def _engine():
    _check_config()
    app = current_app._get_current_object()
    with _engine_lock:
        cached = app.extensions.get("feedback_engine")
        if cached is not None:
            return cached
        url = app.config["FEEDBACK_DATABASE_URL"]
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://"):]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        elif url.startswith("sqlite:"):
            if not (app.testing or app.config.get("FEEDBACK_ALLOW_LOCAL_SQLITE")):
                raise FeedbackConfigurationError("SQLite is restricted to local development.")
        elif not url.startswith("postgresql+psycopg://"):
            raise FeedbackConfigurationError("Unsupported feedback database.")
        options = {"pool_pre_ping": True}
        if url.startswith("postgresql+psycopg://"):
            options["connect_args"] = {"connect_timeout": 5}
        engine = create_engine(url, **options)
        try:
            metadata.create_all(engine)
        except SQLAlchemyError:
            engine.dispose()
            raise
        app.extensions["feedback_engine"] = engine
        return engine


def _csrf_token():
    if "feedback_csrf" not in session:
        session["feedback_csrf"] = secrets.token_urlsafe(32)
    return session["feedback_csrf"]


def _check_csrf():
    expected = session.get("feedback_csrf", "")
    supplied = request.form.get("csrf_token", "")
    if not expected or not supplied.isascii() or not hmac.compare_digest(expected, supplied):
        abort(400, "Invalid form token. Refresh the page and try again.")


def _throttle(purpose, limit, seconds):
    address = request.remote_addr or "unknown"
    if current_app.config.get("FEEDBACK_TRUST_ONE_PROXY"):
        forwarded = request.headers.get("X-Forwarded-For", "").rsplit(",", 1)[-1].strip()
        try:
            address = str(ipaddress.ip_address(forwarded))
        except ValueError:
            abort(400, "A valid client address is required.")
    key = current_app.config["SECRET_KEY"].encode("utf-8")
    bucket = hmac.new(key, f"{purpose}:{address}".encode("utf-8"), hashlib.sha256).hexdigest()
    now = int(time.time())
    window = now - now % seconds
    with _engine().begin() as connection:
        connection.execute(throttles.delete().where(throttles.c.window_start < now - 86400))
        attempts = connection.execute(text(
            "INSERT INTO feedback_throttles (bucket, window_start, attempts) "
            "VALUES (:bucket, :window, 1) "
            "ON CONFLICT (bucket, window_start) DO UPDATE "
            "SET attempts = feedback_throttles.attempts + 1 RETURNING attempts"
        ), {"bucket": bucket, "window": window}).scalar_one()
    if attempts > limit:
        abort(429, "Too many attempts. Please try again later.")


def _send_email(category, visibility, message):
    body = {
        "from": current_app.config["FEEDBACK_FROM_EMAIL"],
        "to": [current_app.config["FEEDBACK_TO_EMAIL"]],
        "subject": f"LabProtocol feedback: {CATEGORIES[category]}",
        "text": (
            f"Category: {CATEGORIES[category]}\n"
            f"Visibility requested: {visibility}\n\n{message}\n\n"
            + ("Review the public submission in the feedback administration page."
               if visibility == "public" else "This feedback is private.")
        ),
    }
    outbound = Request(
        "https://api.resend.com/emails",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + current_app.config["FEEDBACK_RESEND_API_KEY"],
            "Content-Type": "application/json",
            "User-Agent": "LabProtocol/1.0",
        },
        method="POST",
    )
    try:
        with urlopen(outbound, timeout=10) as response:
            payload = json.loads(response.read(65536))
    except (URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FeedbackDeliveryError("Email service did not confirm the submission.") from exc
    if not isinstance(payload, dict) or not payload.get("id"):
        raise FeedbackDeliveryError("Email service did not confirm the submission.")


def _page():
    value = request.args.get("page", "1")
    if not value.isascii() or not value.isdigit() or len(value) > 5 or int(value) < 1:
        abort(400, "Invalid page number.")
    return int(value)


def _approved(page):
    with _engine().connect() as connection:
        return connection.execute(
            select(messages.c.category, messages.c.message, messages.c.created_at)
            .where(messages.c.status == "approved")
            .order_by(messages.c.id.desc()).offset((page - 1) * 20).limit(21)
        ).mappings().all()


def _render_feedback(error=None, status=200):
    try:
        page = _page()
        approved = _approved(page)
    except (FeedbackConfigurationError, SQLAlchemyError) as exc:
        current_app.logger.error("Feedback unavailable: %s", type(exc).__name__)
        return render_template("feedback.html", unavailable=True, error=(
            "Feedback is temporarily unavailable. Please contact the site administrator."
        ), categories=CATEGORIES), 503
    return render_template(
        "feedback.html", unavailable=False, error=error, approved=approved[:20],
        page=page, has_next=len(approved) > 20, categories=CATEGORIES, csrf_token=_csrf_token(),
    ), status


@feedback.after_request
def _no_cache(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@feedback.route("", methods=["GET", "POST"])
def index():
    if request.method == "GET":
        return _render_feedback()
    if request.content_length is None or request.content_length > 65536:
        abort(413)
    try:
        _check_config()
        _check_csrf()
        _throttle("submit", 20, 600)
        category = request.form.get("category", "")
        visibility = request.form.get("visibility", "")
        message = request.form.get("message", "").strip()
        if category not in CATEGORIES or visibility not in ("private", "public"):
            return _render_feedback("Choose a valid category and visibility.", 400)
        if not 1 <= len(message) <= 4000:
            return _render_feedback("Enter a message of 1–4000 characters.", 400)

        if visibility == "public":
            with _engine().begin() as connection:
                connection.execute(messages.insert().values(
                    category=category, message=message, status="pending"
                ))
        try:
            _send_email(category, visibility, message)
        except FeedbackDeliveryError as exc:
            current_app.logger.error("Feedback email failed: %s", type(exc).__name__)
            if visibility == "public":
                flash(
                    "Your feedback was saved for review, but email notification could not be "
                    "confirmed. Please do not resubmit.", "warning"
                )
                return redirect(url_for("feedback.index"))
            return _render_feedback(
                "The email service did not confirm delivery. Your private feedback was not "
                "saved; it may already have been sent. Contact the administrator before retrying.", 503
            )
        flash(
            "Your feedback was submitted and the email service accepted the notification."
            + (" It will appear publicly only after approval." if visibility == "public" else ""),
            "success",
        )
        return redirect(url_for("feedback.index"))
    except (FeedbackConfigurationError, SQLAlchemyError) as exc:
        current_app.logger.error("Feedback submission unavailable: %s", type(exc).__name__)
        return _render_feedback("Feedback could not be submitted. Please try again later.", 503)


@feedback.route("/admin", methods=["GET", "POST"])
def admin():
    try:
        _check_config()
        if request.method == "POST":
            if request.content_length is None or request.content_length > 8192:
                abort(413)
            _check_csrf()
            _throttle("login", 10, 900)
            password = request.form.get("password", "")
            try:
                password_valid = len(password) <= 256 and check_password_hash(
                    current_app.config["FEEDBACK_ADMIN_PASSWORD_HASH"], password
                )
            except ValueError as exc:
                raise FeedbackConfigurationError("Invalid administrator password hash.") from exc
            if not password_valid:
                return render_template("feedback_admin.html", logged_in=False,
                                       error="Invalid password.", csrf_token=_csrf_token()), 401
            session.clear()
            session.permanent = True
            session["feedback_admin"] = True
            return redirect(url_for("feedback.admin"))
        if not session.get("feedback_admin"):
            return render_template("feedback_admin.html", logged_in=False, csrf_token=_csrf_token())
        page = _page()
        with _engine().connect() as connection:
            entries = connection.execute(
                select(messages).order_by(messages.c.id.desc()).offset((page - 1) * 20).limit(21)
            ).mappings().all()
        return render_template(
            "feedback_admin.html", logged_in=True, entries=entries[:20],
            page=page, has_next=len(entries) > 20,
            categories=CATEGORIES, csrf_token=_csrf_token(),
        )
    except (FeedbackConfigurationError, SQLAlchemyError) as exc:
        current_app.logger.error("Feedback administration unavailable: %s", type(exc).__name__)
        return render_template("feedback_admin.html", unavailable=True), 503


@feedback.post("/admin/<int:message_id>/<action>")
def moderate(message_id, action):
    if not session.get("feedback_admin"):
        abort(403)
    if request.content_length is None or request.content_length > 8192:
        abort(413)
    _check_csrf()
    if action not in ("approve", "hide"):
        abort(404)
    try:
        with _engine().begin() as connection:
            result = connection.execute(
                update(messages).where(messages.c.id == message_id)
                .values(status="approved" if action == "approve" else "hidden")
            )
            if result.rowcount != 1:
                abort(404)
    except (FeedbackConfigurationError, SQLAlchemyError) as exc:
        current_app.logger.error("Feedback moderation unavailable: %s", type(exc).__name__)
        abort(503, "Feedback could not be updated.")
    return redirect(url_for("feedback.admin"))


@feedback.post("/admin/logout")
def logout():
    if request.content_length is None or request.content_length > 8192:
        abort(413)
    _check_csrf()
    session.clear()
    return redirect(url_for("feedback.admin"))

"""Tests for the Direct-zol RNA isolation workflow."""

import io
import unittest

from docx import Document

from app import app
from direct_zol import build_direct_zol_protocol


class DirectZolTests(unittest.TestCase):
    def test_dnase_reagent_quantities_and_loading(self):
        protocol = build_direct_zol_protocol(3, 400, 50, True)
        reagents = {row["name"]: row for row in protocol["reagents"]}
        self.assertEqual(reagents["Ethanol (95–100%)"]["total"], 1200)
        self.assertEqual(reagents["Direct-zol RNA PreWash, prepared"]["total"], 2400)
        self.assertEqual(reagents["RNA Wash Buffer, prepared"]["total"], 3300)
        self.assertEqual(reagents["Reconstituted DNase I (6 U/µL)"]["total"], 15)
        self.assertEqual(reagents["DNA Digestion Buffer"]["total"], 225)
        self.assertEqual(reagents["DNase/RNase-free water for elution"]["total"], 150)
        text = "\n".join(protocol["steps"])
        self.assertIn("800 µL mixture", text)
        self.assertIn("2 load(s) per sample", text)
        self.assertIn("15 minutes", text)

    def test_omitting_dnase_and_boundary_volumes(self):
        protocol = build_direct_zol_protocol(2, 350, 25, False)
        reagents = {row["name"]: row for row in protocol["reagents"]}
        self.assertEqual(reagents["RNA Wash Buffer, prepared"]["total"], 1400)
        self.assertNotIn("DNA Digestion Buffer", reagents)
        self.assertIn("1 load(s) per sample", "\n".join(protocol["steps"]))
        self.assertIn("residual DNA may remain", "\n".join(protocol["preparation"]))
        self.assertNotIn("15 minutes", "\n".join(protocol["steps"]))

    def test_rejects_invalid_inputs(self):
        for args in [
            (0, 400, 50, True), (1.5, 400, 50, True),
            (1, 0, 50, True), (1, float("nan"), 50, True),
            (1, 400, 24.9, True), (1, 400, float("inf"), True),
            (1, 400, 50, "yes"), (10 ** 400, 400, 50, True),
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                build_direct_zol_protocol(*args)


class DirectZolRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.data = {
            "num_samples": "3",
            "lysate_volume": "400",
            "elution_volume": "50",
            "dnase": "yes",
        }

    def test_navigation_and_form(self):
        for path in ("/", "/new-protocol"):
            self.assertIn(b"/rna-isolation/direct-zol", self.client.get(path).data)
        response = self.client.get("/rna-isolation/direct-zol")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"already lysed", response.data)

    def test_calculation_and_word_export_match(self):
        response = self.client.post("/rna-isolation/direct-zol", data=self.data)
        html = response.get_data(as_text=True)
        self.assertIn("2 load(s) per sample", html)
        self.assertIn("RNA Wash Buffer, prepared", html)
        self.assertIn("3300", html)
        response = self.client.post(
            "/rna-isolation/direct-zol", data={**self.data, "action": "download_docx"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("direct_zol_rna_isolation.docx", response.headers["Content-Disposition"])
        document = Document(io.BytesIO(response.data))
        paragraphs = "\n".join(p.text for p in document.paragraphs)
        tables = "\n".join(cell.text for table in document.tables
                           for row in table.rows for cell in row.cells)
        self.assertIn("2 load(s) per sample", paragraphs)
        self.assertIn("15 minutes", paragraphs)
        self.assertIn("RNA Wash Buffer, prepared", tables)
        self.assertIn("3300", tables)

    def test_omitted_dnase_and_invalid_download(self):
        response = self.client.post("/rna-isolation/direct-zol", data={**self.data, "dnase": "no"})
        self.assertIn(b"residual DNA may remain", response.data)
        self.assertNotIn(b"DNA Digestion Buffer", response.data)
        response = self.client.post("/rna-isolation/direct-zol", data={
            **self.data, "elution_volume": "24", "action": "download_docx",
        })
        self.assertIn(b"at least 25", response.data)
        self.assertNotIn("attachment", response.headers.get("Content-Disposition", ""))

    def test_word_rounds_reagents_and_procedure_from_unrounded_values(self):
        data = {**self.data, "lysate_volume": "101.2345", "elution_volume": "25.6789",
                "num_samples": "2", "action": "download_docx"}
        response = self.client.post("/rna-isolation/direct-zol", data=data)
        self.assertEqual(response.status_code, 200)
        document = Document(io.BytesIO(response.data))
        text = "\n".join(p.text for p in document.paragraphs)
        rows = {row.cells[0].text: [cell.text for cell in row.cells]
                for row in document.tables[0].rows[1:]}
        self.assertEqual(rows["Ethanol (95–100%)"][1:], ["101.23", "202.47"])
        self.assertIn("mix 101.23 µL lysate", text)
        self.assertIn("Load the 202.47 µL mixture", text)
        self.assertIn("Apply 25.68 µL", text)


if __name__ == "__main__":
    unittest.main()

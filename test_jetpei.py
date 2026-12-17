from io import BytesIO
import unittest

from docx import Document
from werkzeug.datastructures import MultiDict

from app import app
from jetpei_calculations import calculate_jetpei_master_mix
from test_hbs import HiddenFormParser


def example_acids():
    return [
        {"name": "pGFP", "amount_per_well_ng": 750,
         "stock_concentration_ng_per_ul": 500},
        {"name": "pGEM", "amount_per_well_ng": 500,
         "stock_concentration_ng_per_ul": 500},
        {"name": "HMW Poly(I:C)", "amount_per_well_ng": 3750,
         "stock_concentration_ng_per_ul": 500},
    ]


class JetpeiCalculationTests(unittest.TestCase):
    def test_priority_10cm_example_includes_all_components_and_excess(self):
        mix = calculate_jetpei_master_mix(
            example_acids(), 3, 10, {"pei_per_vessel_ul": None}, 250
        )
        self.assertAlmostEqual(mix["preparation_wells"], 3.3)
        self.assertAlmostEqual(mix["diluent_per_tube_total_ul"], 825)
        self.assertAlmostEqual(mix["reagent_volume_ul"], 33)
        self.assertEqual(mix["reagent_volume_per_well_ul"], 10)
        for acid, total in zip(mix["nucleic_acids"], (4.95, 3.3, 24.75)):
            self.assertAlmostEqual(acid["total_volume_ul"], total)
        self.assertAlmostEqual(mix["transfection_mixture_volume_per_reaction_ul"], 520)
        self.assertAlmostEqual(mix["total_mixture_volume_ul"], 1716)

    def test_control_carrier_and_fixed_older_pei_amount(self):
        control = calculate_jetpei_master_mix(
            [example_acids()[0]], 3, 10, {"pei_per_vessel_ul": None},
            250, 5000, 500
        )
        carrier = control["nucleic_acids"][1]
        self.assertEqual(carrier["amount_per_well_ng"], 4250)
        self.assertEqual(carrier["volume_per_well_ul"], 8.5)
        self.assertAlmostEqual(carrier["total_volume_ul"], 28.05)

        old = calculate_jetpei_master_mix(
            [{"name": "DNA", "amount_per_well_ng": 500,
              "stock_concentration_ng_per_ul": 500}],
            3, 10, {"pei_per_vessel_ul": 0.7}, 14
        )
        self.assertAlmostEqual(old["reagent_volume_ul"], 2.31)
        self.assertAlmostEqual(old["diluent_per_tube_total_ul"], 46.2)
        self.assertAlmostEqual(old["transfection_mixture_volume_per_reaction_ul"], 29.7)

    def test_rejects_missing_diluent_missing_nucleic_acid_and_excess_target(self):
        for value in (None, 0, float("nan")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                calculate_jetpei_master_mix(example_acids(), 1, 0, {"pei_per_vessel_ul": 1.5}, value)
        with self.assertRaisesRegex(ValueError, "positive nucleic-acid"):
            calculate_jetpei_master_mix([], 1, 0, {"pei_per_vessel_ul": None}, 250)
        with self.assertRaisesRegex(ValueError, "exceeds the target"):
            calculate_jetpei_master_mix(example_acids(), 1, 0, {"pei_per_vessel_ul": None}, 250, 1000)


class JetpeiRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.form = {
            "strains": ["WT", "Mutant", "Mutant2"], "treatments": "Experimental",
            "technical_replicates": "1", "culture_format": "100_mm_dish",
            "group_replicates_0": "1", "group_replicates_1": "1",
            "group_replicates_2": "1", "preparation_excess_percent": "10",
            "temperature_celsius": "37", "co2_percent": "5",
            "incubation_time_hours": "8", "protocol_name": "jetPEI example",
            "acid_name_0": ["pGFP", "pGEM", "HMW Poly(I:C)"],
            "acid_amount_0": ["750", "500", "3750"],
            "acid_concentration_0": ["500", "500", "500"]
        }

    def test_10cm_workflow_and_word_export(self):
        for url in ("/", "/new-protocol"):
            self.assertIn(b"/transfection/jetpei", self.client.get(url).data)
        setup = self.client.post("/transfection/jetpei", data={
            **self.form, "stage": "setup"
        })
        self.assertIn(b"value=\"8\"", setup.data)
        self.assertIn(b"250", setup.data)
        generated = self.client.post("/transfection/jetpei", data={
            **self.form, "stage": "generate_protocol"
        })
        self.assertEqual(generated.status_code, 200)
        text = generated.get_data(as_text=True)
        for value in ("825", "Opti-MEM", "33", "520", "65 °C", "15–20 minutes",
                      "figure-8", "8 hours", "instead of 500"):
            self.assertIn(value, text)
        self.assertNotIn("JetPRIME ratio", text)
        parser = HiddenFormParser()
        parser.feed(text)
        form = next(MultiDict(form) for form in parser.forms
                    if ("stage", "download_docx") in form)
        download = self.client.post("/transfection/jetpei", data=form)
        self.assertEqual(download.status_code, 200)
        doc = Document(BytesIO(download.data))
        doc_text = "\n".join(
            [p.text for p in doc.paragraphs]
            + [cell.text for table in doc.tables for row in table.rows for cell in row.cells]
        )
        for value in ("825", "Opti-MEM", "33", "520", "15–20 minutes", "instead of 500"):
            self.assertIn(value, doc_text)

    def test_other_formats_require_diluent_and_preserve_it(self):
        form = {
            **self.form, "culture_format": "24_well_plate",
            "acid_name_0": ["DNA"], "acid_amount_0": ["500"],
            "acid_concentration_0": ["500"],
        }
        missing = self.client.post("/transfection/jetpei", data={
            **form, "stage": "generate_protocol"
        })
        self.assertIn(b"Enter the confirmed diluent volume per tube", missing.data)
        generated = self.client.post("/transfection/jetpei", data={
            **form, "stage": "generate_protocol",
            "jetpei_diluent_per_tube_24_well_plate": "14"
        })
        text = generated.get_data(as_text=True)
        for value in ("46.2", "2.31", "29.7", "15–30 minutes", "1 mg/mL"):
            self.assertIn(value, text)
        self.assertNotIn("TRIzol", text)
        parser = HiddenFormParser()
        parser.feed(text)
        download_form = next(MultiDict(f) for f in parser.forms
                             if ("stage", "download_docx") in f)
        self.assertEqual(download_form["jetpei_diluent_per_tube_24_well_plate"], "14.0")
        edited_form = download_form.copy()
        edited_form.add("action", "edit_details")
        edited = self.client.post("/transfection/jetpei", data=edited_form)
        self.assertIn(b'name="jetpei_diluent_per_tube_24_well_plate"', edited.data)
        self.assertIn(b'value="14.0"', edited.data)
        self.assertEqual(self.client.post(
            "/transfection/jetpei", data=download_form
        ).status_code, 200)

        twelve = self.client.post("/transfection/jetpei", data={
            **form, "stage": "setup", "culture_format": "12_well_plate"
        })
        self.assertIn(b"100", twelve.data)
        self.assertIn(b"30", twelve.data)


if __name__ == "__main__":
    unittest.main()

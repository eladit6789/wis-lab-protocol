from io import BytesIO
import unittest

from docx import Document

from app import app
import test_hbs


class ExperimentBuilderTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.experiment = {
            "format": "labprotocol-experiment", "version": 1,
            "name": "Reporter experiment", "background": "Background text",
            "aim": "Measure reporter", "method": "Overall plan", "steps": []
        }

    def test_navigation_is_available_and_marks_current_section(self):
        pages = {
            "/": ("/", "Home"),
            "/new-protocol": ("/new-protocol", "Protocols"),
            "/experiment": ("/experiment", "Experiment builder"),
            "/transfection/jetprime": ("/new-protocol", "Protocols"),
            "/cdna": ("/new-protocol", "Protocols"),
            "/rna-isolation/direct-zol": ("/new-protocol", "Protocols"),
            "/dilution": ("/dilution", "Dilution calculator"),
        }
        for path, (active_path, label) in pages.items():
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                self.assertIn('aria-label="Main navigation"', html)
                self.assertIn(
                    f'href="{active_path}" aria-current="page">{label}</a>',
                    html
                )
                self.assertIn('href="/static/site.css"', html)

    def test_protocol_directory_links_to_all_methods(self):
        response = self.client.get("/new-protocol")
        html = response.get_data(as_text=True)
        for path in ("/transfection/jetprime", "/transfection/lipofectamine",
                     "/transfection/hbs", "/transfection/jetpei", "/cdna",
                     "/rna-isolation/direct-zol", "/experiment"):
            with self.subTest(path=path):
                self.assertIn(f'href="{path}"', html)

    def test_tools_menu_contains_dilution_calculator(self):
        response = self.client.get("/")
        html = response.get_data(as_text=True)
        menu = html.split('<details class="site-nav__tools', 1)[1].split(
            "</details>", 1
        )[0]
        self.assertIn("<summary>Tools</summary>", menu)
        self.assertIn('href="/dilution">Dilution calculator</a>', menu)

    def transfection_step(self, method):
        source = test_hbs.HbsRouteTests()
        source.setUp()
        form = {
            **source.form, "stage": "generate_protocol",
            "jetpei_diluent_per_tube_24_well_plate": "14"
        }
        response = self.client.post(f"/transfection/{method}", data=form)
        self.assertIn(b"Download Word document", response.data)
        parser = test_hbs.HiddenFormParser()
        parser.feed(response.get_data(as_text=True))
        fields = next(form for form in parser.forms
                      if ("stage", "download_docx") in form)
        return {
            "id": method, "type": "transfection", "method": method,
            "fields": [list(pair) for pair in fields
                       if pair[0] not in ("stage", "action")]
        }

    def test_all_transfections_export_with_custom_steps_in_order(self):
        for method in ("hbs", "jetprime", "lipofectamine", "jetpei"):
            with self.subTest(method=method):
                self.experiment["steps"] = [
                    {"id": "before", "type": "custom", "name": "Lysis",
                     "instructions": "User lysis instructions"},
                    self.transfection_step(method),
                    {"id": "after", "type": "custom", "name": "RNA isolation",
                     "instructions": "User RNA instructions"}
                ]
                self.assertEqual(self.client.post(
                    "/experiment/validate", json=self.experiment
                ).status_code, 200)
                response = self.client.post("/experiment/download", json=self.experiment)
                self.assertEqual(response.status_code, 200)
                document = Document(BytesIO(response.data))
                paragraphs = [paragraph.text for paragraph in document.paragraphs]
                text = "\n".join(paragraphs)
                tables = "\n".join(cell.text for table in document.tables
                                   for row in table.rows for cell in row.cells)
                self.assertNotIn("Plate Layout", text)
                for value in ("Reporter experiment", "Background text", "Measure reporter",
                              "Overall plan", "User lysis instructions", "User RNA instructions",
                              "confirm compatibility", "HBS example"):
                    self.assertIn(value, text)
                self.assertLess(text.index("User lysis instructions"), text.index("HBS example"))
                self.assertLess(text.index("HBS example"), text.index("User RNA instructions"))
                self.assertIn("Firefly", tables)
                self.assertIn("WT", tables)
                if method == "hbs":
                    self.assertIn("203.9", tables)
                    self.assertIn("Confirm before use", text)

    def test_manual_layouts_are_exported_in_order_with_exact_wells(self):
        self.experiment["steps"] = [
            {"id": "layout", "type": "plate_layout", "plates": [
                {"format": "24", "wells": {
                    "D6": {"cell": "Mutant", "treatment": "Drug"},
                    "A2": {"cell": "WT", "treatment": "Control"},
                }},
                {"format": "384", "wells": {
                    "P24": {"cell": "WT", "treatment": "Drug"}
                }}
            ]},
            self.transfection_step("hbs")
        ]
        self.assertEqual(self.client.post(
            "/experiment/validate", json=self.experiment
        ).status_code, 200)
        response = self.client.post("/experiment/download", json=self.experiment)
        self.assertEqual(response.status_code, 200)
        document = Document(BytesIO(response.data))
        paragraphs = [p.text for p in document.paragraphs]
        self.assertLess(paragraphs.index("1. Plate layout"),
                        paragraphs.index("2. Cell transfection"))
        self.assertIn("Plate 1 (24-well)", paragraphs)
        self.assertIn("Plate 2 (384-well)", paragraphs)
        self.assertIn("Columns 19–24", paragraphs)
        self.assertIn("independent of transfection calculations", "\n".join(paragraphs))
        first = document.tables[0]
        self.assertEqual(first.cell(0, 0).text, "A1\nEmpty")
        self.assertEqual(first.cell(0, 1).text, "A2\nWT\nControl")
        self.assertEqual(first.cell(3, 5).text, "D6\nMutant\nDrug")
        last_panel = document.tables[4]
        self.assertEqual(last_panel.cell(15, 5).text, "P24\nWT\nDrug")

    def test_layout_validation_rejects_bad_wells_and_empty_layout_on_export(self):
        step = {"id": "layout", "type": "plate_layout", "plates": []}
        self.experiment["steps"] = [step]
        self.assertEqual(self.client.post(
            "/experiment/validate", json=self.experiment
        ).status_code, 200)
        self.assertIn("add at least one plate", self.client.post(
            "/experiment/download", json=self.experiment
        ).get_json()["error"])
        step["plates"] = [{"format": "6", "wells": {
            "C1": {"cell": "WT", "treatment": "Control"}
        }}]
        self.assertEqual(self.client.post(
            "/experiment/validate", json=self.experiment
        ).status_code, 400)

    def test_layout_lists_and_existing_layouts_validate(self):
        step = {"id": "layout", "type": "plate_layout", "plates": [{
            "format": "6", "wells": {
                "A1": {"cell": "WT", "treatment": "Control"}
            }
        }]}
        self.experiment["steps"] = [step]
        self.assertEqual(self.client.post(
            "/experiment/validate", json=self.experiment
        ).status_code, 200)
        step["cell_types"] = ["WT", "Mutant"]
        step["treatments"] = ["Control", "Drug"]
        self.assertEqual(self.client.post(
            "/experiment/validate", json=self.experiment
        ).status_code, 200)
        step["cell_types"] = ["Mutant"]
        response = self.client.post("/experiment/validate", json=self.experiment)
        self.assertEqual(response.status_code, 400)
        self.assertIn("assigned cell", response.get_json()["error"])
        step["cell_types"] = ["WT", "WT"]
        self.assertEqual(self.client.post(
            "/experiment/validate", json=self.experiment
        ).status_code, 400)

    def test_partial_wells_are_saved_and_labeled_in_word(self):
        self.experiment["steps"] = [{
            "id": "layout", "type": "plate_layout",
            "cell_types": ["WT"], "treatments": ["Drug"],
            "plates": [{"format": "6", "wells": {
                "A1": {"cell": "WT", "treatment": ""},
                "A2": {"cell": "", "treatment": "Drug"},
                "B2": {"cell": "WT", "treatment": "Drug"},
            }}]
        }]
        self.assertEqual(self.client.post(
            "/experiment/validate", json=self.experiment
        ).status_code, 200)
        response = self.client.post("/experiment/download", json=self.experiment)
        self.assertEqual(response.status_code, 200)
        layout = Document(BytesIO(response.data)).tables[0]
        self.assertEqual(layout.cell(0, 0).text, "A1\nWT\nTreatment not assigned")
        self.assertEqual(layout.cell(0, 1).text, "A2\nCell type not assigned\nDrug")
        self.assertEqual(layout.cell(1, 1).text, "B2\nWT\nDrug")
        self.assertEqual(layout.cell(1, 2).text, "B3\nEmpty")

    def test_empty_optional_sections_are_omitted_from_word_document(self):
        self.experiment["steps"] = [
            {"id": "a", "type": "custom", "name": "PCR",
             "instructions": "User instructions"}
        ]
        for background, aim, method in (
            ("", "", "Overall plan"),
            ("Background text", "", ""),
            ("", "Measure reporter", ""),
            ("", "", ""),
        ):
            with self.subTest(background=background, aim=aim, method=method):
                experiment = {**self.experiment, "background": background,
                              "aim": aim, "method": method}
                response = self.client.post("/experiment/download", json=experiment)
                self.assertEqual(response.status_code, 200)
                paragraphs = [p.text for p in Document(BytesIO(response.data)).paragraphs]
                self.assertEqual("Background and Aim" in paragraphs, bool(background or aim))
                self.assertEqual("Overall method" in paragraphs, bool(method))
                self.assertNotIn("Not specified.", paragraphs)
                for value in (background, aim, method):
                    if value:
                        self.assertIn(value, paragraphs)

    def test_existing_background_and_aim_share_one_word_section(self):
        self.experiment["steps"] = [
            {"id": "a", "type": "custom", "name": "PCR",
             "instructions": "User instructions"}
        ]
        response = self.client.post("/experiment/download", json=self.experiment)
        self.assertEqual(response.status_code, 200)
        paragraphs = [p.text for p in Document(BytesIO(response.data)).paragraphs]
        self.assertIn("Background and Aim", paragraphs)
        self.assertIn("Background text\n\nMeasure reporter", paragraphs)
        self.assertNotIn("Background", paragraphs)
        self.assertNotIn("Aim", paragraphs)

    def test_invalid_or_incomplete_experiments_show_errors(self):
        self.assertEqual(self.client.post("/experiment/validate", json={}).status_code, 400)
        self.assertEqual(self.client.post("/experiment/download", json=self.experiment).status_code, 400)
        self.experiment["steps"] = [
            {"id": "a", "type": "custom", "name": "PCR", "instructions": ""}
        ]
        self.assertEqual(self.client.post("/experiment/validate", json=self.experiment).status_code, 200)
        response = self.client.post("/experiment/download", json=self.experiment)
        self.assertIn("enter a name and instructions", response.get_json()["error"])
        self.experiment["steps"] = [self.transfection_step("hbs")]
        self.experiment["steps"][0]["fields"] = [
            pair for pair in self.experiment["steps"][0]["fields"]
            if pair[0] != "culture_format"
        ]
        response = self.client.post("/experiment/download", json=self.experiment)
        self.assertEqual(response.status_code, 400)
        self.assertIn("Select a valid culture format", response.get_json()["error"])
        self.experiment["steps"][0]["method"] = []
        self.assertEqual(self.client.post("/experiment/validate", json=self.experiment).status_code, 400)


if __name__ == "__main__":
    unittest.main()

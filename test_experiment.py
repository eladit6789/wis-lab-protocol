from io import BytesIO
from html.parser import HTMLParser
import unittest
from unittest.mock import patch
from urllib.parse import unquote
from xml.etree import ElementTree

from docx import Document

from app import app, _validate_experiment
import test_hbs


class ExperimentBuilderTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.experiment = {
            "format": "labprotocol-experiment", "version": 1,
            "name": "Reporter experiment", "background": "Background text",
            "aim": "Measure reporter", "method": "Overall plan", "steps": []
        }

    def test_pages_include_svg_favicon_in_head(self):
        class IconParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.in_head = False
                self.icons = []

            def handle_starttag(self, tag, attrs):
                if tag == "head":
                    self.in_head = True
                attributes = dict(attrs)
                if self.in_head and tag == "link" and attributes.get("rel") == "icon":
                    self.icons.append(attributes)

            def handle_endtag(self, tag):
                if tag == "head":
                    self.in_head = False

        pages = [self.client.get(path) for path in (
            "/", "/new-protocol", "/experiment", "/transfection/hbs",
            "/cdna", "/rna-isolation/direct-zol", "/dilution",
        )]
        hbs = test_hbs.HbsRouteTests()
        hbs.setUp()
        pages.append(self.client.post(
            "/transfection/hbs", data={**hbs.form, "stage": "generate_protocol"}
        ))
        with patch("feedback._page", return_value=1), \
             patch("feedback._approved", return_value=[]), \
             patch("feedback._csrf_token", return_value="token"):
            pages.append(self.client.get("/feedback"))

        for response in pages:
            with self.subTest(path=response.request.path):
                self.assertEqual(response.status_code, 200)
                parser = IconParser()
                parser.feed(response.get_data(as_text=True))
                self.assertEqual(len(parser.icons), 1)
                icon = parser.icons[0]
                self.assertEqual(icon["type"], "image/svg+xml")
                self.assertTrue(icon["href"].startswith("data:image/svg+xml,"))
                svg = ElementTree.fromstring(unquote(icon["href"].split(",", 1)[1]))
                self.assertEqual(svg.tag, "{http://www.w3.org/2000/svg}svg")
                self.assertEqual("".join(svg.itertext()), "\U0001f9ea")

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
        self.assertGreater(html.index('href="/feedback">Feedback</a>'),
                           html.index("</details>"))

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

    def test_transfection_word_rounding_and_reagent_order_for_all_methods(self):
        source = test_hbs.HbsRouteTests()
        source.setUp()
        form = {
            **source.form, "stage": "download_docx",
            "jetpei_diluent_per_tube_24_well_plate": "14",
            "acid_name_0": ["Firefly", "Renilla 1.234", "GFP"],
            "acid_concentration_0": ["50", "28.8", "25000"],
        }
        preview = self.client.post("/transfection/hbs", data={**form, "stage": "generate_protocol"})
        self.assertIn("5.208333333 µL", preview.get_data(as_text=True))
        for method in ("hbs", "jetprime", "lipofectamine", "jetpei"):
            with self.subTest(method=method):
                response = self.client.post(f"/transfection/{method}", data=form)
                self.assertEqual(response.status_code, 200)
                document = Document(BytesIO(response.data))
                paragraphs = "\n".join(p.text for p in document.paragraphs)
                table = document.tables[1]
                rows = {row.cells[0].text: [cell.text for cell in row.cells]
                        for row in table.rows[1:]}
                order = list(rows)
                self.assertEqual(rows["Renilla 1.234"][3:], ["1.04 µL", "5.21 µL"])
                self.assertEqual(rows["GFP"][3:], ["<0.01 µL", "<0.01 µL"])
                self.assertIn("Renilla 1.234", paragraphs)
                self.assertIn("5.21 µL", paragraphs)
                self.assertIn("<0.01 µL", paragraphs)
                self.assertIn("verify exact values before use", paragraphs)
                acids = [name for name in order if name in
                         ("Empty Vector (pGEM)", "Firefly", "Renilla 1.234", "GFP")]
                if method == "hbs":
                    self.assertEqual(order, ["DDW", *acids, "CaCl2 (2.5 M)", "2x HBS"])
                else:
                    reagent = "JetPRIME" if method == "jetprime" else (
                        "Lipofectamine 2000" if method == "lipofectamine" else "jetPEI / PEI"
                    )
                    buffer = next(name for name in order if name not in acids and name != reagent)
                    expected = ([buffer, *acids, reagent] if method == "jetpei"
                                else [*acids, buffer, reagent])
                    self.assertEqual(order, expected)
                    if method in ("jetpei", "lipofectamine"):
                        self.assertIn("buffer row is the total for both tubes", paragraphs)
                    if method == "jetpei":
                        self.assertEqual(rows[buffer][4], "140 µL")
                        self.assertIn("Tube 1: add 70 µL", paragraphs)
                        self.assertIn("Tube 2: add 70 µL", paragraphs)

    def test_lipofectamine_word_rounds_split_buffer_independently(self):
        source = test_hbs.HbsRouteTests()
        source.setUp()
        form = {
            **source.form, "stage": "download_docx", "culture_format": "96_well_plate",
            "group_replicates_0": "1", "technical_replicates": "1",
        }
        response = self.client.post("/transfection/lipofectamine", data=form)
        document = Document(BytesIO(response.data))
        paragraphs = "\n".join(p.text for p in document.paragraphs)
        rows = {row.cells[0].text: [cell.text for cell in row.cells]
                for row in document.tables[1].rows[1:]}
        self.assertEqual(rows["Opti-MEM"][4], "16.67 µL")
        self.assertIn("8.33 µL of Opti-MEM", paragraphs)
        self.assertIn("totals may differ from displayed components", paragraphs)

    def test_combined_transfection_word_rounds_without_changing_user_text(self):
        layout, step = self.linked_transfection_steps("hbs")
        for field in step["fields"]:
            if field == ["acid_concentration_0", "30.0"]:
                field[1] = "28.8"
        self.experiment["background"] = "Sample 1.234 remains unchanged."
        self.experiment["steps"] = [layout, step]
        response = self.client.post("/experiment/download", json=self.experiment)
        self.assertEqual(response.status_code, 200)
        document = Document(BytesIO(response.data))
        paragraphs = "\n".join(p.text for p in document.paragraphs)
        rows = [row for table in document.tables for row in table.rows
                if len(row.cells) == 5 and row.cells[0].text == "Renilla"]
        self.assertEqual(rows[0].cells[3].text, "1.04 µL")
        self.assertIn("1.04 µL", paragraphs)
        self.assertIn("Sample 1.234 remains unchanged.", paragraphs)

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

    def linked_rna_steps(self):
        layout = {
            "id": "layout", "type": "plate_layout",
            "plates": [
                {"id": "plate-one", "format": "6", "wells": {
                    "A1": {"cell": "WT", "treatment": "Control"},
                    "A2": {"cell": "WT", "treatment": ""},
                }},
                {"id": "plate-two", "format": "6", "wells": {
                    "B1": {"cell": "Mutant", "treatment": "Drug"},
                }},
            ],
        }
        rna = {
            "id": "rna", "type": "rna_isolation", "source_layout_id": "layout",
            "samples": [
                {"plate_id": "plate-one", "plate_format": "6", "well": "A1",
                 "cell": "WT", "treatment": "Control"},
                {"plate_id": "plate-two", "plate_format": "6", "well": "B1",
                 "cell": "Mutant", "treatment": "Drug"},
            ],
            "lysate_volume": "400", "elution_volume": "50", "dnase": "yes",
        }
        return layout, rna

    def test_linked_rna_export_includes_selected_samples_and_reagent_totals(self):
        layout, rna = self.linked_rna_steps()
        self.experiment["steps"] = [layout, rna]
        self.assertEqual(self.client.post("/experiment/validate", json=self.experiment).status_code, 200)
        response = self.client.post("/experiment/download", json=self.experiment)
        self.assertEqual(response.status_code, 200)
        document = Document(BytesIO(response.data))
        paragraphs = "\n".join(p.text for p in document.paragraphs)
        self.assertIn("one separate sample per well", paragraphs)
        self.assertIn("Samples must already be lysed", paragraphs)
        self.assertIn("Samples: 2", paragraphs)
        sample_table = document.tables[2]
        self.assertEqual([cell.text for cell in sample_table.rows[1].cells],
                         ["Sample 1", "Plate 1, A1", "WT", "Control"])
        self.assertEqual([cell.text for cell in sample_table.rows[2].cells],
                         ["Sample 2", "Plate 2, B1", "Mutant", "Drug"])
        reagent_table = document.tables[3]
        self.assertEqual([cell.text for cell in reagent_table.rows[1].cells],
                         ["Ethanol (95–100%)", "400", "800"])

    def test_linked_rna_rejects_stale_missing_or_duplicate_samples(self):
        for change in ("changed", "removed", "format", "duplicate", "plate_id",
                       "source", "order", "no_samples", "volume", "dnase"):
            layout, rna = self.linked_rna_steps()
            self.experiment["steps"] = [layout, rna]
            if change == "changed":
                layout["plates"][0]["wells"]["A1"]["treatment"] = "New"
            elif change == "removed":
                layout["plates"].pop(0)
            elif change == "format":
                layout["plates"][0]["format"] = "12"
            elif change == "duplicate":
                rna["samples"].append(dict(rna["samples"][0]))
            elif change == "plate_id":
                layout["plates"][1]["id"] = "plate-one"
            elif change == "source":
                rna["source_layout_id"] = "missing"
            elif change == "order":
                self.experiment["steps"] = [rna, layout]
            elif change == "no_samples":
                rna["samples"] = []
            elif change == "volume":
                rna["lysate_volume"] = ""
            elif change == "dnase":
                rna["dnase"] = ""
            with self.subTest(change=change):
                response = self.client.post("/experiment/download", json=self.experiment)
                self.assertEqual(response.status_code, 400, response.get_json())

    def test_linked_rna_plate_identity_survives_reordering(self):
        layout, rna = self.linked_rna_steps()
        layout["plates"].reverse()
        self.experiment["steps"] = [layout, rna]
        response = self.client.post("/experiment/download", json=self.experiment)
        self.assertEqual(response.status_code, 200)
        sample_table = Document(BytesIO(response.data)).tables[2]
        self.assertEqual(sample_table.cell(1, 1).text, "Plate 2, A1")
        self.assertEqual(sample_table.cell(2, 1).text, "Plate 1, B1")

    def test_incomplete_rna_step_can_be_reopened_but_not_exported(self):
        layout, rna = self.linked_rna_steps()
        rna.update(source_layout_id="", samples=[], lysate_volume="", dnase="")
        self.experiment["steps"] = [layout, rna]
        self.assertEqual(self.client.post("/experiment/validate", json=self.experiment).status_code, 200)
        self.assertEqual(self.client.post("/experiment/download", json=self.experiment).status_code, 400)

    def linked_transfection_steps(self, method):
        transfection = self.transfection_step(method)
        layout = {
            "id": "layout", "type": "plate_layout",
            "plates": [{"id": "plate-one", "format": "24", "wells": {
                "A1": {"cell": "WT", "treatment": "Renilla"},
                "A2": {"cell": "WT", "treatment": "Renilla"},
                "A3": {"cell": "WT", "treatment": "Renilla"},
            }}],
        }
        transfection["link"] = {
            "source_layout_id": "layout",
            "samples": [
                {"plate_id": "plate-one", "plate_format": "24", "well": well,
                 "cell": "WT", "treatment": "Renilla"}
                for well in ("A1", "A2", "A3")
            ],
        }
        return layout, transfection

    def test_linked_transfection_repeats_use_one_well_recipe_for_each_method(self):
        for method in ("hbs", "jetprime", "lipofectamine", "jetpei"):
            with self.subTest(method=method):
                layout, step = self.linked_transfection_steps(method)
                self.experiment["steps"] = [layout, step]
                protocol = _validate_experiment(self.experiment, require_complete=True)[1]
                config = protocol["treatment_configs"][0]
                self.assertEqual(protocol["total_wells"], 3)
                self.assertEqual(config["number_of_wells"], 1)
                self.assertEqual(config["master_mix"]["preparation_wells"], 1)
                for acid in config["master_mix"]["nucleic_acids"]:
                    self.assertAlmostEqual(acid["total_volume_ul"], acid["volume_per_well_ul"])
                response = self.client.post("/experiment/download", json=self.experiment)
                self.assertEqual(response.status_code, 200)
                document = Document(BytesIO(response.data))
                text = "\n".join(p.text for p in document.paragraphs)
                tables = "\n".join(cell.text for table in document.tables
                                   for row in table.rows for cell in row.cells)
                self.assertIn("1 well per representative mix", text)
                self.assertIn("not all selected wells", text)
                self.assertIn("Decide how many separate mixes", text)
                self.assertNotIn("Source well", tables)
                self.assertNotIn("Selected wells from plate layout step", text)
                self.assertIn("the layout may show additional wells", text)
                self.assertIn("Volume per representative mix", tables)
                self.assertIn("Selected wells per cell type / treatment", tables)
                firefly = next(row for table in document.tables for row in table.rows
                               if len(row.cells) == 5 and row.cells[0].text == "Firefly")
                self.assertEqual(firefly.cells[3].text, "1 µL")
                self.assertEqual(firefly.cells[4].text, "1 µL")

    def test_linked_transfection_recipes_cover_one_well_per_cell_type(self):
        for method in ("hbs", "jetprime", "lipofectamine", "jetpei"):
            with self.subTest(method=method):
                layout, step = self.linked_transfection_steps(method)
                for pair in step["fields"]:
                    if pair[0] == "preparation_excess_percent":
                        pair[1] = "10"
                step["fields"].extend([
                    ["strains", "Mutant 1"], ["strains", "Mutant 2"],
                    ["treatments", "Control"], ["acid_name_1", "DNA"],
                    ["acid_amount_1", "20"], ["acid_concentration_1", "10"],
                ])
                wells = {}
                samples = []
                for treatment_index, treatment in enumerate(("Renilla", "Control")):
                    for replicate in range(4):
                        for cell_index, cell in enumerate(("WT", "Mutant 1", "Mutant 2")):
                            offset = treatment_index * 12 + replicate * 3 + cell_index
                            well = f'{chr(65 + offset // 6)}{offset % 6 + 1}'
                            wells[well] = {"cell": cell, "treatment": treatment}
                            samples.append({
                                "plate_id": "plate-one", "plate_format": "24",
                                "well": well, "cell": cell, "treatment": treatment,
                            })
                layout["plates"][0]["wells"] = wells
                step["link"]["samples"] = samples
                self.experiment["steps"] = [layout, step]
                protocol = _validate_experiment(self.experiment, require_complete=True)[1]
                self.assertEqual(protocol["total_wells"], 24)
                self.assertEqual(len(protocol["treatment_configs"]), 2)
                for config in protocol["treatment_configs"]:
                    self.assertEqual(config["number_of_wells"], 3)
                    self.assertEqual(config["mix_cell_types"], ["WT", "Mutant 1", "Mutant 2"])
                    self.assertAlmostEqual(config["master_mix"]["preparation_wells"], 3.3)
                    for acid in config["master_mix"]["nucleic_acids"]:
                        self.assertAlmostEqual(
                            acid["total_volume_ul"], acid["volume_per_well_ul"] * 3.3
                        )
                    mix = config["master_mix"]
                    if method == "hbs":
                        for per_well, total in (
                            ("water_per_well_ul", "water_total_ul"),
                            ("cacl2_per_well_ul", "cacl2_total_ul"),
                            ("hbs_per_well_ul", "hbs_total_ul"),
                        ):
                            self.assertAlmostEqual(mix[total], mix[per_well] * 3.3)
                    else:
                        self.assertAlmostEqual(
                            mix["reagent_volume_ul"], mix["reagent_volume_per_well_ul"] * 3.3
                        )
                        self.assertAlmostEqual(
                            mix["buffer_volume_ul"], mix["buffer_volume_per_reaction_ul"] * 3.3
                        )
                response = self.client.post("/experiment/download", json=self.experiment)
                self.assertEqual(response.status_code, 200)
                document = Document(BytesIO(response.data))
                text = "\n".join(p.text for p in document.paragraphs)
                tables = "\n".join(cell.text for table in document.tables
                                   for row in table.rows for cell in row.cells)
                self.assertEqual(text.count("3 wells per representative mix"), 2)
                self.assertNotIn("4 separate mixes", text)
                self.assertIn("WT / Renilla: 4", tables)
                self.assertIn("Mutant 2 / Control: 4", tables)
                self.assertIn("D6", tables)
                self.assertNotIn("Plate 1, D6", tables)
                firefly = next(row for table in document.tables for row in table.rows
                               if len(row.cells) == 5 and row.cells[0].text == "Firefly")
                self.assertEqual(firefly.cells[4].text, "3.3 µL")

    def test_linked_transfection_handles_unequal_repeats_and_ignores_old_mix_numbers(self):
        layout, step = self.linked_transfection_steps("jetprime")
        step["fields"].append(["strains", "Mutant"])
        layout["plates"][0]["wells"]["A3"]["cell"] = "Mutant"
        step["link"]["samples"][2]["cell"] = "Mutant"
        step["link"]["samples"][0]["mix_id"] = "99"
        self.experiment["steps"] = [layout, step]
        protocol = _validate_experiment(self.experiment, require_complete=True)[1]
        config = protocol["treatment_configs"][0]
        self.assertEqual(config["number_of_wells"], 2)
        self.assertEqual(config["mix_cell_types"], ["WT", "Mutant"])
        self.assertEqual(config["master_mix"]["preparation_wells"], 2)
        self.assertEqual(
            [group["technical_replicates"] for group in protocol["experimental_groups"]],
            [2, 1]
        )
        response = self.client.post("/experiment/download", json=self.experiment)
        self.assertEqual(response.status_code, 200)
        text = "\n".join(p.text for p in Document(BytesIO(response.data)).paragraphs)
        self.assertIn("adjust quantities for incomplete sets", text)
        self.assertNotIn("Mix 99", text)

    def test_linked_transfection_checks_assignments_and_plate_format(self):
        for change in ("changed", "missing_cell", "unknown_treatment", "format",
                       "source", "no_samples", "duplicate", "order"):
            layout, step = self.linked_transfection_steps("jetprime")
            self.experiment["steps"] = [layout, step]
            if change == "changed":
                layout["plates"][0]["wells"]["A1"]["treatment"] = "New"
            elif change == "missing_cell":
                layout["plates"][0]["wells"]["A1"]["cell"] = ""
                step["link"]["samples"][0]["cell"] = ""
            elif change == "unknown_treatment":
                layout["plates"][0]["wells"]["A1"]["treatment"] = "New"
                step["link"]["samples"][0]["treatment"] = "New"
            elif change == "format":
                layout["plates"][0]["format"] = "12"
                for sample in step["link"]["samples"]:
                    sample["plate_format"] = "12"
            elif change == "source":
                step["link"]["source_layout_id"] = "missing"
            elif change == "no_samples":
                step["link"]["samples"] = []
            elif change == "duplicate":
                step["link"]["samples"].append(dict(step["link"]["samples"][0]))
            elif change == "order":
                self.experiment["steps"] = [step, layout]
            with self.subTest(change=change):
                response = self.client.post("/experiment/download", json=self.experiment)
                self.assertEqual(response.status_code, 400, response.get_json())

    def test_linked_transfection_counts_only_selected_groups_with_per_mix_excess(self):
        layout, step = self.linked_transfection_steps("jetprime")
        for pair in step["fields"]:
            if pair[0] == "preparation_excess_percent":
                pair[1] = "10"
        step["fields"].extend([
            ["strains", "Mutant"], ["treatments", "Control"],
            ["acid_name_1", "DNA"], ["acid_amount_1", "20"],
            ["acid_concentration_1", "10"],
        ])
        layout["plates"][0]["wells"]["A3"] = {"cell": "Mutant", "treatment": "Control"}
        step["link"]["samples"][2].update(cell="Mutant", treatment="Control")
        self.experiment["steps"] = [layout, step]
        protocol = _validate_experiment(self.experiment, require_complete=True)[1]
        self.assertEqual(
            [(group["strain"], group["treatment"], group["technical_replicates"])
             for group in protocol["experimental_groups"]],
            [("WT", "Renilla", 2), ("Mutant", "Control", 1)]
        )
        self.assertEqual([config["number_of_wells"] for config in protocol["treatment_configs"]], [1, 1])
        for config in protocol["treatment_configs"]:
            self.assertAlmostEqual(config["master_mix"]["preparation_wells"], 1.1)
            for acid in config["master_mix"]["nucleic_acids"]:
                self.assertAlmostEqual(acid["total_volume_ul"], acid["volume_per_well_ul"] * 1.1)
        document = Document(BytesIO(self.client.post("/experiment/download", json=self.experiment).data))
        firefly = next(row for table in document.tables for row in table.rows
                       if len(row.cells) == 5 and row.cells[0].text == "Firefly")
        self.assertEqual(firefly.cells[3].text, "1 µL")
        self.assertEqual(firefly.cells[4].text, "1.1 µL")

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

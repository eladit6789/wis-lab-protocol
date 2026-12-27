"""Tests for nucleic acid dilution calculations."""
import unittest
from html.parser import HTMLParser

from dilution_calculations import DilutionCalculations, DilutionCalculationError


class DownloadFormParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_download_form = False
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form" and attrs.get("id") == "download-form":
            self.in_download_form = True
        elif tag == "input" and self.in_download_form:
            self.fields[attrs["name"]] = attrs.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self.in_download_form = False


class DilutionCalculationTests(unittest.TestCase):
    """Test dilution calculation logic."""

    def test_calculation_error_on_empty_samples(self):
        """Reject empty sample list."""
        with self.assertRaises(DilutionCalculationError):
            DilutionCalculations([])

    def test_calculation_error_on_missing_sample_keys(self):
        """Reject samples missing required keys."""
        with self.assertRaises(DilutionCalculationError):
            DilutionCalculations([{"name": "sample1", "c1": 100}])

    def test_calculation_error_on_invalid_concentration(self):
        """Reject non-numeric concentrations."""
        with self.assertRaises(DilutionCalculationError):
            DilutionCalculations([{
                "name": "sample1",
                "c1": "invalid",
                "v2": 100,
                "c2": 10
            }])

    def test_calculation_error_on_zero_concentration(self):
        """Reject zero or negative concentrations."""
        with self.assertRaises(DilutionCalculationError):
            DilutionCalculations([{
                "name": "sample1",
                "c1": 0,
                "v2": 100,
                "c2": 10
            }])

    def test_calculation_error_on_zero_volume(self):
        """Reject zero or negative volumes."""
        with self.assertRaises(DilutionCalculationError):
            DilutionCalculations([{
                "name": "sample1",
                "c1": 100,
                "v2": 0,
                "c2": 10
            }])

    def test_calculation_error_on_final_concentration_exceeds_initial(self):
        """Reject when c2 > c1 (impossible dilution)."""
        with self.assertRaises(DilutionCalculationError):
            DilutionCalculations([{
                "name": "sample1",
                "c1": 10,
                "v2": 100,
                "c2": 20
            }])

    def test_simple_dilution_1_to_10(self):
        """Test 1:10 dilution (100 ng/µL to 10 ng/µL)."""
        calc = DilutionCalculations([{
            "name": "sample1",
            "c1": 100,
            "v2": 100,
            "c2": 10
        }])
        result = calc.calculate_all_dilutions()[0]
        
        self.assertEqual(result["v1_stock"], 10)
        self.assertEqual(result["v_ddw"], 90)
        self.assertEqual(result["total_volume"], 100)
        self.assertEqual(result["dilution_ratio"], 10)

    def test_dilution_1_to_5(self):
        """Test 1:5 dilution (50 ng/µL to 10 ng/µL in 50 µL total)."""
        calc = DilutionCalculations([{
            "name": "sample1",
            "c1": 50,
            "v2": 50,
            "c2": 10
        }])
        result = calc.calculate_all_dilutions()[0]
        
        self.assertEqual(result["v1_stock"], 10)
        self.assertEqual(result["v_ddw"], 40)
        self.assertEqual(result["total_volume"], 50)
        self.assertEqual(result["dilution_ratio"], 5)

    def test_dilution_with_fractional_volumes(self):
        """Test dilution that results in fractional volumes."""
        calc = DilutionCalculations([{
            "name": "sample1",
            "c1": 100,
            "v2": 100,
            "c2": 7
        }])
        result = calc.calculate_all_dilutions()[0]
        
        self.assertEqual(result["v1_stock"], 7)
        self.assertEqual(result["v_ddw"], 93)
        self.assertEqual(result["total_volume"], 100)
        self.assertAlmostEqual(result["dilution_ratio"], 14.29, places=1)

    def test_multiple_samples(self):
        """Test calculations for multiple samples with different dilutions."""
        samples = [
            {"name": "RNA_1", "c1": 100, "v2": 100, "c2": 10},
            {"name": "RNA_2", "c1": 200, "v2": 50, "c2": 20},
            {"name": "DNA_1", "c1": 500, "v2": 200, "c2": 50}
        ]
        calc = DilutionCalculations(samples)
        results = calc.calculate_all_dilutions()
        
        self.assertEqual(len(results), 3)
        self.assertEqual(results[0]["name"], "RNA_1")
        self.assertEqual(results[1]["name"], "RNA_2")
        self.assertEqual(results[2]["name"], "DNA_1")

    def test_dilution_ratio_text_format(self):
        """Test that dilution ratio is formatted correctly."""
        calc = DilutionCalculations([{
            "name": "sample1",
            "c1": 100,
            "v2": 100,
            "c2": 10
        }])
        result = calc.calculate_all_dilutions()[0]
        
        self.assertEqual(result["dilution_ratio_text"], "1:9")

    def test_fractional_stock_to_water_ratios(self):
        for c1, c2, expected in ((100, 40, "1:1.5"), (100, 80, "1:0.25"),
                                 (100, 99.9, "1:0.001001")):
            with self.subTest(c1=c1, c2=c2):
                sample = {"name": "sample", "c1": c1, "c2": c2, "v2": 100}
                result = DilutionCalculations([sample]).calculate_all_dilutions()[0]
                self.assertEqual(result["dilution_ratio_text"], expected)
                if c2 == 40:
                    self.assertEqual(result["v1_stock"], 40)
                    self.assertEqual(result["v_ddw"], 60)

    def test_no_dilution_needed(self):
        """Test when c1 == c2 (no dilution needed)."""
        calc = DilutionCalculations([{
            "name": "sample1",
            "c1": 50,
            "v2": 100,
            "c2": 50
        }])
        result = calc.calculate_all_dilutions()[0]
        
        self.assertEqual(result["v1_stock"], 100)
        self.assertEqual(result["v_ddw"], 0)
        self.assertEqual(result["dilution_ratio"], 1)
        self.assertEqual(result["dilution_ratio_text"], "1:0")

    def test_summarize_includes_all_samples(self):
        """Test that summarize returns all samples with dilution info."""
        samples = [
            {"name": "S1", "c1": 100, "v2": 100, "c2": 10},
            {"name": "S2", "c1": 200, "v2": 50, "c2": 20}
        ]
        calc = DilutionCalculations(samples)
        summary = calc.summarize()
        
        self.assertEqual(summary["num_samples"], 2)
        self.assertEqual(len(summary["dilutions"]), 2)
        self.assertEqual(summary["dilutions"][0]["name"], "S1")
        self.assertEqual(summary["dilutions"][1]["name"], "S2")

    def test_instructions_generated(self):
        """Test that instructions are generated correctly."""
        samples = [
            {"name": "RNA_1", "c1": 100, "v2": 100, "c2": 10}
        ]
        calc = DilutionCalculations(samples)
        instructions = calc.get_instructions()
        
        self.assertIn("NUCLEIC ACID DILUTION PROTOCOL", instructions)
        self.assertIn("RNA_1", instructions)
        self.assertIn("10", instructions)
        self.assertIn("DDW", instructions)
        self.assertIn("Mix gently", instructions)

    def test_invalid_units_and_non_finite_values_are_rejected(self):
        sample = {"name": "S1", "c1": "100", "c2": "10", "v2": "100"}
        for field, value in (("unit", "mM"), ("c1", "nan"), ("v2", "inf")):
            with self.subTest(field=field), self.assertRaises(DilutionCalculationError):
                DilutionCalculations([{**sample, field: value}])

    def test_water_for_existing_sample(self):
        sample = {"name": "S1", "c1": "100", "c2": "25", "v1": "10", "unit": "µM"}
        result = DilutionCalculations.calculate_water_to_add(sample)
        self.assertEqual(result["water"], "30")
        self.assertEqual(result["final_volume"], "40")
        self.assertEqual(result["unit"], "µM")

        result = DilutionCalculations.calculate_water_to_add({**sample, "c2": "100"})
        self.assertEqual(result["water"], "0")
        self.assertEqual(result["final_volume"], "10")

        result = DilutionCalculations.calculate_water_to_add(
            {**sample, "c1": "3", "c2": "2", "v1": "0.001"}
        )
        self.assertEqual(result["water"], "0.0005")
        self.assertEqual(result["final_volume"], "0.0015")

    def test_existing_sample_rejects_invalid_values(self):
        sample = {"name": "S1", "c1": "100", "c2": "10", "v1": "10"}
        for field, value in (("c2", "101"), ("c2", "0"), ("v1", "0"),
                             ("c1", "nan"), ("v1", "inf"), ("unit", "mM"),
                             ("c2", "")):
            with self.subTest(field=field, value=value), self.assertRaises(DilutionCalculationError):
                DilutionCalculations.calculate_water_to_add({**sample, field: value})
        with self.assertRaises(DilutionCalculationError):
            DilutionCalculations.calculate_water_to_add(
                {**sample, "c1": "1e308", "c2": "1e-308"}
            )


class DilutionFlaskRouteTests(unittest.TestCase):
    """Test dilution Flask routes."""

    def setUp(self):
        """Set up Flask test client."""
        from app import app
        self.app = app
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()

    def test_dilution_route_loads(self):
        """GET /dilution should return 200 status."""
        response = self.client.get('/dilution')
        self.assertEqual(response.status_code, 200)

    def test_dilution_route_displays_form(self):
        """GET /dilution should display the input form."""
        response = self.client.get('/dilution')
        self.assertIn(b'Nucleic Acid Dilution', response.data)
        self.assertIn(b'Calculate Dilution', response.data)
        self.assertIn(b'Use all the liquid already in the tube', response.data)
        self.assertIn(b'Choose the desired final volume and concentration', response.data)
        self.assertIn(b'you do not need to use the entire stock', response.data)

    def test_existing_sample_form_calculates_and_preserves_input(self):
        response = self.client.post('/dilution/water', data={
            'c1': '100', 'c2': '25', 'v1': '10', 'unit': 'µM',
        })
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('Water to add: 30 µL', html)
        self.assertIn('Final volume: 40 µL', html)
        self.assertIn('Desired concentration: 25 µM', html)
        self.assertIn('<option value="µM" selected>', html)
        self.assertIn('Calculate Dilution', html)
        self.assertIn('action="/dilution" id="dilution-form"', html)

    def test_existing_sample_form_displays_errors(self):
        response = self.client.post('/dilution/water', data={
            'c1': '10', 'c2': '20', 'v1': '5', 'unit': 'ng/µL',
        })
        html = response.get_data(as_text=True)
        self.assertIn('cannot be greater than', html)
        self.assertIn('value="20"', html)
        self.assertNotIn('Water to add:', html)

    def test_dilution_post_with_single_sample(self):
        """POST /dilution with one sample should calculate dilution."""
        response = self.client.post('/dilution', data={
            'action': 'calculate',
            'num_samples': '1',
            'sample_0_name': 'RNA_1',
            'sample_0_c1': '100',
            'sample_0_v2': '100',
            'sample_0_c2': '10'
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Dilution Instructions', response.data)

    def test_fractional_ratio_in_page_and_download(self):
        response = self.client.post('/dilution', data={
            'action': 'calculate', 'num_samples': '1', 'sample_0_name': 'S1',
            'sample_0_c1': '100', 'sample_0_c2': '40', 'sample_0_v2': '100',
        })
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('1:1.5', html)
        parser = DownloadFormParser()
        parser.feed(html)
        download = self.client.post('/dilution', data=parser.fields)
        self.assertEqual(download.status_code, 200)
        self.assertIn('1:1.5', download.get_data(as_text=True))

    def test_dilution_post_with_multiple_samples(self):
        """POST /dilution with multiple samples should calculate all."""
        response = self.client.post('/dilution', data={
            'action': 'calculate',
            'num_samples': '2',
            'sample_0_name': 'RNA_1',
            'sample_0_c1': '100',
            'sample_0_v2': '100',
            'sample_0_c2': '10',
            'sample_1_name': 'DNA_1',
            'sample_1_c1': '200',
            'sample_1_v2': '50',
            'sample_1_c2': '20'
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Sample: DNA_1', response.data)

    def test_update_preserves_sample_positions_and_unit(self):
        response = self.client.post('/dilution', data={
            'action': 'update_samples',
            'num_samples': '3',
            'sample_0_name': 'RNA_1',
            'sample_0_c1': '100',
            'sample_0_c2': '10',
            'sample_0_v2': '100',
        })
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('value="RNA_1"', html)
        self.assertIn('id="sample_2_name"', html)

        response = self.client.post('/dilution', data={
            'action': 'update_samples',
            'num_samples': '3',
            'sample_1_name': 'RNA_2',
            'sample_1_c1': '100',
            'sample_1_c2': '10',
            'sample_1_v2': '100',
            'sample_1_unit': 'µM',
        })
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('id="sample_2_name"', html)
        self.assertIn('value="RNA_2"', html)
        self.assertIn('<option value="µM" selected>', html)
        self.assertLess(html.index('Sample 2</h3>'), html.index('value="RNA_2"'))
        self.assertLess(html.index('value="RNA_2"'), html.index('Sample 3</h3>'))

    def test_calculation_and_download_preserve_per_sample_units(self):
        response = self.client.post('/dilution', data={
            'action': 'calculate',
            'num_samples': '2',
            'sample_0_name': 'RNA & DNA',
            'sample_0_c1': '100',
            'sample_0_c2': '10',
            'sample_0_v2': '100',
            'sample_0_unit': 'µM',
            'sample_1_name': 'S2',
            'sample_1_c1': '200',
            'sample_1_c2': '20',
            'sample_1_v2': '50',
            'sample_1_unit': 'ng/µL',
        })
        html = response.get_data(as_text=True)
        self.assertIn('10.0 µM', html)
        self.assertIn('20.0 ng/µL', html)
        parser = DownloadFormParser()
        parser.feed(html)
        download = self.client.post('/dilution', data=parser.fields)
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.mimetype, 'text/plain')
        self.assertIn('attachment;', download.headers['Content-Disposition'])
        self.assertIn('dilution_instructions.txt', download.headers['Content-Disposition'])
        text = download.get_data(as_text=True)
        self.assertIn('RNA & DNA', text)
        self.assertIn('Final concentration: 10.0 µM', text)
        self.assertIn('Final concentration: 20.0 ng/µL', text)
        self.assertIn('Add 10.0 µL of stock solution', text)

    def test_invalid_or_incomplete_submissions_report_errors(self):
        for action, changes, message in (
            ('calculate', {'sample_0_c2': ''}, 'all fields for sample 1'),
            ('download', {'sample_0_unit': 'mM'}, 'Invalid concentration unit'),
            ('download', {'sample_0_c1': 'nan'}, 'must be finite'),
        ):
            data = {
                'action': action, 'num_samples': '1', 'sample_0_name': 'S1',
                'sample_0_c1': '100', 'sample_0_c2': '10', 'sample_0_v2': '100',
            }
            data.update(changes)
            with self.subTest(action=action, changes=changes):
                response = self.client.post('/dilution', data=data)
                self.assertIn(message, response.get_data(as_text=True))
                self.assertNotIn('attachment', response.headers.get('Content-Disposition', ''))


if __name__ == "__main__":
    unittest.main()

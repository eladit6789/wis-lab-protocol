"""Tests for cDNA synthesis calculations and protocol generation."""
import unittest
import io
from docx import Document
from cdna_calculations import CdnaCalculations, CdnaCalculationError
from cdna_document import generate_cdna_protocol


class CdnaCalculationTests(unittest.TestCase):
    """Test cDNA calculation logic."""

    def test_calculation_error_on_invalid_sample_count(self):
        """Reject non-positive or non-integer sample counts."""
        with self.assertRaises(CdnaCalculationError):
            CdnaCalculations(0)
        with self.assertRaises(CdnaCalculationError):
            CdnaCalculations(-5)
        with self.assertRaises(CdnaCalculationError):
            CdnaCalculations(1.5)

    def test_calculation_error_on_invalid_rna_volume(self):
        """Reject non-positive RNA volumes."""
        with self.assertRaises(CdnaCalculationError):
            CdnaCalculations(10, rna_total_volume=0)
        with self.assertRaises(CdnaCalculationError):
            CdnaCalculations(10, rna_total_volume=-5)

    def test_per_reaction_volumes_match_protocol(self):
        """Verify per-reaction volumes match the ABI protocol."""
        calc = CdnaCalculations(5)
        self.assertEqual(calc.PER_REACTION["buffer"], 2)
        self.assertEqual(calc.PER_REACTION["dntp"], 0.8)
        self.assertEqual(calc.PER_REACTION["random_primers"], 2)
        self.assertEqual(calc.PER_REACTION["poly_dt_primers"], 2)
        self.assertEqual(calc.PER_REACTION["enzyme"], 0.7)
        self.assertEqual(calc.PER_REACTION["rnase_inhibitor"], 0.5)
        self.assertEqual(calc.PER_REACTION["rna_volume"], 14)

    def test_total_reaction_volume_is_20ul(self):
        """Verify total reaction volume is 20 µL."""
        calc = CdnaCalculations(5)
        self.assertEqual(calc.TOTAL_REACTION_VOLUME, 20)

    def test_master_mix_prepared_for_15_reactions(self):
        """Master mix should accommodate num_samples + excess (minimum 2 extra)."""
        calc = CdnaCalculations(10, excess_percent=10)
        # 10 + max(2, int(10 * 10 / 100)) = 10 + max(2, 1) = 10 + 2 = 12
        self.assertEqual(calc.mix_buffer, 12)

    def test_calculate_mix_volumes_for_12_samples(self):
        """Test master mix volume calculation for 12 samples with 10% excess."""
        calc = CdnaCalculations(12, excess_percent=10)
        # 12 + max(2, int(12 * 10 / 100)) = 12 + max(2, 1) = 12 + 2 = 14
        expected_reactions = 14
        mix_vols = calc.calculate_mix_volumes()

        self.assertEqual(mix_vols["buffer"], 2 * expected_reactions)
        self.assertEqual(mix_vols["dntp"], 0.8 * expected_reactions)
        self.assertEqual(mix_vols["primers"], 2 * expected_reactions)
        self.assertEqual(mix_vols["enzyme"], 0.7 * expected_reactions)
        self.assertEqual(mix_vols["rnase_inhibitor"], 0.5 * expected_reactions)

    def test_per_sample_mix_volume_before_rna(self):
        """Test total master mix volume per sample (before RNA addition)."""
        calc = CdnaCalculations(5)
        per_sample = calc.calculate_per_sample_mix_volume()

        expected = 2 + 0.8 + 2 + 0.7 + 0.5
        self.assertAlmostEqual(per_sample, expected, places=1)

    def test_thermal_cycler_program_has_four_steps(self):
        """Thermal cycler program should have 4 steps: 25°C, 37°C, 85°C, 4°C hold."""
        calc = CdnaCalculations(5)
        program = calc.get_thermal_cycler_program()

        self.assertEqual(len(program), 4)
        self.assertEqual(program[0]["temperature"], 25)
        self.assertEqual(program[0]["duration"], 10)
        self.assertEqual(program[1]["temperature"], 37)
        self.assertEqual(program[1]["duration"], 120)
        self.assertEqual(program[2]["temperature"], 85)
        self.assertEqual(program[2]["duration"], 5)
        self.assertEqual(program[3]["temperature"], 4)

    def test_storage_instructions_include_short_and_long_term(self):
        """Verify storage instructions cover both short and long-term options."""
        calc = CdnaCalculations(5)
        storage = calc.get_storage_instructions()

        self.assertIn("short_term", storage)
        self.assertIn("long_term", storage)
        self.assertIn("use", storage)
        self.assertEqual(storage["short_term"], "2°C to 6°C")
        self.assertEqual(storage["long_term"], "-25°C to -15°C")

    def test_summarize_includes_all_calculation_details(self):
        """Summarize should return a complete overview of the cDNA prep."""
        calc = CdnaCalculations(8, rna_total_volume=14, primer_type="poly_dt", excess_percent=15)
        summary = calc.summarize()

        self.assertEqual(summary["num_samples"], 8)
        self.assertEqual(summary["rna_total_volume"], 14)
        self.assertEqual(summary["primer_type"], "poly_dt")
        self.assertEqual(summary["primer_name"], "Poly-dT")
        self.assertEqual(summary["excess_percent"], 15)
        self.assertIn("master_mix_volumes", summary)
        self.assertIn("thermal_cycler_program", summary)
        self.assertIn("storage_instructions", summary)

    def test_different_sample_counts(self):
        """Test calculations for different sample counts."""
        for num_samples in [1, 5, 12, 24, 48]:
            calc = CdnaCalculations(num_samples, excess_percent=10)
            self.assertEqual(calc.num_samples, num_samples)
            # Master mix should include excess
            self.assertGreater(calc.mix_buffer, num_samples)

    def test_rna_sample_volumes_and_limits(self):
        samples = [
            {"name": "A", "concentration": 100},
            {"name": "B", "concentration": 25},
        ]
        summary = CdnaCalculations(2, rna_samples=samples, rna_amount_ng=350).summarize()
        self.assertEqual(summary["rna_samples"][0]["rna_volume"], 3.5)
        self.assertEqual(summary["rna_samples"][0]["water_volume"], 10.5)
        self.assertEqual(summary["rna_samples"][1]["rna_volume"], 14)
        self.assertEqual(summary["rna_samples"][1]["water_volume"], 0)
        with self.assertRaisesRegex(CdnaCalculationError, "exceeding"):
            CdnaCalculations(2, rna_samples=samples, rna_amount_ng=351)
        with self.assertRaises(CdnaCalculationError):
            CdnaCalculations(1, rna_total_volume=20)
        for concentration in (0, -1, float("nan"), float("inf")):
            with self.subTest(concentration=concentration), self.assertRaises(CdnaCalculationError):
                CdnaCalculations(1, rna_samples=[{"name": "A", "concentration": concentration}])

    def test_excess_is_rounded_up(self):
        self.assertEqual(CdnaCalculations(21, excess_percent=10).mix_buffer, 24)

    def test_primer_type_validation(self):
        """Reject invalid primer types."""
        with self.assertRaises(CdnaCalculationError):
            CdnaCalculations(5, primer_type="invalid")

    def test_excess_percent_validation(self):
        """Reject negative excess percent."""
        with self.assertRaises(CdnaCalculationError):
            CdnaCalculations(5, excess_percent=-10)

    def test_random_vs_poly_dt_primers(self):
        """Test that primer type affects the calculation summary."""
        calc_random = CdnaCalculations(10, primer_type="random")
        calc_poly = CdnaCalculations(10, primer_type="poly_dt")

        summary_random = calc_random.summarize()
        summary_poly = calc_poly.summarize()

        self.assertEqual(summary_random["primer_name"], "Random Hexamer")
        self.assertEqual(summary_poly["primer_name"], "Poly-dT")


class CdnaDocumentTests(unittest.TestCase):
    """Test cDNA protocol document generation."""

    def test_document_rounds_calculated_sample_volumes_without_zeroing_small_values(self):
        calc = CdnaCalculations(2, rna_samples=[
            {"name": "Sample 1.234", "concentration": 150},
            {"name": "Concentrated", "concentration": 100000},
        ])
        doc = generate_cdna_protocol(2, 14, calc)
        table = doc.tables[0]
        self.assertEqual([cell.text for cell in table.rows[1].cells],
                         ["Sample 1.234", "150", "3.33", "10.67"])
        self.assertEqual(table.rows[2].cells[2].text, "<0.01")
        self.assertIn("verify exact values before use", "\n".join(p.text for p in doc.paragraphs))
        self.assertAlmostEqual(calc.rna_samples[0]["rna_volume"], 500 / 150)

    def test_document_generation_succeeds(self):
        """Generate a valid Word document from cDNA calculations."""
        calc = CdnaCalculations(12)
        doc = generate_cdna_protocol(12, 14, calc)

        self.assertIsNotNone(doc)
        # Check that document has paragraphs (title, sections, etc.)
        self.assertGreater(len(doc.paragraphs), 0)

    def test_document_contains_key_sections(self):
        """Verify document includes all major protocol sections."""
        calc = CdnaCalculations(10)
        doc = generate_cdna_protocol(10, 14, calc)

        full_text = "\n".join([p.text for p in doc.paragraphs])

        self.assertIn("cDNA Synthesis Protocol", full_text)
        self.assertIn("Experiment Overview", full_text)
        self.assertIn("Prepare RNA Samples", full_text)
        self.assertIn("cDNA Synthesis", full_text)
        self.assertIn("Master Mix Preparation", full_text)
        self.assertIn("Thermal Cycler Program", full_text)
        self.assertIn("Storage and Use", full_text)

    def test_document_includes_sample_count(self):
        """Document should reference the correct sample count."""
        calc = CdnaCalculations(12)
        doc = generate_cdna_protocol(12, 14, calc)

        full_text = "\n".join([p.text for p in doc.paragraphs])
        self.assertIn("12", full_text)

    def test_document_includes_thermal_cycler_steps(self):
        """Document should list all thermal cycler steps."""
        calc = CdnaCalculations(5)
        doc = generate_cdna_protocol(5, 14, calc)

        # Check for thermal cycler program section
        full_text = "\n".join([p.text for p in doc.paragraphs])
        self.assertIn("Thermal Cycler Program", full_text)

        # Check tables contain temperature data
        tables = doc.tables
        program_table = tables[-1] if tables else None
        self.assertIsNotNone(program_table, "Document should have a thermal cycler table")

        table_text = ""
        for row in program_table.rows:
            for cell in row.cells:
                table_text += cell.text + " "

        self.assertIn("25", table_text)  # 25°C
        self.assertIn("37", table_text)  # 37°C
        self.assertIn("85", table_text)  # 85°C

    def test_document_has_tables(self):
        """Document should contain tables for master mix and thermal cycler program."""
        calc = CdnaCalculations(10)
        doc = generate_cdna_protocol(10, 14, calc)

        tables = doc.tables
        self.assertGreater(len(tables), 0, "Document should contain at least one table")


class CdnaFlaskRouteTests(unittest.TestCase):
    """Test cDNA Flask routes."""

    def setUp(self):
        """Set up Flask test client."""
        from app import app
        self.app = app
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()

    def test_cdna_route_loads(self):
        """GET /cdna should return 200 status."""
        response = self.client.get('/cdna')
        self.assertEqual(response.status_code, 200)

    def test_cdna_route_displays_form(self):
        """GET /cdna should display the input form."""
        response = self.client.get('/cdna')
        self.assertIn(b'cDNA Synthesis Protocol', response.data)
        self.assertIn(b'RNA Samples', response.data)
        self.assertIn(b'Calculate Protocol', response.data)

    def test_cdna_post_with_valid_input(self):
        """POST /cdna with valid samples and RNA volume should calculate protocol."""
        response = self.client.post('/cdna', data={
            'sample_names[]': ['A', 'B'],
            'sample_concentrations[]': ['100', '25'],
            'rna_amount_ng': '350',
            'primer_type': 'poly_dt',
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Protocol Summary', response.data)
        self.assertIn(b'Poly-dT', response.data)
        self.assertIn(b'10.5', response.data)
        self.assertIn(b'RNase Inhibitor', response.data)
        self.assertIn(b'100 mM', response.data)

    def test_cdna_post_with_missing_samples(self):
        """POST /cdna with missing samples should show error."""
        response = self.client.post('/cdna', data={
            'sample_names[]': '',
            'sample_concentrations[]': ''
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Error', response.data)
        self.assertIn(b'Each RNA sample needs', response.data)

    def test_cdna_post_with_invalid_samples(self):
        """POST /cdna with non-integer samples should show error."""
        response = self.client.post('/cdna', data={
            'sample_names[]': 'A',
            'sample_concentrations[]': 'abc'
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Error', response.data)

    def test_cdna_download_generates_word_document(self):
        """POST /cdna with download_docx action should return Word file."""
        response = self.client.post('/cdna', data={
            'sample_names[]': ['A', 'B'],
            'sample_concentrations[]': ['100', '25'],
            'rna_amount_ng': '350',
            'primer_type': 'poly_dt',
            'action': 'download_docx'
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'PK', response.data)  # ZIP file signature for DOCX
        self.assertIn('cDNA_synthesis_2_samples.docx', response.headers['Content-Disposition'])
        doc = Document(io.BytesIO(response.data))
        text = "\n".join(p.text for p in doc.paragraphs)
        tables = "\n".join(cell.text for table in doc.tables for row in table.rows for cell in row.cells)
        self.assertIn("Step 1: Prepare RNA Samples", text)
        self.assertIn("Step 2: Prepare cDNA Mix", text)
        self.assertIn("after the enzyme", text)
        self.assertIn("10.5", tables)
        self.assertIn("Poly-dT Primers (10 µM)", tables)
        self.assertIn("RNase Inhibitor", tables)

    def test_impossible_rna_amount_is_rejected(self):
        response = self.client.post('/cdna', data={
            'sample_names[]': 'dilute',
            'sample_concentrations[]': '10',
            'rna_amount_ng': '500',
            'action': 'download_docx',
        })
        self.assertIn(b'exceeding', response.data)
        self.assertNotIn('attachment', response.headers.get('Content-Disposition', ''))


if __name__ == "__main__":
    unittest.main()


import unittest

from plate_layout import PLATE_FORMATS, build_manual_plate_layouts


class PlateLayoutTests(unittest.TestCase):
    def test_formats_and_manual_assignments(self):
        for plate_format, dimensions in PLATE_FORMATS.items():
            with self.subTest(plate_format=plate_format):
                last = f'{chr(64 + dimensions["rows"])}{dimensions["columns"]}'
                layout = build_manual_plate_layouts([{
                    "format": plate_format,
                    "wells": {last: {"cell": "KO", "treatment": "Drug"}}
                }])[0]
                self.assertEqual(len(layout["rows"]), dimensions["rows"])
                self.assertEqual(len(layout["rows"][0]), dimensions["columns"])
                self.assertEqual(layout["rows"][-1][-1], {
                    "position": last, "strain": "KO", "treatment": "Drug"
                })
                self.assertIsNone(layout["rows"][0][0]["strain"])

    def test_invalid_assignments_are_rejected(self):
        invalid = [
            {"format": "24", "wells": {"E1": {"cell": "WT", "treatment": "Drug"}}},
            {"format": "24", "wells": {"A7": {"cell": "WT", "treatment": "Drug"}}},
            {"format": "24", "wells": {"A1": {"cell": " ", "treatment": "Drug"}}},
            {"format": "24", "wells": {"A1": {"cell": "", "treatment": ""}}},
            {"format": "24", "wells": {"A1": {"cell": "WT"}}},
            {"format": "unsupported", "wells": {}},
        ]
        for plate in invalid:
            with self.subTest(plate=plate), self.assertRaises(ValueError):
                build_manual_plate_layouts([plate])


if __name__ == "__main__":
    unittest.main()

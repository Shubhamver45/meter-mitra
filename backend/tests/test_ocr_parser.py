import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.ocr_parser import (
    classify_meter_screen,
    extract_candidate_reading,
    validate_reading_sanity,
)


class OcrParserTests(unittest.TestCase):
    def test_detects_non_kwh_screen(self):
        screen = classify_meter_screen(["2026-12-10", "MD 2.45 kW"])
        self.assertFalse(screen["isKwhScreen"])

    def test_extracts_kwh_reading(self):
        res = extract_candidate_reading(
            [
                {"text": "CUM kWh", "confidence": 96.0},
                {"text": "04518", "confidence": 97.5},
            ],
            previous_reading=4500.0,
        )
        self.assertEqual(res["readingKwh"], 4518.0)
        self.assertFalse(res["needsFallback"])

    def test_sanity_catches_missing_decimal_jump(self):
        check = validate_reading_sanity(
            new_reading=45183.0,
            previous_reading=4500.0,
            days_since_previous=3.0,
        )
        self.assertTrue(check["valid"])
        self.assertTrue(check["needsOverride"])
        self.assertIn("decimal point", check["warnings"][0])

    def test_sanity_blocks_lower_reading(self):
        check = validate_reading_sanity(
            new_reading=4490.0,
            previous_reading=4500.0,
            days_since_previous=3.0,
        )
        self.assertFalse(check["valid"])


if __name__ == "__main__":
    unittest.main()

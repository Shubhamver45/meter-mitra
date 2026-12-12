import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.ocr_parser import (
    RETAKE_KWH_MESSAGE,
    classify_meter_screen,
    extract_candidate_reading,
    is_date_or_time_token,
    validate_ocr_screen_reading,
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

    def test_rejects_time_15_12_against_4469(self):
        self.assertTrue(is_date_or_time_token("15.12"))
        self.assertTrue(is_date_or_time_token("15:12"))
        res = extract_candidate_reading(
            [{"text": "15.12", "confidence": 99.5}],
            previous_reading=4469.0,
        )
        self.assertIsNone(res["readingKwh"])
        self.assertFalse(res["screen"]["isKwhScreen"])
        self.assertEqual(res["screen"]["message"], RETAKE_KWH_MESSAGE)

    def test_rejects_date_12_12_26_against_4469(self):
        self.assertTrue(is_date_or_time_token("12 12 26"))
        self.assertTrue(is_date_or_time_token("12-12-26"))
        res = extract_candidate_reading(
            [{"text": "12 12 26", "confidence": 99.2}],
            previous_reading=4469.0,
        )
        self.assertIsNone(res["readingKwh"])
        self.assertFalse(res["screen"]["isKwhScreen"])
        self.assertEqual(res["screen"]["message"], RETAKE_KWH_MESSAGE)

    def test_accepts_4470_5_against_4469(self):
        self.assertFalse(is_date_or_time_token("4470.5"))
        res = extract_candidate_reading(
            [
                {"text": "CUM kWh", "confidence": 97.0},
                {"text": "4470.5", "confidence": 98.1},
            ],
            previous_reading=4469.0,
        )
        self.assertEqual(res["readingKwh"], 4470.5)
        self.assertTrue(res["screen"]["isKwhScreen"])
        self.assertFalse(res["needsFallback"])

    def test_rejects_over_50_units_or_lower_even_high_confidence(self):
        high = extract_candidate_reading(
            [{"text": "4530", "confidence": 99.8}],
            previous_reading=4469.0,
        )
        self.assertIsNone(high["readingKwh"])
        self.assertFalse(high["screen"]["isKwhScreen"])
        self.assertEqual(high["screen"]["message"], RETAKE_KWH_MESSAGE)

        self.assertEqual(validate_ocr_screen_reading(4460.0, 4469.0), RETAKE_KWH_MESSAGE)
        self.assertEqual(validate_ocr_screen_reading(4525.0, 4469.0), RETAKE_KWH_MESSAGE)
        self.assertIsNone(validate_ocr_screen_reading(4470.5, 4469.0))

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

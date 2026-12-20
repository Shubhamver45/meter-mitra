import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.ocr_parser import (
    RETAKE_KWH_MESSAGE,
    UNCONFIRMED_UNIT_MESSAGE,
    classify_meter_screen,
    extract_candidate_reading,
    is_date_or_time_token,
    validate_ocr_screen_reading,
    validate_reading_sanity,
)


class OcrParserTests(unittest.TestCase):
    def test_detects_non_kwh_units_and_allows_missing_label_as_unconfirmed(self):
        for label in ("MD 2.45 kW", "4470.5 kVAh", "PF 0.98", "4.2 kW", "230 V", "4.2 A", "50 Hz"):
            screen = classify_meter_screen([label])
            self.assertFalse(screen["isKwhScreen"], msg=f"Expected rejection for {label}")
            self.assertTrue(screen["explicitNonKwh"], msg=f"Expected explicitNonKwh for {label}")
            self.assertEqual(screen["message"], RETAKE_KWH_MESSAGE)

        missing = classify_meter_screen(["4470.5"])
        self.assertTrue(missing["isKwhScreen"])
        self.assertFalse(missing["explicitNonKwh"])
        self.assertTrue(missing["unitUnconfirmed"])
        self.assertEqual(missing["message"], UNCONFIRMED_UNIT_MESSAGE)

    def test_extracts_kwh_reading(self):
        res = extract_candidate_reading(
            [
                {"text": "CUM kWh", "confidence": 96.0},
                {"text": "04518", "confidence": 97.5},
            ],
            previous_reading=4500.0,
        )
        self.assertEqual(res["readingKwh"], 4518.0)
        self.assertFalse(res["unitUnconfirmed"])
        self.assertFalse(res["needsFallback"])

    def test_missing_or_far_kwh_label_sets_unit_unconfirmed_and_triggers_fallback(self):
        missing = extract_candidate_reading(
            [{"text": "4470.5", "confidence": 99.0}],
            previous_reading=4469.0,
        )
        self.assertEqual(missing["readingKwh"], 4470.5)
        self.assertTrue(missing["unitUnconfirmed"])
        self.assertTrue(missing["needsFallback"])
        self.assertTrue(missing["screen"]["isKwhScreen"])

        far = extract_candidate_reading(
            [
                {"text": "4470.5", "confidence": 99.0, "box": {"Left": 0.2, "Top": 0.2, "Width": 0.3, "Height": 0.1}},
                {"text": "kWh", "confidence": 98.0, "box": {"Left": 0.2, "Top": 0.85, "Width": 0.1, "Height": 0.05}},
            ],
            previous_reading=4469.0,
        )
        self.assertEqual(far["readingKwh"], 4470.5)
        self.assertTrue(far["unitUnconfirmed"])
        self.assertTrue(far["needsFallback"])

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
        self.assertFalse(res["unitUnconfirmed"])
        self.assertTrue(res["screen"]["isKwhScreen"])
        self.assertFalse(res["needsFallback"])

    def test_recovers_missing_decimal_on_032966_against_3293(self):
        res = extract_candidate_reading(
            [{"text": "032966", "confidence": 99.9}],
            previous_reading=3293.0,
        )
        self.assertEqual(res["readingKwh"], 3296.6)
        self.assertTrue(res["inferredDecimal"])
        self.assertTrue(res["unitUnconfirmed"])
        self.assertTrue(res["needsFallback"])
        self.assertTrue(res["screen"]["isKwhScreen"])

    def test_scaled_lower_032937_against_3296_6_triggers_fallback_not_retake_kvah(self):
        res = extract_candidate_reading(
            [{"text": "032937", "confidence": 99.9}],
            previous_reading=3296.6,
        )
        self.assertEqual(res["readingKwh"], 3293.7)
        self.assertTrue(res["inferredDecimal"])
        self.assertTrue(res["lowerThanPrevious"])
        self.assertTrue(res["needsFallback"])
        self.assertFalse(res["rejectedOutOfRange"])
        self.assertNotIn("kVAh", res["errorMessage"])

    def test_rejects_over_50_units_even_high_confidence(self):
        high = extract_candidate_reading(
            [{"text": "kWh", "confidence": 99.0}, {"text": "4530", "confidence": 99.8}],
            previous_reading=4469.0,
        )
        self.assertIsNone(high["readingKwh"])
        self.assertFalse(high["screen"]["isKwhScreen"])
        self.assertEqual(high["screen"]["message"], RETAKE_KWH_MESSAGE)
        self.assertEqual(validate_ocr_screen_reading(4525.0, 4469.0), RETAKE_KWH_MESSAGE)
        self.assertIsNone(validate_ocr_screen_reading(4470.5, 4469.0))

    def test_lower_reading_returns_specific_message_not_kwh_message(self):
        res = extract_candidate_reading(
            [{"text": "kWh", "confidence": 98.0}, {"text": "4460", "confidence": 98.0}],
            previous_reading=4469.0,
        )
        self.assertTrue(res["lowerThanPrevious"])
        self.assertEqual(
            res["errorMessage"],
            "This reading is lower than your last one (4469). Check the number or edit your setup.",
        )
        self.assertNotIn("kVAh", res["errorMessage"])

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
        self.assertEqual(
            check["errors"][0],
            "This reading is lower than your last one (4500). Check the number or edit your setup.",
        )


if __name__ == "__main__":
    unittest.main()

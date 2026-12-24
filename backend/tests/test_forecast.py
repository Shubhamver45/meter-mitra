import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.forecast import NEED_MORE_READINGS_MESSAGE, forecast_cycle


class ForecastTests(unittest.TestCase):
    def test_recency_weighted_forecast(self):
        readings = [
            {"readingKwh": 1012.0, "timestamp": "2026-12-04T12:00:00Z"},
            {"readingKwh": 1024.0, "timestamp": "2026-12-07T12:00:00Z"},
            {"readingKwh": 1042.0, "timestamp": "2026-12-10T12:00:00Z"},
        ]
        result = forecast_cycle(
            baseline_reading=1000.0,
            baseline_date="2026-12-01",
            readings=readings,
            cycle_days=30,
            now_iso="2026-12-10T12:00:00Z",
        )
        self.assertTrue(result["forecastReady"])
        self.assertEqual(result["unitsUsedSoFar"], 42.0)
        # Recent interval is 6 units/day vs earlier 4/day, so weighted rate > simple avg (4.42)
        self.assertGreater(result["weightedDailyUnits"], result["simpleDailyUnits"])
        self.assertGreater(result["projectedUnits"], 120.0)

    def test_no_readings_not_ready(self):
        result = forecast_cycle(
            baseline_reading=1000.0,
            baseline_date="2026-12-10",
            readings=[],
            cycle_days=30,
            now_iso="2026-12-10T18:00:00Z",
        )
        self.assertFalse(result["forecastReady"])
        self.assertEqual(result["projectedUnits"], 0.0)
        self.assertEqual(result["forecastMessage"], NEED_MORE_READINGS_MESSAGE)

    def test_single_reading_not_ready_even_days_after_baseline(self):
        result = forecast_cycle(
            baseline_reading=1000.0,
            baseline_date="2026-12-01",
            readings=[{"readingKwh": 1015.0, "timestamp": "2026-12-05T12:00:00Z"}],
            cycle_days=30,
            now_iso="2026-12-05T12:00:00Z",
        )
        self.assertFalse(result["forecastReady"])
        self.assertEqual(result["forecastMessage"], "Take another photo tomorrow to see your forecast")

    def test_two_readings_under_20_hours_apart_not_ready(self):
        result = forecast_cycle(
            baseline_reading=1000.0,
            baseline_date="2026-12-01",
            readings=[
                {"readingKwh": 1010.0, "timestamp": "2026-12-10T08:00:00Z"},
                {"readingKwh": 1012.0, "timestamp": "2026-12-10T18:00:00Z"},
            ],
            cycle_days=30,
            now_iso="2026-12-10T18:00:00Z",
        )
        self.assertFalse(result["forecastReady"])
        self.assertEqual(result["forecastMessage"], "Take another photo tomorrow to see your forecast")

    def test_two_readings_20_hours_apart_ready(self):
        result = forecast_cycle(
            baseline_reading=1000.0,
            baseline_date="2026-12-01",
            readings=[
                {"readingKwh": 1010.0, "timestamp": "2026-12-10T08:00:00Z"},
                {"readingKwh": 1015.0, "timestamp": "2026-12-11T04:00:00Z"},
            ],
            cycle_days=30,
            now_iso="2026-12-11T04:00:00Z",
        )
        self.assertTrue(result["forecastReady"])
        self.assertEqual(result["forecastMessage"], "")

    def test_skipped_day_interval_does_not_over_amplify_weight(self):
        # Baseline + 3 normal intervals (~4-5 u/day) then a skipped-day interval (2.2 days @ 12 u/day).
        # With capped 1.0x duration scaling, weightedDailyUnits stays under 8.5 u/day instead of spiking.
        result = forecast_cycle(
            baseline_reading=3288.0,
            baseline_date="2026-12-18",
            readings=[
                {"readingKwh": 3293.0, "timestamp": "2026-12-19T07:43:27Z"},
                {"readingKwh": 3296.6, "timestamp": "2026-12-19T19:28:38Z"},
                {"readingKwh": 3297.7, "timestamp": "2026-12-20T04:00:34Z"},
                {"readingKwh": 3303.3, "timestamp": "2026-12-21T08:50:08Z"},
                {"readingKwh": 3329.7, "timestamp": "2026-12-23T13:41:30Z"},
            ],
            cycle_days=30,
            now_iso="2026-12-23T13:41:30Z",
        )
        self.assertTrue(result["forecastReady"])
        self.assertLess(result["weightedDailyUnits"], 8.5)


if __name__ == "__main__":
    unittest.main()

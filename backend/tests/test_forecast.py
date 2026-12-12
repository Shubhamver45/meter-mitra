import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.forecast import forecast_cycle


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


if __name__ == "__main__":
    unittest.main()

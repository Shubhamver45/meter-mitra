import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.appliances import build_what_to_cut, compose_alert_messages
from core.tariff import evaluate_slab_risk


class ApplianceTests(unittest.TestCase):
    def test_what_to_cut_ac_and_geyser(self):
        cuts = build_what_to_cut(
            excess_units=20.0,
            days_remaining=10,
            selected_appliances=["ac", "geyser", "fridge"],
        )
        self.assertTrue(cuts["needsCut"])
        self.assertEqual(cuts["dailyUnitsToCut"], 2.0)
        self.assertEqual(cuts["recommendations"][0]["applianceId"], "ac")
        self.assertEqual(cuts["recommendations"][0]["minutesPerDay"], 100)
        self.assertEqual(cuts["recommendations"][1]["applianceId"], "geyser")
        self.assertEqual(cuts["recommendations"][1]["minutesPerDay"], 60)

    def test_alert_composition_bilingual(self):
        forecast = {
            "forecastReady": True,
            "weightedDailyUnits": 4.5,
            "projectedUnits": 135.0,
            "cycleDays": 30,
            "daysRemaining": 15,
        }
        risk = evaluate_slab_risk(135.0, 67.5, days_remaining=15)
        cuts = build_what_to_cut(risk["excessUnits"], 15, ["ac"])
        msg = compose_alert_messages("Deshmukh Home", forecast, risk, cuts)
        self.assertEqual(msg["alertType"], "SLAB_WARNING")
        self.assertIn("135", msg["englishBody"])
        self.assertIn("युनिट", msg["marathiBody"])

    def test_no_on_track_message_until_forecast_exists(self):
        pending = build_what_to_cut(
            excess_units=0.0,
            days_remaining=20,
            selected_appliances=[],
            forecast_ready=False,
        )
        self.assertFalse(pending["needsCut"])
        self.assertNotIn("On track", pending["headline"])

        ready_ok = build_what_to_cut(
            excess_units=0.0,
            days_remaining=20,
            selected_appliances=[],
            forecast_ready=True,
        )
        self.assertIn("On track", ready_ok["headline"])


if __name__ == "__main__":
    unittest.main()

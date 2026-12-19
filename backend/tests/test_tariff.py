import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.tariff import calculate_bill, evaluate_slab_risk


class TariffTests(unittest.TestCase):
    def test_under_100_units_single_phase(self):
        bill = calculate_bill(80, cycle_days=30, connection_type="SINGLE_PHASE")
        # Fixed 130 + Energy (80 * 3.96 = 316.8) + Wheeling (80 * 1.60 = 128) = 574.8
        # Duty 16% of 574.8 = 91.968 -> Total = 666.77
        self.assertEqual(bill["fixedCharge"], 130.0)
        self.assertEqual(bill["energyCharge"], 316.8)
        self.assertEqual(bill["wheelingCharge"], 128.0)
        self.assertAlmostEqual(bill["totalEstimatedBill"], 666.77, places=2)
        self.assertTrue(bill["estimated"])

    def test_telescopic_250_units_with_fac(self):
        bill = calculate_bill(
            250,
            tariff={
                "tariffId": "TEST",
                "fixedChargeMonthly": 130.0,
                "wheelingChargePerUnit": 1.60,
                "facPerUnit": 0.10,
                "electricityDutyPct": 16.0,
                "taxOnSalePerUnit": 0.0,
                "slabs": [
                    {"min": 0, "max": 100, "energyRate": 3.96, "label": "0-100"},
                    {"min": 100, "max": 300, "energyRate": 10.80, "label": "101-300"},
                ],
            },
        )
        # Energy: 100*3.96 + 150*10.80 = 2016
        # Wheeling: 250*1.60 = 400, FAC: 25, Fixed: 130 -> Base = 2571
        # Duty 16%: 411.36 -> Total: 2982.36
        self.assertEqual(bill["energyCharge"], 2016.0)
        self.assertEqual(bill["facCharge"], 25.0)
        self.assertAlmostEqual(bill["totalEstimatedBill"], 2982.36, places=2)

    def test_prorata_cycle_days(self):
        # 33 days scales 100-unit slab to 110 units
        risk = evaluate_slab_risk(108, 60, days_remaining=10, cycle_days=33)
        self.assertFalse(risk["isCrossingSlab"])
        self.assertEqual(risk["targetSlabLimit"], 110.0)

    def test_slab_crossing_detection(self):
        risk = evaluate_slab_risk(128, 72, days_remaining=10, cycle_days=30)
        self.assertTrue(risk["isCrossingSlab"])
        self.assertEqual(risk["targetSlabLimit"], 100.0)
        self.assertEqual(risk["excessUnits"], 28.0)
        self.assertGreater(risk["potentialSavingsInr"], 300.0)

    def test_commercial_office_lt_ii_tariff(self):
        bill = calculate_bill(250, cycle_days=30, connection_type="COMMERCIAL_LT_II")
        # Energy: 200*8.90 + 50*12.10 = 1780 + 605 = 2385
        # Wheeling: 250*1.60 = 400, Fixed: 520, Duty 21% on energy: 500.85 -> 3805.85
        self.assertEqual(bill["fixedCharge"], 520.0)
        self.assertEqual(bill["energyCharge"], 2385.0)
        self.assertEqual(bill["electricityDutyPct"], 21.0)
        self.assertAlmostEqual(bill["electricityDuty"], 500.85, places=2)
        self.assertAlmostEqual(bill["totalEstimatedBill"], 3805.85, places=2)

    def test_goa_ltds_ii_domestic_31_units(self):
        # Test both via DynamoDB-style Goa schedule slabs AND explicit (units, rate) pairs.
        bill = calculate_bill(
            31,
            connection_type="GOA_LTDS_II",
            sanctioned_load_kw=4.46,
            fuel_adjustment=0.56,
            prompt_payment_rebate=-1.48,
            energy_pairs=[(23, 1.95), (8, 2.10)],
        )
        self.assertEqual(bill["billingDemandKw"], 3.79)
        self.assertAlmostEqual(bill["fixedCharge"], 94.75, places=2)
        self.assertAlmostEqual(bill["energyCharge"], 61.65, places=2)
        self.assertAlmostEqual(bill["fuelAdjustment"], 0.56, places=2)
        self.assertAlmostEqual(bill["promptPaymentRebate"], -1.48, places=2)
        self.assertAlmostEqual(bill["electricityDuty"], 6.20, places=2)
        self.assertAlmostEqual(bill["publicLightingDuty"], 1.55, places=2)
        self.assertAlmostEqual(bill["totalEstimatedBill"], 163.23, places=2)
        self.assertAlmostEqual(bill["payableBill"], 163.00, places=2)

        bill_from_schedule = calculate_bill(
            31,
            connection_type="GOA_LTDS_II",
            sanctioned_load_kw=4.46,
            fuel_adjustment=0.56,
            prompt_payment_rebate=-1.48,
        )
        self.assertAlmostEqual(bill_from_schedule["totalEstimatedBill"], 163.23, places=2)
        self.assertAlmostEqual(bill_from_schedule["payableBill"], 163.00, places=2)


if __name__ == "__main__":
    unittest.main()

import json
import os
import sys
import tempfile
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lambdas.api_handler import handler as api_lambda_handler
from lambdas.daily_scheduler import run_daily_check
from lambdas.service import handle_request


class ServiceFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["METER_MITRA_LOCAL_DB"] = str(Path(self.tmp.name) / "db.json")
        os.environ.pop("PHOTOS_BUCKET", None)
        os.environ.pop("USERS_TABLE", None)

    def tearDown(self):
        self.tmp.cleanup()

    def test_full_chain_setup_to_slab_warning(self):
        # 1. Setup 10 days ago
        status, dash = handle_request(
            "POST",
            "/setup",
            body={
                "userId": "u1",
                "householdName": "Patil Home",
                "baselineReading": 4400.0,
                "baselineDate": "2026-12-01",
                "connectionType": "SINGLE_PHASE",
                "cycleDays": 30,
                "appliances": ["ac", "geyser"],
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(dash["setupComplete"])

        # 2. Presigned URL
        status, up = handle_request("POST", "/upload-url", body={"userId": "u1", "filename": "m.jpg"})
        self.assertEqual(status, 200)
        self.assertIn("s3Key", up)

        # 3. Non-kWh screen rejection simulation
        status, non_kwh = handle_request(
            "POST",
            "/analyze-meter",
            body={"userId": "u1", "s3Key": up["s3Key"], "simulationMode": "non_kwh"},
        )
        self.assertEqual(status, 200)
        self.assertFalse(non_kwh["screen"]["isKwhScreen"])

        # 4. Glare fallback simulation -> Bedrock Vision
        status, glare = handle_request(
            "POST",
            "/analyze-meter",
            body={"userId": "u1", "s3Key": up["s3Key"], "simulationMode": "glare"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(glare["bedrockFallbackUsed"])
        self.assertEqual(glare["provider"], "bedrock_vision")

        # 5. Confirm a high-usage reading on day 10 (45 units used -> ~135 projected)
        status, dash = handle_request(
            "POST",
            "/readings",
            body={
                "userId": "u1",
                "readingKwh": 4445.0,
                "timestamp": "2026-12-11T12:00:00Z",
                "ocrProvider": "bedrock_vision",
                "ocrConfidence": 94.0,
                "userEdited": False,
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(dash["slabRisk"]["isCrossingSlab"])
        self.assertGreater(dash["forecast"]["projectedUnits"], 100.0)
        self.assertTrue(dash["whatToCut"]["needsCut"])

        # 6. Lower reading rejected by sanity check
        status, err = handle_request(
            "POST",
            "/readings",
            body={"userId": "u1", "readingKwh": 4440.0, "timestamp": "2026-12-12T12:00:00Z"},
        )
        self.assertEqual(status, 422)
        self.assertIn("lower than", err["error"])

        # 7. Daily scheduler runs cleanly
        summary = run_daily_check()
        self.assertEqual(len(summary), 1)
        self.assertEqual(summary[0]["alertType"], "SLAB_WARNING")

        # 8. API Gateway Lambda wrapper works
        gw_resp = api_lambda_handler(
            {
                "requestContext": {"http": {"method": "GET"}},
                "rawPath": "/api/dashboard",
                "queryStringParameters": {"userId": "u1"},
            },
            None,
        )
        self.assertEqual(gw_resp["statusCode"], 200)
        parsed = json.loads(gw_resp["body"])
        self.assertEqual(parsed["user"]["householdName"], "Patil Home")

    def test_winter_demo_seed_uses_geyser(self):
        status, demo = handle_request("POST", "/demo/seed", body={"userId": "demo-winter"})
        self.assertEqual(status, 200)
        self.assertIn("geyser", demo["user"]["appliances"])
        self.assertNotIn("ac", demo["user"]["appliances"])
        self.assertTrue(demo["slabRisk"]["isCrossingSlab"])
        self.assertEqual(demo["whatToCut"]["recommendations"][0]["applianceId"], "geyser")


if __name__ == "__main__":
    unittest.main()

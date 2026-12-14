from datetime import datetime, timezone
import json
import os
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.ocr_parser import RETAKE_KWH_MESSAGE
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
        self.assertEqual(dash["user"]["appliances"], ["ac", "geyser"])
        self.assertFalse(dash["forecast"]["forecastReady"])
        self.assertEqual(dash["forecast"]["readingCount"], 0)
        self.assertNotIn("On track", dash["whatToCut"]["headline"])
        self.assertEqual(
            dash["forecast"]["forecastMessage"],
            "Take another photo tomorrow to see your forecast",
        )

        # 2. Presigned URL
        status, up = handle_request("POST", "/upload-url", body={"userId": "u1", "filename": "m.jpg"})
        self.assertEqual(status, 200)
        self.assertIn("s3Key", up)

        # 3. Non-kWh screen rejection simulation returns 400 with exact kWh message
        status, non_kwh = handle_request(
            "POST",
            "/analyze-meter",
            body={"userId": "u1", "s3Key": up["s3Key"], "simulationMode": "non_kwh"},
        )
        self.assertEqual(status, 400)
        self.assertFalse(non_kwh["screen"]["isKwhScreen"])
        self.assertEqual(non_kwh["error"], "Wait until the display shows kWh (not kVAh) and retake.")

        # 4. Glare fallback simulation -> Bedrock Vision
        status, glare = handle_request(
            "POST",
            "/analyze-meter",
            body={"userId": "u1", "s3Key": up["s3Key"], "simulationMode": "glare"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(glare["bedrockFallbackUsed"])
        self.assertEqual(glare["provider"], "bedrock_vision")

        # 5. First reading alone does not show a forecast yet
        status, dash1 = handle_request(
            "POST",
            "/readings",
            body={
                "userId": "u1",
                "readingKwh": 4422.0,
                "timestamp": "2026-12-06T12:00:00Z",
                "ocrProvider": "rekognition",
                "ocrConfidence": 96.0,
            },
        )
        self.assertEqual(status, 200)
        self.assertFalse(dash1["forecast"]["forecastReady"])
        self.assertEqual(dash1["forecast"]["readingCount"], 1)
        self.assertNotIn("On track", dash1["whatToCut"]["headline"])
        self.assertEqual(
            dash1["forecast"]["forecastMessage"],
            "Take another photo tomorrow to see your forecast",
        )

        # 6. Second reading >= 20 hours later unlocks forecast + slab warning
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
        self.assertTrue(dash["forecast"]["forecastReady"])
        self.assertTrue(dash["slabRisk"]["isCrossingSlab"])
        self.assertGreater(dash["forecast"]["projectedUnits"], 100.0)
        self.assertTrue(dash["whatToCut"]["needsCut"])

        # 7. Lower reading rejected with specific message (never the kWh screen message)
        status, err = handle_request(
            "POST",
            "/readings",
            body={"userId": "u1", "readingKwh": 4440.0, "timestamp": "2026-12-12T12:00:00Z"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(
            err["error"],
            "This reading is lower than your last one (4445). Check the number or edit your setup.",
        )
        self.assertNotIn("kVAh", err["error"])

        # 8. Daily scheduler runs cleanly
        summary = run_daily_check()
        self.assertEqual(len(summary), 1)
        self.assertEqual(summary[0]["alertType"], "SLAB_WARNING")

        # 9. API Gateway Lambda wrapper works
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

    def test_edit_setup_with_new_baseline_deletes_existing_readings(self):
        handle_request(
            "POST",
            "/setup",
            body={
                "userId": "real-user-1",
                "householdName": "Real Home",
                "baselineReading": 4400.0,
                "baselineDate": "2026-12-01",
            },
        )
        handle_request(
            "POST",
            "/readings",
            body={"userId": "real-user-1", "readingKwh": 4412.0, "timestamp": "2026-12-05T10:00:00Z"},
        )
        status, updated = handle_request(
            "POST",
            "/setup",
            body={
                "userId": "real-user-1",
                "householdName": "Real Home",
                "baselineReading": 4500.0,
                "baselineDate": "2026-12-12",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["readings"], [])
        self.assertEqual(updated["user"]["baselineReading"], 4500.0)

    def test_demo_uses_demo_home_isolated_from_real_user(self):
        handle_request(
            "POST",
            "/setup",
            body={
                "userId": "home-abc123",
                "householdName": "My Real Home",
                "baselineReading": 1200.0,
                "baselineDate": "2026-12-01",
            },
        )
        status, demo = handle_request("POST", "/demo/seed", body={"userId": "home-abc123"})
        self.assertEqual(status, 200)
        self.assertEqual(demo["user"]["userId"], "demo-home")
        self.assertIn("geyser", demo["user"]["appliances"])
        self.assertNotIn("ac", demo["user"]["appliances"])

        # Real user stays untouched
        status, real_dash = handle_request("GET", "/dashboard", query={"userId": "home-abc123"})
        self.assertEqual(status, 200)
        self.assertEqual(real_dash["user"]["householdName"], "My Real Home")
        self.assertEqual(real_dash["user"]["baselineReading"], 1200.0)

    def test_reset_deletes_user_and_readings(self):
        handle_request(
            "POST",
            "/setup",
            body={
                "userId": "reset-user",
                "householdName": "Reset Home",
                "baselineReading": 2200.0,
                "baselineDate": "2026-12-01",
            },
        )
        handle_request(
            "POST",
            "/readings",
            body={"userId": "reset-user", "readingKwh": 2210.0, "timestamp": "2026-12-03T10:00:00Z"},
        )
        status, cleared = handle_request("POST", "/reset", body={"userId": "reset-user"})
        self.assertEqual(status, 200)
        self.assertFalse(cleared["setupComplete"])

    def test_rejects_setup_today_with_used_so_far_over_50(self):
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        status, err = handle_request(
            "POST",
            "/setup",
            body={
                "userId": "today-user",
                "householdName": "Today Home",
                "baselineReading": 4400.0,
                "baselineDate": today,
                "currentReading": 4460.0,
            },
        )
        self.assertEqual(status, 400)
        self.assertIn("50 units", err["error"])
        self.assertNotIn("kVAh", err["error"])

    def test_analyze_meter_unit_labels_and_4469_cases(self):
        handle_request(
            "POST",
            "/setup",
            body={
                "userId": "u4469",
                "householdName": "Test Home",
                "baselineReading": 4469.0,
                "baselineDate": "2026-12-11",
                "connectionType": "SINGLE_PHASE",
            },
        )
        os.environ["PHOTOS_BUCKET"] = "dummy-bucket"
        try:
            for bad_detections in (
                [{"text": "15.12", "confidence": 99.4}],
                [{"text": "12 12 26", "confidence": 99.2}],
                [{"text": "4470.5", "confidence": 99.0}],  # missing kWh label
                [{"text": "kVAh", "confidence": 98.0}, {"text": "4470.5", "confidence": 98.0}],
                [{"text": "kW", "confidence": 98.0}, {"text": "4470.5", "confidence": 98.0}],
                [{"text": "MD", "confidence": 98.0}, {"text": "4470.5", "confidence": 98.0}],
                [{"text": "PF", "confidence": 98.0}, {"text": "4470.5", "confidence": 98.0}],
            ):
                with patch("lambdas.ocr_service._wait_for_s3_object", return_value=True), patch(
                    "lambdas.ocr_service._call_rekognition", return_value=bad_detections
                ):
                    resp = api_lambda_handler(
                        {
                            "requestContext": {"http": {"method": "POST"}},
                            "rawPath": "/api/analyze-meter",
                            "body": json.dumps({"userId": "u4469", "s3Key": "meters/u4469/test.jpg"}),
                        },
                        None,
                    )
                    self.assertEqual(resp["statusCode"], 400, msg=f"Expected 400 for {bad_detections}")
                    self.assertEqual(json.loads(resp["body"])["error"], RETAKE_KWH_MESSAGE)

            # Valid kWh reading
            with patch("lambdas.ocr_service._wait_for_s3_object", return_value=True), patch(
                "lambdas.ocr_service._call_rekognition",
                return_value=[
                    {"text": "CUM kWh", "confidence": 96.8},
                    {"text": "4470.5", "confidence": 97.9},
                ],
            ):
                resp = api_lambda_handler(
                    {
                        "requestContext": {"http": {"method": "POST"}},
                        "rawPath": "/api/analyze-meter",
                        "body": json.dumps({"userId": "u4469", "s3Key": "meters/u4469/test.jpg"}),
                    },
                    None,
                )
                self.assertEqual(resp["statusCode"], 200)
                self.assertEqual(json.loads(resp["body"])["readingKwh"], 4470.5)
        finally:
            os.environ.pop("PHOTOS_BUCKET", None)

    def test_s3_head_object_retries_three_times_and_recovers(self):
        from types import SimpleNamespace
        from lambdas.ocr_service import _wait_for_s3_object

        calls = {"count": 0}

        class FakeS3:
            def head_object(self, Bucket, Key):  # noqa: N803
                calls["count"] += 1
                if calls["count"] < 3:
                    raise RuntimeError("404 Not Found")
                return {"ContentLength": 1234}

        fake_boto3 = SimpleNamespace(client=lambda *_args, **_kwargs: FakeS3())
        with patch.dict(sys.modules, {"boto3": fake_boto3}), patch(
            "lambdas.ocr_service.time.sleep"
        ) as mock_sleep:
            ok = _wait_for_s3_object("bucket", "meters/u1/test.jpg", "ap-south-1")

        self.assertTrue(ok)
        self.assertEqual(calls["count"], 3)
        self.assertEqual(mock_sleep.call_count, 2)
        mock_sleep.assert_called_with(1.0)

    def test_missing_s3_object_and_rekognition_error_return_upload_failed(self):
        handle_request(
            "POST",
            "/setup",
            body={
                "userId": "u-up",
                "householdName": "Upload Home",
                "baselineReading": 4469.0,
                "baselineDate": "2026-12-11",
            },
        )
        os.environ["PHOTOS_BUCKET"] = "dummy-bucket"
        try:
            with patch("lambdas.ocr_service._wait_for_s3_object", return_value=False):
                resp = api_lambda_handler(
                    {
                        "requestContext": {"http": {"method": "POST"}},
                        "rawPath": "/api/analyze-meter",
                        "body": json.dumps({"userId": "u-up", "s3Key": "meters/u-up/missing.jpg"}),
                    },
                    None,
                )
                self.assertEqual(resp["statusCode"], 400)
                self.assertEqual(
                    json.loads(resp["body"])["error"],
                    "Photo upload failed, please try again",
                )

            with patch("lambdas.ocr_service._wait_for_s3_object", return_value=True), patch(
                "lambdas.ocr_service._call_rekognition",
                side_effect=RuntimeError("InvalidS3ObjectException"),
            ):
                resp = api_lambda_handler(
                    {
                        "requestContext": {"http": {"method": "POST"}},
                        "rawPath": "/api/analyze-meter",
                        "body": json.dumps({"userId": "u-up", "s3Key": "meters/u-up/bad.jpg"}),
                    },
                    None,
                )
                self.assertEqual(resp["statusCode"], 400)
                self.assertEqual(
                    json.loads(resp["body"])["error"],
                    "Photo upload failed, please try again",
                )
        finally:
            os.environ.pop("PHOTOS_BUCKET", None)

    def test_unexpected_exception_returns_500_with_error_code_and_logs_traceback(self):
        with patch("lambdas.api_handler.handle_request", side_effect=RuntimeError("boom")), self.assertLogs(
            "lambdas.api_handler", level="ERROR"
        ) as logs:
            resp = api_lambda_handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/api/readings",
                    "body": json.dumps({"userId": "u1", "readingKwh": 4500}),
                },
                None,
            )
        self.assertEqual(resp["statusCode"], 500)
        body = json.loads(resp["body"])
        self.assertIn("Something went wrong on our side", body["error"])
        self.assertTrue(body.get("errorCode", "").startswith("MM-"))
        self.assertNotIn("kVAh", body["error"])
        self.assertTrue(any("RuntimeError: boom" in line for line in logs.output))

    def test_new_setup_defaults_appliances_unticked_and_waits_for_forecast(self):
        status, dash = handle_request(
            "POST",
            "/setup",
            body={
                "userId": "fresh-home",
                "householdName": "Fresh Home",
                "baselineReading": 3000.0,
                "baselineDate": "2026-12-01",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(dash["user"]["appliances"], [])
        self.assertEqual(dash["forecast"]["readingCount"], 0)
        self.assertNotIn("On track", dash["whatToCut"]["headline"])

        status, after_one = handle_request(
            "POST",
            "/readings",
            body={
                "userId": "fresh-home",
                "readingKwh": 3004.0,
                "timestamp": "2026-12-10T10:00:00Z",
            },
        )
        self.assertEqual(status, 200)
        self.assertFalse(after_one["forecast"]["forecastReady"])
        self.assertEqual(after_one["forecast"]["readingCount"], 1)
        self.assertNotIn("On track", after_one["whatToCut"]["headline"])


if __name__ == "__main__":
    unittest.main()

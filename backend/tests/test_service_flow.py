from datetime import datetime, timedelta, timezone
import json
import os
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.auth import verify_pin
from core.ocr_parser import RETAKE_KWH_MESSAGE, UNCONFIRMED_UNIT_MESSAGE
from core.storage import get_store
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

    def test_read_only_demo_has_six_readings_over_12_days_and_auth_required(self):
        status, err = handle_request("GET", "/dashboard")
        self.assertEqual(status, 401)
        self.assertIn("sign in", err["error"].lower())

        st, demo = handle_request("GET", "/demo")
        self.assertEqual(st, 200)
        self.assertTrue(demo["readOnly"])
        self.assertEqual(demo["user"]["userId"], "demo-home")
        self.assertEqual(demo["user"]["purpose"], "home")
        self.assertEqual(len(demo["readings"]), 6)
        self.assertGreater(demo["forecast"]["projectedUnits"], 100.0)
        self.assertTrue(demo["slabRisk"]["isCrossingSlab"])
        self.assertTrue(demo["whatToCut"]["needsCut"])
        self.assertGreater(len(demo["whatToCut"]["recommendations"]), 0)

        # Demo cannot be mutated
        for path, body in (
            ("/readings", {"userId": "demo-home", "readingKwh": 4480.0}),
            ("/appliances", {"userId": "demo-home", "appliances": ["ac"]}),
            ("/reset", {"userId": "demo-home"}),
        ):
            st_mut, _ = handle_request("POST", path, body=body)
            self.assertEqual(st_mut, 403)

    def test_pins_are_salted_hashed_never_plaintext(self):
        st, reg = handle_request(
            "POST",
            "/auth/register",
            body={"identifier": "9876543210", "pin": "4321", "displayName": "Pin Check"},
        )
        self.assertEqual(st, 200)
        acct = get_store().get_account("9876543210")
        self.assertIsNotNone(acct)
        self.assertNotIn("pin", acct)
        self.assertNotIn("4321", acct["pinHash"])
        self.assertNotIn("4321", acct["salt"])
        self.assertEqual(len(acct["salt"]), 32)
        self.assertEqual(len(acct["pinHash"]), 64)
        self.assertTrue(verify_pin("4321", acct["salt"], acct["pinHash"]))
        self.assertFalse(verify_pin("9999", acct["salt"], acct["pinHash"]))

    def test_blocks_duplicate_meter_label_within_account_and_suggests_suffix(self):
        st1, reg_a = handle_request(
            "POST",
            "/auth/register",
            body={"identifier": "9123456789", "pin": "1234", "displayName": "User A"},
        )
        self.assertEqual(st1, 200)
        headers_a = {"Authorization": f"Bearer {reg_a['token']}"}

        st2, reg_b = handle_request(
            "POST",
            "/auth/register",
            body={"identifier": "9223456789", "pin": "1234", "displayName": "User B"},
        )
        self.assertEqual(st2, 200)
        headers_b = {"Authorization": f"Bearer {reg_b['token']}"}

        start_date = (datetime.now(timezone.utc) - timedelta(days=5)).strftime("%Y-%m-%d")

        # First meter labeled "My Home" succeeds
        st_first, first = handle_request(
            "POST",
            "/setup",
            headers=headers_a,
            body={
                "purpose": "home",
                "householdName": "My Home",
                "baselineReading": 3000.0,
                "baselineDate": start_date,
            },
        )
        self.assertEqual(st_first, 200)
        first_id = first["user"]["meterId"]

        # Duplicate label on same account (case/whitespace-insensitive) is blocked with "My Home 2" suggestion
        st_dup, dup = handle_request(
            "POST",
            "/setup",
            headers=headers_a,
            body={
                "purpose": "home",
                "householdName": "  my home ",
                "baselineReading": 4000.0,
                "baselineDate": start_date,
            },
        )
        self.assertEqual(st_dup, 400)
        self.assertEqual(dup["suggestedLabel"], "My Home 2")
        self.assertIn("My Home 2", dup["error"])

        # Editing the same existing meter keeping its own label is still allowed
        st_edit, _ = handle_request(
            "POST",
            "/setup",
            headers=headers_a,
            body={
                "meterId": first_id,
                "purpose": "home",
                "householdName": "My Home",
                "baselineReading": 3000.0,
                "baselineDate": start_date,
                "email": "edited@example.com",
            },
        )
        self.assertEqual(st_edit, 200)

        # Adding "My Home 2" succeeds, and a third "My Home" suggests "My Home 3"
        st_second, _ = handle_request(
            "POST",
            "/setup",
            headers=headers_a,
            body={
                "purpose": "home",
                "householdName": "My Home 2",
                "baselineReading": 4000.0,
                "baselineDate": start_date,
            },
        )
        self.assertEqual(st_second, 200)

        st_dup3, dup3 = handle_request(
            "POST",
            "/setup",
            headers=headers_a,
            body={
                "purpose": "home",
                "householdName": "My Home",
                "baselineReading": 5000.0,
                "baselineDate": start_date,
            },
        )
        self.assertEqual(st_dup3, 400)
        self.assertEqual(dup3["suggestedLabel"], "My Home 3")

        # Another account can still create its own "My Home"
        st_b, _ = handle_request(
            "POST",
            "/setup",
            headers=headers_b,
            body={
                "purpose": "home",
                "householdName": "My Home",
                "baselineReading": 2100.0,
                "baselineDate": start_date,
            },
        )
        self.assertEqual(st_b, 200)

    def test_multi_user_and_home_plus_office_meters_isolated(self):
        # Register User A (Shubham) and User B (Priya)
        st, reg_a = handle_request(
            "POST",
            "/auth/register",
            body={"identifier": "9876543210", "pin": "1234", "displayName": "Shubham"},
        )
        self.assertEqual(st, 200)
        headers_a = {"Authorization": f"Bearer {reg_a['token']}"}

        # Duplicate registration blocked
        st, _ = handle_request(
            "POST",
            "/auth/register",
            body={"identifier": "9876543210", "pin": "9999", "displayName": "Other"},
        )
        self.assertEqual(st, 409)

        # Wrong PIN blocked
        st, _ = handle_request(
            "POST",
            "/auth/login",
            body={"identifier": "9876543210", "pin": "0000"},
        )
        self.assertEqual(st, 401)

        st, reg_b = handle_request(
            "POST",
            "/auth/register",
            body={"identifier": "priya@example.com", "pin": "5678", "displayName": "Priya"},
        )
        self.assertEqual(st, 200)
        headers_b = {"Authorization": f"Bearer {reg_b['token']}"}

        now = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0)
        start_date = (now - timedelta(days=10)).strftime("%Y-%m-%d")

        # User A creates Home meter + Office meter
        st, home_dash = handle_request(
            "POST",
            "/setup",
            headers=headers_a,
            body={
                "purpose": "home",
                "householdName": "Pune Home",
                "baselineReading": 4400.0,
                "baselineDate": start_date,
                "connectionType": "SINGLE_PHASE",
            },
        )
        self.assertEqual(st, 200)
        home_id = home_dash["user"]["meterId"]
        self.assertEqual(home_dash["user"]["appliances"], [])

        st, office_dash = handle_request(
            "POST",
            "/setup",
            headers=headers_a,
            body={
                "purpose": "office",
                "householdName": "MG Road Office",
                "baselineReading": 9100.0,
                "baselineDate": start_date,
                "connectionType": "COMMERCIAL_LT_II",
            },
        )
        self.assertEqual(st, 200)
        office_id = office_dash["user"]["meterId"]
        self.assertNotEqual(home_id, office_id)
        self.assertEqual(len(office_dash["meters"]), 2)
        self.assertTrue(any(a["id"] == "office_ac" for a in office_dash["applianceCatalog"]))

        # User B creates their own Home meter — isolated from User A
        st, b_dash = handle_request(
            "POST",
            "/setup",
            headers=headers_b,
            body={
                "purpose": "home",
                "householdName": "Priya Flat",
                "baselineReading": 1200.0,
                "baselineDate": start_date,
            },
        )
        self.assertEqual(st, 200)
        self.assertEqual(len(b_dash["meters"]), 1)

        # Add 2 readings to User A Home -> forecast crosses 100u slab
        handle_request(
            "POST",
            "/readings",
            headers=headers_a,
            body={
                "meterId": home_id,
                "readingKwh": 4422.0,
                "timestamp": (now - timedelta(days=5)).isoformat().replace("+00:00", "Z"),
            },
        )
        st, home_after = handle_request(
            "POST",
            "/readings",
            headers=headers_a,
            body={
                "meterId": home_id,
                "readingKwh": 4445.0,
                "timestamp": now.isoformat().replace("+00:00", "Z"),
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(home_after["forecast"]["forecastReady"])
        self.assertTrue(home_after["slabRisk"]["isCrossingSlab"])

        # Office meter still has 0 readings (isolated!)
        st, office_check = handle_request(
            "GET",
            "/dashboard",
            query={"meterId": office_id},
            headers=headers_a,
        )
        self.assertEqual(st, 200)
        self.assertEqual(office_check["readings"], [])

        # Resetting Home deletes only Home, leaving Office intact
        st, after_reset = handle_request(
            "POST",
            "/reset",
            headers=headers_a,
            body={"meterId": home_id},
        )
        self.assertEqual(st, 200)
        self.assertEqual(len(after_reset["meters"]), 1)
        self.assertEqual(after_reset["meters"][0]["meterId"], office_id)

        # Daily scheduler processes all meters cleanly and skips ACCOUNT records
        summary = run_daily_check()
        self.assertEqual(len(summary), 2)  # User A Office + User B Home

    def test_100_plus_users_scale(self):
        for i in range(105):
            st, reg = handle_request(
                "POST",
                "/auth/register",
                body={"identifier": f"user{i}@example.com", "pin": "1234", "displayName": f"User {i}"},
            )
            self.assertEqual(st, 200)
            st2, setup_res = handle_request(
                "POST",
                "/setup",
                headers={"Authorization": f"Bearer {reg['token']}"},
                body={
                    "purpose": "home",
                    "householdName": f"Home {i}",
                    "baselineReading": 1000.0 + i,
                    "baselineDate": "2026-12-01",
                },
            )
            self.assertEqual(st2, 200)
            self.assertTrue(setup_res["setupComplete"])

        summary = run_daily_check()
        self.assertEqual(len(summary), 105)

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
        # Local mode without PHOTOS_BUCKET returns honest manual confirmation message (no fake readings)
        st_local, local_res = handle_request(
            "POST",
            "/analyze-meter",
            body={"userId": "u4469", "s3Key": "meters/u4469/local.jpg"},
        )
        self.assertEqual(st_local, 200)
        self.assertTrue(local_res["cloudOcrUnavailable"])
        self.assertIsNone(local_res["readingKwh"])

        os.environ["PHOTOS_BUCKET"] = "dummy-bucket"
        try:
            for bad_detections in (
                [{"text": "15.12", "confidence": 99.4}],
                [{"text": "12 12 26", "confidence": 99.2}],
                [{"text": "kVAh", "confidence": 98.0}, {"text": "4470.5", "confidence": 98.0}],
                [{"text": "kW", "confidence": 98.0}, {"text": "4470.5", "confidence": 98.0}],
                [{"text": "MD", "confidence": 98.0}, {"text": "4470.5", "confidence": 98.0}],
                [{"text": "PF", "confidence": 98.0}, {"text": "4470.5", "confidence": 98.0}],
                [{"text": "230 V", "confidence": 98.0}, {"text": "4470.5", "confidence": 98.0}],
                [{"text": "4.2 A", "confidence": 98.0}, {"text": "4470.5", "confidence": 98.0}],
                [{"text": "50 Hz", "confidence": 98.0}, {"text": "4470.5", "confidence": 98.0}],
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

            # Ambiguous / missing unit label invokes Bedrock fallback; if Bedrock also sees no label, accept as unitUnconfirmed=True
            from types import SimpleNamespace

            class FakeBody:
                def read(self):
                    return b"fake-jpeg"

            class FakeS3:
                def get_object(self, Bucket, Key):  # noqa: N803
                    return {"Body": FakeBody()}

            fake_boto3 = SimpleNamespace(client=lambda *_args, **_kwargs: FakeS3())
            with patch.dict(sys.modules, {"boto3": fake_boto3}), patch(
                "lambdas.ocr_service._wait_for_s3_object", return_value=True
            ), patch(
                "lambdas.ocr_service._call_rekognition",
                return_value=[{"text": "4470.5", "confidence": 99.0}],
            ), patch(
                "lambdas.ocr_service._call_bedrock_vision",
                return_value={
                    "screen_type": "other",
                    "unit_label": "none",
                    "reading_kwh": 4470.5,
                    "confidence": 92.0,
                    "notes": "No unit label visible.",
                },
            ):
                resp = api_lambda_handler(
                    {
                        "requestContext": {"http": {"method": "POST"}},
                        "rawPath": "/api/analyze-meter",
                        "body": json.dumps({"userId": "u4469", "s3Key": "meters/u4469/nolabel.jpg"}),
                    },
                    None,
                )
                self.assertEqual(resp["statusCode"], 200)
                parsed = json.loads(resp["body"])
                self.assertEqual(parsed["readingKwh"], 4470.5)
                self.assertTrue(parsed["unitUnconfirmed"])
                self.assertEqual(parsed["screen"]["message"], UNCONFIRMED_UNIT_MESSAGE)

            # Saving an unconfirmed-unit reading requires unitUnconfirmedConfirmed=True
            st_unconf, err_unconf = handle_request(
                "POST",
                "/readings",
                body={
                    "userId": "u4469",
                    "readingKwh": 4470.5,
                    "unitUnconfirmed": True,
                    "unitUnconfirmedConfirmed": False,
                },
            )
            self.assertEqual(st_unconf, 400)
            self.assertEqual(err_unconf["error"], UNCONFIRMED_UNIT_MESSAGE)

            st_conf, ok_conf = handle_request(
                "POST",
                "/readings",
                body={
                    "userId": "u4469",
                    "readingKwh": 4470.5,
                    "unitUnconfirmed": True,
                    "unitUnconfirmedConfirmed": True,
                },
            )
            self.assertEqual(st_conf, 200)
            self.assertEqual(ok_conf["readings"][-1]["readingKwh"], 4470.5)

            # If Bedrock sees a different unit label (e.g. kvah), reject with 400
            with patch.dict(sys.modules, {"boto3": fake_boto3}), patch(
                "lambdas.ocr_service._wait_for_s3_object", return_value=True
            ), patch(
                "lambdas.ocr_service._call_rekognition",
                return_value=[{"text": "4470.5", "confidence": 85.0}],
            ), patch(
                "lambdas.ocr_service._call_bedrock_vision",
                return_value={
                    "screen_type": "kvah",
                    "unit_label": "kvah",
                    "reading_kwh": None,
                    "confidence": 95.0,
                    "notes": "kVAh shown.",
                },
            ):
                resp = api_lambda_handler(
                    {
                        "requestContext": {"http": {"method": "POST"}},
                        "rawPath": "/api/analyze-meter",
                        "body": json.dumps({"userId": "u4469", "s3Key": "meters/u4469/kvah.jpg"}),
                    },
                    None,
                )
                self.assertEqual(resp["statusCode"], 400)
                self.assertEqual(json.loads(resp["body"])["error"], RETAKE_KWH_MESSAGE)

            with patch("lambdas.ocr_service._wait_for_s3_object", return_value=True), patch(
                "lambdas.ocr_service._call_rekognition",
                return_value=[
                    {"text": "CUM kWh", "confidence": 96.8},
                    {"text": "4471.5", "confidence": 97.9},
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
                parsed = json.loads(resp["body"])
                self.assertEqual(parsed["readingKwh"], 4471.5)
                self.assertFalse(parsed["unitUnconfirmed"])

            # Real photo case: '032966' with missing unit label against last reading 3293 -> Bedrock sees 3296.6 (or falls back gracefully)
            handle_request(
                "POST",
                "/setup",
                body={
                    "userId": "u3293",
                    "householdName": "My Home",
                    "baselineReading": 3288.0,
                    "baselineDate": "2026-12-18",
                },
            )
            handle_request(
                "POST",
                "/readings",
                body={
                    "userId": "u3293",
                    "readingKwh": 3293.0,
                    "timestamp": "2026-12-19T07:43:27Z",
                },
            )
            with patch.dict(sys.modules, {"boto3": fake_boto3}), patch(
                "lambdas.ocr_service._wait_for_s3_object", return_value=True
            ), patch(
                "lambdas.ocr_service._call_rekognition",
                return_value=[{"text": "032966", "confidence": 99.9}],
            ), patch(
                "lambdas.ocr_service._call_bedrock_vision",
                side_effect=RuntimeError("Bedrock access not enabled"),
            ):
                resp = api_lambda_handler(
                    {
                        "requestContext": {"http": {"method": "POST"}},
                        "rawPath": "/api/analyze-meter",
                        "body": json.dumps({"userId": "u3293", "s3Key": "meters/u3293/green.jpg"}),
                    },
                    None,
                )
                self.assertEqual(resp["statusCode"], 200)
                parsed = json.loads(resp["body"])
                self.assertEqual(parsed["readingKwh"], 3296.6)
                self.assertTrue(parsed["unitUnconfirmed"])

            # Next day glare/scratch: Rekognition misreads '03297.7' as '032937' against 3296.6 -> Bedrock corrects to 3297.7
            handle_request(
                "POST",
                "/readings",
                body={
                    "userId": "u3293",
                    "readingKwh": 3296.6,
                    "timestamp": "2026-12-19T18:30:00Z",
                },
            )
            with patch.dict(sys.modules, {"boto3": fake_boto3}), patch(
                "lambdas.ocr_service._wait_for_s3_object", return_value=True
            ), patch(
                "lambdas.ocr_service._call_rekognition",
                return_value=[{"text": "032937", "confidence": 99.9}],
            ), patch(
                "lambdas.ocr_service._call_bedrock_vision",
                return_value={
                    "screen_type": "cumulative_kwh",
                    "unit_label": "kwh",
                    "reading_kwh": 3297.7,
                    "confidence": 94.0,
                    "notes": "Read 03297.7 kWh despite scratch glare.",
                },
            ):
                resp = api_lambda_handler(
                    {
                        "requestContext": {"http": {"method": "POST"}},
                        "rawPath": "/api/analyze-meter",
                        "body": json.dumps({"userId": "u3293", "s3Key": "meters/u3293/day2.jpg"}),
                    },
                    None,
                )
                self.assertEqual(resp["statusCode"], 200)
                parsed = json.loads(resp["body"])
                self.assertEqual(parsed["readingKwh"], 3297.7)
                self.assertTrue(parsed["bedrockFallbackUsed"])
                self.assertFalse(parsed["unitUnconfirmed"])

            # If Bedrock also fails on '032937' against 3296.6, return honest lower-reading error (never kVAh retake)
            with patch.dict(sys.modules, {"boto3": fake_boto3}), patch(
                "lambdas.ocr_service._wait_for_s3_object", return_value=True
            ), patch(
                "lambdas.ocr_service._call_rekognition",
                return_value=[{"text": "032937", "confidence": 99.9}],
            ), patch(
                "lambdas.ocr_service._call_bedrock_vision",
                side_effect=RuntimeError("Bedrock access not enabled"),
            ):
                resp = api_lambda_handler(
                    {
                        "requestContext": {"http": {"method": "POST"}},
                        "rawPath": "/api/analyze-meter",
                        "body": json.dumps({"userId": "u3293", "s3Key": "meters/u3293/day2.jpg"}),
                    },
                    None,
                )
                self.assertEqual(resp["statusCode"], 400)
                parsed = json.loads(resp["body"])
                self.assertIn("lower than your last one (3296.6)", parsed["error"])
                self.assertNotIn("kVAh", parsed["error"])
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

    def test_goa_utility_setup_and_forecast_from_tariff_store(self):
        now = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0)
        st, reg = handle_request(
            "POST",
            "/auth/register",
            body={"identifier": "goa@example.com", "pin": "1234", "displayName": "Goa Home"},
        )
        self.assertEqual(st, 200)
        headers = {"Authorization": f"Bearer {reg['token']}"}

        st, setup_res = handle_request(
            "POST",
            "/setup",
            headers=headers,
            body={
                "utility": "GOA_ED",
                "purpose": "home",
                "householdName": "Panaji Home",
                "baselineReading": 1200.0,
                "baselineDate": (now - timedelta(days=30)).strftime("%Y-%m-%d"),
                "connectionType": "GOA_LTDS_II",
                "sanctionedLoadKw": 4.46,
                "fuelAdjustment": 0.56,
                "promptPaymentRebate": -1.48,
            },
        )
        self.assertEqual(st, 200)
        meter_id = setup_res["user"]["meterId"]
        self.assertEqual(setup_res["tariff"]["tariffId"], "GOA_LTDS_II_DOMESTIC")

        handle_request(
            "POST",
            "/readings",
            headers=headers,
            body={
                "meterId": meter_id,
                "readingKwh": 1215.0,
                "timestamp": (now - timedelta(days=15)).isoformat().replace("+00:00", "Z"),
            },
        )
        st, dash = handle_request(
            "POST",
            "/readings",
            headers=headers,
            body={
                "meterId": meter_id,
                "readingKwh": 1231.0,
                "timestamp": now.isoformat().replace("+00:00", "Z"),
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(dash["forecast"]["forecastReady"])
        self.assertEqual(dash["forecast"]["projectedUnits"], 31.0)
        self.assertAlmostEqual(dash["slabRisk"]["projectedBill"]["totalEstimatedBill"], 163.23, places=2)
        self.assertAlmostEqual(dash["slabRisk"]["projectedBill"]["payableBill"], 163.00, places=2)

    def test_low_confidence_ocr_without_bedrock_requires_manual_entry(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        handle_request(
            "POST",
            "/setup",
            body={
                "userId": "u3303",
                "householdName": "My Home",
                "baselineReading": 3288.0,
                "baselineDate": "2026-12-18",
            },
        )
        handle_request(
            "POST",
            "/readings",
            body={
                "userId": "u3303",
                "readingKwh": 3303.3,
                "timestamp": "2026-12-21T08:50:08Z",
            },
        )

        os.environ["PHOTOS_BUCKET"] = "meter-mitra-test-bucket"
        try:
            fake_s3 = SimpleNamespace(
                get_object=lambda **_: {"Body": SimpleNamespace(read=lambda: b"\xff\xd8\xff\xe0fakejpeg")},
            )
            fake_boto3 = SimpleNamespace(client=lambda name, **_: fake_s3)

            with patch.dict(sys.modules, {"boto3": fake_boto3}), patch(
                "lambdas.ocr_service._wait_for_s3_object", return_value=True
            ), patch(
                "lambdas.ocr_service._call_rekognition",
                return_value=[{"text": "3349", "confidence": 19.8}],
            ), patch(
                "lambdas.ocr_service._call_bedrock_vision",
                side_effect=RuntimeError("Error 002, account disabled"),
            ):
                resp = api_lambda_handler(
                    {
                        "requestContext": {"http": {"method": "POST"}},
                        "rawPath": "/api/analyze-meter",
                        "body": json.dumps({"userId": "u3303", "s3Key": "meters/u3303/blurry.jpg"}),
                    },
                    None,
                )
                self.assertEqual(resp["statusCode"], 200)
                parsed = json.loads(resp["body"])
                self.assertTrue(parsed["lowConfidence"])
                self.assertTrue(parsed["unitUnconfirmed"])
                self.assertIsNone(parsed["readingKwh"])
                self.assertEqual(parsed["provider"], "manual")
        finally:
            os.environ.pop("PHOTOS_BUCKET", None)

    def test_delete_reading_recalculates_forecast(self):
        st, reg = handle_request(
            "POST",
            "/auth/register",
            body={"identifier": "del@example.com", "pin": "1234", "displayName": "Delete Test"},
        )
        self.assertEqual(st, 200)
        headers = {"Authorization": f"Bearer {reg['token']}"}

        st, setup_res = handle_request(
            "POST",
            "/setup",
            headers=headers,
            body={
                "householdName": "My Home",
                "baselineReading": 3288.0,
                "baselineDate": "2026-12-18",
            },
        )
        self.assertEqual(st, 200)
        meter_id = setup_res["user"]["meterId"]

        handle_request(
            "POST",
            "/readings",
            headers=headers,
            body={
                "meterId": meter_id,
                "readingKwh": 3293.0,
                "timestamp": "2026-12-19T07:43:27Z",
            },
        )
        handle_request(
            "POST",
            "/readings",
            headers=headers,
            body={
                "meterId": meter_id,
                "readingKwh": 3303.3,
                "timestamp": "2026-12-21T08:50:08Z",
            },
        )
        st, bad_dash = handle_request(
            "POST",
            "/readings",
            headers=headers,
            body={
                "meterId": meter_id,
                "readingKwh": 3349.0,
                "timestamp": "2026-12-23T13:41:30Z",
            },
        )
        self.assertEqual(st, 200)
        bad_id = bad_dash["readings"][-1]["readingId"]
        self.assertEqual(len(bad_dash["readings"]), 3)

        st, cleaned = handle_request(
            "POST",
            "/readings/delete",
            headers=headers,
            body={"meterId": meter_id, "readingId": bad_id},
        )
        self.assertEqual(st, 200)
        self.assertEqual(len(cleaned["readings"]), 2)
        self.assertEqual(cleaned["forecast"]["latestReading"], 3303.3)
        self.assertLess(cleaned["forecast"]["weightedDailyUnits"], bad_dash["forecast"]["weightedDailyUnits"])

        st_missing, _ = handle_request(
            "POST",
            "/readings/delete",
            headers=headers,
            body={"meterId": meter_id, "readingId": "nonexistent"},
        )
        self.assertEqual(st_missing, 404)

    def test_week_gap_allows_up_to_50_units_per_day_in_ocr(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        now = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0)
        st, reg = handle_request(
            "POST",
            "/auth/register",
            body={"identifier": "week@example.com", "pin": "1234", "displayName": "Week Skip"},
        )
        self.assertEqual(st, 200)
        headers = {"Authorization": f"Bearer {reg['token']}"}

        st, setup_res = handle_request(
            "POST",
            "/setup",
            headers=headers,
            body={
                "householdName": "Week Home",
                "baselineReading": 3250.0,
                "baselineDate": (now - timedelta(days=10)).strftime("%Y-%m-%d"),
            },
        )
        self.assertEqual(st, 200)
        meter_id = setup_res["user"]["meterId"]

        handle_request(
            "POST",
            "/readings",
            headers=headers,
            body={
                "meterId": meter_id,
                "readingKwh": 3300.0,
                "timestamp": (now - timedelta(days=7)).isoformat().replace("+00:00", "Z"),
            },
        )

        os.environ["PHOTOS_BUCKET"] = "meter-mitra-test-bucket"
        try:
            fake_boto3 = SimpleNamespace(client=lambda name, **_: SimpleNamespace())
            with patch.dict(sys.modules, {"boto3": fake_boto3}), patch(
                "lambdas.ocr_service._wait_for_s3_object", return_value=True
            ), patch(
                "lambdas.ocr_service._call_rekognition",
                return_value=[{"text": "kWh", "confidence": 99.0}, {"text": "3365.0", "confidence": 98.5}],
            ):
                # 65 units over 7 days (~9.3/day) exceeds 50 total but is well under 7 * 50 = 350.
                st_ok, ok_res = handle_request(
                    "POST",
                    "/analyze-meter",
                    headers=headers,
                    body={
                        "meterId": meter_id,
                        "s3Key": "meters/week/ok.jpg",
                        "timestamp": now.isoformat().replace("+00:00", "Z"),
                    },
                )
                self.assertEqual(st_ok, 200)
                self.assertEqual(ok_res["readingKwh"], 3365.0)

            with patch.dict(sys.modules, {"boto3": fake_boto3}), patch(
                "lambdas.ocr_service._wait_for_s3_object", return_value=True
            ), patch(
                "lambdas.ocr_service._call_rekognition",
                return_value=[{"text": "kWh", "confidence": 99.0}, {"text": "3700.0", "confidence": 98.5}],
            ):
                # 400 units over 7 days exceeds 7 * 50 = 350 and is still rejected.
                st_bad, _ = handle_request(
                    "POST",
                    "/analyze-meter",
                    headers=headers,
                    body={
                        "meterId": meter_id,
                        "s3Key": "meters/week/too-high.jpg",
                        "timestamp": now.isoformat().replace("+00:00", "Z"),
                    },
                )
                self.assertEqual(st_bad, 400)
        finally:
            os.environ.pop("PHOTOS_BUCKET", None)


if __name__ == "__main__":
    unittest.main()

"""Shared API request handler used by AWS API Gateway Lambda and local dev server."""

import math
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from core.appliances import APPLIANCE_CATALOG, build_what_to_cut, compose_alert_messages
from core.forecast import forecast_cycle, parse_iso_dt
from core.ocr_parser import (
    RETAKE_KWH_MESSAGE,
    lower_reading_message,
    validate_ocr_screen_reading,
    validate_reading_sanity,
)
from core.storage import get_store
from core.tariff import DEFAULT_TARIFF_SCHEDULES, evaluate_slab_risk
from lambdas.ocr_service import analyze_meter_photo


DEFAULT_USER_ID = "demo-home"
IST_TZ = timezone(timedelta(hours=5, minutes=30))


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _today_dates(client_today: Optional[str] = None) -> set:
    dates = {
        datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        datetime.now(IST_TZ).strftime("%Y-%m-%d"),
    }
    if client_today and isinstance(client_today, str):
        dates.add(client_today.strip()[:10])
    return dates


def _compute_dashboard(user_id: str) -> Dict[str, Any]:
    store = get_store()
    user = store.get_user(user_id)
    if not user:
        return {
            "setupComplete": False,
            "userId": user_id,
            "applianceCatalog": list(APPLIANCE_CATALOG.values()),
            "tariffs": DEFAULT_TARIFF_SCHEDULES,
        }

    readings = store.list_readings(user_id)
    conn_type = user.get("connectionType", "SINGLE_PHASE")
    cycle_days = int(user.get("cycleDays", 30))
    tariff = store.get_tariff(conn_type)

    forecast = forecast_cycle(
        baseline_reading=float(user["baselineReading"]),
        baseline_date=user["baselineDate"],
        readings=readings,
        cycle_days=cycle_days,
    )

    slab_risk = evaluate_slab_risk(
        projected_units=forecast["projectedUnits"],
        units_used_so_far=forecast["unitsUsedSoFar"],
        days_remaining=forecast["daysRemaining"],
        tariff=tariff,
        cycle_days=cycle_days,
        connection_type=conn_type,
    )

    appliances = user.get("appliances") if user.get("appliances") is not None else []
    excess_for_cuts = slab_risk["excessUnits"] if (forecast["forecastReady"] and slab_risk["isCrossingSlab"]) else 0.0
    cuts = build_what_to_cut(
        excess_units=excess_for_cuts,
        days_remaining=forecast["daysRemaining"],
        selected_appliances=appliances,
        forecast_ready=forecast["forecastReady"],
    )

    alert_preview = compose_alert_messages(
        household_name=user.get("householdName", "Your Home"),
        forecast=forecast,
        slab_risk=slab_risk,
        cuts=cuts,
    )

    return {
        "setupComplete": True,
        "user": user,
        "readings": readings,
        "tariff": tariff,
        "forecast": forecast,
        "slabRisk": slab_risk,
        "whatToCut": cuts,
        "alertPreview": alert_preview,
        "applianceCatalog": list(APPLIANCE_CATALOG.values()),
    }


def _publish_sns_alert(subject: str, body: str, email: Optional[str] = None) -> Dict[str, Any]:
    topic_arn = os.environ.get("ALERTS_TOPIC_ARN")
    if not topic_arn:
        return {
            "delivered": False,
            "mode": "local_preview",
            "message": "Simulated SNS email locally (set ALERTS_TOPIC_ARN on AWS to deliver real emails).",
        }

    import boto3  # type: ignore

    region = os.environ.get("AWS_REGION", "ap-south-1")
    sns = boto3.client("sns", region_name=region)
    if email:
        sns.subscribe(TopicArn=topic_arn, Protocol="email", Endpoint=email)
    resp = sns.publish(TopicArn=topic_arn, Subject=subject[:100], Message=body)
    return {
        "delivered": True,
        "mode": "aws_sns",
        "messageId": resp.get("MessageId"),
    }


def handle_request(
    method: str,
    path: str,
    query: Optional[Dict[str, str]] = None,
    body: Optional[Dict[str, Any]] = None,
) -> Tuple[int, Dict[str, Any]]:
    """Route HTTP requests for Meter Mitra API."""
    query = query or {}
    body = body or {}
    store = get_store()
    user_id = query.get("userId") or body.get("userId") or DEFAULT_USER_ID
    clean_path = "/" + path.strip("/")

    if method == "GET" and clean_path == "/health":
        return 200, {"status": "ok", "service": "meter-mitra", "timestamp": _utc_now_iso()}

    if method == "GET" and clean_path == "/tariffs":
        conn_type = query.get("connectionType", "SINGLE_PHASE")
        return 200, {
            "tariff": store.get_tariff(conn_type),
            "defaults": DEFAULT_TARIFF_SCHEDULES,
        }

    if method == "GET" and clean_path == "/dashboard":
        return 200, _compute_dashboard(user_id)

    if method == "POST" and clean_path == "/setup":
        try:
            baseline_reading = float(body["baselineReading"])
            baseline_date = str(body["baselineDate"]).strip()
            parse_iso_dt(baseline_date)
        except (KeyError, ValueError, TypeError) as exc:
            return 400, {"error": f"Invalid baselineReading or baselineDate: {exc}"}

        if not math.isfinite(baseline_reading) or baseline_reading < 0:
            return 400, {"error": "baselineReading must be a valid non-negative number."}

        existing = store.get_user(user_id)
        baseline_changed = bool(
            existing
            and round(baseline_reading, 2) != round(float(existing.get("baselineReading", -1)), 2)
        )

        # Reject setup when baseline date is today and 'used so far' would exceed 50 units.
        today_set = _today_dates(body.get("todayDate"))
        if baseline_date[:10] in today_set:
            used_so_far: Optional[float] = None
            if body.get("usedSoFar") is not None:
                try:
                    used_so_far = float(body["usedSoFar"])
                except (ValueError, TypeError):
                    return 400, {"error": "usedSoFar must be a valid number."}
            elif body.get("currentReading") is not None:
                try:
                    used_so_far = float(body["currentReading"]) - baseline_reading
                except (ValueError, TypeError):
                    return 400, {"error": "currentReading must be a valid number."}
            elif existing and not baseline_changed:
                existing_readings = store.list_readings(user_id)
                if existing_readings:
                    used_so_far = float(existing_readings[-1]["readingKwh"]) - baseline_reading

            if used_so_far is not None and used_so_far > 50.0:
                return 400, {
                    "error": (
                        "Used so far cannot be above 50 units when the setup date is today. "
                        "Check your meter reading or select your last bill's reading date."
                    )
                }

        if baseline_changed:
            store.clear_readings(user_id)

        existing_dict = existing or {}
        default_appliances = (
            body["appliances"]
            if "appliances" in body and body["appliances"] is not None
            else (
                existing_dict["appliances"]
                if "appliances" in existing_dict and existing_dict["appliances"] is not None
                else []
            )
        )
        user = {
            "userId": user_id,
            "householdName": str(body.get("householdName") or existing_dict.get("householdName") or "My Home"),
            "baselineReading": round(baseline_reading, 2),
            "baselineDate": baseline_date,
            "connectionType": str(body.get("connectionType") or "SINGLE_PHASE").upper(),
            "cycleDays": int(body.get("cycleDays") or 30),
            "appliances": default_appliances,
            "email": body.get("email") or existing_dict.get("email") or "",
            "updatedAt": _utc_now_iso(),
        }
        store.put_user(user)
        return 200, _compute_dashboard(user_id)

    if method == "POST" and clean_path == "/reset":
        store.delete_user(user_id)
        store.clear_readings(user_id)
        return 200, _compute_dashboard(user_id)

    if method == "POST" and clean_path == "/appliances":
        user = store.get_user(user_id)
        if not user:
            return 404, {"error": "Complete 30-second setup first."}
        appliances = body.get("appliances")
        if not isinstance(appliances, list):
            return 400, {"error": "appliances must be a list"}
        user["appliances"] = [str(a) for a in appliances]
        user["updatedAt"] = _utc_now_iso()
        store.put_user(user)
        return 200, _compute_dashboard(user_id)

    if method == "POST" and clean_path == "/upload-url":
        filename = str(body.get("filename") or "meter.jpg")
        ext = "png" if filename.lower().endswith(".png") else "jpg"
        content_type = "image/png" if ext == "png" else "image/jpeg"
        s3_key = f"meters/{user_id}/{uuid.uuid4().hex}.{ext}"
        bucket = os.environ.get("PHOTOS_BUCKET")

        if bucket:
            import boto3  # type: ignore

            region = os.environ.get("AWS_REGION", "ap-south-1")
            s3 = boto3.client("s3", region_name=region)
            upload_url = s3.generate_presigned_url(
                ClientMethod="put_object",
                Params={
                    "Bucket": bucket,
                    "Key": s3_key,
                    "ContentType": content_type,
                },
                ExpiresIn=300,
            )
            return 200, {"uploadUrl": upload_url, "s3Key": s3_key, "contentType": content_type, "mode": "s3"}

        return 200, {
            "uploadUrl": f"/api/local-upload?key={s3_key}",
            "s3Key": s3_key,
            "contentType": content_type,
            "mode": "local",
        }

    if method == "POST" and clean_path == "/analyze-meter":
        s3_key = str(body.get("s3Key") or "local/demo.jpg")
        simulation_mode = body.get("simulationMode")
        user = store.get_user(user_id)
        readings = store.list_readings(user_id) if user else []
        prev_reading = (
            float(readings[-1]["readingKwh"])
            if readings
            else (float(user["baselineReading"]) if user else None)
        )
        prev_ts = (
            readings[-1]["timestamp"]
            if readings
            else (user["baselineDate"] if user else _utc_now_iso())
        )
        try:
            now_ts = str(body.get("timestamp") or _utc_now_iso())
            days_since = max(0.0, (parse_iso_dt(now_ts) - parse_iso_dt(prev_ts)).total_seconds() / 86400.0)
        except ValueError as exc:
            return 400, {"error": f"Invalid timestamp: {exc}"}

        ocr_result = analyze_meter_photo(
            s3_key=s3_key,
            previous_reading=prev_reading,
            simulation_mode=simulation_mode,
        )
        if ocr_result.get("uploadFailed"):
            return 400, {
                **ocr_result,
                "error": ocr_result.get("error") or "Photo upload failed, please try again",
                "previousReading": prev_reading,
                "sanity": None,
            }
        if ocr_result.get("lowerThanPrevious"):
            return 400, {
                **ocr_result,
                "error": ocr_result.get("error") or lower_reading_message(prev_reading or 0.0),
                "previousReading": prev_reading,
                "sanity": None,
            }

        screen_error = validate_ocr_screen_reading(
            ocr_result.get("readingKwh"),
            prev_reading,
        )
        if not ocr_result.get("screen", {}).get("isKwhScreen") or screen_error:
            return 400, {
                **ocr_result,
                "error": screen_error or RETAKE_KWH_MESSAGE,
                "previousReading": prev_reading,
                "sanity": None,
            }

        sanity = validate_reading_sanity(
            new_reading=float(ocr_result["readingKwh"]),
            previous_reading=prev_reading,
            days_since_previous=days_since,
        )
        return 200, {
            **ocr_result,
            "previousReading": prev_reading,
            "sanity": sanity,
        }

    if method == "POST" and clean_path == "/readings":
        user = store.get_user(user_id)
        if not user:
            return 404, {"error": "Complete 30-second setup first."}
        try:
            reading_kwh = float(body["readingKwh"])
        except (KeyError, ValueError, TypeError):
            return 400, {"error": "readingKwh must be a valid number."}

        if not math.isfinite(reading_kwh):
            return 400, {"error": "readingKwh must be a valid finite number."}

        timestamp = str(body.get("timestamp") or _utc_now_iso())
        try:
            parse_iso_dt(timestamp)
        except ValueError:
            return 400, {"error": "Invalid reading timestamp."}

        readings = store.list_readings(user_id)
        prev_reading = float(readings[-1]["readingKwh"]) if readings else float(user["baselineReading"])
        prev_ts = readings[-1]["timestamp"] if readings else user["baselineDate"]
        days_since = max(0.0, (parse_iso_dt(timestamp) - parse_iso_dt(prev_ts)).total_seconds() / 86400.0)

        sanity = validate_reading_sanity(
            new_reading=reading_kwh,
            previous_reading=prev_reading,
            days_since_previous=days_since,
        )
        if not sanity["valid"]:
            return 400, {"error": sanity["errors"][0], "sanity": sanity}
        if sanity["needsOverride"] and not body.get("overrideConfirmed"):
            return 400, {"error": sanity["warnings"][0], "sanity": sanity}

        entry = {
            "userId": user_id,
            "timestamp": timestamp,
            "readingId": uuid.uuid4().hex[:12],
            "readingKwh": round(reading_kwh, 2),
            "s3Key": str(body.get("s3Key") or ""),
            "ocrProvider": str(body.get("ocrProvider") or "manual"),
            "ocrConfidence": float(body.get("ocrConfidence") or 100.0),
            "userEdited": bool(body.get("userEdited", False)),
            "sanityOverride": bool(body.get("overrideConfirmed", False)),
        }
        store.add_reading(entry)
        return 200, _compute_dashboard(user_id)

    if method == "POST" and clean_path == "/alerts/test":
        dashboard = _compute_dashboard(user_id)
        if not dashboard.get("setupComplete"):
            return 404, {"error": "Complete setup before sending alerts."}
        email = body.get("email") or dashboard["user"].get("email")
        if email and email != dashboard["user"].get("email"):
            dashboard["user"]["email"] = email
            store.put_user(dashboard["user"])
        alert = dashboard["alertPreview"]
        full_body = f"{alert['englishBody']}\n\n---\n{alert['marathiBody']}"
        delivery = _publish_sns_alert(alert["subject"], full_body, email=email or None)
        return 200, {"alert": alert, "delivery": delivery}

    if method == "POST" and clean_path == "/demo/seed":
        # Always seed under 'demo-home' so demo data never mixes with real browser user IDs.
        demo_uid = DEFAULT_USER_ID
        now = datetime.now(timezone.utc)
        baseline_dt = now.replace(hour=9, minute=0, second=0, microsecond=0)
        start_dt = baseline_dt - timedelta(days=12)
        user = {
            "userId": demo_uid,
            "householdName": "Kulkarni Family (Pune · Winter)",
            "baselineReading": 4420.0,
            "baselineDate": start_dt.strftime("%Y-%m-%d"),
            "connectionType": "SINGLE_PHASE",
            "cycleDays": 30,
            "appliances": ["geyser", "fridge", "iron"],
            "email": body.get("email") or "",
            "updatedAt": _utc_now_iso(),
        }
        store.put_user(user)
        store.clear_readings(demo_uid)
        sample_snaps = [
            (3, 4430.5, "rekognition", 96.4),
            (7, 4445.0, "rekognition", 94.8),
            (10, 4458.5, "bedrock_vision", 93.5),
            (12, 4469.0, "rekognition", 97.1),
        ]
        for day_offset, val, prov, conf in sample_snaps:
            ts = (start_dt + timedelta(days=day_offset)).isoformat().replace("+00:00", "Z")
            store.add_reading(
                {
                    "userId": demo_uid,
                    "timestamp": ts,
                    "readingId": f"demo-{day_offset}",
                    "readingKwh": val,
                    "s3Key": f"demo/day-{day_offset}.jpg",
                    "ocrProvider": prov,
                    "ocrConfidence": conf,
                    "userEdited": False,
                    "sanityOverride": False,
                }
            )
        return 200, _compute_dashboard(demo_uid)

    return 404, {"error": f"Unknown route: {method} {clean_path}"}

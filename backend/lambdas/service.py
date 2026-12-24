"""Shared API request handler supporting 100+ users and multiple meters per account."""

import json
import math
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from core.appliances import build_what_to_cut, compose_alert_messages, get_appliance_catalog
from core.auth import (
    create_session_token,
    hash_pin,
    normalize_identifier,
    validate_identifier,
    verify_pin,
    verify_session_token,
)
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


def _slugify_meter_id(label: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (label or "meter").lower()).strip("-")[:20] or "meter"
    return f"{slug}-{uuid.uuid4().hex[:6]}"


def _extract_bearer_token(headers: Optional[Dict[str, str]]) -> Optional[str]:
    if not headers:
        return None
    for k, v in headers.items():
        if k.lower() == "authorization" and isinstance(v, str):
            parts = v.strip().split(" ", 1)
            if len(parts) == 2 and parts[0].lower() == "bearer":
                return parts[1].strip()
    return None


def _public_account(acct: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "accountId": acct["accountId"],
        "identifier": acct.get("identifier", ""),
        "displayName": acct.get("displayName", ""),
        "createdAt": acct.get("createdAt", ""),
    }


def _list_account_meters(store: Any, account_id: str) -> List[Dict[str, Any]]:
    acct = store.get_account(account_id)
    if acct and isinstance(acct.get("meterIds"), list):
        meters: List[Dict[str, Any]] = []
        for mid in acct["meterIds"]:
            m = store.get_user(f"{account_id}::{mid}")
            if m:
                meters.append(m)
        if meters or acct["meterIds"] == []:
            return meters
    return store.list_meters_for_account(account_id)


def _meter_summary(m: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "meterId": m.get("meterId") or m["userId"].split("::", 1)[-1],
        "householdName": m.get("householdName", "My Meter"),
        "purpose": m.get("purpose", "home"),
        "connectionType": m.get("connectionType", "SINGLE_PHASE"),
        "baselineReading": m.get("baselineReading"),
        "baselineDate": m.get("baselineDate"),
    }


def _compute_dashboard(
    user_id: Optional[str],
    account: Optional[Dict[str, Any]] = None,
    meters: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    store = get_store()
    meter_summaries = [_meter_summary(m) for m in (meters or [])]

    user = store.get_user(user_id) if user_id else None
    if not user:
        return {
            "setupComplete": False,
            "userId": user_id,
            "account": _public_account(account) if account else None,
            "meters": meter_summaries,
            "applianceCatalog": get_appliance_catalog("home"),
            "tariffs": DEFAULT_TARIFF_SCHEDULES,
        }

    purpose = user.get("purpose", "home")
    readings = store.list_readings(user["userId"])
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
        sanctioned_load_kw=user.get("sanctionedLoadKw"),
        fuel_adjustment=float(user.get("fuelAdjustment") or 0.0),
        prompt_payment_rebate=float(user.get("promptPaymentRebate") or 0.0),
    )

    appliances = user.get("appliances") if user.get("appliances") is not None else []
    excess_for_cuts = (
        slab_risk["excessUnits"]
        if (forecast["forecastReady"] and slab_risk["isCrossingSlab"])
        else 0.0
    )
    cuts = build_what_to_cut(
        excess_units=excess_for_cuts,
        days_remaining=forecast["daysRemaining"],
        selected_appliances=appliances,
        forecast_ready=forecast["forecastReady"],
    )

    alert_preview = compose_alert_messages(
        household_name=user.get("householdName", "Your Meter"),
        forecast=forecast,
        slab_risk=slab_risk,
        cuts=cuts,
    )

    return {
        "setupComplete": True,
        "account": _public_account(account) if account else None,
        "meters": meter_summaries,
        "user": user,
        "readings": readings,
        "tariff": tariff,
        "forecast": forecast,
        "slabRisk": slab_risk,
        "whatToCut": cuts,
        "alertPreview": alert_preview,
        "applianceCatalog": get_appliance_catalog(purpose),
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
        # Per-email SNS filter policy ensures each user only receives their own meter alerts.
        sns.subscribe(
            TopicArn=topic_arn,
            Protocol="email",
            Endpoint=email,
            Attributes={"FilterPolicy": json.dumps({"targetEmail": [email.lower()]})},
        )
        msg_attrs = {"targetEmail": {"DataType": "String", "StringValue": email.lower()}}
    else:
        msg_attrs = {}

    resp = sns.publish(
        TopicArn=topic_arn,
        Subject=subject[:100],
        Message=body,
        MessageAttributes=msg_attrs,
    )
    return {
        "delivered": True,
        "mode": "aws_sns",
        "messageId": resp.get("MessageId"),
    }


def _build_read_only_demo_dashboard(store: Any) -> Dict[str, Any]:
    """Compute a read-only sample Home dashboard under 'demo-home' (6 readings over 12 days)."""
    now = datetime.now(timezone.utc).replace(hour=9, minute=0, second=0, microsecond=0)
    start_dt = now - timedelta(days=12)
    demo_user = {
        "userId": "demo-home",
        "accountId": "demo-home",
        "meterId": "demo-home",
        "purpose": "home",
        "householdName": "Sample Home (Pune · Winter)",
        "baselineReading": 4420.0,
        "baselineDate": start_dt.strftime("%Y-%m-%d"),
        "connectionType": "SINGLE_PHASE",
        "cycleDays": 30,
        "appliances": ["geyser", "fridge", "iron"],
        "email": "",
        "readOnly": True,
    }
    sample_snaps = [
        (2, 4427.5, "rekognition", 96.2),
        (4, 4435.5, "rekognition", 95.8),
        (6, 4444.0, "rekognition", 97.0),
        (8, 4453.0, "bedrock_vision", 93.5),
        (10, 4462.5, "rekognition", 96.4),
        (12, 4472.5, "rekognition", 97.1),
    ]
    readings = [
        {
            "userId": "demo-home",
            "timestamp": (start_dt + timedelta(days=day_offset)).isoformat().replace("+00:00", "Z"),
            "readingId": f"demo-{day_offset}",
            "readingKwh": val,
            "s3Key": f"demo/day-{day_offset}.jpg",
            "ocrProvider": prov,
            "ocrConfidence": conf,
            "userEdited": False,
            "sanityOverride": False,
        }
        for day_offset, val, prov, conf in sample_snaps
    ]
    tariff = store.get_tariff("SINGLE_PHASE")
    forecast = forecast_cycle(
        baseline_reading=float(demo_user["baselineReading"]),
        baseline_date=demo_user["baselineDate"],
        readings=readings,
        cycle_days=30,
    )
    slab_risk = evaluate_slab_risk(
        projected_units=forecast["projectedUnits"],
        units_used_so_far=forecast["unitsUsedSoFar"],
        days_remaining=forecast["daysRemaining"],
        tariff=tariff,
        cycle_days=30,
        connection_type="SINGLE_PHASE",
    )
    cuts = build_what_to_cut(
        excess_units=slab_risk["excessUnits"] if slab_risk["isCrossingSlab"] else 0.0,
        days_remaining=forecast["daysRemaining"],
        selected_appliances=demo_user["appliances"],
        forecast_ready=forecast["forecastReady"],
    )
    alert_preview = compose_alert_messages(
        household_name=demo_user["householdName"],
        forecast=forecast,
        slab_risk=slab_risk,
        cuts=cuts,
    )
    return {
        "setupComplete": True,
        "readOnly": True,
        "account": {
            "accountId": "demo-home",
            "identifier": "demo-home",
            "displayName": "Sample Account (Read-Only)",
        },
        "meters": [_meter_summary(demo_user)],
        "user": demo_user,
        "readings": readings,
        "tariff": tariff,
        "forecast": forecast,
        "slabRisk": slab_risk,
        "whatToCut": cuts,
        "alertPreview": alert_preview,
        "applianceCatalog": get_appliance_catalog("home"),
    }


def _resolve_context(
    store: Any,
    query: Dict[str, str],
    body: Dict[str, Any],
    headers: Optional[Dict[str, str]],
) -> Tuple[Optional[int], Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[str]]:
    """Resolve authenticated account + active meter storage key, or direct userId if unauthenticated test."""
    token = _extract_bearer_token(headers)
    if token is not None:
        payload = verify_session_token(token)
        if not payload:
            return 401, {"error": "Session expired or invalid. Please sign in again."}, None, None
        account = store.get_account(payload["sub"])
        if not account:
            return 401, {"error": "Account not found. Please sign in again."}, None, None
        meter_id = (
            query.get("meterId")
            or body.get("meterId")
            or (account.get("meterIds") or [None])[0]
        )
        storage_id = f"{account['accountId']}::{meter_id}" if meter_id else None
        return None, None, account, storage_id

    # If client didn't send Authorization header, require auth on protected routes unless explicit userId provided (tests).
    explicit_uid = query.get("userId") or body.get("userId")
    if explicit_uid:
        return None, None, None, str(explicit_uid)

    return 401, {"error": "Please sign in to access your meters."}, None, None


def handle_request(
    method: str,
    path: str,
    query: Optional[Dict[str, str]] = None,
    body: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[int, Dict[str, Any]]:
    """Route HTTP requests for Meter Mitra API."""
    query = query or {}
    body = body or {}
    store = get_store()
    clean_path = "/" + path.strip("/")

    if method == "GET" and clean_path == "/health":
        return 200, {"status": "ok", "service": "meter-mitra", "timestamp": _utc_now_iso()}

    if method == "GET" and clean_path == "/tariffs":
        conn_type = query.get("connectionType", "SINGLE_PHASE")
        return 200, {
            "tariff": store.get_tariff(conn_type),
            "defaults": DEFAULT_TARIFF_SCHEDULES,
        }

    if method == "GET" and clean_path == "/demo":
        return 200, _build_read_only_demo_dashboard(store)

    # --- Authentication endpoints for 100+ users ---
    if method == "POST" and clean_path == "/auth/register":
        identifier = str(body.get("identifier") or "").strip()
        pin = str(body.get("pin") or "").strip()
        display_name = str(body.get("displayName") or "").strip() or "Meter Mitra User"

        id_err = validate_identifier(identifier)
        if id_err:
            return 400, {"error": id_err}
        if not re.match(r"^\d{4,6}$", pin):
            return 400, {"error": "Choose a 4 to 6 digit numeric PIN."}

        norm_id = normalize_identifier(identifier)
        if store.get_account(norm_id):
            return 409, {"error": "An account with this email or mobile already exists. Please sign in."}

        creds = hash_pin(pin)
        account = {
            "accountId": norm_id,
            "identifier": identifier.strip(),
            "displayName": display_name,
            "salt": creds["salt"],
            "pinHash": creds["pinHash"],
            "meterIds": [],
            "createdAt": _utc_now_iso(),
        }
        store.put_account(account)
        token = create_session_token(norm_id)
        return 200, {
            "token": token,
            "account": _public_account(account),
            "meters": [],
        }

    if method == "POST" and clean_path == "/auth/login":
        identifier = str(body.get("identifier") or "").strip()
        pin = str(body.get("pin") or "").strip()
        if not identifier or not pin:
            return 400, {"error": "Enter your email/mobile and PIN."}

        norm_id = normalize_identifier(identifier)
        account = store.get_account(norm_id)
        if not account or not verify_pin(pin, account["salt"], account["pinHash"]):
            return 401, {"error": "Incorrect email/mobile or PIN."}

        token = create_session_token(norm_id)
        meters = _list_account_meters(store, norm_id)
        return 200, {
            "token": token,
            "account": _public_account(account),
            "meters": [_meter_summary(m) for m in meters],
        }

    # Resolve account + active meter for all remaining routes.
    err_status, err_body, account, user_id = _resolve_context(store, query, body, headers)
    if err_status is not None and err_body is not None:
        return err_status, err_body

    if method == "POST" and (
        user_id == "demo-home"
        or body.get("meterId") == "demo-home"
        or (account and account.get("accountId") == "demo-home")
    ):
        return 403, {"error": "Demo account is read-only. Create an account to track your own meter."}

    if method == "GET" and clean_path == "/auth/me":
        if not account:
            return 401, {"error": "Please sign in."}
        meters = _list_account_meters(store, account["accountId"])
        return 200, {
            "account": _public_account(account),
            "meters": [_meter_summary(m) for m in meters],
        }

    if method == "GET" and clean_path == "/dashboard":
        meters = _list_account_meters(store, account["accountId"]) if account else []
        return 200, _compute_dashboard(user_id, account=account, meters=meters)

    if method == "POST" and clean_path == "/setup":
        try:
            baseline_reading = float(body["baselineReading"])
            baseline_date = str(body["baselineDate"]).strip()
            parse_iso_dt(baseline_date)
        except (KeyError, ValueError, TypeError) as exc:
            return 400, {"error": f"Invalid baselineReading or baselineDate: {exc}"}

        if not math.isfinite(baseline_reading) or baseline_reading < 0:
            return 400, {"error": "baselineReading must be a valid non-negative number."}

        utility = str(body.get("utility") or ("GOA_ED" if str(body.get("connectionType") or "").upper() == "GOA_LTDS_II" else "MSEDCL")).upper()
        purpose = "office" if str(body.get("purpose") or "").lower() == "office" else "home"
        default_label = "My Office" if purpose == "office" else "My Home"
        label = str(body.get("householdName") or "").strip() or default_label
        default_conn = (
            "GOA_LTDS_II"
            if utility == "GOA_ED"
            else ("COMMERCIAL_LT_II" if purpose == "office" else "SINGLE_PHASE")
        )
        conn_type = str(body.get("connectionType") or default_conn).upper()
        if conn_type not in DEFAULT_TARIFF_SCHEDULES:
            conn_type = default_conn
        if conn_type == "GOA_LTDS_II":
            utility = "GOA_ED"

        meter_id: Optional[str] = None
        if account:
            requested_mid = body.get("meterId")
            meter_id = str(requested_mid).strip() if requested_mid else _slugify_meter_id(label)
            user_id = f"{account['accountId']}::{meter_id}"
            normalized_label = " ".join(label.lower().split())
            account_meters = _list_account_meters(store, account["accountId"])
            existing_labels = {
                " ".join(str(m.get("householdName") or "").lower().split()): str(
                    m.get("householdName") or label
                ).strip()
                for m in account_meters
                if (m.get("meterId") or m["userId"].split("::", 1)[-1]) != meter_id
            }
            if normalized_label in existing_labels:
                matched_label = existing_labels[normalized_label] or label
                base_label = re.sub(r"\s+\d+$", "", matched_label).strip() or matched_label
                idx = 2
                suggestion = f"{base_label} {idx}"
                while " ".join(suggestion.lower().split()) in existing_labels:
                    idx += 1
                    suggestion = f"{base_label} {idx}"
                return 400, {
                    "error": f'You already have a meter named "{label}". Use a different label (for example, "{suggestion}").',
                    "suggestedLabel": suggestion,
                }

        if not user_id:
            return 400, {"error": "Missing meter or user identifier."}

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
        default_email = (
            str(body.get("email") or "").strip()
            or existing_dict.get("email")
            or (account.get("identifier") if account and "@" in str(account.get("identifier", "")) else "")
            or ""
        )
        user = {
            "userId": user_id,
            "accountId": account["accountId"] if account else None,
            "meterId": meter_id or user_id,
            "utility": utility,
            "purpose": purpose,
            "householdName": label,
            "baselineReading": round(baseline_reading, 2),
            "baselineDate": baseline_date,
            "connectionType": conn_type,
            "sanctionedLoadKw": (
                float(body["sanctionedLoadKw"])
                if body.get("sanctionedLoadKw") not in (None, "")
                else existing_dict.get("sanctionedLoadKw", 4.46 if conn_type == "GOA_LTDS_II" else None)
            ),
            "fuelAdjustment": (
                float(body["fuelAdjustment"])
                if body.get("fuelAdjustment") not in (None, "")
                else float(existing_dict.get("fuelAdjustment") or 0.0)
            ),
            "promptPaymentRebate": (
                float(body["promptPaymentRebate"])
                if body.get("promptPaymentRebate") not in (None, "")
                else float(existing_dict.get("promptPaymentRebate") or 0.0)
            ),
            "cycleDays": max(1, min(60, int(body.get("cycleDays") or 30))),
            "appliances": default_appliances,
            "email": default_email,
            "createdAt": existing_dict.get("createdAt") or _utc_now_iso(),
            "updatedAt": _utc_now_iso(),
        }
        store.put_user(user)

        if account and meter_id:
            meter_ids = list(account.get("meterIds") or [])
            if meter_id not in meter_ids:
                meter_ids.append(meter_id)
                account["meterIds"] = meter_ids
                store.put_account(account)

        meters = _list_account_meters(store, account["accountId"]) if account else []
        return 200, _compute_dashboard(user_id, account=account, meters=meters)

    if method == "POST" and clean_path == "/reset":
        if not user_id:
            return 400, {"error": "No meter selected to reset."}
        store.delete_user(user_id)
        store.clear_readings(user_id)
        if account:
            mid = user_id.split("::", 1)[-1]
            account["meterIds"] = [m for m in (account.get("meterIds") or []) if m != mid]
            store.put_account(account)
            meters = _list_account_meters(store, account["accountId"])
            next_uid = f"{account['accountId']}::{meters[0]['meterId']}" if meters else None
            return 200, _compute_dashboard(next_uid, account=account, meters=meters)
        return 200, _compute_dashboard(user_id)

    if method == "POST" and clean_path == "/appliances":
        user = store.get_user(user_id) if user_id else None
        if not user:
            return 404, {"error": "Complete meter setup first."}
        appliances = body.get("appliances")
        if not isinstance(appliances, list):
            return 400, {"error": "appliances must be a list"}
        user["appliances"] = [str(a) for a in appliances]
        user["updatedAt"] = _utc_now_iso()
        store.put_user(user)
        meters = _list_account_meters(store, account["accountId"]) if account else []
        return 200, _compute_dashboard(user_id, account=account, meters=meters)

    if method == "POST" and clean_path == "/upload-url":
        if not user_id:
            return 400, {"error": "Select or create a meter before uploading a photo."}
        filename = str(body.get("filename") or "meter.jpg")
        ext = "png" if filename.lower().endswith(".png") else "jpg"
        content_type = "image/png" if ext == "png" else "image/jpeg"
        safe_prefix = re.sub(r"[^a-zA-Z0-9_-]", "_", user_id)
        s3_key = f"meters/{safe_prefix}/{uuid.uuid4().hex}.{ext}"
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
        if not user_id:
            return 400, {"error": "Select or create a meter first."}
        s3_key = str(body.get("s3Key") or "").strip()
        if not s3_key:
            return 400, {"error": "Photo upload failed, please try again"}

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

        ocr_max_delta = round(50.0 * max(1.0, days_since), 2)
        ocr_result = analyze_meter_photo(
            s3_key=s3_key,
            previous_reading=prev_reading,
            max_delta=ocr_max_delta,
        )
        if ocr_result.get("cloudOcrUnavailable") or ocr_result.get("lowConfidence"):
            return 200, {
                **ocr_result,
                "previousReading": prev_reading,
                "sanity": None,
            }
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
            max_delta=ocr_max_delta,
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
        user = store.get_user(user_id) if user_id else None
        if not user:
            return 404, {"error": "Complete meter setup first."}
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

        if body.get("unitUnconfirmed") and not body.get("unitUnconfirmedConfirmed"):
            return 400, {
                "error": "We couldn't see the unit label. Check that your meter shows kWh, then confirm"
            }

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
            "unitUnconfirmedConfirmed": bool(body.get("unitUnconfirmedConfirmed", False)),
        }
        store.add_reading(entry)
        meters = _list_account_meters(store, account["accountId"]) if account else []
        return 200, _compute_dashboard(user_id, account=account, meters=meters)

    if method == "POST" and clean_path == "/readings/delete":
        user = store.get_user(user_id) if user_id else None
        if not user:
            return 404, {"error": "Complete meter setup first."}
        reading_id = str(body.get("readingId") or "").strip()
        if not reading_id:
            return 400, {"error": "readingId is required."}
        deleted = store.delete_reading(user_id, reading_id)
        if not deleted:
            return 404, {"error": "Reading not found."}
        meters = _list_account_meters(store, account["accountId"]) if account else []
        return 200, _compute_dashboard(user_id, account=account, meters=meters)

    if method == "POST" and clean_path == "/alerts/test":
        meters = _list_account_meters(store, account["accountId"]) if account else []
        dashboard = _compute_dashboard(user_id, account=account, meters=meters)
        if not dashboard.get("setupComplete"):
            return 404, {"error": "Complete meter setup before sending alerts."}
        email = str(body.get("email") or dashboard["user"].get("email") or "").strip()
        if email and email != dashboard["user"].get("email"):
            dashboard["user"]["email"] = email
            store.put_user(dashboard["user"])
        alert = dashboard["alertPreview"]
        full_body = f"{alert['englishBody']}\n\n---\n{alert['marathiBody']}"
        delivery = _publish_sns_alert(alert["subject"], full_body, email=email or None)
        return 200, {"alert": alert, "delivery": delivery}

    return 404, {"error": f"Unknown route: {method} {clean_path}"}

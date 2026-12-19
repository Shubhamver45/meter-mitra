"""EventBridge Scheduler daily job: recalculate projections for all users/meters and send SNS alerts."""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.appliances import build_what_to_cut, compose_alert_messages  # noqa: E402
from core.forecast import forecast_cycle, parse_iso_dt  # noqa: E402
from core.storage import get_store  # noqa: E402
from core.tariff import evaluate_slab_risk  # noqa: E402


def run_daily_check() -> List[Dict[str, Any]]:
    store = get_store()
    topic_arn = os.environ.get("ALERTS_TOPIC_ARN")
    region = os.environ.get("AWS_REGION", "ap-south-1")
    sns = None
    if topic_arn:
        import boto3  # type: ignore

        sns = boto3.client("sns", region_name=region)

    now = datetime.now(timezone.utc)
    results: List[Dict[str, Any]] = []

    for user in store.list_users():
        if user.get("recordType") == "ACCOUNT" or "baselineReading" not in user:
            continue
        uid = user["userId"]
        readings = store.list_readings(uid)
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
        cuts = build_what_to_cut(
            excess_units=slab_risk["excessUnits"] if (forecast["forecastReady"] and slab_risk["isCrossingSlab"]) else 0.0,
            days_remaining=forecast["daysRemaining"],
            selected_appliances=user.get("appliances") if user.get("appliances") is not None else [],
            forecast_ready=forecast["forecastReady"],
        )
        alert = compose_alert_messages(
            household_name=user.get("householdName", "Your Meter"),
            forecast=forecast,
            slab_risk=slab_risk,
            cuts=cuts,
        )

        last_ts = readings[-1]["timestamp"] if readings else user["baselineDate"]
        days_since_snap = (now - parse_iso_dt(last_ts)).total_seconds() / 86400.0
        should_notify = (forecast["forecastReady"] and slab_risk["isCrossingSlab"]) or days_since_snap >= 3.0

        published = False
        user_email = str(user.get("email") or "").strip().lower()
        if should_notify and sns and topic_arn and user_email:
            sns.publish(
                TopicArn=topic_arn,
                Subject=alert["subject"][:100],
                Message=f"{alert['englishBody']}\n\n---\n{alert['marathiBody']}",
                MessageAttributes={"targetEmail": {"DataType": "String", "StringValue": user_email}},
            )
            published = True

        results.append(
            {
                "userId": uid,
                "alertType": alert["alertType"],
                "shouldNotify": should_notify,
                "published": published,
                "projectedUnits": forecast["projectedUnits"],
            }
        )

    return results


def handler(_event: Dict[str, Any], _context: Any) -> Dict[str, Any]:
    summary = run_daily_check()
    print(json.dumps({"dailyCheckSummary": summary}))
    return {"statusCode": 200, "processed": len(summary), "results": summary}

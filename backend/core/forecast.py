"""Recency-weighted consumption forecasting for Meter Mitra."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def parse_iso_dt(value: str) -> datetime:
    """Parse ISO-8601 date or datetime string into an aware UTC datetime."""
    text = value.strip()
    if len(text) == 10:
        dt = datetime.strptime(text, "%Y-%m-%d")
        return dt.replace(tzinfo=timezone.utc)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def forecast_cycle(
    baseline_reading: float,
    baseline_date: str,
    readings: List[Dict[str, Any]],
    cycle_days: int = 30,
    now_iso: Optional[str] = None,
) -> Dict[str, Any]:
    """Forecast total billing-cycle units using recency-weighted interval rates."""
    start_dt = parse_iso_dt(baseline_date)
    now_dt = parse_iso_dt(now_iso) if now_iso else datetime.now(timezone.utc)

    # Sort confirmed readings chronologically.
    ordered = sorted(readings, key=lambda r: parse_iso_dt(r["timestamp"]))

    latest_reading = float(baseline_reading)
    latest_dt = start_dt
    points = [{"reading": float(baseline_reading), "dt": start_dt}]
    for item in ordered:
        points.append(
            {
                "reading": float(item["readingKwh"]),
                "dt": parse_iso_dt(item["timestamp"]),
            }
        )
        latest_reading = float(item["readingKwh"])
        latest_dt = parse_iso_dt(item["timestamp"])

    units_used_so_far = max(0.0, latest_reading - float(baseline_reading))
    elapsed_days = max(0.0, (latest_dt - start_dt).total_seconds() / 86400.0)
    calendar_elapsed = max(0.0, (now_dt - start_dt).total_seconds() / 86400.0)
    effective_elapsed = max(elapsed_days, calendar_elapsed)
    days_remaining = max(0, int(round(cycle_days - effective_elapsed)))

    # Build interval rates while damping sub-6-hour snapshots into cumulative progress.
    intervals: List[Dict[str, float]] = []
    anchor = points[0]
    for point in points[1:]:
        delta_days = (point["dt"] - anchor["dt"]).total_seconds() / 86400.0
        delta_units = point["reading"] - anchor["reading"]
        if delta_days >= 0.25 and delta_units >= 0:
            intervals.append(
                {
                    "rate": delta_units / delta_days,
                    "days": delta_days,
                    "units": delta_units,
                }
            )
            anchor = point

    if intervals:
        # Linear recency weights (1, 2, ..., n) scaled slightly by interval duration.
        weighted_sum = 0.0
        total_weight = 0.0
        for idx, iv in enumerate(intervals, start=1):
            weight = float(idx) * min(3.0, max(0.5, iv["days"]))
            weighted_sum += iv["rate"] * weight
            total_weight += weight
        weighted_daily_rate = weighted_sum / total_weight if total_weight > 0 else 0.0
        forecast_ready = True
    elif elapsed_days >= 0.25 and units_used_so_far > 0:
        weighted_daily_rate = units_used_so_far / elapsed_days
        forecast_ready = True
    else:
        weighted_daily_rate = 0.0
        forecast_ready = False

    projected_units = units_used_so_far + (weighted_daily_rate * days_remaining)
    simple_avg_rate = (
        units_used_so_far / elapsed_days if elapsed_days >= 0.25 else weighted_daily_rate
    )

    return {
        "forecastReady": forecast_ready,
        "baselineReading": round(float(baseline_reading), 2),
        "latestReading": round(latest_reading, 2),
        "unitsUsedSoFar": round(units_used_so_far, 2),
        "elapsedDays": round(effective_elapsed, 1),
        "daysRemaining": days_remaining,
        "cycleDays": int(cycle_days),
        "weightedDailyUnits": round(weighted_daily_rate, 2),
        "simpleDailyUnits": round(simple_avg_rate, 2),
        "projectedUnits": round(projected_units, 2),
        "readingCount": len(ordered),
    }

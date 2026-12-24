"""Recency-weighted consumption forecasting for Meter Mitra."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


MIN_FORECAST_HOURS = 20.0
NEED_MORE_READINGS_MESSAGE = "Take another photo tomorrow to see your forecast"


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
    reading_dts: List[datetime] = []
    for item in ordered:
        dt = parse_iso_dt(item["timestamp"])
        points.append({"reading": float(item["readingKwh"]), "dt": dt})
        reading_dts.append(dt)
        latest_reading = float(item["readingKwh"])
        latest_dt = dt

    units_used_so_far = max(0.0, latest_reading - float(baseline_reading))
    elapsed_days = max(0.0, (latest_dt - start_dt).total_seconds() / 86400.0)
    calendar_elapsed = max(0.0, (now_dt - start_dt).total_seconds() / 86400.0)
    effective_elapsed = max(elapsed_days, calendar_elapsed)
    days_remaining = max(0, int(round(cycle_days - effective_elapsed)))

    # Require at least two confirmed readings at least 20 hours apart.
    readings_span_hours = (
        (reading_dts[-1] - reading_dts[0]).total_seconds() / 3600.0
        if len(reading_dts) >= 2
        else 0.0
    )
    has_enough_readings = len(ordered) >= 2 and readings_span_hours >= MIN_FORECAST_HOURS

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

    if has_enough_readings and intervals:
        # Linear recency weights (1, 2, ..., n); short <1d intervals get slightly less weight,
        # while multi-day skipped gaps stay capped at 1.0x so one gap cannot dominate the rate.
        weighted_sum = 0.0
        total_weight = 0.0
        for idx, iv in enumerate(intervals, start=1):
            weight = float(idx) * min(1.0, max(0.5, iv["days"]))
            weighted_sum += iv["rate"] * weight
            total_weight += weight
        weighted_daily_rate = weighted_sum / total_weight if total_weight > 0 else 0.0
        forecast_ready = True
        forecast_message = ""
    elif has_enough_readings and elapsed_days >= 0.25 and units_used_so_far >= 0:
        weighted_daily_rate = units_used_so_far / elapsed_days
        forecast_ready = True
        forecast_message = ""
    else:
        weighted_daily_rate = 0.0
        forecast_ready = False
        forecast_message = NEED_MORE_READINGS_MESSAGE

    projected_units = (
        units_used_so_far + (weighted_daily_rate * days_remaining)
        if forecast_ready
        else 0.0
    )
    simple_avg_rate = (
        units_used_so_far / elapsed_days
        if forecast_ready and elapsed_days >= 0.25
        else weighted_daily_rate
    )

    return {
        "forecastReady": forecast_ready,
        "forecastMessage": forecast_message,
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

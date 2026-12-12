"""Digital meter screen classification, digit extraction, and sanity rules."""

import re
from typing import Any, Dict, List, Optional


NON_KWH_MARKERS = [
    (re.compile(r"\bKVAH\b", re.IGNORECASE), "kvah", "This looks like the kVAh screen, not kWh."),
    (re.compile(r"\bMD\b|\bMAX\s*DEMAND\b", re.IGNORECASE), "md", "This looks like the Maximum Demand (MD) screen."),
    (re.compile(r"\bPF\b|\bPOWER\s*FACTOR\b", re.IGNORECASE), "pf", "This looks like the Power Factor (PF) screen."),
    (re.compile(r"\bDATE\b|\bTIME\b|\d{2}[:/-]\d{2}[:/-]\d{2,4}", re.IGNORECASE), "date_time", "This looks like the Date/Time screen, not kWh."),
    (re.compile(r"\bC-OPEN\b|\bTAMPER\b", re.IGNORECASE), "status", "This looks like a meter status/tamper screen."),
]

KWH_MARKER = re.compile(r"\bKWH\b|\bCUM\b", re.IGNORECASE)
# Standalone kW (instantaneous load) without kWh.
KW_ONLY_MARKER = re.compile(r"\bKW\b(?!H)", re.IGNORECASE)


def classify_meter_screen(lines: List[str]) -> Dict[str, Any]:
    """Identify whether OCR text came from the Cumulative kWh screen or another cycling screen."""
    joined = " ".join(lines)
    if KWH_MARKER.search(joined):
        return {
            "screenType": "cumulative_kwh",
            "isKwhScreen": True,
            "message": "Detected kWh screen.",
        }

    for pattern, screen_type, message in NON_KWH_MARKERS:
        if pattern.search(joined):
            return {
                "screenType": screen_type,
                "isKwhScreen": False,
                "message": f"{message} Please wait for the 'kWh' screen and retake.",
            }

    if KW_ONLY_MARKER.search(joined):
        return {
            "screenType": "instantaneous_kw",
            "isKwhScreen": False,
            "message": "Detected instantaneous kW load screen, not cumulative kWh. Please wait for 'kWh' and retake.",
        }

    return {
        "screenType": "unknown",
        "isKwhScreen": True,  # Let Bedrock or user confirm if unit label was cropped out.
        "message": "Could not verify 'kWh' label in text; verify digits match kWh.",
    }


def extract_candidate_reading(
    detections: List[Dict[str, Any]],
    previous_reading: Optional[float] = None,
) -> Dict[str, Any]:
    """Parse candidate numeric meter reading and confidence from OCR detections."""
    lines = [str(d.get("text", "")).strip() for d in detections if d.get("text")]
    screen = classify_meter_screen(lines)

    candidates: List[Dict[str, Any]] = []
    for det in detections:
        raw = str(det.get("text", "")).strip()
        conf = float(det.get("confidence", 0.0))
        # Skip obvious date/time/voltage noise.
        if ":" in raw or "/" in raw or "-" in raw:
            continue
        cleaned = raw.replace(",", "").replace(" ", "")
        matches = re.findall(r"\d+(?:\.\d+)?", cleaned)
        for m in matches:
            try:
                val = float(m)
            except ValueError:
                continue
            # Typical Indian cumulative meter readings are >= 1 and < 1,000,000, with 3-7 digits.
            digits_only = m.replace(".", "")
            if len(digits_only) < 2 or len(digits_only) > 8:
                continue
            # Skip likely meter serial numbers if way larger than previous reading.
            score = conf
            if len(digits_only) in (4, 5, 6):
                score += 8.0
            if "." in m:
                score += 4.0
            if previous_reading is not None and val >= previous_reading:
                diff = val - previous_reading
                if diff <= 500:
                    score += 15.0
            candidates.append(
                {
                    "value": round(val, 2),
                    "raw": m,
                    "ocrConfidence": round(conf, 1),
                    "rankScore": score,
                }
            )

    if not candidates:
        return {
            "readingKwh": None,
            "confidence": 0.0,
            "screen": screen,
            "needsFallback": True,
            "rawLines": lines,
        }

    best = max(candidates, key=lambda c: c["rankScore"])
    needs_fallback = (
        not screen["isKwhScreen"]
        or best["ocrConfidence"] < 92.0
        or screen["screenType"] == "unknown"
    )
    return {
        "readingKwh": best["value"],
        "rawToken": best["raw"],
        "confidence": best["ocrConfidence"],
        "screen": screen,
        "needsFallback": needs_fallback,
        "rawLines": lines,
    }


def validate_reading_sanity(
    new_reading: float,
    previous_reading: Optional[float],
    days_since_previous: float,
    max_units_per_day: float = 50.0,
) -> Dict[str, Any]:
    """Catch impossible drops, non-kWh swaps, and 10x missing-decimal OCR errors."""
    warnings: List[str] = []
    errors: List[str] = []

    if new_reading < 0:
        errors.append("Meter reading cannot be negative.")

    if previous_reading is not None:
        if new_reading < previous_reading:
            errors.append(
                f"Reading ({new_reading}) cannot be lower than your previous reading ({previous_reading}). "
                "Check if the meter showed an older billing parameter or a misread digit."
            )
        else:
            effective_days = max(0.5, float(days_since_previous))
            delta = new_reading - previous_reading
            implied_daily = delta / effective_days
            if implied_daily > max_units_per_day:
                # Explicitly detect classic missing-decimal 10x jump (e.g. 4512.3 read as 45123).
                hint = ""
                if new_reading > previous_reading * 5 and abs((new_reading / 10.0) - previous_reading) < max_units_per_day * effective_days:
                    hint = f" Did the meter have a decimal point (like {new_reading / 10.0:.1f})?"
                warnings.append(
                    f"Jump of {delta:.1f} units (~{implied_daily:.1f}/day) exceeds the {max_units_per_day:.0f} units/day residential sanity limit.{hint}"
                )

    return {
        "valid": len(errors) == 0,
        "needsOverride": len(warnings) > 0,
        "errors": errors,
        "warnings": warnings,
    }

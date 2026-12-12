"""Digital meter screen classification, digit extraction, and sanity rules."""

import math
import re
from typing import Any, Dict, List, Optional


RETAKE_KWH_MESSAGE = (
    "This doesn't look like the kWh screen. Wait until the display shows kWh and retake."
)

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

TIME_COLON_RE = re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?$")
TWO_PART_DOT_RE = re.compile(r"^(\d{1,2})\.(\d{2})$")
DATE_SEP_RE = re.compile(r"^\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}$")
DATE_SPACE_RE = re.compile(r"^\d{1,2}\s+\d{1,2}\s+\d{2,4}$")
ISO_DATE_RE = re.compile(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}$")
EMBEDDED_DATE_SPACE_RE = re.compile(r"\b\d{1,2}\s+\d{1,2}\s+\d{2,4}\b")
EMBEDDED_DATE_SEP_RE = re.compile(r"\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b")
EMBEDDED_TIME_COLON_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")


def is_date_or_time_token(token: str) -> bool:
    """Return True if token looks like a clock time (HH.MM, HH:MM) or date (DD.MM, DD-MM-YY, DD MM YY)."""
    text = token.strip()
    if not text:
        return False
    if TIME_COLON_RE.match(text) or DATE_SEP_RE.match(text) or DATE_SPACE_RE.match(text) or ISO_DATE_RE.match(text):
        return True
    dot_match = TWO_PART_DOT_RE.match(text)
    if dot_match:
        a = int(dot_match.group(1))
        b = int(dot_match.group(2))
        is_time = 0 <= a <= 23 and 0 <= b <= 59
        is_day_month = 1 <= a <= 31 and 1 <= b <= 12
        if is_time or is_day_month:
            return True
    return False


def validate_ocr_screen_reading(
    reading_kwh: Optional[float],
    previous_reading: Optional[float],
    max_delta: float = 50.0,
) -> Optional[str]:
    """Return a retake error message if reading is invalid or > max_delta from previous_reading."""
    if reading_kwh is None:
        return RETAKE_KWH_MESSAGE
    try:
        val = float(reading_kwh)
    except (TypeError, ValueError):
        return RETAKE_KWH_MESSAGE
    if not math.isfinite(val) or val < 0:
        return RETAKE_KWH_MESSAGE
    if previous_reading is not None:
        prev = float(previous_reading)
        if val < prev or (val - prev) > max_delta:
            return RETAKE_KWH_MESSAGE
    return None


def classify_meter_screen(lines: List[str]) -> Dict[str, Any]:
    """Identify whether OCR text came from the Cumulative kWh screen or another cycling screen."""
    joined = " ".join(lines)
    if KWH_MARKER.search(joined):
        return {
            "screenType": "cumulative_kwh",
            "isKwhScreen": True,
            "message": "Detected kWh screen.",
        }

    for pattern, screen_type, _message in NON_KWH_MARKERS:
        if pattern.search(joined):
            return {
                "screenType": screen_type,
                "isKwhScreen": False,
                "message": RETAKE_KWH_MESSAGE,
            }

    if KW_ONLY_MARKER.search(joined):
        return {
            "screenType": "instantaneous_kw",
            "isKwhScreen": False,
            "message": RETAKE_KWH_MESSAGE,
        }

    # Check if any line looks like a standalone date or time screen (e.g. '15.12', '12 12 26').
    for line in lines:
        stripped = line.strip()
        if (
            is_date_or_time_token(stripped)
            or EMBEDDED_DATE_SPACE_RE.search(stripped)
            or EMBEDDED_DATE_SEP_RE.search(stripped)
            or EMBEDDED_TIME_COLON_RE.search(stripped)
        ):
            return {
                "screenType": "date_time",
                "isKwhScreen": False,
                "message": RETAKE_KWH_MESSAGE,
            }

    return {
        "screenType": "unknown",
        "isKwhScreen": True,  # Let Bedrock or user confirm if unit label was cropped out.
        "message": "Could not verify 'kWh' label in text; verify digits match kWh.",
    }


def extract_candidate_reading(
    detections: List[Dict[str, Any]],
    previous_reading: Optional[float] = None,
    max_delta: float = 50.0,
) -> Dict[str, Any]:
    """Parse candidate numeric meter reading and confidence from OCR detections."""
    lines = [str(d.get("text", "")).strip() for d in detections if d.get("text")]
    screen = classify_meter_screen(lines)

    candidates: List[Dict[str, Any]] = []
    rejected_candidates: List[Dict[str, Any]] = []

    for det in detections:
        raw = str(det.get("text", "")).strip()
        conf = float(det.get("confidence", 0.0))

        # Reject whole tokens that look like time (HH.MM, HH:MM) or date (DD.MM, DD-MM-YY, DD MM YY).
        if is_date_or_time_token(raw):
            continue
        if ":" in raw or "/" in raw or "-" in raw:
            continue

        # Strip embedded space-separated dates (e.g. "DATE 12 12 26") before collapsing spaces.
        sanitized_raw = EMBEDDED_DATE_SPACE_RE.sub(" ", raw)
        cleaned = sanitized_raw.replace(",", "").replace(" ", "")
        matches = re.findall(r"\d+(?:\.\d+)?", cleaned)
        for m in matches:
            if is_date_or_time_token(m):
                continue
            try:
                val = float(m)
            except ValueError:
                continue
            if not math.isfinite(val):
                continue

            digits_only = m.replace(".", "")
            if len(digits_only) < 2 or len(digits_only) > 8:
                continue

            in_kwh_window = True
            if previous_reading is not None:
                in_kwh_window = val >= previous_reading and (val - previous_reading) <= max_delta

            score = conf
            if len(digits_only) in (4, 5, 6):
                score += 8.0
            if "." in m:
                score += 4.0
            if in_kwh_window and previous_reading is not None:
                score += 25.0

            candidate = {
                "value": round(val, 2),
                "raw": m,
                "ocrConfidence": round(conf, 1),
                "rankScore": score,
                "inWindow": in_kwh_window,
            }
            if in_kwh_window:
                candidates.append(candidate)
            else:
                rejected_candidates.append(candidate)

    if not candidates:
        out_of_range = len(rejected_candidates) > 0
        screen_out = dict(screen)
        if out_of_range or not screen_out["isKwhScreen"]:
            screen_out["isKwhScreen"] = False
            screen_out["message"] = RETAKE_KWH_MESSAGE
        return {
            "readingKwh": None,
            "confidence": 0.0,
            "screen": screen_out,
            "needsFallback": screen_out["isKwhScreen"],  # Do not accept rejected date/time/out-of-range as valid.
            "rejectedOutOfRange": out_of_range,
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
        "rejectedOutOfRange": False,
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

    if not math.isfinite(new_reading) or new_reading < 0:
        errors.append("Meter reading must be a valid non-negative number.")
        return {"valid": False, "needsOverride": False, "errors": errors, "warnings": warnings}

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

"""Digital meter screen classification, digit extraction, and sanity rules."""

import math
import re
from typing import Any, Dict, List, Optional


RETAKE_KWH_MESSAGE = "Wait until the display shows kWh (not kVAh) and retake."
UNCONFIRMED_UNIT_MESSAGE = (
    "We couldn't see the unit label. Check that your meter shows kWh, then confirm"
)

NON_KWH_MARKERS = [
    (re.compile(r"\bKVAH\b|\bKVARH?\b", re.IGNORECASE), "kvah"),
    (re.compile(r"\bMD\b|\bMAX\s*DEMAND\b", re.IGNORECASE), "md"),
    (re.compile(r"\bPF\b|\bPOWER\s*FACTOR\b", re.IGNORECASE), "pf"),
    (re.compile(r"\bKW\b(?!H)", re.IGNORECASE), "instantaneous_kw"),
    (re.compile(r"(?:\b|\d+\s*)HZ\b", re.IGNORECASE), "frequency_hz"),
    (re.compile(r"\bVOLTS?\b|(?:\b|\d+\s*)V\b", re.IGNORECASE), "voltage_v"),
    (re.compile(r"\bAMPS?\b|(?:\b|\d+\s*)A\b", re.IGNORECASE), "current_a"),
    (re.compile(r"\bDATE\b|\bTIME\b|\d{2}[:/-]\d{2}[:/-]\d{2,4}", re.IGNORECASE), "date_time"),
    (re.compile(r"\bC-OPEN\b|\bTAMPER\b", re.IGNORECASE), "status"),
]

KWH_MARKER = re.compile(r"\bKWH\b", re.IGNORECASE)

TIME_COLON_RE = re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?$")
TWO_PART_DOT_RE = re.compile(r"^(\d{1,2})\.(\d{2})$")
DATE_SEP_RE = re.compile(r"^\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}$")
DATE_SPACE_RE = re.compile(r"^\d{1,2}\s+\d{1,2}\s+\d{2,4}$")
ISO_DATE_RE = re.compile(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}$")
EMBEDDED_DATE_SPACE_RE = re.compile(r"\b\d{1,2}\s+\d{1,2}\s+\d{2,4}\b")
EMBEDDED_DATE_SEP_RE = re.compile(r"\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b")
EMBEDDED_TIME_COLON_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")


def format_reading_value(value: float) -> str:
    """Format kWh reading cleanly without trailing '.0' for whole numbers."""
    rounded = round(float(value), 2)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:g}"


def lower_reading_message(previous_reading: float) -> str:
    """Return user-facing error for a reading lower than the previous one."""
    prev_str = format_reading_value(previous_reading)
    return (
        f"This reading is lower than your last one ({prev_str}). "
        "Check the number or edit your setup."
    )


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


def _boxes_are_near(box_a: Optional[Dict[str, Any]], box_b: Optional[Dict[str, Any]]) -> bool:
    """Check whether two normalized OCR bounding boxes are near each other on the meter LCD."""
    if not box_a or not box_b:
        return True
    ax = float(box_a.get("Left", 0.0)) + float(box_a.get("Width", 0.0)) / 2.0
    ay = float(box_a.get("Top", 0.0)) + float(box_a.get("Height", 0.0)) / 2.0
    ah = float(box_a.get("Height", 0.0))

    bx = float(box_b.get("Left", 0.0)) + float(box_b.get("Width", 0.0)) / 2.0
    by = float(box_b.get("Top", 0.0)) + float(box_b.get("Height", 0.0)) / 2.0
    bh = float(box_b.get("Height", 0.0))

    max_dy = max(0.30, 3.0 * max(ah, bh))
    return abs(ay - by) <= max_dy and abs(ax - bx) <= 0.65


def validate_ocr_screen_reading(
    reading_kwh: Optional[float],
    previous_reading: Optional[float],
    max_delta: float = 50.0,
) -> Optional[str]:
    """Return an error message if OCR reading is invalid, lower than previous, or > max_delta above it."""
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
        if val < prev:
            return lower_reading_message(prev)
        if (val - prev) > max_delta:
            return RETAKE_KWH_MESSAGE
    return None


def classify_meter_screen(lines: List[str]) -> Dict[str, Any]:
    """Reject explicit different units or date/time; allow missing label as unitUnconfirmed."""
    joined = " ".join(lines)

    for pattern, screen_type in NON_KWH_MARKERS:
        if pattern.search(joined):
            return {
                "screenType": screen_type,
                "isKwhScreen": False,
                "explicitNonKwh": True,
                "unitUnconfirmed": False,
                "message": RETAKE_KWH_MESSAGE,
            }

    for line in lines:
        stripped = line.strip()
        if (
            is_date_or_time_token(stripped)
            or EMBEDDED_DATE_SPACE_RE.search(stripped)
            or EMBEDDED_DATE_SEP_RE.search(stripped)
            or EMBEDDED_TIME_COLON_RE.search(stripped)
        ):
            if not KWH_MARKER.search(joined):
                return {
                    "screenType": "date_time",
                    "isKwhScreen": False,
                    "explicitNonKwh": True,
                    "unitUnconfirmed": False,
                    "message": RETAKE_KWH_MESSAGE,
                }

    if KWH_MARKER.search(joined):
        return {
            "screenType": "cumulative_kwh",
            "isKwhScreen": True,
            "explicitNonKwh": False,
            "unitUnconfirmed": False,
            "message": "Detected kWh screen.",
        }

    return {
        "screenType": "missing_kwh_label",
        "isKwhScreen": True,
        "explicitNonKwh": False,
        "unitUnconfirmed": True,
        "message": UNCONFIRMED_UNIT_MESSAGE,
    }


def extract_candidate_reading(
    detections: List[Dict[str, Any]],
    previous_reading: Optional[float] = None,
    max_delta: float = 50.0,
) -> Dict[str, Any]:
    """Extract numeric meter reading; reject only different units/date-time or out-of-range values."""
    lines = [str(d.get("text", "")).strip() for d in detections if d.get("text")]
    screen = classify_meter_screen(lines)
    kwh_boxes = [
        d.get("box")
        for d in detections
        if d.get("text") and KWH_MARKER.search(str(d.get("text", "")))
    ]
    max_conf = max((float(d.get("confidence", 0.0)) for d in detections), default=0.0)

    # Reject immediately if an explicit non-kWh unit or date/time screen was detected.
    if screen.get("explicitNonKwh"):
        return {
            "readingKwh": None,
            "confidence": round(max_conf, 1),
            "screen": screen,
            "needsFallback": False,
            "unitUnconfirmed": False,
            "rejectedOutOfRange": False,
            "lowerThanPrevious": False,
            "rawLines": lines,
        }

    candidates: List[Dict[str, Any]] = []
    decimal_candidates: List[Dict[str, Any]] = []
    lower_candidates: List[Dict[str, Any]] = []
    over_range_candidates: List[Dict[str, Any]] = []

    for det in detections:
        raw = str(det.get("text", "")).strip()
        conf = float(det.get("confidence", 0.0))
        det_box = det.get("box")

        if is_date_or_time_token(raw):
            continue
        if ":" in raw or "/" in raw or "-" in raw:
            continue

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

            near_kwh = any(_boxes_are_near(det_box, kb) for kb in kwh_boxes) if kwh_boxes else False

            score = conf
            if len(digits_only) in (4, 5, 6):
                score += 8.0
            if "." in m:
                score += 4.0
            if near_kwh:
                score += 12.0

            candidate = {
                "value": round(val, 2),
                "raw": m,
                "ocrConfidence": round(conf, 1),
                "rankScore": score,
                "nearKwh": near_kwh,
            }

            if previous_reading is not None:
                if val < previous_reading:
                    lower_candidates.append(candidate)
                    continue
                if (val - previous_reading) > max_delta:
                    # Handle 5+1 digital meters (e.g. '032966' -> 3296.6) where OCR drops the faint decimal dot.
                    if "." not in m and val >= previous_reading * 5:
                        scaled = round(val / 10.0, 1)
                        if previous_reading <= scaled <= previous_reading + max_delta:
                            decimal_candidates.append(
                                {
                                    **candidate,
                                    "value": scaled,
                                    "inferredDecimal": True,
                                    "rankScore": score + 20.0,
                                }
                            )
                            continue
                        if 0 < (previous_reading - scaled) <= max_delta:
                            lower_candidates.append(
                                {
                                    **candidate,
                                    "value": scaled,
                                    "inferredDecimal": True,
                                    "rankScore": score + 15.0,
                                }
                            )
                            continue
                    over_range_candidates.append(candidate)
                    continue
                candidate["rankScore"] += 25.0

            candidates.append(candidate)

    if not candidates:
        if decimal_candidates:
            best_dec = max(decimal_candidates, key=lambda c: c["rankScore"])
            unit_unconfirmed = not best_dec["nearKwh"]
            screen_out = dict(screen)
            screen_out["isKwhScreen"] = True
            screen_out["unitUnconfirmed"] = unit_unconfirmed
            if unit_unconfirmed:
                screen_out["message"] = UNCONFIRMED_UNIT_MESSAGE
            return {
                "readingKwh": best_dec["value"],
                "rawToken": best_dec["raw"],
                "confidence": best_dec["ocrConfidence"],
                "screen": screen_out,
                "needsFallback": True,  # Always ask Bedrock Vision to verify the faint decimal dot & unit label.
                "unitUnconfirmed": unit_unconfirmed,
                "inferredDecimal": True,
                "rejectedOutOfRange": False,
                "lowerThanPrevious": False,
                "rawLines": lines,
            }

        if lower_candidates and previous_reading is not None:
            best_lower = max(lower_candidates, key=lambda c: c["rankScore"])
            unit_unconfirmed = not best_lower["nearKwh"]
            return {
                "readingKwh": best_lower["value"],
                "rawToken": best_lower["raw"],
                "confidence": best_lower["ocrConfidence"],
                "screen": screen,
                "needsFallback": unit_unconfirmed or best_lower["ocrConfidence"] < 92.0 or bool(best_lower.get("inferredDecimal")),
                "unitUnconfirmed": unit_unconfirmed,
                "inferredDecimal": bool(best_lower.get("inferredDecimal")),
                "rejectedOutOfRange": False,
                "lowerThanPrevious": True,
                "errorMessage": lower_reading_message(previous_reading),
                "rawLines": lines,
            }

        out_of_range = len(over_range_candidates) > 0
        return {
            "readingKwh": None,
            "confidence": round(max_conf, 1),
            "screen": {
                **screen,
                "isKwhScreen": False,
                "unitUnconfirmed": False,
                "message": RETAKE_KWH_MESSAGE,
            },
            "needsFallback": not out_of_range,
            "unitUnconfirmed": False,
            "rejectedOutOfRange": out_of_range,
            "lowerThanPrevious": False,
            "rawLines": lines,
        }

    near_candidates = [c for c in candidates if c["nearKwh"]]
    best = max(near_candidates or candidates, key=lambda c: c["rankScore"])
    unit_unconfirmed = not best["nearKwh"]
    needs_fallback = unit_unconfirmed or best["ocrConfidence"] < 92.0
    screen_out = dict(screen)
    if unit_unconfirmed:
        screen_out["isKwhScreen"] = True
        screen_out["unitUnconfirmed"] = True
        screen_out["message"] = UNCONFIRMED_UNIT_MESSAGE

    return {
        "readingKwh": best["value"],
        "rawToken": best["raw"],
        "confidence": best["ocrConfidence"],
        "screen": screen_out,
        "needsFallback": needs_fallback,
        "unitUnconfirmed": unit_unconfirmed,
        "rejectedOutOfRange": False,
        "lowerThanPrevious": False,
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
            errors.append(lower_reading_message(previous_reading))
        else:
            effective_days = max(0.5, float(days_since_previous))
            delta = new_reading - previous_reading
            implied_daily = delta / effective_days
            if implied_daily > max_units_per_day:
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

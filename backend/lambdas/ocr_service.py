"""Hybrid meter OCR service: Amazon Rekognition DetectText with Bedrock Vision fallback."""

import json
import logging
import os
import re
import time
from typing import Any, Dict, Optional

from core.ocr_parser import (
    RETAKE_KWH_MESSAGE,
    UNCONFIRMED_UNIT_MESSAGE,
    extract_candidate_reading,
    lower_reading_message,
    validate_ocr_screen_reading,
)


logger = logging.getLogger(__name__)
PHOTO_UPLOAD_FAILED_MESSAGE = "Photo upload failed, please try again"
LOCAL_OCR_UNAVAILABLE_MESSAGE = (
    "Cloud OCR requires AWS S3 & Rekognition. Enter the kWh digits shown on your meter below."
)

NON_KWH_BEDROCK_UNITS = {"kvah", "kw", "md", "pf", "v", "a", "hz", "date_time"}
NON_KWH_BEDROCK_SCREENS = {
    "kvah",
    "instantaneous_kw",
    "md",
    "pf",
    "voltage",
    "current",
    "frequency",
    "date_time",
}

BEDROCK_PROMPT = """You are reading an Indian digital electricity meter (MSEDCL / Mahavitaran).
Digital meters cycle through multiple screens (Cumulative kWh, kVAh, kW, MD, PF, V, A, Hz, Date, Time).

Examine the photo carefully and return ONLY valid JSON with these exact keys:
{
  "screen_type": "cumulative_kwh" | "kvah" | "instantaneous_kw" | "md" | "pf" | "voltage" | "current" | "frequency" | "date_time" | "other" | "unreadable",
  "unit_label": "kwh" | "kvah" | "kw" | "md" | "pf" | "v" | "a" | "hz" | "date_time" | "none",
  "reading_kwh": <number or null>,
  "has_decimal": <boolean>,
  "confidence": <number 0-100>,
  "notes": "<short explanation>"
}

Rules:
- Report what unit label is shown next to the main digits in unit_label.
- If a DIFFERENT unit label (kVAh, kW, MD, PF, V, A, Hz) or date/time is shown next to the main digits, set unit_label to that label and set reading_kwh to null.
- If NO unit label is visible at all next to the main digits (cropped or faint), set unit_label to "none" and still set reading_kwh if the main digits are clearly readable.
- Watch carefully for 7-segment LCD glare, partial segments, and faint decimal points on 5+1 digit displays (e.g. 03296.6 where the last digit is tenths).
- Do not include leading zeros in the numeric JSON value."""


def _parse_bedrock_json(text: str) -> Dict[str, Any]:
    cleaned = text.strip()
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not match:
        raise ValueError("Bedrock response did not contain JSON")
    return json.loads(match.group(0))


def _wait_for_s3_object(
    bucket: str,
    key: str,
    region: str,
    max_attempts: int = 3,
    delay_seconds: float = 1.0,
) -> bool:
    """Confirm the uploaded S3 object exists via head_object, retrying up to 3 times."""
    import boto3  # type: ignore

    s3 = boto3.client("s3", region_name=region)
    for attempt in range(1, max_attempts + 1):
        try:
            s3.head_object(Bucket=bucket, Key=key)
            return True
        except Exception as exc:
            logger.warning(
                "S3 head_object attempt %d/%d failed for s3://%s/%s: %s",
                attempt,
                max_attempts,
                bucket,
                key,
                exc,
            )
            if attempt < max_attempts:
                time.sleep(delay_seconds)
    return False


def _call_rekognition(bucket: str, key: str, region: str) -> list:
    import boto3  # type: ignore

    client = boto3.client("rekognition", region_name=region)
    resp = client.detect_text(Image={"S3Object": {"Bucket": bucket, "Name": key}})
    detections = []
    for item in resp.get("TextDetections", []):
        if item.get("Type") in ("LINE", "WORD"):
            detections.append(
                {
                    "text": item.get("DetectedText", ""),
                    "confidence": float(item.get("Confidence", 0.0)),
                    "box": item.get("Geometry", {}).get("BoundingBox"),
                }
            )
    return detections


def _call_bedrock_vision(
    image_bytes: bytes,
    image_format: str,
    region: str,
    previous_reading: Optional[float] = None,
) -> Dict[str, Any]:
    import boto3  # type: ignore

    primary = os.environ.get(
        "BEDROCK_MODEL_ID",
        "apac.anthropic.claude-3-5-sonnet-20241022-v2:0",
    )
    fallback_model = os.environ.get("BEDROCK_FALLBACK_MODEL_ID", "apac.amazon.nova-lite-v1:0")
    model_ids = [primary] + ([fallback_model] if fallback_model and fallback_model != primary else [])

    prompt = BEDROCK_PROMPT
    if previous_reading is not None:
        prompt += f"\nContext: The household's previous confirmed kWh reading was {previous_reading}."

    client = boto3.client("bedrock-runtime", region_name=region)
    last_exc: Optional[Exception] = None
    for model_id in model_ids:
        try:
            resp = client.converse(
                modelId=model_id,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "image": {
                                    "format": image_format,
                                    "source": {"bytes": image_bytes},
                                }
                            },
                            {"text": prompt},
                        ],
                    }
                ],
                inferenceConfig={"maxTokens": 300, "temperature": 0.0},
            )
            blocks = resp["output"]["message"]["content"]
            raw_text = "\n".join(b.get("text", "") for b in blocks if "text" in b)
            return _parse_bedrock_json(raw_text)
        except Exception as exc:
            logger.warning("Bedrock converse failed for model %s: %s", model_id, exc)
            last_exc = exc
    raise last_exc or RuntimeError("All Bedrock vision models failed")


def _detect_image_format(key: str, image_bytes: Optional[bytes]) -> str:
    lower = key.lower()
    if lower.endswith(".png"):
        return "png"
    if lower.endswith(".webp"):
        return "webp"
    if image_bytes and image_bytes[:4] == b"\x89PNG":
        return "png"
    return "jpeg"


def analyze_meter_photo(
    s3_key: str,
    previous_reading: Optional[float] = None,
    max_delta: float = 50.0,
) -> Dict[str, Any]:
    """Verify S3 object, run Rekognition DetectText, and invoke Bedrock fallback on glare or ambiguous label."""
    bucket = os.environ.get("PHOTOS_BUCKET")
    region = os.environ.get("AWS_REGION", "ap-south-1")

    if not bucket:
        return {
            "provider": "manual",
            "bedrockFallbackUsed": False,
            "unitUnconfirmed": False,
            "readingKwh": None,
            "confidence": 0.0,
            "cloudOcrUnavailable": True,
            "error": LOCAL_OCR_UNAVAILABLE_MESSAGE,
            "screen": {
                "screenType": "manual_entry",
                "isKwhScreen": False,
                "message": LOCAL_OCR_UNAVAILABLE_MESSAGE,
            },
            "rawLines": [],
            "notes": LOCAL_OCR_UNAVAILABLE_MESSAGE,
        }

    if not _wait_for_s3_object(bucket, s3_key, region, max_attempts=3, delay_seconds=1.0):
        return {
            "provider": "rekognition",
            "bedrockFallbackUsed": False,
            "unitUnconfirmed": False,
            "readingKwh": None,
            "confidence": 0.0,
            "uploadFailed": True,
            "error": PHOTO_UPLOAD_FAILED_MESSAGE,
            "screen": {
                "screenType": "upload_failed",
                "isKwhScreen": False,
                "message": PHOTO_UPLOAD_FAILED_MESSAGE,
            },
            "rawLines": [],
            "notes": PHOTO_UPLOAD_FAILED_MESSAGE,
        }

    try:
        detections = _call_rekognition(bucket, s3_key, region)
    except Exception as exc:
        logger.warning("Rekognition detect_text failed for s3://%s/%s: %s", bucket, s3_key, exc)
        return {
            "provider": "rekognition",
            "bedrockFallbackUsed": False,
            "unitUnconfirmed": False,
            "readingKwh": None,
            "confidence": 0.0,
            "uploadFailed": True,
            "error": PHOTO_UPLOAD_FAILED_MESSAGE,
            "screen": {
                "screenType": "upload_failed",
                "isKwhScreen": False,
                "message": PHOTO_UPLOAD_FAILED_MESSAGE,
            },
            "rawLines": [],
            "notes": PHOTO_UPLOAD_FAILED_MESSAGE,
        }

    parsed = extract_candidate_reading(detections, previous_reading, max_delta=max_delta)

    if parsed["screen"].get("explicitNonKwh"):
        return {
            "provider": "rekognition",
            "bedrockFallbackUsed": False,
            "unitUnconfirmed": False,
            "readingKwh": None,
            "confidence": parsed["confidence"],
            "screen": {
                **parsed["screen"],
                "isKwhScreen": False,
                "message": RETAKE_KWH_MESSAGE,
            },
            "rawLines": parsed["rawLines"],
            "notes": RETAKE_KWH_MESSAGE,
        }

    if not parsed["needsFallback"] and not parsed.get("lowerThanPrevious") and not parsed.get("rejectedOutOfRange"):
        return {
            "provider": "rekognition",
            "bedrockFallbackUsed": False,
            "unitUnconfirmed": bool(parsed.get("unitUnconfirmed", False)),
            "readingKwh": parsed["readingKwh"],
            "confidence": parsed["confidence"],
            "screen": parsed["screen"],
            "rawLines": parsed["rawLines"],
            "notes": "Read via Amazon Rekognition DetectText.",
        }

    # Invoke Bedrock Vision fallback for low confidence, glare, or ambiguous/missing unit label.
    try:
        import boto3  # type: ignore

        s3 = boto3.client("s3", region_name=region)
        obj = s3.get_object(Bucket=bucket, Key=s3_key)
        img_bytes = obj["Body"].read()
        img_fmt = _detect_image_format(s3_key, img_bytes)
        bedrock_data = _call_bedrock_vision(
            img_bytes,
            img_fmt,
            region,
            previous_reading=previous_reading,
        )
    except Exception as exc:
        logger.warning("Bedrock fallback failed for s3://%s/%s: %s", bucket, s3_key, exc)
        # If Rekognition already found a valid in-range candidate without a unit label, return it as unconfirmed.
        if parsed.get("readingKwh") is not None and not parsed.get("lowerThanPrevious"):
            conf = float(parsed.get("confidence") or 0.0)
            if conf < 50.0:
                low_conf_msg = (
                    f"Photo was too blurry or glare-heavy to trust the digits ({round(conf)}% confidence). "
                    "Check your meter photo and type the kWh reading manually."
                )
                return {
                    "provider": "manual",
                    "bedrockFallbackUsed": False,
                    "unitUnconfirmed": True,
                    "lowConfidence": True,
                    "readingKwh": None,
                    "confidence": conf,
                    "screen": {
                        **parsed["screen"],
                        "screenType": "low_confidence",
                        "isKwhScreen": True,
                        "unitUnconfirmed": True,
                        "message": low_conf_msg,
                    },
                    "rawLines": parsed["rawLines"],
                    "notes": low_conf_msg,
                }
            return {
                "provider": "rekognition",
                "bedrockFallbackUsed": False,
                "unitUnconfirmed": True,
                "readingKwh": parsed["readingKwh"],
                "confidence": parsed["confidence"],
                "screen": {
                    **parsed["screen"],
                    "isKwhScreen": True,
                    "unitUnconfirmed": True,
                    "message": UNCONFIRMED_UNIT_MESSAGE,
                },
                "rawLines": parsed["rawLines"],
                "notes": UNCONFIRMED_UNIT_MESSAGE,
            }
        if parsed.get("lowerThanPrevious"):
            return {
                "provider": "rekognition",
                "bedrockFallbackUsed": False,
                "unitUnconfirmed": bool(parsed.get("unitUnconfirmed", False)),
                "readingKwh": parsed["readingKwh"],
                "confidence": parsed["confidence"],
                "screen": parsed["screen"],
                "lowerThanPrevious": True,
                "error": parsed.get("errorMessage") or lower_reading_message(previous_reading or 0.0),
                "rawLines": parsed["rawLines"],
                "notes": parsed.get("errorMessage"),
            }
        return {
            "provider": "bedrock_vision",
            "bedrockFallbackUsed": True,
            "unitUnconfirmed": False,
            "readingKwh": None,
            "confidence": 0.0,
            "screen": {
                "screenType": "unreadable",
                "isKwhScreen": False,
                "message": RETAKE_KWH_MESSAGE,
            },
            "rawLines": parsed["rawLines"],
            "notes": RETAKE_KWH_MESSAGE,
        }

    screen_type = str(bedrock_data.get("screen_type") or "unknown").lower()
    raw_unit = bedrock_data.get("unit_label")
    if raw_unit is None and "kwh_label_visible" in bedrock_data:
        unit_label = "kwh" if bedrock_data.get("kwh_label_visible") else "none"
    else:
        unit_label = str(raw_unit or "none").lower()

    if unit_label in NON_KWH_BEDROCK_UNITS or screen_type in NON_KWH_BEDROCK_SCREENS:
        return {
            "provider": "bedrock_vision",
            "bedrockFallbackUsed": True,
            "unitUnconfirmed": False,
            "readingKwh": None,
            "confidence": float(bedrock_data.get("confidence", 0.0)),
            "screen": {
                "screenType": screen_type,
                "isKwhScreen": False,
                "message": RETAKE_KWH_MESSAGE,
            },
            "rawLines": parsed["rawLines"],
            "notes": bedrock_data.get("notes", RETAKE_KWH_MESSAGE),
        }

    reading_val = bedrock_data.get("reading_kwh")
    if reading_val is None:
        return {
            "provider": "bedrock_vision",
            "bedrockFallbackUsed": True,
            "unitUnconfirmed": False,
            "readingKwh": None,
            "confidence": float(bedrock_data.get("confidence", 0.0)),
            "screen": {
                "screenType": screen_type,
                "isKwhScreen": False,
                "message": RETAKE_KWH_MESSAGE,
            },
            "rawLines": parsed["rawLines"],
            "notes": bedrock_data.get("notes", RETAKE_KWH_MESSAGE),
        }

    numeric_val = float(reading_val)
    # Handle 5+1 digital meters if Bedrock also omitted a faint decimal dot while previous reading is nearby.
    if (
        previous_reading is not None
        and "." not in str(reading_val)
        and (numeric_val - previous_reading) > max_delta
        and numeric_val >= previous_reading * 5
    ):
        scaled_val = round(numeric_val / 10.0, 1)
        if previous_reading <= scaled_val <= previous_reading + max_delta:
            numeric_val = scaled_val

    unit_unconfirmed = unit_label != "kwh"

    if previous_reading is not None and numeric_val < previous_reading:
        err_msg = lower_reading_message(previous_reading)
        return {
            "provider": "bedrock_vision",
            "bedrockFallbackUsed": True,
            "unitUnconfirmed": unit_unconfirmed,
            "readingKwh": numeric_val,
            "confidence": float(bedrock_data.get("confidence", 0.0)),
            "screen": {
                "screenType": screen_type,
                "isKwhScreen": True,
                "message": err_msg,
            },
            "lowerThanPrevious": True,
            "error": err_msg,
            "rawLines": parsed["rawLines"],
            "notes": err_msg,
        }

    range_error = validate_ocr_screen_reading(numeric_val, previous_reading, max_delta=max_delta)
    if range_error:
        return {
            "provider": "bedrock_vision",
            "bedrockFallbackUsed": True,
            "unitUnconfirmed": False,
            "readingKwh": None,
            "confidence": float(bedrock_data.get("confidence", 0.0)),
            "screen": {
                "screenType": "non_kwh_range",
                "isKwhScreen": False,
                "message": range_error,
            },
            "rawLines": parsed["rawLines"],
            "notes": range_error,
        }

    return {
        "provider": "bedrock_vision",
        "bedrockFallbackUsed": True,
        "unitUnconfirmed": unit_unconfirmed,
        "readingKwh": numeric_val,
        "confidence": float(bedrock_data.get("confidence", 0.0)),
        "screen": {
            "screenType": "missing_kwh_label" if unit_unconfirmed else "cumulative_kwh",
            "isKwhScreen": True,
            "unitUnconfirmed": unit_unconfirmed,
            "message": UNCONFIRMED_UNIT_MESSAGE if unit_unconfirmed else "Verified cumulative kWh screen via Bedrock Vision.",
        },
        "rawLines": parsed["rawLines"],
        "notes": bedrock_data.get(
            "notes",
            UNCONFIRMED_UNIT_MESSAGE if unit_unconfirmed else "Bedrock Vision fallback verified kWh reading.",
        ),
    }

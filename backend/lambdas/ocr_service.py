"""Hybrid meter OCR service: Amazon Rekognition DetectText with Bedrock Vision fallback."""

import json
import os
import re
from typing import Any, Dict, Optional

from core.ocr_parser import (
    RETAKE_KWH_MESSAGE,
    extract_candidate_reading,
    validate_ocr_screen_reading,
)


BEDROCK_PROMPT = """You are reading an Indian residential digital electricity meter (MSEDCL / Mahavitaran).
Digital meters cycle through multiple screens (Cumulative kWh, kVAh, Instantaneous kW, MD, Date, Time, Voltage, PF).

Examine the photo carefully and return ONLY valid JSON with these exact keys:
{
  "screen_type": "cumulative_kwh" | "kvah" | "instantaneous_kw" | "md" | "date_time" | "other" | "unreadable",
  "reading_kwh": <number or null>,
  "has_decimal": <boolean>,
  "confidence": <number 0-100>,
  "notes": "<short explanation>"
}

Rules:
- Only set reading_kwh if the screen shows cumulative kWh energy (or digits clearly representing kWh total). If it is clearly kVAh, MD, kW instantaneous load, or Date/Time, set reading_kwh to null and screen_type accordingly.
- Watch carefully for 7-segment LCD glare, partial segments, and decimal points (e.g., 04512.3 vs 45123).
- Do not include leading zeros in the numeric JSON value."""


def _parse_bedrock_json(text: str) -> Dict[str, Any]:
    cleaned = text.strip()
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not match:
        raise ValueError("Bedrock response did not contain JSON")
    return json.loads(match.group(0))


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
                }
            )
    return detections


def _call_bedrock_vision(image_bytes: bytes, image_format: str, region: str) -> Dict[str, Any]:
    import boto3  # type: ignore

    model_id = os.environ.get(
        "BEDROCK_MODEL_ID",
        "apac.anthropic.claude-3-5-sonnet-20241022-v2:0",
    )
    client = boto3.client("bedrock-runtime", region_name=region)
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
                    {"text": BEDROCK_PROMPT},
                ],
            }
        ],
        inferenceConfig={"maxTokens": 300, "temperature": 0.0},
    )
    blocks = resp["output"]["message"]["content"]
    raw_text = "\n".join(b.get("text", "") for b in blocks if "text" in b)
    return _parse_bedrock_json(raw_text)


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
    local_bytes: Optional[bytes] = None,
    simulation_mode: Optional[str] = None,
) -> Dict[str, Any]:
    """Run Rekognition DetectText first; invoke Bedrock Vision if confidence or screen check is uncertain."""
    bucket = os.environ.get("PHOTOS_BUCKET")
    region = os.environ.get("AWS_REGION", "ap-south-1")

    # Local / demo simulation path when AWS S3 bucket is not configured.
    if not bucket:
        mode = (simulation_mode or "").lower()
        base = float(previous_reading) if previous_reading is not None else 4500.0
        if mode == "non_kwh" or "kw_screen" in s3_key.lower() or "md" in s3_key.lower():
            detections = [
                {"text": "MD 2.34 kW", "confidence": 95.2},
                {"text": "2026-12-10", "confidence": 98.0},
            ]
            parsed = extract_candidate_reading(detections, previous_reading)
            return {
                "provider": "rekognition",
                "bedrockFallbackUsed": False,
                "readingKwh": None,
                "confidence": 95.2,
                "screen": parsed["screen"],
                "rawLines": parsed["rawLines"],
                "notes": "Non-kWh meter screen detected. Wait for the 'kWh' screen and retake.",
            }

        if mode == "glare" or "glare" in s3_key.lower():
            # Simulate Rekognition low confidence due to meter-box glare -> Bedrock Vision succeeds.
            return {
                "provider": "bedrock_vision",
                "bedrockFallbackUsed": True,
                "readingKwh": round(base + 14.2, 1),
                "confidence": 94.0,
                "screen": {
                    "screenType": "cumulative_kwh",
                    "isKwhScreen": True,
                    "message": "Bedrock Vision verified cumulative kWh display despite plastic cover glare.",
                },
                "rawLines": ["CUM kWh", "??514.2"],
                "notes": "Rekognition confidence was 61% due to glare; Bedrock Vision fallback recovered digits.",
            }

        # Default clear local simulation: incremental plausible kWh reading.
        simulated_val = round(base + 11.4, 1)
        detections = [
            {"text": "CUM kWh", "confidence": 97.4},
            {"text": f"{simulated_val:07.1f}", "confidence": 96.1},
        ]
        parsed = extract_candidate_reading(detections, previous_reading)
        return {
            "provider": "rekognition",
            "bedrockFallbackUsed": False,
            "readingKwh": parsed["readingKwh"],
            "confidence": parsed["confidence"],
            "screen": parsed["screen"],
            "rawLines": parsed["rawLines"],
            "notes": "Local demo OCR (Rekognition simulation). Confirm or edit digits before saving.",
        }

    # Real AWS path: Rekognition first, Bedrock Vision fallback on low confidence or ambiguous screen.
    detections = _call_rekognition(bucket, s3_key, region)
    parsed = extract_candidate_reading(detections, previous_reading)

    if not parsed["screen"]["isKwhScreen"] or parsed.get("rejectedOutOfRange"):
        return {
            "provider": "rekognition",
            "bedrockFallbackUsed": False,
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

    if not parsed["needsFallback"] and parsed["readingKwh"] is not None:
        return {
            "provider": "rekognition",
            "bedrockFallbackUsed": False,
            "readingKwh": parsed["readingKwh"],
            "confidence": parsed["confidence"],
            "screen": parsed["screen"],
            "rawLines": parsed["rawLines"],
            "notes": "Read via Amazon Rekognition DetectText.",
        }

    import boto3  # type: ignore

    s3 = boto3.client("s3", region_name=region)
    obj = s3.get_object(Bucket=bucket, Key=s3_key)
    img_bytes = obj["Body"].read()
    img_fmt = _detect_image_format(s3_key, img_bytes)

    bedrock_data = _call_bedrock_vision(img_bytes, img_fmt, region)
    screen_type = bedrock_data.get("screen_type", "unknown")
    is_kwh = screen_type == "cumulative_kwh"
    reading_val = bedrock_data.get("reading_kwh")

    if not is_kwh:
        return {
            "provider": "bedrock_vision",
            "bedrockFallbackUsed": True,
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

    range_error = validate_ocr_screen_reading(
        float(reading_val) if reading_val is not None else None,
        previous_reading,
    )
    if range_error:
        return {
            "provider": "bedrock_vision",
            "bedrockFallbackUsed": True,
            "readingKwh": None,
            "confidence": float(bedrock_data.get("confidence", 0.0)),
            "screen": {
                "screenType": "non_kwh_range",
                "isKwhScreen": False,
                "message": RETAKE_KWH_MESSAGE,
            },
            "rawLines": parsed["rawLines"],
            "notes": RETAKE_KWH_MESSAGE,
        }

    return {
        "provider": "bedrock_vision",
        "bedrockFallbackUsed": True,
        "readingKwh": float(reading_val),
        "confidence": float(bedrock_data.get("confidence", 0.0)),
        "screen": {
            "screenType": screen_type,
            "isKwhScreen": True,
            "message": "Verified cumulative kWh screen via Bedrock Vision.",
        },
        "rawLines": parsed["rawLines"],
        "notes": bedrock_data.get("notes", "Bedrock Vision fallback used due to glare/angle/screen check."),
    }

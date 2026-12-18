"""AWS API Gateway HTTP API (v2) Lambda entrypoint."""

import json
import logging
import sys
import uuid
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lambdas.service import handle_request  # noqa: E402


logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

CORS_HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
}


def handler(event: Dict[str, Any], _context: Any) -> Dict[str, Any]:
    http_ctx = event.get("requestContext", {}).get("http", {})
    method = (http_ctx.get("method") or event.get("httpMethod") or "GET").upper()
    if method == "OPTIONS":
        return {"statusCode": 204, "headers": CORS_HEADERS, "body": ""}

    raw_path = event.get("rawPath") or event.get("path") or "/"
    if raw_path.startswith("/api/"):
        raw_path = raw_path[4:]
    query = event.get("queryStringParameters") or {}
    headers = event.get("headers") or {}

    body_obj: Dict[str, Any] = {}
    if event.get("body"):
        try:
            body_obj = json.loads(event["body"])
        except (json.JSONDecodeError, TypeError):
            return {
                "statusCode": 400,
                "headers": CORS_HEADERS,
                "body": json.dumps({"error": "Invalid JSON body"}),
            }

    try:
        status, payload = handle_request(
            method,
            raw_path,
            query=query,
            body=body_obj,
            headers=headers,
        )
    except Exception:
        error_code = f"MM-{uuid.uuid4().hex[:6].upper()}"
        logger.exception("Unhandled error [%s] processing %s %s", error_code, method, raw_path)
        return {
            "statusCode": 500,
            "headers": CORS_HEADERS,
            "body": json.dumps(
                {
                    "error": f"Something went wrong on our side (code: {error_code}).",
                    "errorCode": error_code,
                }
            ),
        }

    return {
        "statusCode": status,
        "headers": CORS_HEADERS,
        "body": json.dumps(payload),
    }

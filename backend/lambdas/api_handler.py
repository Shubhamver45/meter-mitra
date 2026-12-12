"""AWS API Gateway HTTP API (v2) Lambda entrypoint."""

import json
import sys
from pathlib import Path
from typing import Any, Dict

# Ensure core/ and lambdas/ are importable when packaged in Lambda bundle.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lambdas.service import handle_request  # noqa: E402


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

    body_obj: Dict[str, Any] = {}
    if event.get("body"):
        try:
            body_obj = json.loads(event["body"])
        except json.JSONDecodeError:
            return {
                "statusCode": 400,
                "headers": CORS_HEADERS,
                "body": json.dumps({"error": "Invalid JSON body"}),
            }

    status, payload = handle_request(method, raw_path, query=query, body=body_obj)
    return {
        "statusCode": status,
        "headers": CORS_HEADERS,
        "body": json.dumps(payload),
    }

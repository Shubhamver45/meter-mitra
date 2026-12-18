"""Zero-dependency local HTTP dev server for Meter Mitra."""

import json
import logging
import os
import sys
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lambdas.service import handle_request  # noqa: E402
from seed_tariffs import seed  # noqa: E402


logger = logging.getLogger(__name__)
UPLOAD_DIR = ROOT / "local_uploads"


class MeterMitraHandler(BaseHTTPRequestHandler):
    def _send_json(self, status: int, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,PUT,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type,Authorization")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,PUT,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type,Authorization")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path[4:] if parsed.path.startswith("/api/") else parsed.path
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        req_headers = {k: v for k, v in self.headers.items()}
        try:
            status, payload = handle_request("GET", path, query=query, headers=req_headers)
        except Exception:
            error_code = f"MM-{uuid.uuid4().hex[:6].upper()}"
            logger.exception("Unhandled error [%s] processing GET %s", error_code, path)
            status, payload = 500, {
                "error": f"Something went wrong on our side (code: {error_code}).",
                "errorCode": error_code,
            }
        self._send_json(status, payload)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path[4:] if parsed.path.startswith("/api/") else parsed.path
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            self._send_json(400, {"error": "Invalid JSON"})
            return
        req_headers = {k: v for k, v in self.headers.items()}
        try:
            status, payload = handle_request("POST", path, query=query, body=body, headers=req_headers)
        except Exception:
            error_code = f"MM-{uuid.uuid4().hex[:6].upper()}"
            logger.exception("Unhandled error [%s] processing POST %s", error_code, path)
            status, payload = 500, {
                "error": f"Something went wrong on our side (code: {error_code}).",
                "errorCode": error_code,
            }
        self._send_json(status, payload)

    def do_PUT(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        key = query.get("key", ["upload.jpg"])[0].lstrip("/")
        length = int(self.headers.get("Content-Length", "0"))
        blob = self.rfile.read(length) if length > 0 else b""
        dest = (UPLOAD_DIR / key).resolve()
        if not str(dest).startswith(str(UPLOAD_DIR.resolve())):
            self._send_json(400, {"error": "Invalid key"})
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(blob)
        self._send_json(200, {"stored": key, "bytes": len(blob)})

    def log_message(self, format: str, *args) -> None:
        print(f"[MeterMitraAPI] {format % args}")


def main() -> None:
    seed()
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer(("127.0.0.1", port), MeterMitraHandler)
    print(f"Meter Mitra local API running on http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()

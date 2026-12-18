"""Stdlib-only multi-user account hashing and HMAC session tokens for Meter Mitra."""

import base64
import hashlib
import hmac
import json
import os
import re
import time
from typing import Any, Dict, Optional


TOKEN_TTL_SECONDS = 30 * 24 * 3600


def normalize_identifier(identifier: str) -> str:
    """Normalize an email or mobile number into a canonical account identifier."""
    raw = (identifier or "").strip()
    if "@" in raw:
        return raw.lower()
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits or raw.lower()


def validate_identifier(identifier: str) -> Optional[str]:
    """Return error string if identifier is neither a valid email nor a 10+ digit mobile."""
    norm = normalize_identifier(identifier)
    if "@" in norm:
        if re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", norm):
            return None
        return "Enter a valid email address or 10-digit mobile number."
    if re.match(r"^\d{10,15}$", norm):
        return None
    return "Enter a valid email address or 10-digit mobile number."


def hash_pin(pin: str, salt_hex: Optional[str] = None) -> Dict[str, str]:
    """Hash a user's PIN/passcode with PBKDF2-HMAC-SHA256."""
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 100_000)
    return {"salt": salt.hex(), "pinHash": digest.hex()}


def verify_pin(pin: str, salt_hex: str, expected_hash_hex: str) -> bool:
    """Constant-time PIN verification."""
    computed = hash_pin(pin, salt_hex)["pinHash"]
    return hmac.compare_digest(computed, expected_hash_hex)


def _signing_secret() -> bytes:
    secret = (
        os.environ.get("AUTH_SECRET")
        or os.environ.get("ALERTS_TOPIC_ARN")
        or os.environ.get("USERS_TABLE")
        or "meter-mitra-local-dev-secret"
    )
    return hashlib.sha256(secret.encode("utf-8")).digest()


def _b64_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64_decode(text: str) -> bytes:
    padding = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode(text + padding)


def create_session_token(account_id: str) -> str:
    """Issue a signed HMAC-SHA256 session token valid for 30 days."""
    payload = {
        "sub": account_id,
        "iat": int(time.time()),
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    raw_payload = _b64_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(_signing_secret(), raw_payload.encode("ascii"), hashlib.sha256).digest()
    return f"{raw_payload}.{_b64_encode(sig)}"


def verify_session_token(token: Optional[str]) -> Optional[Dict[str, Any]]:
    """Verify session token signature and expiration; return payload or None."""
    if not token or "." not in token:
        return None
    parts = token.strip().split(".", 1)
    if len(parts) != 2:
        return None
    raw_payload, raw_sig = parts
    expected_sig = hmac.new(_signing_secret(), raw_payload.encode("ascii"), hashlib.sha256).digest()
    try:
        actual_sig = _b64_decode(raw_sig)
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        payload = json.loads(_b64_decode(raw_payload).decode("utf-8"))
    except Exception:
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    if not payload.get("sub"):
        return None
    return payload

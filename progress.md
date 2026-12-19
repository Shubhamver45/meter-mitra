# Meter Mitra Progress

## Completed
- **Relaxed Unit-Label Verification & `032966` Decimal Recovery:**
  - Rejects explicit non-kWh units (`kVAh`, `kW`, `MD`, `PF`, `V`, `A`, `Hz`) and date/time patterns; accepts missing/unconfirmed unit labels as `unitUnconfirmed: true` with UI confirmation checkbox (`SnapMeterModal.tsx`).
  - Recovers missing decimal dots on 5+1 digital meters (e.g., glare-heavy `032966` -> `3296.6` against previous reading `3293`) in `backend/core/ocr_parser.py` and `backend/lambdas/ocr_service.py`, triggering Bedrock Vision verification with `apac.amazon.nova-lite-v1:0` fallback.
- **Read-Only Demo & Multi-User / Multi-Meter Architecture:**
  - Added read-only `GET /demo` (`demo-home`, 6 readings over 12 days) and `"Try demo"` button on `AuthScreen.tsx` without mixing into real user data.
  - Salted PBKDF2-HMAC-SHA256 PIN auth + signed 30-day HMAC-SHA256 session tokens (`backend/core/auth.py`).
  - Per-account multi-meter support (`Home` / Residential LT-I 1-Phase & 3-Phase + `Office` / Commercial LT-II with 21% electricity duty, plus `"Your Office Appliances"` label in `WhatToCut.tsx`).
  - Paginated DynamoDB scans + per-email SNS `FilterPolicy` isolation in `backend/lambdas/service.py` and `backend/lambdas/daily_scheduler.py`.
- **Frontend Auth & Meter Switcher (`frontend/src/`):**
  - `AuthScreen.tsx` (Sign In / Create Account with email or mobile + 4–6 digit PIN + `Try demo`).
  - Meter switcher pills (`Home: ...`, `Office: ...`, `+ Add Meter`, `Edit Setup`, `Sign Out`).
  - Real camera/photo upload in `SnapMeterModal.tsx` (1600px JPEG resize + S3 presigned PUT + `head_object` 3x retry + Rekognition + Bedrock Vision fallback).

## Verified
- `python3 -m unittest discover -s backend/tests -v`: **34 tests passed**.
- `npm --prefix frontend run build`: `tsc -b && vite build` **passed**.
- `npm --prefix infra run build` & `cdk synth --quiet`: **passed**.

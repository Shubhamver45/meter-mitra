#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

MODE="${1:-local}"

case "$MODE" in
  aws)
    cd "$ROOT_DIR/frontend"
    VITE_API_BASE_URL="https://o9vc1er1yh.execute-api.ap-south-1.amazonaws.com" npm run dev
    ;;
  local)
    python3 "$ROOT_DIR/backend/local_server.py" &
    API_PID=$!

    cleanup() {
      kill "$API_PID" 2>/dev/null || true
    }
    trap cleanup EXIT

    cd "$ROOT_DIR/frontend"
    npm run dev
    ;;
  *)
    echo "Usage: $0 [local|aws]" >&2
    exit 1
    ;;
esac

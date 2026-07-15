#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PID_FILE="${PID_FILE:-server.pid}"

if [[ ! -f "$PID_FILE" ]]; then
  echo "server pid file not found"
  exit 0
fi

PID="$(cat "$PID_FILE")"
if kill -0 "$PID" >/dev/null 2>&1; then
  kill "$PID"
  for _ in {1..20}; do
    if ! kill -0 "$PID" >/dev/null 2>&1; then
      break
    fi
    sleep 0.2
  done
fi

if kill -0 "$PID" >/dev/null 2>&1; then
  kill -9 "$PID" >/dev/null 2>&1 || true
fi

rm -f "$PID_FILE"
echo "server stopped"

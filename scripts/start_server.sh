#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PORT="${PORT:-5001}"
PID_FILE="${PID_FILE:-server.pid}"
LOG_FILE="${LOG_FILE:-server.log}"
WORKERS="${WORKERS:-1}"
THREADS="${THREADS:-4}"

if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" >/dev/null 2>&1; then
  echo "server already running: pid $(cat "$PID_FILE")"
  exit 0
fi

if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "port $PORT is already in use"
  lsof -nP -iTCP:"$PORT" -sTCP:LISTEN
  exit 1
fi

GUNICORN_BIN="${GUNICORN_BIN:-.venv/bin/gunicorn}"
if [[ ! -x "$GUNICORN_BIN" ]]; then
  echo "gunicorn not found at $GUNICORN_BIN"
  exit 1
fi

: > "$LOG_FILE"
"$GUNICORN_BIN" app:app \
  --bind "0.0.0.0:${PORT}" \
  --workers "$WORKERS" \
  --threads "$THREADS" \
  --timeout 180 \
  --daemon \
  --pid "$PID_FILE" \
  --access-logfile "$LOG_FILE" \
  --error-logfile "$LOG_FILE"

for _ in {1..20}; do
  if [[ -f "$PID_FILE" ]]; then
    break
  fi
  sleep 0.1
done

if [[ ! -f "$PID_FILE" ]]; then
  echo "server started but pid file was not created"
  exit 1
fi

echo "server started: pid $(cat "$PID_FILE"), port $PORT"

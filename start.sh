#!/bin/sh
set -eu

PUBLIC_PORT="${PORT:-3000}"
INTERNAL_API_PORT=8000

echo "[replyflow] Running Alembic database migrations..."
cd /app/backend
alembic upgrade head

echo "[replyflow] Starting FastAPI backend on 127.0.0.1:${INTERNAL_API_PORT}..."
uvicorn app.main:app --host 127.0.0.1 --port "${INTERNAL_API_PORT}" --proxy-headers --forwarded-allow-ips='*' &
API_PID=$!

cleanup() {
  echo "[replyflow] Shutting down services..."
  kill -TERM "${WEB_PID:-}" 2>/dev/null || true
  kill -TERM "${API_PID:-}" 2>/dev/null || true
  wait "${WEB_PID:-}" 2>/dev/null || true
  wait "${API_PID:-}" 2>/dev/null || true
}
trap cleanup TERM INT

# Wait for FastAPI health check before exposing Next.js proxy
echo "[replyflow] Waiting for FastAPI health check..."
READY=0
for i in $(seq 1 40); do
  if ! kill -0 "${API_PID}" 2>/dev/null; then
    echo "[replyflow] ERROR: FastAPI exited prematurely."
    exit 1
  fi
  if python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${INTERNAL_API_PORT}/api/health', timeout=2)" 2>/dev/null; then
    READY=1
    break
  fi
  sleep 0.5
done

if [ "${READY}" -ne 1 ]; then
  echo "[replyflow] ERROR: FastAPI did not become healthy in time."
  exit 1
fi
echo "[replyflow] FastAPI is healthy."

echo "[replyflow] Starting Next.js frontend on 0.0.0.0:${PUBLIC_PORT}..."
cd /app/frontend
node /app/frontend/node_modules/next/dist/bin/next start -H 0.0.0.0 -p "${PUBLIC_PORT}" &
WEB_PID=$!

# Monitor both processes; exit non-zero if either crashes so Railway restarts cleanly
while true; do
  if ! kill -0 "${API_PID}" 2>/dev/null; then
    echo "[replyflow] ERROR: FastAPI backend stopped unexpectedly."
    cleanup
    exit 1
  fi
  if ! kill -0 "${WEB_PID}" 2>/dev/null; then
    echo "[replyflow] ERROR: Next.js frontend stopped unexpectedly."
    cleanup
    exit 1
  fi
  sleep 2
done

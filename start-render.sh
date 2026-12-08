#!/bin/sh
set -e

echo "[PulseDesk] Starting FastAPI backend on 127.0.0.1:8000..."
uvicorn app.main:app --app-dir /app/backend --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!

echo "[PulseDesk] Starting Next.js web app on 127.0.0.1:3001..."
cd /app/web
node /app/web/node_modules/next/dist/bin/next start -H 127.0.0.1 -p 3001 &
WEB_PID=$!

cd /app
echo "[PulseDesk] Starting HTTP + WebSocket gateway on 0.0.0.0:${PORT:-10000}..."
exec node /app/render-gateway.mjs

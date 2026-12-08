# Stage 1: Build Next.js Frontend
FROM node:20-bookworm-slim AS web-builder
WORKDIR /app/web
COPY web/package.json web/package-lock.json* ./
RUN npm install
COPY web/ ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

# Stage 2: Unified Production Runtime (FastAPI + Next.js + HTTP/WS Gateway)
FROM python:3.12-slim-bookworm
WORKDIR /app

RUN apt-get update \
  && apt-get install -y --no-install-recommends libstdc++6 ca-certificates \
  && rm -rf /var/lib/apt/lists/*

# Copy Node 20 runtime from Stage 1
COPY --from=web-builder /usr/local/bin/node /usr/local/bin/node

# Install FastAPI dependencies
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

# Copy Backend & Built Web App
COPY backend/ /app/backend/
COPY --from=web-builder /app/web/package.json /app/web/package.json
COPY --from=web-builder /app/web/next.config.ts /app/web/next.config.ts
COPY --from=web-builder /app/web/public /app/web/public
COPY --from=web-builder /app/web/.next /app/web/.next
COPY --from=web-builder /app/web/node_modules /app/web/node_modules

COPY render-gateway.mjs /app/render-gateway.mjs
COPY start-render.sh /app/start-render.sh
RUN sed -i 's/\r$//' /app/start-render.sh && chmod +x /app/start-render.sh

ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1
ENV PORT=10000

EXPOSE 10000
CMD ["/app/start-render.sh"]

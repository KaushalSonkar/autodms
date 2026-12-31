# =============================================================================
# Single-Service Production Dockerfile (Next.js Frontend + FastAPI Backend)
# Perfect for Railway, Render, Fly.io, or any single-container PaaS.
#
# Architecture inside container:
#   Public :${PORT:-3000} -> Next.js (serves UI + proxies /api/* transparently)
#   Local  127.0.0.1:8000 -> FastAPI (runs Alembic migrations + background workers)
# =============================================================================

# --- Stage 1: Build Next.js frontend (Debian Bookworm glibc) ---
FROM node:22-bookworm-slim AS frontend-builder
WORKDIR /build/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
# Next.js rewrites evaluate BACKEND_URL at build time; FastAPI runs on localhost:8000 in-container
ENV BACKEND_URL=http://127.0.0.1:8000 \
    NEXT_TELEMETRY_DISABLED=1
RUN npm run build


# --- Stage 2: Combined runtime (Python 3.13 + Node 22 binary) ---
FROM python:3.13-slim-bookworm AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    BACKEND_URL=http://127.0.0.1:8000

# Install libstdc++6 required by Node.js 22 binary on Debian slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends libstdc++6 \
    && rm -rf /var/lib/apt/lists/*

# Copy Node.js 22 runtime binary from glibc Bookworm builder stage
COPY --from=frontend-builder /usr/local/bin/node /usr/local/bin/node

# Install backend Python dependencies
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

# Copy backend source & Alembic migrations
COPY backend/ /app/backend/

# Copy built Next.js frontend artifacts & runtime dependencies
COPY --from=frontend-builder /build/frontend/package.json /app/frontend/package.json
COPY --from=frontend-builder /build/frontend/next.config.ts /app/frontend/next.config.ts
COPY --from=frontend-builder /build/frontend/.next /app/frontend/.next
COPY --from=frontend-builder /build/frontend/node_modules /app/frontend/node_modules

# Copy supervisor startup script (strip CRLF in case repo was edited on Windows)
COPY start.sh /app/start.sh
RUN sed -i 's/\r$//' /app/start.sh && chmod +x /app/start.sh

EXPOSE 3000

CMD ["/app/start.sh"]

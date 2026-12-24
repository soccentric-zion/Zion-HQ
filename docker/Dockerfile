# syntax=docker/dockerfile:1
# ──────────────────────────────────────────────────────────────────────────────
# Zion-HQ — API + agent-gateway runtime image.
#
# Installs both Python services from source (the gateway depends on the api
# package). The same image serves either entrypoint; docker-compose selects
# the command per service.
#
# Production notes (fail-closed):
#   - ZIONHQ_ENV defaults to production here, and both services then refuse to
#     start on default secrets, plaintext or non-https URLs. See
#     api/app/config.py and agent-gateway/gateway/config.py.
#   - Build context = repo root.
# ──────────────────────────────────────────────────────────────────────────────
FROM python:3.12.16-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH=/venv/bin:$PATH
WORKDIR /app

FROM base AS build
# Needed by dependencies that have no wheel for this platform.
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential \
 && rm -rf /var/lib/apt/lists/*
RUN python -m venv /venv
COPY api/ ./api/
COPY agent-gateway/ ./agent-gateway/
RUN pip install -e ./api -e ./agent-gateway

FROM base
COPY --from=build /venv /venv
COPY --from=build /app /app
COPY alembic.ini ./
COPY migrations/ ./migrations/
COPY docker/init/hq_init.py ./
RUN useradd --system --uid 10001 --no-create-home zionhq
USER 10001

ENV ZIONHQ_ENV=production
# Default: start the REST/WebSocket API.
# Override with `python -m gateway.server` for the gRPC gateway.
EXPOSE 8000 50051
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

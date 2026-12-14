# syntax=docker/dockerfile:1
# One image: the engine (backend/) and the web UI it serves (frontend/, built here).
#   docker build -t syspilot-engine .
# deploy/docker/ holds a Compose stack around it, deploy/helm/ a chart for Kubernetes.

# Node 24: the version frontend/package-lock.json was written with (npm 10 of Node 22 rejects it).
FROM node:24-alpine AS ui
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim AS deps
COPY backend/requirements.txt /tmp/requirements.txt
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

FROM python:3.13-slim
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app/backend \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    USER=syspilot \
    HOME=/data \
    ENGINE_HOST=0.0.0.0 \
    ENGINE_PORT=8010 \
    ENGINE_DATA_DIR=/data \
    ENGINE_UI_DIR=/app/frontend/dist
# Fonts for the PDF of a report (without them it is drawn with the built-in fonts, in Western European characters only).
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
RUN groupadd --gid 10001 syspilot \
 && useradd --uid 10001 --gid 10001 --home-dir /data --no-create-home --shell /usr/sbin/nologin syspilot \
 && install -d -o 10001 -g 10001 -m 0700 /data
COPY --from=deps /opt/venv /opt/venv
COPY backend/engine /app/backend/engine
COPY backend/skills /app/backend/skills
COPY backend/config/inventory.example.yaml /app/backend/config/inventory.example.yaml
COPY --from=ui /src/frontend/dist /app/frontend/dist
COPY --chmod=0755 backend/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN python -m compileall -q /app/backend/engine \
 && printf '#!/bin/sh\nexec python -W ignore -m engine.cli "$@"\n' > /usr/local/bin/syspilot && chmod 0755 /usr/local/bin/syspilot
WORKDIR /app
USER 10001:10001
VOLUME /data
EXPOSE 8010
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=4 \
  CMD ["python", "-c", "import os,urllib.request as u; u.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('ENGINE_PORT','8010'), timeout=4)"]
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["serve"]

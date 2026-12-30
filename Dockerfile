FROM node:22-bookworm-slim AS web
WORKDIR /web
RUN npm install -g pnpm@12.11.2
COPY apps/web/package.json apps/web/pnpm-lock.yaml apps/web/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY apps/web/ ./
ENV NEXT_TELEMETRY_DISABLED=1 REPOATLAS_EXPORT=1 NEXT_PUBLIC_API_ORIGIN=""
RUN pnpm build

FROM python:3.14-slim-trixie

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /srv/repoatlas/apps/api

COPY apps/api/pyproject.toml apps/api/uv.lock ./

RUN uv sync --locked --no-dev --no-cache

RUN useradd --create-home --uid 10001 appuser

COPY apps/api/app ./app
COPY apps/api/alembic.ini ./
COPY apps/api/alembic ./alembic

COPY --from=web /web/out ./public
USER appuser

ENV PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt
EXPOSE 10000
CMD ["python", "-m", "app.release"]

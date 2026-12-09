# Azra SolarOps API image. Build context: repository root.
FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"
RUN pip install --no-cache-dir "uv>=0.11,<0.12"
# pg_dump/pg_restore for the nightly backup and restore drill (ADR 0019); same major version
# as the PostgreSQL 17 server.
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client-17 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
# Dependencies first for layer caching.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY apps/api ./apps/api
COPY services ./services
COPY migrations ./migrations
COPY alembic.ini ./
RUN uv sync --frozen --no-dev

ARG GIT_COMMIT=unknown
ENV GIT_COMMIT=${GIT_COMMIT}

RUN useradd --system --uid 10001 --no-create-home azra \
    && mkdir -p /data/files && chown azra /data/files
USER azra

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=2).status == 200 else 1)"]

# Apply migrations, then serve.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn azra_api.main:app --app-dir apps/api --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]

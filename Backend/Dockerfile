# TrustCheckout Backend — development image (Phase 1 skeleton)
FROM python:3.12-slim

WORKDIR /app

# Install dependencies first (better layer caching).
COPY pyproject.toml ./
RUN pip install --no-cache-dir -e .

COPY app ./app

# Alembic needs these at runtime: compose does NOT run migrations
# automatically, so the operator runs `alembic upgrade head` inside
# the backend container (see docs/phase4-local-dev.md). Added in
# Phase 4 — before this, the image had no migrations folder and
# `docker compose up` left the database without tables.
COPY alembic.ini ./
COPY migrations ./migrations

EXPOSE 8000

# Health endpoint is GET /health (see app/api/v1/health.py).
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=5)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml ./
RUN pip install --no-cache-dir -e .

# PDF export renders Vietnamese text with DejaVu Sans (see
# app/services/pdf_export.py); python:3.12-slim ships no fonts.
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Phase 5: Playwright browsers are NOT installed in the API image by
# default (they add ~200 MB and the API never launches a browser).
# Build the worker image with --build-arg INSTALL_PLAYWRIGHT_BROWSERS=true
# to include Chromium (``playwright install --with-deps`` also pulls
# the OS libraries Chromium needs on this slim image).
ARG INSTALL_PLAYWRIGHT_BROWSERS=false
RUN if [ "$INSTALL_PLAYWRIGHT_BROWSERS" = "true" ]; then \
      pip install --no-cache-dir playwright && \
      playwright install --with-deps chromium; \
    fi

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini

EXPOSE 8000

# The API waits for db/redis health in Compose; the healthcheck below is
# for the container itself.
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=2)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

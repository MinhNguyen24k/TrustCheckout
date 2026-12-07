# TrustCheckout MCP server image (Phase 12).
# Build context is the repository root (see Infra/docker-compose.yml
# or: docker build -f MCP/Dockerfile -t trustcheckout-mcp .).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv

COPY Backend/ ./Backend/
COPY MCP/ ./MCP/
RUN pip install --no-cache-dir -e ./Backend -e ./MCP

WORKDIR /srv/MCP

EXPOSE 8001

# Streamable HTTP: one access JWT per request (Authorization: Bearer).
# No MCP_ACCESS_TOKEN is baked in — the token comes from the caller.
CMD ["python", "-m", "server.main", "--transport", "streamable-http", "--host", "0.0.0.0", "--port", "8001"]

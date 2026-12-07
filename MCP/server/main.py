"""TrustCheckout MCP server entrypoint — Phase 12.

Usage (from the repository root, with the Backend venv active)::

    # stdio — the token of the user the server acts as:
    MCP_ACCESS_TOKEN=<access JWT from a login> \
    DATABASE_URL="sqlite+aiosqlite:////tmp/trustcheckout.db" \
        python -m server.main --transport stdio

    # streamable HTTP — one token per request, no startup token needed:
    DATABASE_URL="postgresql+psycopg_async://..." \
        python -m server.main --transport streamable-http --port 8001

Run it from ``MCP/`` so ``server`` is importable; ``main.py`` also
adds ``Backend/`` to ``sys.path`` so ``app.*`` imports work in a
plain checkout without installing the backend package.

Environment variables (see ``MCP/.env.example``):

- ``MCP_TRANSPORT`` — ``stdio`` (default) or ``streamable-http``.
- ``MCP_ACCESS_TOKEN`` — required for stdio; the access JWT the
  server acts as. Get one by logging in to the REST API and reading
  the ``tc_access`` cookie (or the Bearer token). The token expires
  after 15 minutes by default; restart the server with a fresh token.
- ``MCP_HTTP_HOST`` / ``MCP_HTTP_PORT`` — streamable-http bind
  address (default 127.0.0.1:8001).
- ``DATABASE_URL``, ``SECRET_KEY``, ``STORAGE_PATH`` — same as the
  Backend (see the root ``.env.example``).

The MCP server is an optional add-on: the REST API keeps working
when this process is not running, and this process never starts the
API itself.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

# Make ``app.*`` (Backend) importable from a plain checkout.
_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "Backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))
if str(Path(__file__).resolve().parent.parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import get_settings  # noqa: E402
from app.core.database import get_session_factory  # noqa: E402

from server.context import REQUEST_TOKEN, McpEnvironment, McpError, resolve_user  # noqa: E402
from server.mcp_app import build_server  # noqa: E402

logger = logging.getLogger("trustcheckout.mcp")


def _build_environment(transport: str) -> McpEnvironment:
    settings = get_settings()
    startup_token = None
    if transport == "stdio":
        startup_token = os.environ.get("MCP_ACCESS_TOKEN") or None
        if not startup_token:
            raise SystemExit(
                "MCP_ACCESS_TOKEN is required for the stdio transport: "
                "log in to the TrustCheckout API and pass the access JWT "
                "(tc_access cookie value). The server has no anonymous mode."
            )
    return McpEnvironment(
        settings=settings,
        session_factory=get_session_factory(settings),
        startup_token=startup_token,
    )


def _http_app(env: McpEnvironment):
    """Streamable-HTTP app with per-request auth.

    The middleware reads ``Authorization: Bearer <token>`` and stores
    the token in the ``REQUEST_TOKEN`` context variable, so every tool
    / resource / prompt call in that request is authenticated as the
    caller of that request. A request without a header gets no token
    and is rejected as unauthenticated by the handlers.
    """
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.requests import Request

    server = build_server(env)
    inner = server.streamable_http_app()

    class _AuthMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request: Request, call_next):
            header = request.headers.get("authorization", "")
            token = None
            if header.lower().startswith("bearer "):
                token = header[7:].strip() or None
            REQUEST_TOKEN.set(token)
            try:
                return await call_next(request)
            finally:
                REQUEST_TOKEN.set(None)

    # The SDK app is itself a Starlette app; attach the middleware
    # before the first request so the stack is built with it.
    inner.add_middleware(_AuthMiddleware)
    return inner


def main() -> None:
    parser = argparse.ArgumentParser(description="TrustCheckout MCP server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default=os.environ.get("MCP_TRANSPORT", "stdio"),
        help="MCP transport (default: stdio, or $MCP_TRANSPORT)",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("MCP_HTTP_HOST", "127.0.0.1"),
        help="streamable-http bind host (default 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("MCP_HTTP_PORT", "8001")),
        help="streamable-http bind port (default 8001)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    env = _build_environment(args.transport)
    if args.transport == "stdio":
        # Fail fast on a bad token instead of failing on the first
        # tool call, when the client may already be mid-conversation.
        async def _validate_startup_token() -> None:
            async with env.session_factory() as db:
                user = await resolve_user(db, env.settings, env.startup_token)
                logger.info("MCP server authenticated as %s (%s)", user.email, user.id)

        try:
            asyncio.run(_validate_startup_token())
        except McpError as exc:
            raise SystemExit(f"MCP_ACCESS_TOKEN is not valid: {exc.message}") from exc
    server = build_server(env)
    logger.info("TrustCheckout MCP server starting (transport=%s)", args.transport)

    if args.transport == "stdio":
        asyncio.run(server.run_stdio_async())
    else:
        import uvicorn

        app = _http_app(env)
        uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()

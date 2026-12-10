"""FastAPI application factory.

Phase 2 endpoints: /health (liveness), /api/v1/health (readiness),
/api/v1/auth/*, /api/v1/organizations/*,
/api/v1/organizations/{org_id}/overview (Phase 3),
/api/v1/organizations/{org_id}/websites/*,
/api/v1/organizations/{org_id}/imports/* and /datasets/* (Phase 4),
/api/v1/organizations/{org_id}/websites/{website_id}/audits/* (Phase 5),
/findings/* (Phase 6) and /journey/* (Phase 7) and
/process-mining/* (Phase 8) and /risk/* (Phase 9) and
/recommendations/* (Phase 10).
Audit, dark patterns, journey analytics, process mining, risk
assessment and recommendations are implemented; billing and MCP are
Phase 10+.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router as v1_router
from app.core.config import get_settings
from app.core.errors import UnhandledErrorMiddleware, register_error_handlers
from app.core.event_loop import ensure_windows_proactor_loop
from app.core.logging import configure_logging

# 2026-12-05: on Windows the runtime can end up with a
# SelectorEventLoop, which cannot start Playwright's driver
# subprocess (NotImplementedError). Set the Proactor policy here,
# at import time — uvicorn imports this module before creating
# its event loop. No-op on Linux.
ensure_windows_proactor_loop()

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: platform-admin bootstrap from
    ``PLATFORM_ADMIN_EMAILS`` (deploy path — the CLI needs a shell).
    It never fails startup: with no emails configured it is a
    no-op, and any database error is logged and swallowed so the
    API still comes up (the admin can be promoted later via the
    CLI or the API)."""
    # 2026-12-05: proves which event loop the server runs on —
    # audit needs ProactorEventLoop on Windows (Playwright driver
    # subprocess); a SelectorEventLoop here means the policy fix
    # did not take effect.
    logger.info("Event loop: %s", type(asyncio.get_running_loop()).__name__)
    settings = get_settings()
    emails = settings.platform_admin_email_list()
    if emails:
        try:
            from app.core.database import get_session_factory
            from app.services import admin_service

            factory = get_session_factory(settings)
            async with factory() as session:
                promoted = await admin_service.promote_bootstrap_admins(session, emails)
            if promoted:
                logger.info("PLATFORM_ADMIN_EMAILS promoted: %s", ", ".join(promoted))
        except Exception as exc:  # noqa: BLE001 — startup must not die here
            logger.warning("PLATFORM_ADMIN_EMAILS bootstrap failed: %s", exc)
    yield


class TrackingIngestCorsMiddleware:
    """CORS for the public tracking ingest (batch 26.44).

    The snippet runs on the customer's own website, so
    ``POST /api/v1/tracking/events`` must accept cross-origin
    browser calls from any shop domain — the global CORS policy
    (frontend origins only, credentials allowed) would block the
    preflight. This middleware handles only that one path: it
    answers the preflight and echoes the Origin on the response.
    No credentials are involved; authentication is the
    ``X-TrustCheckout-Key`` header, and the service additionally
    checks the Origin/Referer/page_url host against the
    website's verified domain.
    """

    PATH = "/api/v1/tracking/events"

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("path") != self.PATH:
            await self.app(scope, receive, send)
            return
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        origin = headers.get(b"origin", b"*")
        cors_headers = [
            (b"access-control-allow-origin", origin),
            (b"access-control-allow-methods", b"POST, OPTIONS"),
            (
                b"access-control-allow-headers",
                b"Content-Type, X-TrustCheckout-Key",
            ),
            (b"access-control-max-age", b"86400"),
            (b"vary", b"Origin"),
        ]
        if scope.get("method") == "OPTIONS":
            await send(
                {
                    "type": "http.response.start",
                    "status": 204,
                    "headers": cors_headers,
                }
            )
            await send({"type": "http.response.body", "body": b""})
            return

        async def send_with_cors(message):
            if message["type"] == "http.response.start":
                message = {
                    **message,
                    "headers": list(message.get("headers", [])) + cors_headers,
                }
            await send(message)

        await self.app(scope, receive, send_with_cors)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(title=settings.app_name, version="0.10.0", lifespan=lifespan)

    # UnhandledErrorMiddleware goes first: added-first is innermost
    # among user middleware, so it sits *inside* CORSMiddleware and its
    # JSON 500s carry Access-Control-Allow-Origin (see errors.py).
    app.add_middleware(UnhandledErrorMiddleware)
    # CORS from env. Production forbids "*" (enforced in Settings).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["*"],
    )
    # Added last = outermost, so tracking preflights are answered
    # before the credentialed frontend CORS policy sees them.
    app.add_middleware(TrackingIngestCorsMiddleware)
    register_error_handlers(app)

    @app.get("/health")
    async def health():
        """Liveness: 200 while the process is up, regardless of dependencies."""
        return {"status": "ok", "service": "trustcheckout-api"}

    app.include_router(v1_router, prefix="/api/v1")
    logger.info("TrustCheckout API starting (env=%s)", settings.env)
    return app


app = create_app()

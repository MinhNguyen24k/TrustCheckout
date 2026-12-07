"""MCP request context — Phase 12.

Authentication model (master prompt §5.4, Phase 0 §MCP):
- The MCP caller authenticates with a TrustCheckout **access JWT** — the
  same token the REST API issues on login (``tc_access`` cookie or
  ``Authorization: Bearer <token>``). The token is resolved with the
  Backend's own ``decode_access_token``; no separate MCP credential
  store exists, so revoking a session (logout / logout-all) revokes
  MCP access too.
- stdio transport: the token comes from ``MCP_ACCESS_TOKEN`` at server
  start and is bound to that one user for the server's lifetime.
- streamable-http transport: the token comes from the per-request
  ``Authorization: Bearer <token>`` header, read by the middleware in
  ``main.py`` and stored in the ``REQUEST_TOKEN`` context variable.
  A request with no (or an invalid) token is rejected before any tool
  runs — there is no anonymous mode.
- Every tool / resource / prompt then checks **organization
  membership** with the Backend's ``get_membership`` (non-members get
  ``not_found``, so an org's existence is never leaked) and, for the
  one write tool, the caller's role permission. MCP never bypasses
  the Backend service layer or its authorization.
"""

from __future__ import annotations

import logging
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field

from app.core.config import Settings
from app.core.deps import get_membership
from app.core.security import decode_access_token
from app.models.identity import OrganizationMember, User
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger("trustcheckout.mcp")

# Per-request access token, set by the HTTP auth middleware (main.py).
# stdio transport has no per-request token and uses the startup token.
REQUEST_TOKEN: ContextVar[str | None] = ContextVar("tc_mcp_request_token", default=None)


class McpError(Exception):
    """An error a tool / resource / prompt may raise.

    ``code`` is a stable machine-readable string (``unauthenticated``,
    ``forbidden``, ``not_found``, ``validation``, ``conflict``,
    ``approval_required``); ``status`` is the HTTP status the same
    condition has in the REST API, so the mapping stays consistent.
    The MCP layer surfaces the message as a tool error; no stack
    trace, token or secret is ever included.
    """

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def http_error_to_mcp(exc: HTTPException) -> McpError:
    """Map a Backend HTTPException to the equivalent McpError."""
    status = exc.status_code
    code = {
        400: "validation",
        401: "unauthenticated",
        403: "forbidden",
        404: "not_found",
        409: "conflict",
        422: "validation",
    }.get(status, "error")
    detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
    return McpError(code, detail, status=status)


@dataclass
class McpEnvironment:
    """Everything the MCP server needs, built once at startup."""

    settings: Settings
    session_factory: async_sessionmaker[AsyncSession]
    startup_token: str | None = None


@dataclass
class McpContext:
    """One authenticated MCP call: the resolved user plus the
    environment. Handlers open their own DB session from the
    factory; the user row was resolved in that same session's
    transaction scope, so membership checks see live data."""

    settings: Settings
    session_factory: async_sessionmaker[AsyncSession]
    user: User
    token_source: str  # "startup" (stdio) or "request" (HTTP header)

    async def open_session(self) -> AsyncSession:
        return self.session_factory()

    async def require_membership(
        self, db: AsyncSession, organization_id: uuid.UUID
    ) -> OrganizationMember:
        """The caller's membership in the org, or McpError(not_found)
        for a non-member — the same 404 as the REST API."""
        try:
            return await get_membership(organization_id, self.user, db)
        except HTTPException as exc:
            raise http_error_to_mcp(exc) from exc

    async def require_permission(
        self, db: AsyncSession, organization_id: uuid.UUID, permission: str
    ) -> OrganizationMember:
        member = await self.require_membership(db, organization_id)
        if not member.has_permission(permission):
            raise McpError(
                "forbidden",
                f"Role {member.role.value} may not perform this action",
                status=403,
            )
        return member


async def resolve_user(db: AsyncSession, settings: Settings, token: str | None) -> User:
    """Resolve an access JWT to a verified, active user."""
    if not token:
        raise McpError(
            "unauthenticated",
            "A TrustCheckout access token is required (MCP_ACCESS_TOKEN "
            "for stdio, or Authorization: Bearer <token> for HTTP)",
            status=401,
        )
    user_id = decode_access_token(settings, token)
    if user_id is None:
        raise McpError("unauthenticated", "Invalid or expired access token", status=401)
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise McpError("unauthenticated", "Account not found or inactive", status=401)
    if not user.is_verified:
        raise McpError("forbidden", "Email address is not verified", status=403)
    return user


async def build_context(env: McpEnvironment) -> McpContext:
    """Build the context for one tool / resource / prompt call from
    the request token (HTTP) or the startup token (stdio)."""
    request_token = REQUEST_TOKEN.get()
    token = request_token if request_token is not None else env.startup_token
    source = "request" if request_token is not None else "startup"
    async with env.session_factory() as db:
        user = await resolve_user(db, env.settings, token)
    return McpContext(
        settings=env.settings,
        session_factory=env.session_factory,
        user=user,
        token_source=source,
    )


def log_tool_call(
    *,
    tool: str,
    user_id: uuid.UUID | None,
    organization_id: str | None,
    arguments: dict,
    duration_ms: float,
    outcome: str,
) -> None:
    """One structured log line per tool execution (master prompt §5.4:
    record tool execution logs). Arguments are logged, but a value
    whose key looks like a secret is redacted first."""
    safe_args = {
        key: ("***" if "token" in key.lower() or "secret" in key.lower() else value)
        for key, value in arguments.items()
    }
    logger.info(
        "mcp.tool_call tool=%s user_id=%s organization_id=%s args=%s duration_ms=%.1f outcome=%s",
        tool,
        str(user_id) if user_id else None,
        organization_id,
        safe_args,
        duration_ms,
        outcome,
    )


@dataclass
class ToolTimer:
    """Small helper so every tool handler logs the same line."""

    tool: str
    user_id: uuid.UUID | None = None
    organization_id: str | None = None
    arguments: dict = field(default_factory=dict)
    _started: float = field(default=0.0, init=False)

    def __enter__(self) -> ToolTimer:
        self._started = time.monotonic()
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        outcome = "error" if exc is not None else "ok"
        log_tool_call(
            tool=self.tool,
            user_id=self.user_id,
            organization_id=self.organization_id,
            arguments=self.arguments,
            duration_ms=(time.monotonic() - self._started) * 1000,
            outcome=outcome,
        )
        return False

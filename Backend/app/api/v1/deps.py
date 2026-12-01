"""Shared API dependencies (Phase 2).

- ``get_db``: one SQLAlchemy session per request (re-exported from
  app/core/database.py so routers import from one place).
- ``get_current_user``: reads the access token from the ``tc_access``
  HttpOnly cookie first, then from ``Authorization: Bearer <token>``
  (for API/test clients). Raises 401 (AppError) when missing/invalid.
- ``require_org_member`` / ``require_org_role``: tenant + role
  checks for organization-scoped routes. Non-members get 404;
  members without the role get 403.
"""

import uuid
from collections.abc import Callable

from fastapi import Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db as _get_db
from app.core.exceptions import not_found, unauthorized
from app.models.organization import OrganizationMember
from app.models.user import User
from app.repositories.organization import OrganizationMemberRepository
from app.repositories.user import UserRepository
from app.security.permissions import Role
from app.security.tokens import decode_access_token

settings = get_settings()

ACCESS_COOKIE = "tc_access"
REFRESH_COOKIE = "tc_refresh"

get_db = _get_db


def _extract_access_token(request: Request) -> str | None:
    token = request.cookies.get(ACCESS_COOKIE)
    if token:
        return token
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return None


def get_current_user(
    request: Request, db: Session = Depends(get_db)
) -> User:
    token = _extract_access_token(request)
    if not token:
        raise unauthorized("Authentication required")
    try:
        user_id = decode_access_token(token)
    except ValueError as exc:
        raise unauthorized("Invalid or expired access token") from exc
    user = UserRepository(db).get_by_id(user_id)
    if user is None or not user.is_active:
        raise unauthorized("Invalid or expired access token")
    return user


def require_org_member(
    org_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> OrganizationMember:
    """Membership of ``org_id`` for the current user, else 404."""
    member = OrganizationMemberRepository(db).get(org_id, user.id)
    if member is None:
        raise not_found("Organization not found")
    return member


def require_org_role(*allowed: Role) -> Callable[..., OrganizationMember]:
    """Dependency factory: membership + role check for org routes."""

    def _dependency(
        org_id: uuid.UUID,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user),
    ) -> OrganizationMember:
        member = require_org_member(org_id, db=db, user=user)
        from app.security.permissions import require_role

        require_role(Role(member.role), *allowed)
        return member

    return _dependency


# --- Auth cookies --------------------------------------------------------


def set_auth_cookies(response: Response, *, access_token: str, refresh_token: str) -> None:
    """Set the HttpOnly auth cookies. ``secure`` is on in production
    only, so plain-http local development keeps working."""
    common = {
        "httponly": True,
        "secure": settings.is_production,
        "samesite": "lax",
        "path": "/",
    }
    response.set_cookie(
        ACCESS_COOKIE, access_token,
        max_age=settings.access_token_expire_minutes * 60, **common,
    )
    response.set_cookie(
        REFRESH_COOKIE, refresh_token,
        max_age=settings.refresh_token_expire_days * 24 * 3600, **common,
    )


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/")

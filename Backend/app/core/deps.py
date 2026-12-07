"""Request-scoped dependencies: current user, verified user, organization
membership and role checks.

Auth is cookie-first: the access JWT lives in the HttpOnly ``tc_access``
cookie (Phase 0 recommendation — the token is never exposed to
JavaScript). A Bearer token is also accepted for non-browser clients.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Cookie, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.security import ACCESS_COOKIE, decode_access_token
from app.models.identity import Organization, OrganizationMember, User


def _unauthenticated(detail: str = "Authentication required") -> HTTPException:
    return HTTPException(status_code=401, detail=detail)


async def get_current_user(
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db)],
    access_cookie: Annotated[str | None, Cookie(alias=ACCESS_COOKIE)] = None,
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    token = access_cookie
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token:
        raise _unauthenticated()
    user_id = decode_access_token(settings, token)
    if user_id is None:
        raise _unauthenticated("Invalid or expired access token")
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise _unauthenticated("Account not found or inactive")
    return user


async def get_current_verified_user(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Workflow 1: email must be verified before the user can do anything
    that touches an organization (create org, manage websites)."""
    if not user.is_verified:
        raise HTTPException(status_code=403, detail="Email address is not verified")
    return user


async def require_platform_admin(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Platform superadmin gate (admin panel, /api/v1/admin).

    This is SEPARATE from the per-organization roles
    (Owner/Admin/Analyst/Viewer): an org Owner or org Admin is NOT
    a platform admin. Every admin endpoint depends on this, so a
    non-admin gets 403 before any handler code runs. The frontend
    hides the /admin section for non-admins, but that is only
    cosmetic — this check is the enforcement.
    """
    if not user.is_platform_admin:
        raise HTTPException(status_code=403, detail="Platform admin access required")
    return user


async def get_membership(
    org_id: uuid.UUID,
    user: User,
    db: AsyncSession,
) -> OrganizationMember:
    """Return the caller's membership, or 404. Returning 404 (not 403)
    for a non-member hides whether the organization exists at all."""
    result = await db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == user.id,
        )
    )
    member = result.scalar_one_or_none()
    if member is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return member


async def require_org_member(
    org_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_verified_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> tuple[Organization, OrganizationMember]:
    org = await db.get(Organization, org_id)
    if org is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    member = await get_membership(org_id, user, db)
    return org, member


def require_permission(permission: str):
    """Dependency factory: the caller must hold ``permission`` in this org."""

    async def _check(
        org_and_member: Annotated[
            tuple[Organization, OrganizationMember], Depends(require_org_member)
        ],
    ) -> tuple[Organization, OrganizationMember]:
        _, member = org_and_member
        if not member.has_permission(permission):
            raise HTTPException(
                status_code=403, detail=f"Role {member.role.value} may not perform this action"
            )
        return org_and_member

    return _check


# Backwards-compatible name used by some routers.
require_org = require_org_member


def org_member_response(member: OrganizationMember, user: User) -> dict:
    return {
        "user_id": str(member.user_id),
        "email": user.email,
        "name": user.name,
        "role": member.role.value,
        "joined_at": member.created_at.isoformat() if member.created_at else None,
    }

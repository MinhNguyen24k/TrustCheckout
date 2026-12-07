"""Organization settings — Phase 11, Workflow 11.

One settings row per organization. Reading settings never creates
a row: when none exists the caller gets the documented defaults.
Updating upserts the row (Owner / Admin only, via the ``org.update``
permission checked in the router). All three notification
preferences send a real email when SMTP is configured (see
``app.services.email_service``): ``audit_completed`` when an audit
finishes, ``risk_computed`` when a risk score is computed,
``recommendation_approved`` when a recommendation moves into
Approved. Each mail goes to every member of the org, in the org's
``default_language``.

Also answers the "what is missing in user management?" question:
Phase 2 already provides list / add / change-role / remove members,
so this phase adds no duplicate member endpoints. What was missing
was a way to see the roles and what each role may do — the
``roles`` listing below returns the real permission map from
``app.models.identity.ROLE_PERMISSIONS``, not a hand-written copy.
"""

from __future__ import annotations

import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import ROLE_PERMISSIONS, Role
from app.models.reports import OrganizationSettings
from app.services import activity_log_service

DEFAULTS: dict = {
    "timezone": "Asia/Ho_Chi_Minh",
    "session_timeout_minutes": 30,
    "default_language": "vi",
    "notify_audit_completed": False,
    "notify_risk_computed": False,
    "notify_recommendation_approved": False,
}

LANGUAGES: frozenset[str] = frozenset({"vi", "en"})


def validate_timezone(timezone: str) -> None:
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"Unknown timezone: {timezone!r}") from exc


def settings_response(settings: OrganizationSettings | None, organization_id: uuid.UUID) -> dict:
    values = dict(DEFAULTS)
    if settings is not None:
        values.update(
            {
                "timezone": settings.timezone,
                "session_timeout_minutes": settings.session_timeout_minutes,
                "default_language": settings.default_language,
                "notify_audit_completed": settings.notify_audit_completed,
                "notify_risk_computed": settings.notify_risk_computed,
                "notify_recommendation_approved": settings.notify_recommendation_approved,
            }
        )
    return {
        "organization_id": str(organization_id),
        "timezone": values["timezone"],
        "session_timeout_minutes": values["session_timeout_minutes"],
        "default_language": values["default_language"],
        "notifications": {
            "audit_completed": values["notify_audit_completed"],
            "risk_computed": values["notify_risk_computed"],
            "recommendation_approved": values["notify_recommendation_approved"],
        },
        "notifications_sent_by_email": {
            "audit_completed": True,
            "risk_computed": True,
            "recommendation_approved": True,
        },
        "updated_at": (
            settings.updated_at.isoformat()
            if settings is not None and settings.updated_at
            else None
        ),
    }


async def get_settings_row(
    db: AsyncSession, organization_id: uuid.UUID
) -> OrganizationSettings | None:
    row = await db.execute(
        select(OrganizationSettings).where(OrganizationSettings.organization_id == organization_id)
    )
    return row.scalar_one_or_none()


async def update_settings(
    db: AsyncSession,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID | None,
    timezone: str | None,
    session_timeout_minutes: int | None,
    default_language: str | None,
    notify_audit_completed: bool | None,
    notify_risk_computed: bool | None,
    notify_recommendation_approved: bool | None,
) -> OrganizationSettings:
    """Upsert the settings row. Every field is optional; only the
    fields the caller supplied are changed. Nothing is updated when
    the caller supplies nothing (422)."""
    supplied = {
        "timezone": timezone,
        "session_timeout_minutes": session_timeout_minutes,
        "default_language": default_language,
        "notify_audit_completed": notify_audit_completed,
        "notify_risk_computed": notify_risk_computed,
        "notify_recommendation_approved": notify_recommendation_approved,
    }
    if all(value is None for value in supplied.values()):
        raise HTTPException(status_code=422, detail="Nothing to update")
    if timezone is not None:
        validate_timezone(timezone)
    if session_timeout_minutes is not None and not 1 <= session_timeout_minutes <= 1440:
        raise HTTPException(
            status_code=422,
            detail="session_timeout_minutes must be between 1 and 1440",
        )
    if default_language is not None and default_language not in LANGUAGES:
        raise HTTPException(status_code=422, detail="default_language must be 'vi' or 'en'")
    settings = await get_settings_row(db, organization_id)
    if settings is None:
        settings = OrganizationSettings(organization_id=organization_id)
        db.add(settings)
    changed: dict = {}
    for field, value in supplied.items():
        if value is not None:
            setattr(settings, field, value)
            changed[field] = value
    activity_log_service.record(
        db,
        organization_id,
        actor_id,
        activity_log_service.ACTION_SETTINGS_UPDATED,
        "organization_settings",
        None,
        {"changed": changed},
    )
    await db.commit()
    await db.refresh(settings)
    return settings


async def org_session_timeout(db: AsyncSession, organization_id: uuid.UUID) -> int | None:
    """The org's saved journey session gap (minutes), or None when
    the org never saved settings. Callers fall back to their own
    default — this helper only reads the row, it never invents a
    value."""
    row = await get_settings_row(db, organization_id)
    return row.session_timeout_minutes if row is not None else None


def roles_response() -> dict:
    """The real role → permission map, in a stable order.

    Analyst is intentionally left out: it is deprecated and no
    longer assignable (see ``app.models.identity.Role``) — existing
    analyst memberships keep their permissions, but the role can no
    longer be granted, so it does not belong in the assignable list.
    """
    return {
        "roles": [
            {
                "role": role.value,
                "permissions": sorted(ROLE_PERMISSIONS[role]),
            }
            for role in Role
            if role != Role.ANALYST
        ],
        "note": (
            "Permissions are enforced by the API on every route; "
            "this listing documents what each role may do. Analyst "
            "is deprecated and no longer assignable."
        ),
    }

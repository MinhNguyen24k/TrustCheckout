"""Settings, roles and activity log API — Phase 11, Workflow 11.

- GET   /organizations/{org_id}/settings — organization settings
  (defaults when none were ever saved). Any member may read.
- PATCH /organizations/{org_id}/settings — update settings
  (Owner / Admin, via ``org.update``). Upserts the settings row.
- GET   /organizations/{org_id}/roles — the roles and the real
  permission map (any member may read). User management itself
  (list / add / change role / remove members) already exists in
  Phase 2 under /organizations/{org_id}/members — it is not
  duplicated here.
- GET   /organizations/{org_id}/activity-log — append-only log of
  key actions, newest first, filtered by ``action`` /
  ``entity_type`` / ``actor_id`` / ``start`` / ``end``. Any member
  may read.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import require_org_member, require_permission
from app.schemas.pagination import page_params, paginate
from app.schemas.settings import (
    ActivityLogListResponse,
    ActivityLogResponse,
    RolesResponse,
    SettingsResponse,
    UpdateSettingsRequest,
)
from app.services import activity_log_service, settings_service

router = APIRouter(prefix="/organizations/{org_id}", tags=["settings"])


@router.get("/settings", response_model=SettingsResponse)
async def get_settings(
    org_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_org_member)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    settings = await settings_service.get_settings_row(db, org.id)
    return SettingsResponse(**settings_service.settings_response(settings, org.id))


@router.patch("/settings", response_model=SettingsResponse)
async def update_settings(
    body: UpdateSettingsRequest,
    org_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("org.update"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, member = org_and_member
    notifications = body.notifications
    settings = await settings_service.update_settings(
        db,
        org.id,
        actor_id=member.user_id,
        timezone=body.timezone,
        session_timeout_minutes=body.session_timeout_minutes,
        default_language=body.default_language,
        notify_audit_completed=notifications.audit_completed if notifications else None,
        notify_risk_computed=notifications.risk_computed if notifications else None,
        notify_recommendation_approved=(
            notifications.recommendation_approved if notifications else None
        ),
    )
    return SettingsResponse(**settings_service.settings_response(settings, org.id))


@router.get("/roles", response_model=RolesResponse)
async def list_roles(
    org_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_org_member)],
):
    return RolesResponse(**settings_service.roles_response())


@router.get("/activity-log", response_model=ActivityLogListResponse)
async def list_activity_log(
    org_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("activity_log.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    action: Annotated[str | None, Query()] = None,
    entity_type: Annotated[str | None, Query()] = None,
    actor_id: Annotated[uuid.UUID | None, Query()] = None,
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
):
    org, _ = org_and_member
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start must not be after end")
    page, page_size = pagination
    entries, total = await activity_log_service.list_entries(
        db, org.id, page, page_size, action, entity_type, actor_id, start, end
    )
    enriched = await activity_log_service.enrich_entries(db, entries)
    return paginate(
        [ActivityLogResponse(**e) for e in enriched],
        total,
        page,
        page_size,
    )

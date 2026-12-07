"""Customer Journey Analytics API — Phase 7, Workflow 6.

Read-only routes, organization-scoped and role-checked
(``journey.read`` — every role, including Viewer).

- GET .../websites/{website_id}/journey/funnel — the ordered checkout
  funnel over the website's datasets (optionally one dataset, and a
  date range).
- GET .../websites/{website_id}/journey/sessions — the paginated
  sessions the funnel was computed from, newest first.
- GET .../datasets/{dataset_id}/journey/funnel and
  GET .../datasets/{dataset_id}/journey/sessions — the same
  computation scoped to one dataset (the website is the dataset's).

Session gap (``session_timeout_minutes``): an explicit query value
wins; otherwise the org's saved setting is used; otherwise the
global default (``settings.journey_session_timeout_minutes``,
30 min). The gap only decides when two events belong to different
sessions — it never touches login/session behaviour.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import require_permission
from app.schemas.journey import JourneyFunnelResponse, JourneySessionResponse
from app.schemas.pagination import page_params, paginate
from app.services import data_service, journey_service, settings_service

router = APIRouter(prefix="/organizations/{org_id}", tags=["journey"])


async def _timeout(
    db: AsyncSession,
    org_id: uuid.UUID,
    settings: Settings,
    session_timeout_minutes: int | None,
) -> int:
    """Session-gap fallback chain (batch #14): an explicit query
    value wins, then the org's saved setting, then the global
    default. Journey-only — login sessions are untouched."""
    if session_timeout_minutes is not None:
        return session_timeout_minutes
    org_timeout = await settings_service.org_session_timeout(db, org_id)
    if org_timeout is not None:
        return org_timeout
    return settings.journey_session_timeout_minutes


@router.get(
    "/websites/{website_id}/journey/funnel",
    response_model=JourneyFunnelResponse,
)
async def get_funnel(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("journey.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    dataset_id: Annotated[uuid.UUID | None, Query()] = None,
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: Annotated[int | None, Query(ge=1, le=1440)] = None,
):
    org, _ = org_and_member
    return await journey_service.compute_journey(
        db,
        org.id,
        website_id,
        dataset_id,
        start,
        end,
        await _timeout(db, org.id, settings, session_timeout_minutes),
    )


@router.get("/websites/{website_id}/journey/sessions", response_model=dict)
async def list_sessions(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("journey.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    dataset_id: Annotated[uuid.UUID | None, Query()] = None,
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: Annotated[int | None, Query(ge=1, le=1440)] = None,
):
    org, _ = org_and_member
    page, page_size = pagination
    rows, total, funnel = await journey_service.list_sessions(
        db,
        org.id,
        website_id,
        dataset_id,
        start,
        end,
        await _timeout(db, org.id, settings, session_timeout_minutes),
        page,
        page_size,
    )
    body = paginate(
        [JourneySessionResponse(**journey_service.session_response(s)) for s in rows],
        total,
        page,
        page_size,
    )
    body["funnel"] = funnel
    return body


@router.get(
    "/datasets/{dataset_id}/journey/funnel",
    response_model=JourneyFunnelResponse,
)
async def get_dataset_funnel(
    org_id: uuid.UUID,
    dataset_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("journey.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: Annotated[int | None, Query(ge=1, le=1440)] = None,
):
    org, _ = org_and_member
    dataset = await data_service.get_dataset(db, org.id, dataset_id)
    return await journey_service.compute_journey(
        db,
        org.id,
        dataset.website_id,
        dataset.id,
        start,
        end,
        await _timeout(db, org.id, settings, session_timeout_minutes),
    )


@router.get("/datasets/{dataset_id}/journey/sessions", response_model=dict)
async def list_dataset_sessions(
    org_id: uuid.UUID,
    dataset_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("journey.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    session_timeout_minutes: Annotated[int | None, Query(ge=1, le=1440)] = None,
):
    org, _ = org_and_member
    page, page_size = pagination
    dataset = await data_service.get_dataset(db, org.id, dataset_id)
    rows, total, funnel = await journey_service.list_sessions(
        db,
        org.id,
        dataset.website_id,
        dataset.id,
        start,
        end,
        await _timeout(db, org.id, settings, session_timeout_minutes),
        page,
        page_size,
    )
    body = paginate(
        [JourneySessionResponse(**journey_service.session_response(s)) for s in rows],
        total,
        page,
        page_size,
    )
    body["funnel"] = funnel
    return body

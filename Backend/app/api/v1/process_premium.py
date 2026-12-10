"""Process Mining premium API (batch 26.44).

NEW features gated by the ``plans.process_mining_premium_enabled``
switch — the existing mining views in ``process_mining.py`` stay
available on every plan. Base path:
``/organizations/{org_id}/websites/{website_id}/process-mining/premium``

Permissions: reads need ``process_mining.read`` (every role);
alert evaluation and remediation need ``process_mining.manage``
(Owner/Admin/Analyst); tracking-key and step-configuration
writes need ``org.update`` (Owner/Admin). Calls while the
switch is off return 403 from the service gate.

The public ingest ``POST /tracking/events`` is authenticated by
the ``X-TrustCheckout-Key`` header instead of a user session.
"""

from __future__ import annotations

import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import get_current_verified_user, require_permission
from app.models.identity import User
from app.schemas.process_premium import (
    AlertsEvaluateResponse,
    AlertsListResponse,
    DarkPatternImpactResponse,
    JourneySegmentsResponse,
    PremiumOverviewResponse,
    ProcessComparisonResponse,
    RemediationRequest,
    RemediationResponse,
    SimulationRequest,
    SimulationResponse,
    StepConfigsResponse,
    StepConfigsUpdateRequest,
    TrackingIngestRequest,
    TrackingIngestResponse,
    TrackingKeyCreateResponse,
    TrackingKeyRevokeResponse,
)
from app.services import email_service, process_premium_service

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/organizations/{org_id}/websites/{website_id}/process-mining/premium",
    tags=["process-mining-premium"],
)
tracking_router = APIRouter(prefix="/tracking", tags=["tracking"])


@router.get("/overview", response_model=PremiumOverviewResponse)
async def get_premium_overview(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    return await process_premium_service.premium_overview(db, org.id, website_id)


@router.post("/tracking-key", response_model=TrackingKeyCreateResponse, status_code=201)
async def create_tracking_key(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    request: Request,
    org_and_member: Annotated[tuple, Depends(require_permission("org.update"))],
    user: Annotated[User, Depends(get_current_verified_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    endpoint = str(request.base_url).rstrip("/") + "/api/v1/tracking/events"
    return await process_premium_service.create_tracking_key(
        db, org.id, website_id, user.id, endpoint
    )


@router.delete("/tracking-key", response_model=TrackingKeyRevokeResponse)
async def revoke_tracking_key(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("org.update"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    return await process_premium_service.revoke_tracking_key(db, org.id, website_id)


@tracking_router.post("/events", response_model=TrackingIngestResponse)
async def ingest_tracking_events(
    body: TrackingIngestRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    x_trustcheckout_key: Annotated[str | None, Header()] = None,
):
    return await process_premium_service.ingest_tracking_events(
        db,
        x_trustcheckout_key,
        body.events,
        origin=request.headers.get("origin"),
        referer=request.headers.get("referer"),
        page_snapshot=body.page_snapshot,
    )


@router.post("/alerts/evaluate", response_model=AlertsEvaluateResponse)
async def evaluate_alerts(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    return await process_premium_service.evaluate_alerts(db, org.id, website_id)


@router.get("/alerts", response_model=AlertsListResponse)
async def list_alerts(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    return await process_premium_service.list_alerts(db, org.id, website_id)


@router.put("/step-configs", response_model=StepConfigsResponse)
async def replace_step_configs(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    body: StepConfigsUpdateRequest,
    org_and_member: Annotated[tuple, Depends(require_permission("org.update"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    return await process_premium_service.replace_step_configs(
        db, org.id, website_id, body.step_configs
    )


@router.get("/journey-segments", response_model=JourneySegmentsResponse)
async def journey_segments(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dropped_limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    org, _ = org_and_member
    return await process_premium_service.journey_segments(db, org.id, website_id, dropped_limit)


@router.post("/simulation", response_model=SimulationResponse)
async def simulation(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    body: SimulationRequest,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    return await process_premium_service.simulate(
        db,
        org.id,
        website_id,
        body.from_activity,
        body.to_activity,
        body.wait_reduction_percent,
        body.remove_repeats,
    )


@router.post("/remediation", response_model=RemediationResponse, status_code=201)
async def remediation(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    body: RemediationRequest,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.manage"))],
    user: Annotated[User, Depends(get_current_verified_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    org, _ = org_and_member
    result, rec, website = await process_premium_service.create_remediation(
        db, org.id, website_id, user.id, body.alert_id, body.due_in_days
    )
    # Assignment email, best effort after the commit (the bell
    # notification already committed with the task).
    if result["created"] and rec.assignee_id is not None:
        try:
            await email_service.notify_recommendation_assigned(db, settings, rec, website)
        except Exception:
            logger.exception("Remediation assignment email failed for recommendation %s", rec.id)
    return result


@router.get("/dark-pattern-impact", response_model=DarkPatternImpactResponse)
async def dark_pattern_impact(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    return await process_premium_service.dark_pattern_impact(db, org.id, website_id)


@router.get("/process-comparison", response_model=ProcessComparisonResponse)
async def process_comparison(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("process_mining.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    return await process_premium_service.process_comparison(db, org.id, website_id)

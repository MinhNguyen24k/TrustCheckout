"""Risk Assessment API — Phase 9, Workflow 8.

- POST .../websites/{website_id}/risk/compute — compute a new TRS
  assessment from the website's real findings (Phase 6), journey
  (Phase 7) and process-mining (Phase 8) data and store it. Every
  compute creates a new row; stored assessments are never updated.
  Requires ``risk.compute`` (Owner / Admin / Analyst — a Viewer may
  read assessments but may not compute one).
- GET .../websites/{website_id}/risk — list assessments, newest
  first, paginated. Requires ``risk.read`` (every role).
- GET .../websites/{website_id}/risk/latest — the newest assessment,
  404 when none has been computed yet.
- GET .../websites/{website_id}/risk/{assessment_id} — one stored
  assessment, with the full input snapshot that reproduces its score.
"""

from __future__ import annotations

import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import require_permission
from app.models.identity import User
from app.models.risk import RiskAssessment
from app.schemas.pagination import page_params, paginate
from app.schemas.risk import (
    ComputeRiskRequest,
    RiskAssessmentListResponse,
    RiskAssessmentResponse,
)
from app.services import email_service, risk_service, website_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/organizations/{org_id}", tags=["risk"])



async def _responses(
    db: AsyncSession, assessments: list[RiskAssessment]
) -> list[RiskAssessmentResponse]:
    """Responses with the computer's name/email resolved (batch 26.30),
    so the UI never shows a raw user UUID."""
    user_ids = {a.computed_by_id for a in assessments if a.computed_by_id}
    users: dict[uuid.UUID, User] = {}
    if user_ids:
        rows = (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()
        users = {user.id: user for user in rows}
    out = []
    for assessment in assessments:
        user = users.get(assessment.computed_by_id) if assessment.computed_by_id else None
        out.append(
            RiskAssessmentResponse(
                **risk_service.assessment_response(
                    assessment,
                    computed_by_name=user.name if user else None,
                    computed_by_email=user.email if user else None,
                )
            )
        )
    return out

@router.post(
    "/websites/{website_id}/risk/compute",
    response_model=RiskAssessmentResponse,
    status_code=201,
)
async def compute_risk(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("risk.compute"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    # Optional for the same reason as recommendations generate: every
    # field of ComputeRiskRequest has a default. The frontend currently
    # sends {} so this never 422'd, but a body-less call would. It sits
    # last because a defaulted parameter cannot precede the Depends
    # parameters above.
    body: ComputeRiskRequest | None = None,
):
    org, member = org_and_member
    req = body if body is not None else ComputeRiskRequest()
    assessment = await risk_service.compute_risk_assessment(
        db,
        org.id,
        website_id,
        computed_by_id=member.user_id,
        dataset_id=req.dataset_id,
        audit_job_id=req.audit_job_id,
        start=req.start,
        end=req.end,
        session_timeout_minutes=req.session_timeout_minutes,
    )
    await db.commit()
    # Best effort, after the assessment is committed (the email
    # contract requires it): a mail failure must never rewrite the
    # assessment. Only sends when the org opted in.
    try:
        website = await website_service.get_website(db, org.id, website_id)
        await email_service.notify_risk_computed(db, settings, assessment, website)
    except Exception:
        logger.exception("Risk-computed notification failed for assessment %s", assessment.id)
    return (await _responses(db, [assessment]))[0]


@router.get("/websites/{website_id}/risk", response_model=RiskAssessmentListResponse)
async def list_risk(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("risk.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
):
    org, _ = org_and_member
    await website_service.get_website(db, org.id, website_id)
    page, page_size = pagination
    assessments, total = await risk_service.list_assessments(
        db, org.id, website_id, page, page_size
    )
    return paginate(await _responses(db, assessments), total, page, page_size)


@router.get(
    "/websites/{website_id}/risk/latest",
    response_model=RiskAssessmentResponse,
)
async def latest_risk(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("risk.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    await website_service.get_website(db, org.id, website_id)
    assessments, _ = await risk_service.list_assessments(db, org.id, website_id, 1, 1)
    if not assessments:
        raise HTTPException(status_code=404, detail="No risk assessment computed yet")
    return (await _responses(db, assessments))[0]


@router.get(
    "/websites/{website_id}/risk/{assessment_id}",
    response_model=RiskAssessmentResponse,
)
async def get_risk(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    assessment_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("risk.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    await website_service.get_website(db, org.id, website_id)
    assessment = await risk_service.get_assessment(db, org.id, website_id, assessment_id)
    return (await _responses(db, [assessment]))[0]

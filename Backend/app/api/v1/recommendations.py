"""Recommendation Engine API — Phase 10, Workflow 9.

- POST .../websites/{website_id}/recommendations/generate — generate
  Draft recommendations from the website's real confirmed findings
  (Phase 6), journey funnel (Phase 7), process-mining bottlenecks
  (Phase 8) and latest risk assessment (Phase 9), scored with BPS.
  Requires ``recommendation.generate`` (Owner / Admin / Analyst).
  Re-generating skips sources that already have an open
  recommendation; it never duplicates one.
- GET .../recommendations — list, highest BPS first, filtered by
  ``status`` / ``priority`` / ``source_type`` / ``assignee_id``.
  Requires ``recommendation.read`` (every role, including Viewer).
- GET .../recommendations/{id} — one recommendation with its BPS
  components and the evidence it cites.
- GET .../recommendations/{id}/history — the lifecycle history.
- PATCH .../recommendations/{id}/status — move through the
  lifecycle (Draft → Pending Review → Approved → In Progress →
  Completed, plus Rejected / Cancelled). Invalid transitions are
  409; approving / rejecting as an Analyst is 403 (management
  decision). Requires ``recommendation.update``.
- PATCH .../recommendations/{id} — assign, set a due date, and edit
  content while the recommendation is still a Draft (409 otherwise).
  Requires ``recommendation.update``.
- DELETE .../recommendations/old — batch 26.76 cleanup: remove every
  Cancelled + Rejected recommendation of this website. Drafts and
  approved / in-progress / completed work stay.
- DELETE .../recommendations/{id} — delete one Draft / Cancelled /
  Rejected recommendation; anything else is 409. Both deletes
  require ``recommendation.delete`` (Owner / Admin only) and are
  written to the organization activity log.
"""

from __future__ import annotations

import logging
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import require_permission
from app.models.recommendations import RecommendationSource, RecommendationStatus
from app.schemas.pagination import page_params, paginate
from app.schemas.recommendations import (
    ChangeStatusRequest,
    CleanupRecommendationsResponse,
    DeleteRecommendationResponse,
    GenerateRecommendationsRequest,
    GenerateRecommendationsResponse,
    RecommendationHistoryListResponse,
    RecommendationListResponse,
    RecommendationResponse,
    UpdateRecommendationRequest,
)
from app.services import (
    email_service,
    notification_service,
    recommendation_service,
    website_service,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/organizations/{org_id}", tags=["recommendations"])


def _to_response(rec, lang: str = "en") -> RecommendationResponse:
    return RecommendationResponse(**recommendation_service.recommendation_response(rec, lang))


@router.post(
    "/websites/{website_id}/recommendations/generate",
    response_model=GenerateRecommendationsResponse,
    status_code=201,
)
async def generate_recommendations(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("recommendation.generate"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    lang: Annotated[Literal["vi", "en"], Query()] = "en",
    # The body is optional: every field of GenerateRecommendationsRequest
    # has a default, and the frontend calls this endpoint with no body
    # at all. A required body here made FastAPI reject body-less calls
    # with 422 "Request validation failed" (live 2026-12-05). It sits
    # last because a defaulted parameter cannot precede the Depends
    # parameters above.
    body: GenerateRecommendationsRequest | None = None,
):
    org, member = org_and_member
    req = body if body is not None else GenerateRecommendationsRequest()
    result = await recommendation_service.generate_recommendations(
        db,
        org.id,
        website_id,
        created_by_id=member.user_id,
        dataset_id=req.dataset_id,
        audit_job_id=req.audit_job_id,
        start=req.start,
        end=req.end,
        session_timeout_minutes=req.session_timeout_minutes,
    )
    await db.commit()
    return GenerateRecommendationsResponse(
        created=[_to_response(rec, lang) for rec in result["created"]],
        skipped=[_to_response(rec, lang) for rec in result["skipped"]],
        inputs=result["inputs"],
    )


@router.get(
    "/websites/{website_id}/recommendations",
    response_model=RecommendationListResponse,
)
async def list_recommendations(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("recommendation.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    status: Annotated[RecommendationStatus | None, Query()] = None,
    priority: Annotated[str | None, Query()] = None,
    source_type: Annotated[RecommendationSource | None, Query()] = None,
    assignee_id: Annotated[uuid.UUID | None, Query()] = None,
    lang: Annotated[Literal["vi", "en"], Query()] = "en",
):
    org, _ = org_and_member
    await website_service.get_website(db, org.id, website_id)
    if priority is not None and priority not in ("low", "medium", "high", "critical"):
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422, detail="priority must be low, medium, high or critical"
        )
    page, page_size = pagination
    recs, total = await recommendation_service.list_recommendations(
        db, org.id, website_id, page, page_size, status, priority, source_type, assignee_id
    )
    return paginate([_to_response(rec, lang) for rec in recs], total, page, page_size)


@router.get(
    "/websites/{website_id}/recommendations/{recommendation_id}",
    response_model=RecommendationResponse,
)
async def get_recommendation(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    recommendation_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("recommendation.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    lang: Annotated[Literal["vi", "en"], Query()] = "en",
):
    org, _ = org_and_member
    await website_service.get_website(db, org.id, website_id)
    rec = await recommendation_service.get_recommendation(db, org.id, website_id, recommendation_id)
    return _to_response(rec, lang)


@router.get(
    "/websites/{website_id}/recommendations/{recommendation_id}/history",
    response_model=RecommendationHistoryListResponse,
)
async def get_history(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    recommendation_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("recommendation.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
):
    org, _ = org_and_member
    await website_service.get_website(db, org.id, website_id)
    await recommendation_service.get_recommendation(db, org.id, website_id, recommendation_id)
    page, page_size = pagination
    entries, total = await recommendation_service.list_history(
        db, recommendation_id, page, page_size
    )
    return paginate(
        [recommendation_service.history_response(entry) for entry in entries],
        total,
        page,
        page_size,
    )


@router.patch(
    "/websites/{website_id}/recommendations/{recommendation_id}/status",
    response_model=RecommendationResponse,
)
async def change_status(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    recommendation_id: uuid.UUID,
    body: ChangeStatusRequest,
    org_and_member: Annotated[tuple, Depends(require_permission("recommendation.update"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    org, member = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    rec = await recommendation_service.get_recommendation(db, org.id, website_id, recommendation_id)
    previous = rec.status
    updated = await recommendation_service.change_status(db, rec, member, body.status, body.note)
    await db.commit()
    # Best effort, only on a transition INTO approved (not on every
    # status update), after the change is committed: a mail failure
    # must never rewrite the lifecycle move. Only sends when the org
    # opted in.
    if body.status == RecommendationStatus.APPROVED and previous != RecommendationStatus.APPROVED:
        try:
            await email_service.notify_recommendation_approved(db, settings, updated, website)
        except Exception:
            logger.exception(
                "Recommendation-approved notification failed for recommendation %s",
                updated.id,
            )
    return _to_response(updated)


@router.patch(
    "/websites/{website_id}/recommendations/{recommendation_id}",
    response_model=RecommendationResponse,
)
async def update_recommendation(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    recommendation_id: uuid.UUID,
    body: UpdateRecommendationRequest,
    org_and_member: Annotated[tuple, Depends(require_permission("recommendation.update"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    org, _ = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    rec = await recommendation_service.get_recommendation(db, org.id, website_id, recommendation_id)
    previous_assignee_id = rec.assignee_id
    fields = body.model_fields_set
    updated = await recommendation_service.update_recommendation(
        db,
        org.id,
        rec,
        assignee_id=body.assignee_id,
        assignee_provided="assignee_id" in fields,
        due_date=body.due_date,
        due_date_provided="due_date" in fields,
        title=body.title,
        problem_description=body.problem_description,
        suggested_action=body.suggested_action,
        expected_outcome=body.expected_outcome,
    )
    # Batch 26.41: the in-app notification commits together with the
    # assignment; the email below is best effort after the commit.
    assigned_to_new_person = (
        updated.assignee_id is not None and updated.assignee_id != previous_assignee_id
    )
    if assigned_to_new_person:
        await notification_service.create_recommendation_assignment_notification(
            db, updated, website
        )
    await db.commit()
    # Batch 26.41: email the assignee when the work is handed to a
    # NEW person — not on unassign, and not when the same person is
    # re-saved. Best effort after the commit, like the approval
    # mail: a mail failure must never undo the assignment.
    if assigned_to_new_person:
        try:
            await email_service.notify_recommendation_assigned(db, settings, updated, website)
        except Exception:
            logger.exception(
                "Recommendation-assigned notification failed for recommendation %s",
                updated.id,
            )
    return _to_response(updated)


@router.delete(
    "/websites/{website_id}/recommendations/old",
    response_model=CleanupRecommendationsResponse,
)
async def cleanup_old_recommendations(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("recommendation.delete"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Delete all Cancelled + Rejected recommendations of this
    website only. Declared before the ``{recommendation_id}`` delete
    so ``old`` is never read as an id."""
    org, member = org_and_member
    await website_service.get_website(db, org.id, website_id)
    result = await recommendation_service.cleanup_old_recommendations(
        db, org.id, website_id, member
    )
    await db.commit()
    return CleanupRecommendationsResponse(**result)


@router.delete(
    "/websites/{website_id}/recommendations/{recommendation_id}",
    response_model=DeleteRecommendationResponse,
)
async def delete_recommendation(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    recommendation_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("recommendation.delete"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, member = org_and_member
    await website_service.get_website(db, org.id, website_id)
    rec = await recommendation_service.get_recommendation(db, org.id, website_id, recommendation_id)
    result = await recommendation_service.delete_recommendation(db, rec, member)
    await db.commit()
    return DeleteRecommendationResponse(**result)

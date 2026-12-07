"""Website API — /api/v1/organizations/{org_id}/websites (Phase 2,
Workflow 2). All routes are organization-scoped and role-checked.
No scanning happens here (Phase 5); verification only proves the caller
controls the site.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.website import WebsiteStatus
from app.schemas.pagination import page_params, paginate
from app.schemas.websites import (
    VerificationAttemptRequest,
    VerificationAttemptResponse,
    VerificationCreate,
    VerificationResponse,
    WebsiteCreate,
    WebsiteResponse,
    WebsiteUpdate,
)
from app.services import website_service as service

router = APIRouter(prefix="/organizations/{org_id}/websites", tags=["websites"])


@router.post("", status_code=201)
async def create_website(
    payload: WebsiteCreate,
    org_and_member: Annotated[tuple, Depends(require_permission("website.create"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    website, verification = await service.create_website(
        db, org.id, payload.name, str(payload.url), payload.category, payload.description
    )
    return {
        "website": service.website_response(website),
        "verification": {
            "method": verification.method.value,
            "token": verification.token,
            "instructions": service.verification_instructions(website, verification),
            "attempts": verification.attempts,
            "verified_at": None,
        },
    }


@router.get("", response_model=dict)
async def list_websites(
    org_and_member: Annotated[tuple, Depends(require_permission("website.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    status: Annotated[WebsiteStatus | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
):
    org, _ = org_and_member
    page, page_size = pagination
    rows, total = await service.list_websites(db, org.id, page, page_size, status, q)
    return paginate([service.website_response(w) for w in rows], total, page, page_size)


@router.get("/{website_id}", response_model=WebsiteResponse)
async def get_website(
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("website.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    website = await service.get_website(db, org.id, website_id)
    return WebsiteResponse(**service.website_response(website))


@router.patch("/{website_id}", response_model=WebsiteResponse)
async def update_website(
    payload: WebsiteUpdate,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("website.update"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    website = await service.get_website(db, org.id, website_id)
    website = await service.update_website(
        db,
        website,
        payload.name,
        str(payload.url) if payload.url is not None else None,
        payload.category,
        payload.description,
    )
    return WebsiteResponse(**service.website_response(website))


@router.post("/{website_id}/archive", response_model=WebsiteResponse)
async def archive_website(
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("website.archive"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    website = await service.get_website(db, org.id, website_id)
    website = await service.set_website_status(db, website, WebsiteStatus.ARCHIVED)
    return WebsiteResponse(**service.website_response(website))


@router.post("/{website_id}/suspend", response_model=WebsiteResponse)
async def suspend_website(
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("website.archive"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    website = await service.get_website(db, org.id, website_id)
    website = await service.set_website_status(db, website, WebsiteStatus.SUSPENDED)
    return WebsiteResponse(**service.website_response(website))


@router.post("/{website_id}/verification", response_model=VerificationResponse)
async def create_verification(
    payload: VerificationCreate,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("website.update"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    website = await service.get_website(db, org.id, website_id)
    verification = await service.get_or_create_verification(db, website, payload.method)
    return VerificationResponse(
        method=verification.method.value,
        token=verification.token,
        instructions=service.verification_instructions(website, verification),
        attempts=verification.attempts,
        verified_at=verification.verified_at.isoformat() if verification.verified_at else None,
    )


@router.post("/{website_id}/verify", response_model=VerificationAttemptResponse)
async def verify_website(
    website_id: uuid.UUID,
    payload: Annotated[VerificationAttemptRequest | None, Body()] = None,
    org_and_member: Annotated[tuple, Depends(require_permission("website.update"))] = None,
    db: Annotated[AsyncSession, Depends(get_db)] = None,
):
    org, _ = org_and_member
    website = await service.get_website(db, org.id, website_id)
    method = payload.method if payload is not None else None
    verification = await service.get_latest_verification(db, website, method)
    if verification is None:
        verification = await service.get_or_create_verification(db, website, method)
    ok, detail = await service.attempt_verification(db, website, verification)
    return VerificationAttemptResponse(
        website_id=str(website.id),
        status=website.status.value,
        verified=ok,
        detail=detail,
        attempts=verification.attempts,
    )

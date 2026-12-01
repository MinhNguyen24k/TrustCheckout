"""Website routes (Phase 2). Thin handlers over
app/services/website_service.py.

Two URL families share this router: org-scoped creation/listing
(``/organizations/{org_id}/websites``) and website-scoped detail /
verification (``/websites/{website_id}/...``).
"""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.deps import get_current_user, get_db
from app.models.user import User
from app.models.website import VerificationMethod
from app.schemas.website import (
    VerificationCheckResponse,
    VerificationOut,
    VerificationStartRequest,
    VerificationStartResponse,
    WebsiteCreate,
    WebsiteListResponse,
    WebsiteOut,
    WebsiteUpdate,
)
from app.services import website_service

router = APIRouter(tags=["websites"])


@router.post(
    "/organizations/{org_id}/websites",
    response_model=WebsiteOut,
    status_code=status.HTTP_201_CREATED,
)
def create_website(
    org_id: uuid.UUID,
    payload: WebsiteCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> WebsiteOut:
    website = website_service.create_website(
        db, org_id=org_id, user=user, name=payload.name, url=payload.url,
        business_category=payload.business_category, description=payload.description,
    )
    return WebsiteOut.model_validate(website)


@router.get("/organizations/{org_id}/websites", response_model=WebsiteListResponse)
def list_websites(
    org_id: uuid.UUID,
    status: str | None = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> WebsiteListResponse:
    items, total = website_service.list_websites(
        db, org_id=org_id, user=user, status=status, skip=skip, limit=limit
    )
    return WebsiteListResponse(
        items=[WebsiteOut.model_validate(w) for w in items],
        total=total, skip=skip, limit=limit,
    )


@router.get("/websites/{website_id}", response_model=WebsiteOut)
def get_website(
    website_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> WebsiteOut:
    website = website_service.get_website(db, website_id=website_id, user=user)
    return WebsiteOut.model_validate(website)


@router.patch("/websites/{website_id}", response_model=WebsiteOut)
def update_website(
    website_id: uuid.UUID,
    payload: WebsiteUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> WebsiteOut:
    website = website_service.update_website(
        db, website_id=website_id, user=user, name=payload.name,
        business_category=payload.business_category, description=payload.description,
    )
    return WebsiteOut.model_validate(website)


@router.post("/websites/{website_id}/archive", response_model=WebsiteOut)
def archive_website(
    website_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> WebsiteOut:
    website = website_service.archive_website(db, website_id=website_id, user=user)
    return WebsiteOut.model_validate(website)


@router.post("/websites/{website_id}/restore", response_model=WebsiteOut)
def restore_website(
    website_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> WebsiteOut:
    website = website_service.restore_website(db, website_id=website_id, user=user)
    return WebsiteOut.model_validate(website)


@router.post(
    "/websites/{website_id}/verification/start",
    response_model=VerificationStartResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_verification(
    website_id: uuid.UUID,
    payload: VerificationStartRequest | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> VerificationStartResponse:
    record, token, instructions = website_service.start_verification(
        db, website_id=website_id, user=user,
        method=VerificationMethod(payload.method) if payload else VerificationMethod.META_TAG,
    )
    return VerificationStartResponse(
        website_id=website_id,
        method=record.method,
        token=token,
        instructions=instructions,
        expires_at=record.expires_at,
    )


@router.post("/websites/{website_id}/verification/check", response_model=VerificationCheckResponse)
def check_verification(
    website_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> VerificationCheckResponse:
    record = website_service.check_verification(db, website_id=website_id, user=user)
    return VerificationCheckResponse(
        website_id=website_id,
        status=record.status,
        verified_at=record.verified_at,
        attempts=record.attempts,
        last_error=record.last_error,
    )


@router.get("/websites/{website_id}/verification", response_model=VerificationOut)
def get_verification(
    website_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> VerificationOut:
    record = website_service.get_verification(db, website_id=website_id, user=user)
    return VerificationOut.model_validate(record)

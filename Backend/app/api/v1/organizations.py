"""Organization routes (Phase 2). Thin handlers over
app/services/organization_service.py.
"""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.deps import get_current_user, get_db
from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.organization import (
    MemberListResponse,
    MemberOut,
    MemberRoleUpdate,
    OrganizationCreate,
    OrganizationListResponse,
    OrganizationOut,
)
from app.services import organization_service

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.post("", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> OrganizationOut:
    org = organization_service.create_organization(db, user=user, name=payload.name)
    return OrganizationOut.model_validate(org)


@router.get("", response_model=OrganizationListResponse)
def list_organizations(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> OrganizationListResponse:
    items, total = organization_service.list_my_organizations(db, user=user, skip=skip, limit=limit)
    return OrganizationListResponse(
        items=[OrganizationOut.model_validate(o) for o in items],
        total=total, skip=skip, limit=limit,
    )


@router.get("/{org_id}", response_model=OrganizationOut)
def get_organization(
    org_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> OrganizationOut:
    org = organization_service.get_organization(db, org_id=org_id, user=user)
    return OrganizationOut.model_validate(org)


@router.get("/{org_id}/members", response_model=MemberListResponse)
def list_members(
    org_id: uuid.UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MemberListResponse:
    items, total = organization_service.list_members(
        db, org_id=org_id, user=user, skip=skip, limit=limit
    )
    return MemberListResponse(items=items, total=total, skip=skip, limit=limit)


@router.patch("/{org_id}/members/{user_id}", response_model=MemberOut)
def update_member_role(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: MemberRoleUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> MemberOut:
    member = organization_service.update_member_role(
        db, org_id=org_id, target_user_id=user_id, new_role=payload.role, actor=actor
    )
    target_user = UserRepository(db).get_by_id(member.user_id)
    # The target user always exists (FK); fall back defensively.
    return MemberOut(
        user_id=member.user_id,
        email=target_user.email if target_user else "",
        full_name=target_user.full_name if target_user else "",
        role=member.role,
        joined_at=member.joined_at,
    )


@router.delete("/{org_id}/members/{user_id}")
def remove_member(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> dict:
    organization_service.remove_member(
        db, org_id=org_id, target_user_id=user_id, actor=actor
    )
    return {"ok": True}

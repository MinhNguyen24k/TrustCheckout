"""Organization API — /api/v1/organizations (Phase 2, Workflow 1)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import (
    get_current_verified_user,
    org_member_response,
    require_org_member,
    require_permission,
)
from app.models.identity import User
from app.schemas.organizations import (
    MemberAddRequest,
    MemberResponse,
    MemberRoleUpdate,
    OrganizationCreate,
    OrganizationResponse,
    OrganizationUpdate,
)
from app.schemas.pagination import page_params, paginate
from app.services import organization_service as service

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.post("", response_model=OrganizationResponse, status_code=201)
async def create_organization(
    payload: OrganizationCreate,
    user: Annotated[User, Depends(get_current_verified_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, member = await service.create_organization(db, user, payload.name, payload.description)
    return OrganizationResponse(**service.organization_response(org, member.role))


@router.get("", response_model=dict)
async def list_organizations(
    user: Annotated[User, Depends(get_current_verified_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
):
    page, page_size = pagination
    rows, total = await service.list_my_organizations(db, user, page, page_size)
    items = [service.organization_response(org, role) for org, role in rows]
    return paginate(items, total, page, page_size)


@router.get("/{org_id}", response_model=OrganizationResponse)
async def get_organization(
    org_and_member: Annotated[tuple, Depends(require_org_member)],
):
    org, member = org_and_member
    return OrganizationResponse(**service.organization_response(org, member.role))


@router.patch("/{org_id}", response_model=OrganizationResponse)
async def update_organization(
    payload: OrganizationUpdate,
    org_and_member: Annotated[tuple, Depends(require_permission("org.update"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, member = org_and_member
    org = await service.update_organization(db, org, payload.name, payload.description)
    return OrganizationResponse(**service.organization_response(org, member.role))


@router.get("/{org_id}/members", response_model=dict)
async def list_members(
    org_and_member: Annotated[tuple, Depends(require_org_member)],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
):
    org, _ = org_and_member
    page, page_size = pagination
    rows = await service.list_members(db, org.id)
    all_items = [org_member_response(member, user) for member, user in rows]
    items = all_items[(page - 1) * page_size : page * page_size]
    return paginate(items, len(all_items), page, page_size)


@router.post("/{org_id}/members", response_model=MemberResponse, status_code=201)
async def add_member(
    payload: MemberAddRequest,
    org_and_member: Annotated[tuple, Depends(require_permission("org.members.invite"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, member = org_and_member
    new_member, user = await service.add_member(db, org, payload.email, payload.role, member)
    return MemberResponse(**org_member_response(new_member, user))


@router.patch("/{org_id}/members/{user_id}", response_model=MemberResponse)
async def update_member_role(
    payload: MemberRoleUpdate,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("org.members.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, member = org_and_member
    target = await service.get_member(db, org.id, user_id)
    updated = await service.update_member_role(db, org, target, payload.role, member)
    target_user = await db.get(User, user_id)
    return MemberResponse(**org_member_response(updated, target_user))


@router.delete("/{org_id}/members/{user_id}")
async def remove_member(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("org.members.manage"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, member = org_and_member
    target = await service.get_member(db, org.id, user_id)
    await service.remove_member(db, org, target, removed_by_id=member.user_id)
    return {"status": "ok"}

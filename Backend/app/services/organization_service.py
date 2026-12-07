"""Organization service — create / read / update / members (Phase 2,
Workflow 1). The creator becomes the first Owner; an organization
always has at least one Owner.
"""

from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import Organization, OrganizationMember, Role, User
from app.services import activity_log_service, billing_service
from app.services.auth_service import normalize_email, slugify


async def create_organization(
    db: AsyncSession,
    owner: User,
    name: str,
    description: str | None,
    commit: bool = True,
) -> tuple[Organization, OrganizationMember]:
    # Batch #22: org creation is capped per user (Free 1, Starter 3,
    # Growth 10, Enterprise 50) — website/audit limits are per org,
    # so without this a Free user could create endless orgs and keep
    # getting more websites and audits. Platform admins bypass it.
    #
    # ``commit=False`` (used by the admin "create org + assign plan
    # in one call" flow): the org/member rows are only flushed, so
    # the caller can create the org and assign its plan in a single
    # transaction and roll the org back if assigning the plan fails.
    # The default (``True``) keeps the standalone behaviour: the
    # org is committed before returning.
    await billing_service.check_organization_limit(db, owner)
    org = Organization(
        name=name.strip(),
        slug=slugify(name),
        description=description,
        created_by_id=owner.id,
    )
    db.add(org)
    await db.flush()
    member = OrganizationMember(organization_id=org.id, user_id=owner.id, role=Role.OWNER)
    db.add(member)
    await db.flush()
    if commit:
        await db.commit()
        await db.refresh(org)
    return org, member


async def list_my_organizations(
    db: AsyncSession, user: User, page: int, page_size: int
) -> tuple[list[tuple[Organization, Role]], int]:
    stmt = (
        select(Organization, OrganizationMember.role)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .where(OrganizationMember.user_id == user.id)
        .order_by(Organization.created_at.desc())
    )
    count = await db.execute(select(func.count()).select_from(stmt.subquery()))
    total = int(count.scalar_one())
    rows = await db.execute(stmt.offset((page - 1) * page_size).limit(page_size))
    return [(org, role) for org, role in rows.all()], total


async def update_organization(
    db: AsyncSession, org: Organization, name: str | None, description: str | None
) -> Organization:
    if name is not None:
        org.name = name.strip()
    if description is not None:
        org.description = description
    await db.commit()
    await db.refresh(org)
    return org


async def list_members(
    db: AsyncSession, org_id: uuid.UUID
) -> list[tuple[OrganizationMember, User]]:
    result = await db.execute(
        select(OrganizationMember, User)
        .join(User, User.id == OrganizationMember.user_id)
        .where(OrganizationMember.organization_id == org_id)
        .order_by(OrganizationMember.created_at.asc())
    )
    return [(member, user) for member, user in result.all()]


async def add_member(
    db: AsyncSession, org: Organization, email: str, role: Role, added_by: OrganizationMember
) -> tuple[OrganizationMember, User]:
    if role == Role.OWNER and added_by.role != Role.OWNER:
        raise HTTPException(status_code=403, detail="Only an Owner can add another Owner")
    if role == Role.ANALYST:
        # Batch #14: Analyst is deprecated and no longer assignable.
        raise HTTPException(
            status_code=422,
            detail="Analyst is no longer assignable; use admin or viewer",
        )
    target_email = normalize_email(email)
    result = await db.execute(select(User).where(User.email == target_email))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=404,
            detail="No TrustCheckout account exists for this email; "
            "the person must register first.",
        )
    existing = await db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org.id,
            OrganizationMember.user_id == user.id,
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="This user is already a member")
    member = OrganizationMember(organization_id=org.id, user_id=user.id, role=role)
    db.add(member)
    await db.commit()
    await db.refresh(member)
    activity_log_service.record(
        db,
        org.id,
        added_by.user_id,
        activity_log_service.ACTION_MEMBER_ADDED,
        "organization_member",
        user.id,
        {"role": role.value, "email": target_email},
    )
    await db.commit()
    return member, user


async def update_member_role(
    db: AsyncSession,
    org: Organization,
    member: OrganizationMember,
    new_role: Role,
    changed_by: OrganizationMember,
) -> OrganizationMember:
    if member.role == Role.OWNER and new_role != Role.OWNER:
        owners = await _count_owners(db, org.id)
        if owners <= 1:
            raise HTTPException(
                status_code=400, detail="An organization must keep at least one Owner"
            )
    if new_role == Role.OWNER and changed_by.role != Role.OWNER:
        raise HTTPException(status_code=403, detail="Only an Owner can promote someone to Owner")
    if new_role == Role.ANALYST:
        # Batch #14: Analyst is deprecated and no longer assignable.
        raise HTTPException(
            status_code=422,
            detail="Analyst is no longer assignable; use admin or viewer",
        )
    member.role = new_role
    await db.commit()
    await db.refresh(member)
    activity_log_service.record(
        db,
        org.id,
        changed_by.user_id,
        activity_log_service.ACTION_MEMBER_ROLE_CHANGED,
        "organization_member",
        member.user_id,
        {"role": new_role.value},
    )
    await db.commit()
    return member


async def remove_member(
    db: AsyncSession,
    org: Organization,
    member: OrganizationMember,
    removed_by_id: uuid.UUID | None = None,
) -> None:
    if member.role == Role.OWNER:
        owners = await _count_owners(db, org.id)
        if owners <= 1:
            raise HTTPException(
                status_code=400, detail="An organization must keep at least one Owner"
            )
    await db.delete(member)
    await db.commit()
    activity_log_service.record(
        db,
        org.id,
        removed_by_id,
        activity_log_service.ACTION_MEMBER_REMOVED,
        "organization_member",
        member.user_id,
        {"role": member.role.value},
    )
    await db.commit()


async def _count_owners(db: AsyncSession, org_id: uuid.UUID) -> int:
    result = await db.execute(
        select(func.count()).select_from(
            select(OrganizationMember)
            .where(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.role == Role.OWNER,
            )
            .subquery()
        )
    )
    return int(result.scalar_one())


async def get_member(db: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID) -> OrganizationMember:
    result = await db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == user_id,
        )
    )
    member = result.scalar_one_or_none()
    if member is None:
        raise HTTPException(status_code=404, detail="Member not found")
    return member


def organization_response(org: Organization, role: Role) -> dict:
    return {
        "id": str(org.id),
        "name": org.name,
        "slug": org.slug,
        "description": org.description,
        "role": role.value,
    }

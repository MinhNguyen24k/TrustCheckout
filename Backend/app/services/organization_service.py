"""Organization service (Phase 2).

Tenant isolation rule: a user who is NOT a member of an organization
gets 404 (not 403) for that organization and everything in it, so
other tenants' objects are indistinguishable from missing ones.
Role failures INSIDE one's own org are 403.

Last-Owner guard: the sole Owner of an organization can neither be
demoted nor removed. Admins may manage members but may never touch
Owner roles or remove an Owner — that needs the ``members:manage_owner``
permission, which only Owner has.
"""

import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import forbidden, not_found
from app.models.organization import Organization, OrganizationMember
from app.models.user import User
from app.repositories.organization import (
    OrganizationMemberRepository,
    OrganizationRepository,
    log_activity,
)
from app.repositories.user import UserRepository
from app.schemas.organization import MemberOut
from app.security.permissions import Role, has_permission, require_permission
from app.services.auth_service import require_verified_email


def get_membership_or_404(
    db: Session, org_id: uuid.UUID, user_id: uuid.UUID
) -> OrganizationMember:
    member = OrganizationMemberRepository(db).get(org_id, user_id)
    if member is None:
        raise not_found("Organization not found")
    return member


def get_organization_for_member(
    db: Session, org_id: uuid.UUID, user: User
) -> tuple[Organization, OrganizationMember]:
    member = get_membership_or_404(db, org_id, user.id)
    org = OrganizationRepository(db).get_by_id(org_id)
    if org is None:  # pragma: no cover - membership implies the org exists
        raise not_found("Organization not found")
    return org, member


def create_organization(db: Session, *, user: User, name: str) -> Organization:
    require_verified_email(user)
    org = OrganizationRepository(db).create(name=name)
    OrganizationMemberRepository(db).add(org_id=org.id, user_id=user.id, role=Role.OWNER)
    log_activity(db, organization_id=org.id, user_id=user.id,
                 action="organization.created", entity_type="organization", entity_id=org.id)
    db.commit()
    return org


def list_my_organizations(
    db: Session, *, user: User, skip: int = 0, limit: int = 20,
) -> tuple[list[Organization], int]:
    return OrganizationRepository(db).list_for_user(user.id, skip=skip, limit=limit)


def get_organization(db: Session, *, org_id: uuid.UUID, user: User) -> Organization:
    org, _member = get_organization_for_member(db, org_id, user)
    return org


def list_members(
    db: Session, *, org_id: uuid.UUID, user: User, skip: int = 0, limit: int = 20,
) -> tuple[list[MemberOut], int]:
    _org, _member = get_organization_for_member(db, org_id, user)
    members, total = OrganizationMemberRepository(db).list_for_org(org_id, skip=skip, limit=limit)
    users = UserRepository(db)
    out: list[MemberOut] = []
    for member in members:
        member_user = users.get_by_id(member.user_id)
        if member_user is None:  # pragma: no cover - FK guarantees the user
            continue
        out.append(
            MemberOut(
                user_id=member.user_id,
                email=member_user.email,
                full_name=member_user.full_name,
                role=member.role,
                joined_at=member.joined_at,
            )
        )
    return out, total


def _check_member_management(
    member: OrganizationMember, *, target: OrganizationMember, new_role: Role | None,
) -> None:
    actor_role = Role(member.role)
    require_permission(actor_role, "members:manage")
    target_role = Role(target.role)
    if target_role == Role.OWNER:
        # Owners can never be changed/removed by this path except by
        # another Owner, and even then the last-Owner guard applies.
        if actor_role != Role.OWNER:
            raise forbidden("Only an Owner can change or remove an Owner")
    if new_role == Role.OWNER and not has_permission(actor_role, "members:manage_owner"):
        raise forbidden("Only an Owner can assign the Owner role")


def update_member_role(
    db: Session, *, org_id: uuid.UUID, target_user_id: uuid.UUID,
    new_role: Role, actor: User,
) -> OrganizationMember:
    _org, member = get_organization_for_member(db, org_id, actor)
    members = OrganizationMemberRepository(db)
    target = members.get(org_id, target_user_id)
    if target is None:
        raise not_found("Member not found")
    _check_member_management(member, target=target, new_role=new_role)
    if Role(target.role) == Role.OWNER and new_role != Role.OWNER:
        if members.count_owners(org_id) <= 1:
            raise forbidden("Cannot demote the last Owner of the organization")
        raise forbidden("An Owner's role cannot be changed")
    updated = members.update_role(target, new_role)
    log_activity(db, organization_id=org_id, user_id=actor.id,
                 action="organization.member.role_updated",
                 entity_type="organization_member", entity_id=target_user_id)
    db.commit()
    return updated


def remove_member(
    db: Session, *, org_id: uuid.UUID, target_user_id: uuid.UUID, actor: User,
) -> None:
    _org, member = get_organization_for_member(db, org_id, actor)
    members = OrganizationMemberRepository(db)
    target = members.get(org_id, target_user_id)
    if target is None:
        raise not_found("Member not found")
    _check_member_management(member, target=target, new_role=None)
    if Role(target.role) == Role.OWNER and members.count_owners(org_id) <= 1:
        raise forbidden("Cannot remove the last Owner of the organization")
    members.remove(target)
    log_activity(db, organization_id=org_id, user_id=actor.id,
                 action="organization.member.removed",
                 entity_type="organization_member", entity_id=target_user_id)
    db.commit()

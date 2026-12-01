"""Organization / membership / activity-log repositories (Phase 2).

Every query that touches an organization is tenant-scoped: callers
pass an ``organization_id`` that was already checked against the
current user's membership (services do that check first and raise
404 for non-members — see app/services/organization_service.py).
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.organization import ActivityLog, Organization, OrganizationMember
from app.security.permissions import Role


class OrganizationRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, *, name: str) -> Organization:
        org = Organization(name=name)
        self.db.add(org)
        self.db.flush()
        return org

    def get_by_id(self, org_id: uuid.UUID) -> Organization | None:
        return self.db.get(Organization, org_id)

    def list_for_user(self, user_id: uuid.UUID, *, skip: int = 0, limit: int = 20) -> tuple[list[Organization], int]:
        """Organizations the user is a member of, newest first."""
        base = (
            select(Organization)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(OrganizationMember.user_id == user_id)
            .order_by(Organization.created_at.desc())
        )
        total = self.db.scalar(
            select(func.count())
            .select_from(Organization)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(OrganizationMember.user_id == user_id)
        ) or 0
        items = list(self.db.scalars(base.offset(skip).limit(limit)))
        return items, total


class OrganizationMemberRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, org_id: uuid.UUID, user_id: uuid.UUID) -> OrganizationMember | None:
        return self.db.scalar(
            select(OrganizationMember).where(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.user_id == user_id,
            )
        )

    def list_for_org(self, org_id: uuid.UUID, *, skip: int = 0, limit: int = 20) -> tuple[list[OrganizationMember], int]:
        total = self.db.scalar(
            select(func.count())
            .select_from(OrganizationMember)
            .where(OrganizationMember.organization_id == org_id)
        ) or 0
        items = list(
            self.db.scalars(
                select(OrganizationMember)
                .where(OrganizationMember.organization_id == org_id)
                .order_by(OrganizationMember.joined_at.asc())
                .offset(skip)
                .limit(limit)
            )
        )
        return items, total

    def add(self, *, org_id: uuid.UUID, user_id: uuid.UUID, role: Role) -> OrganizationMember:
        member = OrganizationMember(
            organization_id=org_id, user_id=user_id, role=role.value
        )
        self.db.add(member)
        self.db.flush()
        return member

    def count_owners(self, org_id: uuid.UUID) -> int:
        return self.db.scalar(
            select(func.count())
            .select_from(OrganizationMember)
            .where(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.role == Role.OWNER.value,
            )
        ) or 0

    def update_role(self, member: OrganizationMember, role: Role) -> OrganizationMember:
        member.role = role.value
        self.db.flush()
        return member

    def remove(self, member: OrganizationMember) -> None:
        self.db.delete(member)
        self.db.flush()


def log_activity(
    db: Session,
    *,
    organization_id: uuid.UUID | None,
    user_id: uuid.UUID | None,
    action: str,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
) -> ActivityLog:
    """Append one activity-log row (called by services, not routes)."""
    entry = ActivityLog(
        organization_id=organization_id,
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    db.add(entry)
    db.flush()
    return entry

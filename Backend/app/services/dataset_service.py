"""Dataset service (Phase 4): list/detail/archive/restore/events.

Tenant isolation first (non-member -> 404), then the permission
check: ``datasets:read`` for every role, ``datasets:manage`` for
Owner/Admin/Analyst (archive/restore are writes; Viewer is
read-only). Archived datasets are excluded from the default list;
their events stay stored.
"""

import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import not_found, validation_error
from app.models.data import DataQualityReport, Dataset, Event
from app.models.user import User
from app.repositories.data import (
    DatasetRepository,
    EventRepository,
    QualityReportRepository,
)
from app.repositories.organization import log_activity
from app.security.permissions import Role, require_permission
from app.services.organization_service import get_membership_or_404


def _get_dataset_for_user(
    db: Session, dataset_id: uuid.UUID, user: User
) -> tuple[Dataset, object]:
    dataset = DatasetRepository(db).get_by_id(dataset_id)
    if dataset is None:
        raise not_found("Dataset not found")
    member = get_membership_or_404(db, dataset.organization_id, user.id)
    return dataset, member


def list_datasets(
    db: Session, *, website_id: uuid.UUID, user: User,
    include_archived: bool = False, skip: int = 0, limit: int = 20,
) -> tuple[list[Dataset], int]:
    from app.services.website_service import _get_website_for_user

    website, member = _get_website_for_user(db, website_id, user)
    require_permission(Role(member.role), "datasets:read")
    return DatasetRepository(db).list_for_website(
        website.id, include_archived=include_archived, skip=skip, limit=limit
    )


def get_dataset_detail(
    db: Session, *, dataset_id: uuid.UUID, user: User,
) -> tuple[Dataset, DataQualityReport | None, list[Event]]:
    dataset, member = _get_dataset_for_user(db, dataset_id, user)
    require_permission(Role(member.role), "datasets:read")
    report = QualityReportRepository(db).get_latest_for_dataset(dataset.id)
    sample = EventRepository(db).sample_for_dataset(dataset.id, limit=20)
    return dataset, report, sample


def archive_dataset(db: Session, *, dataset_id: uuid.UUID, user: User) -> Dataset:
    dataset, member = _get_dataset_for_user(db, dataset_id, user)
    require_permission(Role(member.role), "datasets:manage")
    if dataset.status == "archived":
        raise validation_error("Dataset is already archived")
    DatasetRepository(db).update(dataset, status="archived")
    log_activity(
        db, organization_id=dataset.organization_id, user_id=user.id,
        action="dataset.archived", entity_type="dataset", entity_id=dataset.id,
    )
    db.commit()
    db.refresh(dataset)
    return dataset


def restore_dataset(db: Session, *, dataset_id: uuid.UUID, user: User) -> Dataset:
    dataset, member = _get_dataset_for_user(db, dataset_id, user)
    require_permission(Role(member.role), "datasets:manage")
    if dataset.status != "archived":
        raise validation_error(
            f"Cannot restore a dataset in status '{dataset.status}' (expected 'archived')"
        )
    DatasetRepository(db).update(dataset, status="ready")
    log_activity(
        db, organization_id=dataset.organization_id, user_id=user.id,
        action="dataset.restored", entity_type="dataset", entity_id=dataset.id,
    )
    db.commit()
    db.refresh(dataset)
    return dataset


def list_events(
    db: Session, *, dataset_id: uuid.UUID, user: User,
    case_id: str | None = None, activity: str | None = None,
    skip: int = 0, limit: int = 20,
) -> tuple[list[Event], int]:
    dataset, member = _get_dataset_for_user(db, dataset_id, user)
    require_permission(Role(member.role), "datasets:read")
    return EventRepository(db).list_for_dataset(
        dataset.id, case_id=case_id, activity=activity, skip=skip, limit=limit
    )

"""Dataset routes (Phase 4). Thin handlers over
app/services/dataset_service.py. All reads are allowed for every
role (Viewer included); archive/restore are writes (Owner/Admin/
Analyst only) and are enforced in the service layer.
"""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.data import (
    DatasetDetailOut,
    DatasetListResponse,
    DatasetOut,
    EventListResponse,
    EventOut,
    QualityReportOut,
)
from app.services import dataset_service

router = APIRouter(tags=["datasets"])


@router.get("/websites/{website_id}/datasets", response_model=DatasetListResponse)
def list_datasets(
    website_id: uuid.UUID,
    include_archived: bool = Query(default=False),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DatasetListResponse:
    items, total = dataset_service.list_datasets(
        db, website_id=website_id, user=user,
        include_archived=include_archived, skip=skip, limit=limit,
    )
    return DatasetListResponse(
        items=[DatasetOut.model_validate(d) for d in items],
        total=total, skip=skip, limit=limit,
    )


@router.get("/datasets/{dataset_id}", response_model=DatasetDetailOut)
def get_dataset(
    dataset_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DatasetDetailOut:
    dataset, report, sample = dataset_service.get_dataset_detail(
        db, dataset_id=dataset_id, user=user
    )
    out = DatasetDetailOut.model_validate(dataset)
    out.quality_report = (
        QualityReportOut.model_validate(report) if report is not None else None
    )
    out.events_sample = [EventOut.model_validate(e) for e in sample]
    return out


@router.post("/datasets/{dataset_id}/archive", response_model=DatasetOut)
def archive_dataset(
    dataset_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DatasetOut:
    dataset = dataset_service.archive_dataset(db, dataset_id=dataset_id, user=user)
    return DatasetOut.model_validate(dataset)


@router.post("/datasets/{dataset_id}/restore", response_model=DatasetOut)
def restore_dataset(
    dataset_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DatasetOut:
    dataset = dataset_service.restore_dataset(db, dataset_id=dataset_id, user=user)
    return DatasetOut.model_validate(dataset)


@router.get("/datasets/{dataset_id}/events", response_model=EventListResponse)
def list_events(
    dataset_id: uuid.UUID,
    case_id: str | None = Query(default=None),
    activity: str | None = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> EventListResponse:
    items, total = dataset_service.list_events(
        db, dataset_id=dataset_id, user=user,
        case_id=case_id, activity=activity, skip=skip, limit=limit,
    )
    return EventListResponse(
        items=[EventOut.model_validate(e) for e in items],
        total=total, skip=skip, limit=limit,
    )

"""Import routes (Phase 4). Thin handlers over
app/services/import_service.py.

Upload is multipart; everything else is JSON. When Redis is
unreachable at confirm/rerun time, the worker runs synchronously
in-process via FastAPI BackgroundTasks (same code path — see
app/workers/import_worker.py), so the endpoint still returns 200
with status ``running`` and the job reaches ``completed`` shortly
after.
"""

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.api.v1.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.data import (
    FieldMappingCreate,
    FieldMappingListResponse,
    FieldMappingOut,
    ImportJobListResponse,
    ImportJobOut,
    MappingRequest,
    MappingResponse,
    QualityReportOut,
    ValidationErrorListResponse,
    ValidationErrorOut,
)
from app.services import import_service
from app.workers.import_worker import process_import_job

router = APIRouter(tags=["imports"])


def _to_job_out(job, report=None) -> ImportJobOut:
    out = ImportJobOut.model_validate(job)
    if report is not None:
        out.quality_report = QualityReportOut.model_validate(report)
    return out


@router.post(
    "/websites/{website_id}/imports",
    response_model=ImportJobOut,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a CSV event log (starts an import job)",
)
async def upload_import(
    website_id: uuid.UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ImportJobOut:
    content = await file.read()
    job, _columns = import_service.create_import(
        db, website_id=website_id, user=user,
        filename=file.filename or "upload.csv", content=content,
    )
    return _to_job_out(job)


@router.get("/websites/{website_id}/imports", response_model=ImportJobListResponse)
def list_imports(
    website_id: uuid.UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ImportJobListResponse:
    items, total = import_service.list_imports(
        db, website_id=website_id, user=user, skip=skip, limit=limit
    )
    return ImportJobListResponse(
        items=[ImportJobOut.model_validate(j) for j in items],
        total=total, skip=skip, limit=limit,
    )


@router.get("/imports/{job_id}", response_model=ImportJobOut)
def get_import(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ImportJobOut:
    job, report = import_service.get_import(db, job_id=job_id, user=user)
    return _to_job_out(job, report)


@router.post("/imports/{job_id}/mapping", response_model=MappingResponse)
def apply_mapping(
    job_id: uuid.UUID,
    payload: MappingRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MappingResponse:
    job, report = import_service.apply_mapping(
        db, job_id=job_id, user=user, mapping=payload.mapping,
        saved_mapping_id=payload.saved_mapping_id,
        save_as_name=payload.save_as_name,
    )
    return MappingResponse(
        job=_to_job_out(job, report),
        quality_report=QualityReportOut.model_validate(report),
    )


@router.get(
    "/imports/{job_id}/validation-errors",
    response_model=ValidationErrorListResponse,
)
def list_validation_errors(
    job_id: uuid.UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ValidationErrorListResponse:
    items, total = import_service.list_validation_errors(
        db, job_id=job_id, user=user, skip=skip, limit=limit
    )
    return ValidationErrorListResponse(
        items=[ValidationErrorOut.model_validate(e) for e in items],
        total=total, skip=skip, limit=limit,
    )


@router.post("/imports/{job_id}/confirm", response_model=ImportJobOut)
def confirm_import(
    job_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ImportJobOut:
    job, needs_sync_fallback = import_service.confirm_import(
        db, job_id=job_id, user=user
    )
    if needs_sync_fallback:
        background_tasks.add_task(process_import_job, str(job.id))
    return _to_job_out(job)


@router.post("/imports/{job_id}/rerun", response_model=ImportJobOut)
def rerun_import(
    job_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ImportJobOut:
    job, needs_sync_fallback = import_service.rerun_import(
        db, job_id=job_id, user=user
    )
    if needs_sync_fallback:
        background_tasks.add_task(process_import_job, str(job.id))
    return _to_job_out(job)


@router.get(
    "/websites/{website_id}/field-mappings",
    response_model=FieldMappingListResponse,
)
def list_field_mappings(
    website_id: uuid.UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FieldMappingListResponse:
    items, total = import_service.list_field_mappings(
        db, website_id=website_id, user=user, skip=skip, limit=limit
    )
    return FieldMappingListResponse(
        items=[FieldMappingOut.model_validate(m) for m in items],
        total=total, skip=skip, limit=limit,
    )


@router.post(
    "/websites/{website_id}/field-mappings",
    response_model=FieldMappingOut,
    status_code=status.HTTP_201_CREATED,
)
def save_field_mapping(
    website_id: uuid.UUID,
    payload: FieldMappingCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FieldMappingOut:
    record = import_service.save_field_mapping(
        db, website_id=website_id, user=user, name=payload.name,
        mapping=payload.mapping,
    )
    return FieldMappingOut.model_validate(record)

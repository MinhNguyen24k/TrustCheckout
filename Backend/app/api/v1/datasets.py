"""Data Management API — /api/v1/organizations/{org_id}/imports and
/datasets (Phase 4, Workflow 5). All routes are organization-scoped
and role-checked; a non-member gets 404, a Viewer is read-only.

Flow: upload a CSV -> preview with a column mapping (validation only,
nothing committed) -> confirm (valid rows become a Dataset).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import require_permission
from app.models.data import ImportJobStatus
from app.schemas.datasets import (
    ConfirmImportRequest,
    ConfirmImportResponse,
    DatasetResponse,
    ImportErrorResponse,
    ImportJobResponse,
    ImportPreviewResponse,
    ImportUploadResponse,
    MappingPreviewRequest,
    PreviewErrorItem,
)
from app.schemas.pagination import page_params, paginate
from app.services import data_service as service
from app.services import import_validation as validation

router = APIRouter(prefix="/organizations/{org_id}", tags=["data"])


def _job_response(job) -> dict:
    return service.import_response(job, include_mapping=True)


@router.post("/imports", status_code=201, response_model=ImportUploadResponse)
async def upload_import(
    org_and_member: Annotated[tuple, Depends(require_permission("import.create"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    website_id: Annotated[uuid.UUID, Form()],
    file: Annotated[UploadFile, File()],
    name: Annotated[str | None, Form(max_length=200)] = None,
):
    org, _ = org_and_member
    content = await file.read()
    job, columns = await service.create_import(
        db, settings, org.id, website_id, name, file.filename or "upload.csv", content
    )
    return ImportUploadResponse(
        import_job=ImportJobResponse(**_job_response(job)),
        columns=columns,
        suggested_mapping=validation.suggest_mapping(columns),
    )


@router.get("/imports", response_model=dict)
async def list_imports(
    org_and_member: Annotated[tuple, Depends(require_permission("import.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    status: Annotated[ImportJobStatus | None, Query()] = None,
    website_id: Annotated[uuid.UUID | None, Query()] = None,
):
    org, _ = org_and_member
    page, page_size = pagination
    rows, total = await service.list_imports(db, org.id, page, page_size, status, website_id)
    return paginate([service.import_response(job) for job in rows], total, page, page_size)


@router.get("/imports/{import_id}", response_model=ImportJobResponse)
async def get_import(
    import_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("import.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    job = await service.get_import(db, org.id, import_id)
    return ImportJobResponse(**_job_response(job))


@router.get("/imports/{import_id}/errors", response_model=dict)
async def list_import_errors(
    import_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("import.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
):
    org, _ = org_and_member
    page, page_size = pagination
    job = await service.get_import(db, org.id, import_id)
    rows, total = await service.list_import_errors(db, job, page, page_size)
    return paginate(
        [ImportErrorResponse(**service.import_error_response(e)) for e in rows],
        total,
        page,
        page_size,
    )


@router.post("/imports/{import_id}/preview", response_model=ImportPreviewResponse)
async def preview_import(
    payload: MappingPreviewRequest,
    import_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("import.create"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    org, _ = org_and_member
    job = await service.get_import(db, org.id, import_id)
    result = await service.preview_import(db, settings, job, payload.mapping)
    return ImportPreviewResponse(
        import_job=ImportJobResponse(**_job_response(job)),
        quality_report=service.quality_report_response(job),
        errors=[
            PreviewErrorItem(
                row_number=e.row_number,
                event_id=e.event_id,
                code=e.code,
                field=e.field,
                message=e.message,
            )
            for e in result.errors[:100]
        ],
    )


@router.post("/imports/{import_id}/confirm", status_code=201, response_model=ConfirmImportResponse)
async def confirm_import(
    payload: ConfirmImportRequest,
    import_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("import.create"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    org, _ = org_and_member
    job = await service.get_import(db, org.id, import_id)
    job, dataset = await service.confirm_import(db, settings, job, payload.name)
    return ConfirmImportResponse(
        import_job=ImportJobResponse(**_job_response(job)),
        dataset=DatasetResponse(**service.dataset_response(dataset, job.id)),
    )


@router.get("/datasets", response_model=dict)
async def list_datasets(
    org_and_member: Annotated[tuple, Depends(require_permission("dataset.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    website_id: Annotated[uuid.UUID | None, Query()] = None,
):
    org, _ = org_and_member
    page, page_size = pagination
    rows, total = await service.list_datasets(db, org.id, page, page_size, website_id)
    return paginate(await service.dataset_responses(db, rows), total, page, page_size)


@router.get("/datasets/{dataset_id}", response_model=DatasetResponse)
async def get_dataset(
    dataset_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("dataset.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    dataset = await service.get_dataset(db, org.id, dataset_id)
    return DatasetResponse(**await service.dataset_response_for(db, dataset))


@router.get("/datasets/{dataset_id}/events", response_model=dict)
async def list_events(
    dataset_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("dataset.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    activity: Annotated[str | None, Query(max_length=200)] = None,
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    case_id: Annotated[str | None, Query(max_length=200)] = None,
):
    org, _ = org_and_member
    page, page_size = pagination
    dataset = await service.get_dataset(db, org.id, dataset_id)
    rows, total = await service.list_events(
        db, dataset, page, page_size, activity, start, end, case_id
    )
    return paginate([service.event_response(e) for e in rows], total, page, page_size)


@router.delete("/datasets/{dataset_id}")
async def delete_dataset(
    dataset_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("dataset.delete"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    dataset = await service.get_dataset(db, org.id, dataset_id)
    await service.delete_dataset(db, dataset)
    return {"status": "ok"}

"""Data Management service — CSV import jobs and datasets (Phase 4,
Workflow 5).

Flow (Workflow 5 steps 2–16):
1. ``create_import`` — upload a CSV (size/type checked, stored under
   the configured storage path, columns detected). Status ``queued``.
2. ``preview_import`` — the caller maps source columns to canonical
   fields; every row is validated, nothing is committed. The
   DataQualityReport (counts + per-code breakdown + stored row errors)
   is saved on the job. Status ``previewed``.
3. ``confirm_import`` — the valid rows are committed as Events in a
   new Dataset. Status ``completed`` (no invalid rows) or
   ``partially_completed`` (some rows were invalid and were reported,
   not imported). With zero valid rows the job becomes ``failed`` and
   no dataset is created.

Import is synchronous in Phase 4 (the ``processing`` status is a
transient step inside ``confirm_import``). A background worker
(Phase 5) can reuse the same lifecycle for large files; the API and
statuses do not change.

Storage: files are written as ``{import_job_id}.csv`` inside
``settings.storage_path``. The user-supplied file name is never used
as a path (path traversal), and is only recorded as metadata.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.data import (
    Dataset,
    Event,
    ImportError,
    ImportJob,
    ImportJobStatus,
)
from app.models.website import Website
from app.services import import_validation as validation

# Only the first N row errors are stored as ImportError rows; the
# quality report's error_breakdown still counts every error.
MAX_STORED_ERRORS = 1000


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def _storage_file(settings: Settings, stored_filename: str) -> Path:
    return Path(settings.storage_path) / stored_filename


async def get_website_in_org(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID
) -> Website:
    website = await db.get(Website, website_id)
    if website is None or website.organization_id != organization_id:
        raise HTTPException(status_code=404, detail="Website not found")
    return website


async def get_import(
    db: AsyncSession, organization_id: uuid.UUID, import_id: uuid.UUID
) -> ImportJob:
    job = await db.get(ImportJob, import_id)
    if job is None or job.organization_id != organization_id:
        raise HTTPException(status_code=404, detail="Import job not found")
    return job


async def get_dataset(
    db: AsyncSession, organization_id: uuid.UUID, dataset_id: uuid.UUID
) -> Dataset:
    dataset = await db.get(Dataset, dataset_id)
    if dataset is None or dataset.organization_id != organization_id:
        raise HTTPException(status_code=404, detail="Dataset not found")
    return dataset


async def create_import(
    db: AsyncSession,
    settings: Settings,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    name: str | None,
    filename: str,
    content: bytes,
) -> tuple[ImportJob, list[str]]:
    """Store an uploaded CSV and detect its columns. Raises 404 (website
    not in this org), 413 (too large) or 422 (not a CSV / unreadable)."""
    await get_website_in_org(db, organization_id, website_id)
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the {settings.max_upload_size_mb} MB upload limit",
        )
    if not filename.lower().endswith(".csv"):
        raise HTTPException(status_code=422, detail="Only .csv files can be imported")
    try:
        columns = validation.detect_columns(content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    job = ImportJob(
        organization_id=organization_id,
        website_id=website_id,
        name=(name.strip() if name and name.strip() else Path(filename).stem[:200]),
        source_filename=Path(filename).name[:255],
        stored_filename="",  # set below, once the id exists
        status=ImportJobStatus.QUEUED,
        detected_columns=columns,
    )
    db.add(job)
    await db.flush()  # assigns job.id
    job.stored_filename = f"{job.id}.csv"
    storage_dir = Path(settings.storage_path)
    storage_dir.mkdir(parents=True, exist_ok=True)
    _storage_file(settings, job.stored_filename).write_bytes(content)
    await db.commit()
    await db.refresh(job)
    return job, columns


async def _read_stored_file(settings: Settings, job: ImportJob) -> bytes:
    path = _storage_file(settings, job.stored_filename)
    try:
        return path.read_bytes()
    except OSError as exc:
        raise HTTPException(
            status_code=500, detail="The uploaded file is no longer available in storage"
        ) from exc


async def _existing_event_ids(db: AsyncSession, website_id: uuid.UUID) -> set[str]:
    rows = await db.execute(select(Event.event_id).where(Event.website_id == website_id))
    return set(rows.scalars().all())


def _save_quality_report(
    db: AsyncSession, job: ImportJob, result: validation.ValidationResult
) -> None:
    job.total_rows = result.total_rows
    job.valid_rows = result.valid_rows
    job.invalid_rows = result.invalid_rows
    job.duplicate_rows = result.duplicate_rows
    job.error_breakdown = result.error_breakdown


async def preview_import(
    db: AsyncSession,
    settings: Settings,
    job: ImportJob,
    mapping: dict[str, str],
) -> validation.ValidationResult:
    """Validate every row against the mapping and store the quality
    report. Nothing is committed as events. Only a ``queued`` job can
    be previewed (409 otherwise)."""
    if job.status != ImportJobStatus.QUEUED:
        raise HTTPException(
            status_code=409,
            detail=f"Import job is {job.status.value}; only a queued job can be previewed",
        )
    try:
        validation.validate_mapping(job.detected_columns, mapping)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    content = await _read_stored_file(settings, job)
    existing = await _existing_event_ids(db, job.website_id)
    try:
        result = validation.validate_rows(content, mapping, existing, settings.max_import_rows)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # Replace any previous errors (a re-preview is not possible via the
    # API, but the code stays correct if the lifecycle ever allows it).
    await db.execute(ImportError.__table__.delete().where(ImportError.import_job_id == job.id))
    job.mapping = mapping
    _save_quality_report(db, job, result)
    for error in result.errors[:MAX_STORED_ERRORS]:
        db.add(
            ImportError(
                import_job_id=job.id,
                row_number=error.row_number,
                event_id=error.event_id,
                code=error.code,
                field=error.field,
                message=error.message,
            )
        )
    job.status = ImportJobStatus.PREVIEWED
    await db.commit()
    await db.refresh(job)
    return result


async def confirm_import(
    db: AsyncSession,
    settings: Settings,
    job: ImportJob,
    name: str | None,
) -> tuple[ImportJob, Dataset]:
    """Commit the previewed job's valid rows as a new Dataset. Only a
    ``previewed`` job can be confirmed (409 otherwise). With zero valid
    rows the job becomes ``failed`` and the confirm is rejected (422)
    — an empty dataset would be a meaningless artefact."""
    if job.status != ImportJobStatus.PREVIEWED:
        raise HTTPException(
            status_code=409,
            detail=f"Import job is {job.status.value}; only a previewed job can be confirmed",
        )
    if job.valid_rows == 0:
        job.status = ImportJobStatus.FAILED
        job.failure_reason = "No valid rows to import: every row failed validation"
        await db.commit()
        await db.refresh(job)
        raise HTTPException(
            status_code=422,
            detail="No valid rows to import: every row failed validation",
        )
    content = await _read_stored_file(settings, job)
    existing = await _existing_event_ids(db, job.website_id)
    try:
        result = validation.validate_rows(
            content, job.mapping or {}, existing, settings.max_import_rows
        )
    except ValueError as exc:
        job.status = ImportJobStatus.FAILED
        job.failure_reason = str(exc)
        await db.commit()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result.valid_rows == 0:  # the data changed under us; do not commit nothing
        job.status = ImportJobStatus.FAILED
        job.failure_reason = "No valid rows to import on re-validation"
        await db.commit()
        raise HTTPException(status_code=422, detail="No valid rows to import on re-validation")

    job.status = ImportJobStatus.PROCESSING
    await db.flush()
    dataset = Dataset(
        organization_id=job.organization_id,
        website_id=job.website_id,
        name=(name.strip() if name and name.strip() else job.name),
        source_filename=job.source_filename,
        total_events=len(result.valid_events),
    )
    db.add(dataset)
    await db.flush()
    for event in result.valid_events:
        db.add(
            Event(
                organization_id=job.organization_id,
                dataset_id=dataset.id,
                website_id=job.website_id,
                event_id=event["event_id"],
                case_id=event["case_id"],
                activity=event["activity"],
                timestamp=event["timestamp"],
                page_url=event["page_url"],
                resource=event["resource"],
                attributes=event["attributes"],
            )
        )
    try:
        await db.flush()
    except IntegrityError as exc:  # a duplicate slipped past validation
        await db.rollback()
        job.status = ImportJobStatus.FAILED
        job.failure_reason = "A duplicate event_id was found while committing the import"
        await db.commit()
        raise HTTPException(
            status_code=409, detail="A duplicate event_id was found while committing the import"
        ) from exc
    job.dataset_id = dataset.id
    job.status = (
        ImportJobStatus.COMPLETED if job.invalid_rows == 0 else ImportJobStatus.PARTIALLY_COMPLETED
    )
    await db.commit()
    await db.refresh(job)
    await db.refresh(dataset)
    return job, dataset


async def list_imports(
    db: AsyncSession,
    organization_id: uuid.UUID,
    page: int,
    page_size: int,
    status: ImportJobStatus | None = None,
    website_id: uuid.UUID | None = None,
) -> tuple[list[ImportJob], int]:
    stmt = select(ImportJob).where(ImportJob.organization_id == organization_id)
    if status is not None:
        stmt = stmt.where(ImportJob.status == status)
    if website_id is not None:
        stmt = stmt.where(ImportJob.website_id == website_id)
    count = await db.execute(select(func.count()).select_from(stmt.subquery()))
    total = int(count.scalar_one())
    rows = await db.execute(
        stmt.order_by(ImportJob.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return list(rows.scalars().all()), total


async def list_import_errors(
    db: AsyncSession, job: ImportJob, page: int, page_size: int
) -> tuple[list[ImportError], int]:
    stmt = select(ImportError).where(ImportError.import_job_id == job.id)
    count = await db.execute(select(func.count()).select_from(stmt.subquery()))
    total = int(count.scalar_one())
    rows = await db.execute(
        stmt.order_by(ImportError.row_number).offset((page - 1) * page_size).limit(page_size)
    )
    return list(rows.scalars().all()), total


async def list_datasets(
    db: AsyncSession,
    organization_id: uuid.UUID,
    page: int,
    page_size: int,
    website_id: uuid.UUID | None = None,
) -> tuple[list[Dataset], int]:
    stmt = select(Dataset).where(Dataset.organization_id == organization_id)
    if website_id is not None:
        stmt = stmt.where(Dataset.website_id == website_id)
    count = await db.execute(select(func.count()).select_from(stmt.subquery()))
    total = int(count.scalar_one())
    rows = await db.execute(
        stmt.order_by(Dataset.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return list(rows.scalars().all()), total


async def delete_dataset(db: AsyncSession, dataset: Dataset) -> None:
    """Delete a dataset and its events. Import jobs that created it are
    kept (with their quality reports) and their ``dataset_id`` is
    cleared, so the import history is not rewritten."""
    await db.execute(
        ImportJob.__table__.update()
        .where(ImportJob.dataset_id == dataset.id)
        .values(dataset_id=None)
    )
    await db.delete(dataset)
    await db.commit()


async def list_events(
    db: AsyncSession,
    dataset: Dataset,
    page: int,
    page_size: int,
    activity: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    case_id: str | None = None,
) -> tuple[list[Event], int]:
    stmt = select(Event).where(Event.dataset_id == dataset.id)
    if activity is not None:
        stmt = stmt.where(Event.activity == activity)
    if start is not None:
        stmt = stmt.where(Event.timestamp >= start)
    if end is not None:
        stmt = stmt.where(Event.timestamp <= end)
    if case_id is not None:
        stmt = stmt.where(Event.case_id == case_id)
    count = await db.execute(select(func.count()).select_from(stmt.subquery()))
    total = int(count.scalar_one())
    rows = await db.execute(
        stmt.order_by(Event.timestamp, Event.event_id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows.scalars().all()), total


def quality_report_response(job: ImportJob) -> dict:
    return {
        "total_rows": job.total_rows,
        "valid_rows": job.valid_rows,
        "invalid_rows": job.invalid_rows,
        "duplicate_rows": job.duplicate_rows,
        "error_breakdown": job.error_breakdown or {},
        "failure_reason": job.failure_reason,
    }


def import_response(job: ImportJob, include_mapping: bool = False) -> dict:
    body = {
        "id": str(job.id),
        "organization_id": str(job.organization_id),
        "website_id": str(job.website_id),
        "dataset_id": str(job.dataset_id) if job.dataset_id else None,
        "name": job.name,
        "source_filename": job.source_filename,
        "status": job.status.value,
        "detected_columns": job.detected_columns or [],
        "quality_report": quality_report_response(job),
        "created_at": _iso(job.created_at),
        "updated_at": _iso(job.updated_at),
    }
    if include_mapping:
        body["mapping"] = job.mapping
    return body


async def import_job_ids_for_datasets(
    db: AsyncSession, dataset_ids: list[uuid.UUID]
) -> dict[uuid.UUID, uuid.UUID]:
    """{dataset_id: import_job_id} for the given datasets, in one query.
    The link lives only on ImportJob.dataset_id (see models/data.py)."""
    if not dataset_ids:
        return {}
    rows = await db.execute(
        select(ImportJob.dataset_id, ImportJob.id).where(ImportJob.dataset_id.in_(dataset_ids))
    )
    return {dataset_id: job_id for dataset_id, job_id in rows.all() if dataset_id is not None}


async def dataset_response_for(db: AsyncSession, dataset: Dataset) -> dict:
    job_ids = await import_job_ids_for_datasets(db, [dataset.id])
    return dataset_response(dataset, job_ids.get(dataset.id))


async def dataset_responses(db: AsyncSession, datasets: list[Dataset]) -> list[dict]:
    job_ids = await import_job_ids_for_datasets(db, [d.id for d in datasets])
    return [dataset_response(d, job_ids.get(d.id)) for d in datasets]


def dataset_response(dataset: Dataset, import_job_id: uuid.UUID | None = None) -> dict:
    return {
        "id": str(dataset.id),
        "organization_id": str(dataset.organization_id),
        "website_id": str(dataset.website_id),
        "import_job_id": str(import_job_id) if import_job_id else None,
        "name": dataset.name,
        "source_filename": dataset.source_filename,
        "total_events": dataset.total_events,
        "created_at": _iso(dataset.created_at),
        "updated_at": _iso(dataset.updated_at),
    }


def event_response(event: Event) -> dict:
    return {
        "id": str(event.id),
        "dataset_id": str(event.dataset_id),
        "organization_id": str(event.organization_id),
        "website_id": str(event.website_id),
        "event_id": event.event_id,
        "case_id": event.case_id,
        "activity": event.activity,
        "timestamp": _iso(event.timestamp),
        "page_url": event.page_url,
        "resource": event.resource,
        "attributes": event.attributes or {},
    }


def import_error_response(error: ImportError) -> dict:
    return {
        "id": str(error.id),
        "import_job_id": str(error.import_job_id),
        "row_number": error.row_number,
        "event_id": error.event_id,
        "code": error.code,
        "field": error.field,
        "message": error.message,
    }

"""Import service (Phase 4): upload, mapping + validation dry-run,
confirm / rerun (enqueue), field mappings.

Rules:
- Tenant isolation first: a non-member gets 404 for a website/job
  in another org; a member without the write permission gets 403.
- Write permission is ``imports:manage`` (Owner/Admin/Analyst);
  Viewer is read-only.
- Upload validates: ``.csv`` only, max 10 MB, UTF-8/UTF-8-SIG,
  non-empty header without duplicate columns. It creates the job
  (status ``uploaded``) AND a draft Dataset row in one commit.
- Mapping validates that every REQUIRED canonical field
  (case_id, activity, timestamp) is mapped, then runs a validation
  dry-run over the stored file and stores the DataQualityReport +
  ValidationError rows. Bad rows are quarantined, never silently
  dropped; zero valid rows fails the job.
- Confirm/rerun only enqueue: the worker (app/workers/import_worker)
  does the heavy work. Enqueue failure (Redis unreachable) is NOT
  an error — the router runs the same worker function in-process
  via FastAPI BackgroundTasks (see docs/decisions/phase4-*).
"""

import io
import logging
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.exceptions import conflict, not_found, validation_error
from app.core.storage import get_storage_adapter
from app.models.data import (
    CANONICAL_FIELDS,
    DataQualityReport,
    ImportJob,
)
from app.models.user import User
from app.repositories.data import (
    DatasetRepository,
    FieldMappingRepository,
    ImportJobRepository,
    QualityReportRepository,
    ValidationErrorRepository,
)
from app.repositories.organization import log_activity
from app.security.permissions import Role, require_permission
from app.services.data_quality import (
    MAX_FILE_SIZE_BYTES,
    detect_columns,
    validate_mapping,
    validate_rows,
)
from app.services.organization_service import get_membership_or_404
from app.services.website_service import _get_website_for_user

logger = logging.getLogger(__name__)


def _require_imports_manage(member_role: str) -> None:
    require_permission(Role(member_role), "imports:manage")


def _get_job_for_user(
    db: Session, job_id: uuid.UUID, user: User
) -> tuple[ImportJob, object]:
    """Load a job + the caller's membership of its org (404 for
    non-members, exactly like the Phase 2 website lookups)."""
    job = ImportJobRepository(db).get_by_id(job_id)
    if job is None:
        raise not_found("Import job not found")
    member = get_membership_or_404(db, job.organization_id, user.id)
    return job, member


def _job_report(db: Session, job: ImportJob) -> DataQualityReport | None:
    return QualityReportRepository(db).get_by_job(job.id)


def create_import(
    db: Session, *, website_id: uuid.UUID, user: User,
    filename: str, content: bytes,
) -> tuple[ImportJob, list[str]]:
    """Validate + store an uploaded CSV, create the draft Dataset and
    the ImportJob. Returns (job, detected_columns)."""
    website, member = _get_website_for_user(db, website_id, user)
    _require_imports_manage(member.role)
    safe_name = Path(filename).name.strip() or "upload.csv"
    if not safe_name.lower().endswith(".csv"):
        raise validation_error("Only .csv files are accepted (file must end in .csv)")
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise validation_error(
            f"File is larger than the 10 MB limit ({len(content)} bytes)"
        )
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise validation_error(
            "File must be UTF-8 (or UTF-8 with BOM) encoded"
        ) from None
    try:
        columns = detect_columns(io.StringIO(text))
    except ValueError as exc:
        raise validation_error(str(exc)) from exc

    datasets = DatasetRepository(db)
    dataset_name = Path(safe_name).stem or "dataset"
    dataset = datasets.create(
        website_id=website.id, organization_id=website.organization_id,
        name=dataset_name, source_filename=safe_name, created_by=user.id,
    )
    jobs = ImportJobRepository(db)
    job = jobs.create(
        website_id=website.id, organization_id=website.organization_id,
        dataset_id=dataset.id, filename=safe_name, stored_path="",
        file_size_bytes=len(content), created_by=user.id,
    )
    stored_path = f"datasets/{website.id}/{job.id}/{safe_name}"
    job.stored_path = stored_path
    job.columns = columns
    db.flush()
    try:
        get_storage_adapter().save(stored_path, content)
    except Exception:
        db.rollback()
        raise
    log_activity(
        db, organization_id=website.organization_id, user_id=user.id,
        action="dataset.created", entity_type="dataset", entity_id=dataset.id,
    )
    db.commit()
    db.refresh(job)
    return job, columns


def list_imports(
    db: Session, *, website_id: uuid.UUID, user: User, skip: int = 0, limit: int = 20,
) -> tuple[list[ImportJob], int]:
    website, member = _get_website_for_user(db, website_id, user)
    require_permission(Role(member.role), "imports:read")
    return ImportJobRepository(db).list_for_website(website.id, skip=skip, limit=limit)


def get_import(
    db: Session, *, job_id: uuid.UUID, user: User,
) -> tuple[ImportJob, DataQualityReport | None]:
    job, member = _get_job_for_user(db, job_id, user)
    require_permission(Role(member.role), "imports:read")
    return job, _job_report(db, job)


def list_validation_errors(
    db: Session, *, job_id: uuid.UUID, user: User, skip: int = 0, limit: int = 20,
):
    job, member = _get_job_for_user(db, job_id, user)
    require_permission(Role(member.role), "imports:read")
    return ValidationErrorRepository(db).list_for_job(job.id, skip=skip, limit=limit)


def apply_mapping(
    db: Session, *, job_id: uuid.UUID, user: User,
    mapping: dict[str, str] | None, saved_mapping_id: uuid.UUID | None,
    save_as_name: str | None,
) -> tuple[ImportJob, DataQualityReport]:
    """Validate a mapping, run the validation dry-run, store the
    report + error rows. Returns (job, report)."""
    job, member = _get_job_for_user(db, job_id, user)
    _require_imports_manage(member.role)
    if job.status not in ("uploaded", "validated"):
        raise validation_error(
            f"Cannot map an import job in status '{job.status}' "
            "(expected 'uploaded' or 'validated')"
        )
    mappings = FieldMappingRepository(db)
    saved = None
    if saved_mapping_id is not None:
        saved = mappings.get_by_id(saved_mapping_id)
        if saved is None or saved.website_id != job.website_id:
            raise not_found("Saved mapping not found")
    effective = dict(mapping) if mapping is not None else None
    if effective is None:
        if saved is None:
            raise validation_error("Provide 'mapping' or 'saved_mapping_id'")
        effective = dict(saved.mapping)
    if not isinstance(effective, dict) or not effective:
        raise validation_error("mapping must be a non-empty object")
    for key, value in effective.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise validation_error("mapping must be {csv_column: canonical_field} strings")
    columns = list(job.columns or [])
    if not columns:
        # Defensive: jobs created before columns were stored.
        with get_storage_adapter().open_text(job.stored_path) as handle:
            columns = detect_columns(handle)
    problems = validate_mapping(effective, columns)
    if problems:
        raise validation_error("Invalid mapping: " + "; ".join(problems))

    # Save / update the reusable mapping, if requested.
    mapping_id = saved.id if saved is not None else None
    if mapping is not None and saved is not None:
        mappings.update(saved, mapping=dict(mapping))
        mapping_id = saved.id
    if save_as_name is not None:
        if mappings.get_by_website_and_name(job.website_id, save_as_name) is not None:
            raise conflict(f"A saved mapping named '{save_as_name}' already exists")
        created = mappings.create(
            website_id=job.website_id, organization_id=job.organization_id,
            name=save_as_name, mapping=dict(effective), created_by=user.id,
        )
        mapping_id = created.id

    jobs = ImportJobRepository(db)
    jobs.update(job, status="validating", mapping_id=mapping_id,
                mapping_snapshot=dict(effective))
    db.flush()
    try:
        with get_storage_adapter().open_text(job.stored_path) as handle:
            summary, _valid = validate_rows(
                handle, mapping=effective, dataset_id=job.dataset_id or job.id
            )
    except ValueError as exc:
        jobs.update(job, status="failed", error_message=str(exc))
        db.commit()
        raise validation_error(str(exc)) from exc
    ValidationErrorRepository(db).replace_for_job(
        job.id,
        [
            {"row_number": e.row_number, "field": e.field, "code": e.code,
             "message": e.message}
            for e in summary.errors
        ],
    )
    report = QualityReportRepository(db).upsert_for_job(
        job_id=job.id, dataset_id=job.dataset_id,
        total_rows=summary.total_rows, valid_rows=summary.valid_rows,
        invalid_rows=summary.invalid_rows,
        missing_by_field=summary.missing_by_field,
        duplicate_event_ids=summary.duplicate_event_ids,
        out_of_order_events=summary.out_of_order_events,
    )
    if summary.valid_rows == 0:
        jobs.update(
            job, status="failed",
            error_message=f"No valid rows: {summary.total_rows} rows, "
            f"{summary.invalid_rows} invalid",
        )
    else:
        jobs.update(job, status="validated", error_message=None)
    db.commit()
    db.refresh(job)
    return job, report


def _enqueue_or_fallback(db: Session, job: ImportJob) -> bool:
    """Try to enqueue the job on RQ. Returns True when enqueued,
    False when the caller should run it in-process (Redis
    unreachable — the worker code path is identical)."""
    from app.workers.import_worker import enqueue_import_job

    return enqueue_import_job(str(job.id))


def confirm_import(
    db: Session, *, job_id: uuid.UUID, user: User,
) -> tuple[ImportJob, bool]:
    """Mark the job running and enqueue it. Returns (job,
    needs_sync_fallback): when True the router must run the worker
    in-process via BackgroundTasks."""
    job, member = _get_job_for_user(db, job_id, user)
    _require_imports_manage(member.role)
    if job.status != "validated":
        raise validation_error(
            f"Cannot confirm an import job in status '{job.status}' "
            "(expected 'validated' — map the file and review validation first)"
        )
    ImportJobRepository(db).update(job, status="running", progress=0, error_message=None)
    db.commit()
    db.refresh(job)
    enqueued = _enqueue_or_fallback(db, job)
    return job, not enqueued


def rerun_import(
    db: Session, *, job_id: uuid.UUID, user: User,
) -> tuple[ImportJob, bool]:
    """Re-run a completed/failed job on the same file + mapping
    (same dataset id; the worker replaces the dataset's events, so
    a rerun is idempotent)."""
    job, member = _get_job_for_user(db, job_id, user)
    _require_imports_manage(member.role)
    if job.status not in ("completed", "failed"):
        raise validation_error(
            f"Cannot rerun an import job in status '{job.status}' "
            "(expected 'completed' or 'failed')"
        )
    if job.mapping_snapshot is None and job.mapping_id is None:
        raise validation_error("This job has no mapping to rerun with")
    ImportJobRepository(db).update(job, status="running", progress=0, error_message=None)
    db.commit()
    db.refresh(job)
    enqueued = _enqueue_or_fallback(db, job)
    return job, not enqueued


def list_field_mappings(
    db: Session, *, website_id: uuid.UUID, user: User, skip: int = 0, limit: int = 20,
):
    website, member = _get_website_for_user(db, website_id, user)
    require_permission(Role(member.role), "imports:read")
    return FieldMappingRepository(db).list_for_website(website.id, skip=skip, limit=limit)


def save_field_mapping(
    db: Session, *, website_id: uuid.UUID, user: User, name: str, mapping: dict[str, str],
):
    """Save a reusable mapping. The mapping must use only canonical
    fields and include the REQUIRED ones — a saved mapping that
    cannot be applied is useless, so it is rejected here."""
    website, member = _get_website_for_user(db, website_id, user)
    _require_imports_manage(member.role)
    unknown = sorted(set(mapping.values()) - CANONICAL_FIELDS)
    if unknown:
        raise validation_error(f"Unknown canonical field(s): {', '.join(unknown)}")
    missing = sorted(
        {"case_id", "activity", "timestamp"} - set(mapping.values())
    )
    if missing:
        raise validation_error(
            f"Mapping is missing required canonical field(s): {', '.join(missing)}"
        )
    mappings = FieldMappingRepository(db)
    if mappings.get_by_website_and_name(website.id, name) is not None:
        raise conflict(f"A saved mapping named '{name}' already exists")
    record = mappings.create(
        website_id=website.id, organization_id=website.organization_id,
        name=name, mapping=dict(mapping), created_by=user.id,
    )
    db.commit()
    db.refresh(record)
    return record

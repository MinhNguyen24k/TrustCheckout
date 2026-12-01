"""RQ import worker (Phase 4).

Entry points (both run the same function):
- ``python -m app.workers.import_worker`` — starts an RQ worker
  listening on the ``imports`` queue (used by the ``worker``
  service in Infra/docker-compose.yml).
- The ``rq worker imports`` CLI — the function is importable as
  ``app.workers.import_worker.process_import_job``.
- Tests / the synchronous fallback call ``process_import_job``
  directly (with an explicit session in tests).

Fallback contract (see docs/decisions/phase4-data-management.md):
when Redis is unreachable at enqueue time, the API runs this same
function in-process via FastAPI BackgroundTasks instead of failing
the confirm — same code path, logged as a warning.
"""

import logging
import uuid

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.storage import get_storage_adapter
from app.models.data import DatasetStatus, ImportJobStatus
from app.repositories.data import (
    DatasetRepository,
    EventRepository,
    FieldMappingRepository,
    ImportJobRepository,
    QualityReportRepository,
    ValidationErrorRepository,
)
from app.repositories.organization import log_activity
from app.services.data_quality import validate_rows

logger = logging.getLogger(__name__)

QUEUE_NAME = "imports"

# Overridable session factory: production code uses SessionLocal;
# tests rebind this to their in-memory TestingSessionLocal so the
# worker sees the same database as the API under test.
SESSION_FACTORY = SessionLocal


def enqueue_import_job(job_id: str) -> bool:
    """Enqueue ``process_import_job`` on RQ. Returns False (instead
    of raising) when Redis/RQ is unavailable, so the caller can fall
    back to running the job synchronously in-process."""
    try:
        from redis import Redis
        from rq import Queue

        from app.core.config import get_settings

        queue = Queue(QUEUE_NAME, connection=Redis.from_url(get_settings().redis_url))
        queue.enqueue("app.workers.import_worker.process_import_job", job_id)
        logger.info("Enqueued import job %s on queue '%s'", job_id, QUEUE_NAME)
        return True
    except Exception as exc:  # noqa: BLE001 - any Redis/RQ/URL failure means fallback
        logger.warning(
            "Could not enqueue import job %s on RQ (%s); "
            "caller will run it synchronously instead",
            job_id, exc,
        )
        return False


def _resolve_mapping(db: Session, job) -> dict | None:
    """The frozen snapshot if present, else the saved mapping it
    points at, else None."""
    if job.mapping_snapshot:
        return dict(job.mapping_snapshot)
    if job.mapping_id is not None:
        saved = FieldMappingRepository(db).get_by_id(job.mapping_id)
        if saved is not None:
            return dict(saved.mapping)
    return None


def process_import_job(job_id: str, db: Session | None = None) -> dict:
    """Run one import job to completion. Idempotent: the dataset's
    events are replaced wholesale, so a rerun yields the same event
    count. Returns a small status dict; never raises for a bad file
    (the job is marked ``failed`` with ``error_message`` instead —
    RQ must not retry a deterministically bad import forever).

    ``db`` is injectable for tests; otherwise a fresh session is
    opened from SESSION_FACTORY and closed here.
    """
    own_session = db is None
    session = db if db is not None else SESSION_FACTORY()
    try:
        return _run(session, uuid.UUID(job_id))
    finally:
        if own_session:
            session.close()


def _run(db: Session, job_uuid: uuid.UUID) -> dict:
    jobs = ImportJobRepository(db)
    job = jobs.get_by_id(job_uuid)
    if job is None:
        logger.error("Import job %s not found; nothing to process", job_uuid)
        return {"job_id": str(job_uuid), "status": "not_found"}
    datasets = DatasetRepository(db)
    dataset = datasets.get_by_id(job.dataset_id) if job.dataset_id else None
    try:
        mapping = _resolve_mapping(db, job)
        if mapping is None:
            raise ValueError("Import job has no mapping to apply")
        if dataset is None:
            raise ValueError("Import job has no dataset")
        jobs.update(job, status=ImportJobStatus.RUNNING.value, progress=10)
        db.commit()
        with get_storage_adapter().open_text(job.stored_path) as handle:
            summary, valid_rows = validate_rows(
                handle, mapping=mapping, dataset_id=dataset.id
            )
        jobs.update(job, progress=70)
        db.flush()
        EventRepository(db).replace_for_dataset(
            dataset.id,
            [
                {
                    "event_id": row.event_id,
                    "case_id": row.case_id,
                    "activity": row.activity,
                    "timestamp": row.timestamp,
                    "page_url": row.page_url,
                    "resource": row.resource,
                    "attributes": row.attributes,
                }
                for row in valid_rows
            ],
        )
        ValidationErrorRepository(db).replace_for_job(
            job.id,
            [
                {"row_number": e.row_number, "field": e.field, "code": e.code,
                 "message": e.message}
                for e in summary.errors
            ],
        )
        QualityReportRepository(db).upsert_for_job(
            job_id=job.id, dataset_id=dataset.id,
            total_rows=summary.total_rows, valid_rows=summary.valid_rows,
            invalid_rows=summary.invalid_rows,
            missing_by_field=summary.missing_by_field,
            duplicate_event_ids=summary.duplicate_event_ids,
            out_of_order_events=summary.out_of_order_events,
        )
        if summary.valid_rows == 0:
            datasets.update(
                dataset, row_count=summary.total_rows,
                valid_rows=0, invalid_rows=summary.invalid_rows,
            )
            jobs.update(
                job, status=ImportJobStatus.FAILED.value, progress=100,
                error_message=f"No valid rows: {summary.total_rows} rows, "
                f"{summary.invalid_rows} invalid",
            )
            db.commit()
            return {"job_id": str(job.id), "status": "failed",
                    "error": "no valid rows"}
        datasets.update(
            dataset, status=DatasetStatus.READY.value,
            row_count=summary.total_rows, valid_rows=summary.valid_rows,
            invalid_rows=summary.invalid_rows,
        )
        jobs.update(
            job, status=ImportJobStatus.COMPLETED.value, progress=100,
            error_message=None,
        )
        log_activity(
            db, organization_id=job.organization_id, user_id=job.created_by,
            action="import.completed", entity_type="import_job", entity_id=job.id,
        )
        db.commit()
        logger.info(
            "Import job %s completed: %d/%d rows valid",
            job.id, summary.valid_rows, summary.total_rows,
        )
        return {"job_id": str(job.id), "status": "completed",
                "valid_rows": summary.valid_rows,
                "total_rows": summary.total_rows}
    except Exception as exc:  # worker must mark the job failed, never raise
        db.rollback()
        job = jobs.get_by_id(job_uuid)
        if job is not None:
            jobs.update(
                job, status=ImportJobStatus.FAILED.value,
                error_message=str(exc),
            )
            db.commit()
        logger.exception("Import job %s failed", job_uuid)
        return {"job_id": str(job_uuid), "status": "failed", "error": str(exc)}


def main() -> None:
    """``python -m app.workers.import_worker``: run an RQ worker."""
    import logging as _logging

    from redis import Redis
    from rq import Queue, Worker

    from app.core.config import get_settings

    _logging.basicConfig(level=_logging.INFO)
    connection = Redis.from_url(get_settings().redis_url)
    worker = Worker([Queue(QUEUE_NAME, connection=connection)], connection=connection)
    logger.info("Starting RQ worker on queue '%s'", QUEUE_NAME)
    worker.work()


if __name__ == "__main__":
    main()

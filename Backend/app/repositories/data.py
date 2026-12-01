"""Data-management repositories (Phase 4).

Queries are tenant-scoped by ``organization_id`` / ``website_id``
where they list; single-object lookups deliberately do NOT check
membership — services load the row, then check membership of its
organisation and raise 404 for non-members (Phase 2 pattern).
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.data import (
    DataQualityReport,
    Dataset,
    Event,
    FieldMapping,
    ImportJob,
    ValidationError,
)


class DatasetRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self, *, website_id: uuid.UUID, organization_id: uuid.UUID, name: str,
        source_filename: str | None, created_by: uuid.UUID | None,
    ) -> Dataset:
        dataset = Dataset(
            website_id=website_id, organization_id=organization_id, name=name,
            source_filename=source_filename, created_by=created_by,
        )
        self.db.add(dataset)
        self.db.flush()
        return dataset

    def get_by_id(self, dataset_id: uuid.UUID) -> Dataset | None:
        return self.db.get(Dataset, dataset_id)

    def list_for_website(
        self, website_id: uuid.UUID, *, include_archived: bool = False,
        skip: int = 0, limit: int = 20,
    ) -> tuple[list[Dataset], int]:
        query = select(Dataset).where(Dataset.website_id == website_id)
        count_query = (
            select(func.count()).select_from(Dataset)
            .where(Dataset.website_id == website_id)
        )
        if not include_archived:
            query = query.where(Dataset.status != "archived")
            count_query = count_query.where(Dataset.status != "archived")
        total = self.db.scalar(count_query) or 0
        items = list(
            self.db.scalars(
                query.order_by(Dataset.created_at.desc()).offset(skip).limit(limit)
            )
        )
        return items, total

    def update(self, dataset: Dataset, **fields: object) -> Dataset:
        for key, value in fields.items():
            setattr(dataset, key, value)
        self.db.flush()
        return dataset


class ImportJobRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self, *, website_id: uuid.UUID, organization_id: uuid.UUID,
        dataset_id: uuid.UUID | None, filename: str, stored_path: str,
        file_size_bytes: int, created_by: uuid.UUID | None,
    ) -> ImportJob:
        job = ImportJob(
            website_id=website_id, organization_id=organization_id,
            dataset_id=dataset_id, filename=filename, stored_path=stored_path,
            file_size_bytes=file_size_bytes, created_by=created_by,
        )
        self.db.add(job)
        self.db.flush()
        return job

    def get_by_id(self, job_id: uuid.UUID) -> ImportJob | None:
        return self.db.get(ImportJob, job_id)

    def list_for_website(
        self, website_id: uuid.UUID, *, skip: int = 0, limit: int = 20,
    ) -> tuple[list[ImportJob], int]:
        total = self.db.scalar(
            select(func.count()).select_from(ImportJob)
            .where(ImportJob.website_id == website_id)
        ) or 0
        items = list(
            self.db.scalars(
                select(ImportJob).where(ImportJob.website_id == website_id)
                .order_by(ImportJob.created_at.desc())
                .offset(skip).limit(limit)
            )
        )
        return items, total

    def update(self, job: ImportJob, **fields: object) -> ImportJob:
        for key, value in fields.items():
            setattr(job, key, value)
        self.db.flush()
        return job


class FieldMappingRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self, *, website_id: uuid.UUID, organization_id: uuid.UUID, name: str,
        mapping: dict, created_by: uuid.UUID | None,
    ) -> FieldMapping:
        record = FieldMapping(
            website_id=website_id, organization_id=organization_id,
            name=name, mapping=mapping, created_by=created_by,
        )
        self.db.add(record)
        self.db.flush()
        return record

    def get_by_id(self, mapping_id: uuid.UUID) -> FieldMapping | None:
        return self.db.get(FieldMapping, mapping_id)

    def get_by_website_and_name(self, website_id: uuid.UUID, name: str) -> FieldMapping | None:
        return self.db.scalar(
            select(FieldMapping).where(
                FieldMapping.website_id == website_id, FieldMapping.name == name
            )
        )

    def list_for_website(
        self, website_id: uuid.UUID, *, skip: int = 0, limit: int = 20,
    ) -> tuple[list[FieldMapping], int]:
        total = self.db.scalar(
            select(func.count()).select_from(FieldMapping)
            .where(FieldMapping.website_id == website_id)
        ) or 0
        items = list(
            self.db.scalars(
                select(FieldMapping).where(FieldMapping.website_id == website_id)
                .order_by(FieldMapping.created_at.desc())
                .offset(skip).limit(limit)
            )
        )
        return items, total

    def update(self, record: FieldMapping, **fields: object) -> FieldMapping:
        for key, value in fields.items():
            setattr(record, key, value)
        self.db.flush()
        return record


class QualityReportRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_job(self, job_id: uuid.UUID) -> DataQualityReport | None:
        return self.db.scalar(
            select(DataQualityReport).where(DataQualityReport.import_job_id == job_id)
        )

    def get_latest_for_dataset(self, dataset_id: uuid.UUID) -> DataQualityReport | None:
        """Newest report that references this dataset (final runs
        write dataset_id; the dry-run report also gets it)."""
        return self.db.scalar(
            select(DataQualityReport)
            .where(DataQualityReport.dataset_id == dataset_id)
            .order_by(DataQualityReport.created_at.desc())
        )

    def upsert_for_job(
        self, *, job_id: uuid.UUID, dataset_id: uuid.UUID | None,
        total_rows: int, valid_rows: int, invalid_rows: int,
        missing_by_field: dict, duplicate_event_ids: int, out_of_order_events: int,
    ) -> DataQualityReport:
        """One report per job: replace the previous report for this
        job (a rerun re-validates from scratch)."""
        existing = self.get_by_job(job_id)
        if existing is not None:
            self.db.delete(existing)
            self.db.flush()
        report = DataQualityReport(
            import_job_id=job_id, dataset_id=dataset_id,
            total_rows=total_rows, valid_rows=valid_rows, invalid_rows=invalid_rows,
            missing_by_field=missing_by_field,
            duplicate_event_ids=duplicate_event_ids,
            out_of_order_events=out_of_order_events,
        )
        self.db.add(report)
        self.db.flush()
        return report


class ValidationErrorRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def replace_for_job(self, job_id: uuid.UUID, errors: list[dict]) -> None:
        """Delete previous errors for the job and insert the new set."""
        self.db.execute(
            ValidationError.__table__.delete().where(
                ValidationError.import_job_id == job_id
            )
        )
        for error in errors:
            self.db.add(ValidationError(import_job_id=job_id, **error))
        self.db.flush()

    def list_for_job(
        self, job_id: uuid.UUID, *, skip: int = 0, limit: int = 20,
    ) -> tuple[list[ValidationError], int]:
        total = self.db.scalar(
            select(func.count()).select_from(ValidationError)
            .where(ValidationError.import_job_id == job_id)
        ) or 0
        items = list(
            self.db.scalars(
                select(ValidationError)
                .where(ValidationError.import_job_id == job_id)
                .order_by(ValidationError.row_number.asc(), ValidationError.id.asc())
                .offset(skip).limit(limit)
            )
        )
        return items, total


class EventRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def replace_for_dataset(self, dataset_id: uuid.UUID, rows: list[dict]) -> int:
        """Delete all events of the dataset and insert ``rows``.
        This makes every (re)run idempotent: a rerun never doubles
        the event count."""
        self.db.execute(
            Event.__table__.delete().where(Event.dataset_id == dataset_id)
        )
        for row in rows:
            self.db.add(Event(dataset_id=dataset_id, **row))
        self.db.flush()
        return len(rows)

    def list_for_dataset(
        self, dataset_id: uuid.UUID, *, case_id: str | None = None,
        activity: str | None = None, skip: int = 0, limit: int = 20,
    ) -> tuple[list[Event], int]:
        query = select(Event).where(Event.dataset_id == dataset_id)
        count_query = (
            select(func.count()).select_from(Event)
            .where(Event.dataset_id == dataset_id)
        )
        if case_id is not None:
            query = query.where(Event.case_id == case_id)
            count_query = count_query.where(Event.case_id == case_id)
        if activity is not None:
            query = query.where(Event.activity == activity)
            count_query = count_query.where(Event.activity == activity)
        total = self.db.scalar(count_query) or 0
        items = list(
            self.db.scalars(
                query.order_by(Event.timestamp.asc(), Event.id.asc())
                .offset(skip).limit(limit)
            )
        )
        return items, total

    def sample_for_dataset(self, dataset_id: uuid.UUID, limit: int = 20) -> list[Event]:
        items, _ = self.list_for_dataset(dataset_id, limit=limit)
        return items

"""Phase 4 data models: Dataset, ImportJob, ImportError, Event (Workflow 5).

A Dataset is the validated result of one CSV import for one website in
one organization. Only rows that passed validation are stored as
Events; invalid rows are never silently discarded — they are kept as
ImportError rows on the ImportJob, with a per-code breakdown on the job
itself (the DataQualityReport).

Tenant rule: Dataset, ImportJob and Event are all organization-scoped
(``organization_id``) and every query filters on it. An Event also
carries ``website_id`` so the same ``event_id`` can be re-imported for
a *different* website, while re-importing it for the *same* website is
a duplicate (idempotency, enforced by a unique index).
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, OrganizationScopedMixin


class ImportJobStatus(enum.StrEnum):
    # Uploaded and stored; waiting for the caller to map columns and
    # run the preview (validation) step.
    QUEUED = "queued"
    # Validation ran; the quality report is ready; waiting for confirm.
    PREVIEWED = "previewed"
    # Confirm is committing valid rows (synchronous in Phase 4, so this
    # status is transient; it exists so a future async worker can reuse
    # the same lifecycle).
    PROCESSING = "processing"
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"


class Dataset(Base, OrganizationScopedMixin):
    __tablename__ = "datasets"
    __table_args__ = (
        Index("ix_dataset_organization_id", "organization_id"),
        Index("ix_dataset_website_id", "website_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    website_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("websites.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    # Number of validated rows committed. A dataset only exists after a
    # successful confirm, so this is always >= 1.
    total_events: Mapped[int] = mapped_column(Integer, nullable=False)

    events: Mapped[list[Event]] = relationship(
        "Event", back_populates="dataset", cascade="all, delete-orphan"
    )


class ImportJob(Base, OrganizationScopedMixin):
    __tablename__ = "import_jobs"
    __table_args__ = (
        Index("ix_import_job_organization_id", "organization_id"),
        Index("ix_import_job_website_id", "website_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    website_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("websites.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # The dataset created by the confirm step, if any. Kept nullable so
    # deleting a dataset leaves the job (and its quality report) intact.
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    # File name under the configured storage path (the import id, never
    # the user-supplied file name — see data_service).
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[ImportJobStatus] = mapped_column(
        Enum(
            ImportJobStatus,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=ImportJobStatus.QUEUED,
    )
    # Columns detected in the CSV header, in file order.
    detected_columns: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # The mapping the caller supplied at preview time, if any:
    # {source_column: canonical_field}.
    mapping: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # --- DataQualityReport (populated by the preview step). -------------
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    valid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # {error_code: count} over *all* errors, even those beyond the
    # stored ImportError cap (see MAX_STORED_ERRORS in data_service).
    error_breakdown: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    failure_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # The dataset this job created, if any. Kept nullable so deleting
    # a dataset leaves the job (and its quality report) intact. This
    # is the *only* link between the two tables, deliberately
    # one-directional: a Dataset does not carry an import_job_id, so
    # there is no circular foreign key (SQLite cannot add the second
    # one by ALTER, and two links would record the same fact twice).
    # A dataset's originating job is found by querying ImportJob
    # where dataset_id = the dataset's id (see data_service).
    dataset: Mapped[Dataset | None] = relationship("Dataset", uselist=False)
    errors: Mapped[list[ImportError]] = relationship(
        "ImportError", back_populates="import_job", cascade="all, delete-orphan"
    )


class ImportError(Base):
    """One validation failure for one CSV row. Only the first
    MAX_STORED_ERRORS errors are stored as rows; the job's
    ``error_breakdown`` still counts every error."""

    __tablename__ = "import_errors"
    __table_args__ = (Index("ix_import_error_import_job_id", "import_job_id"),)

    import_job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("import_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # 1-based data-row number in the file (header is row 1).
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    event_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    field: Mapped[str | None] = mapped_column(String(50), nullable=True)
    message: Mapped[str] = mapped_column(String(500), nullable=False)

    import_job: Mapped[ImportJob] = relationship("ImportJob", back_populates="errors")


class Event(Base, OrganizationScopedMixin):
    """One validated event in the canonical schema (Workflow 5).

    ``event_id`` is the source system's id, unique per website (see the
    module docstring). ``case_id`` is a process case / session, not
    necessarily a real customer identity. ``attributes`` holds the
    JSON-decoded ``attributes`` column plus every unmapped source
    column, so no source data is lost at import time.
    """

    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("website_id", "event_id", name="uq_event_website_event_id"),
        Index("ix_event_dataset_timestamp", "dataset_id", "timestamp"),
        Index("ix_event_org_activity", "organization_id", "activity"),
        Index("ix_event_case_timestamp", "case_id", "timestamp"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    website_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("websites.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_id: Mapped[str] = mapped_column(String(200), nullable=False)
    case_id: Mapped[str] = mapped_column(String(200), nullable=False)
    activity: Mapped[str] = mapped_column(String(200), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    page_url: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    resource: Mapped[str | None] = mapped_column(String(500), nullable=True)
    attributes: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    dataset: Mapped[Dataset] = relationship("Dataset", back_populates="events")

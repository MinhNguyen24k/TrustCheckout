"""Data-management models (Phase 4): Dataset, ImportJob, FieldMapping,
DataQualityReport, ValidationError, Event.

Conventions follow Phase 2: UUID primary keys, plain-string status
fields (the enums in this module are the source of truth), timestamptz
created_at/updated_at via TimestampMixin. ``organization_id`` is
denormalised onto Dataset/ImportJob/FieldMapping so tenant checks
never need to join through Website.

Raw CSV files are never stored here — ImportJob stores only
``stored_path``, a relative path inside the storage adapter root
(``datasets/<website_id>/<job_id>/<filename>``).
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin


class DatasetStatus(str, enum.Enum):
    DRAFT = "draft"
    READY = "ready"
    ARCHIVED = "archived"


class ImportJobStatus(str, enum.Enum):
    UPLOADED = "uploaded"
    MAPPING = "mapping"
    VALIDATING = "validating"
    VALIDATED = "validated"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


# Canonical event fields. case_id, activity and timestamp are
# REQUIRED in every mapping; event_id is optional (generated
# deterministically as ``row-{dataset_id}-{row_number}`` when
# unmapped); page_url, resource and attributes are optional.
CANONICAL_FIELDS: frozenset[str] = frozenset(
    {"event_id", "case_id", "activity", "timestamp", "page_url", "resource", "attributes"}
)
REQUIRED_CANONICAL_FIELDS: frozenset[str] = frozenset({"case_id", "activity", "timestamp"})


class Dataset(Base, TimestampMixin):
    """A validated, importable collection of events for one website.
    Created as ``draft`` by an upload; becomes ``ready`` when its
    import job completes; ``archived`` hides it from default lists
    (its events stay stored, Phase 7+ reads only ``ready`` sets)."""

    __tablename__ = "datasets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    website_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("websites.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=DatasetStatus.DRAFT.value
    )
    source_filename: Mapped[str | None] = mapped_column(String(512), nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    valid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    events: Mapped[list["Event"]] = relationship(
        "Event", back_populates="dataset", cascade="all, delete-orphan"
    )
    import_jobs: Mapped[list["ImportJob"]] = relationship(
        "ImportJob", back_populates="dataset"
    )


class ImportJob(Base, TimestampMixin):
    """One CSV upload and its processing lifecycle.

    ``mapping_snapshot`` is the mapping JSON as applied at mapping
    time, frozen so a later edit of the saved FieldMapping cannot
    change what a confirm/rerun imports. ``mapping_id`` still points
    at the reusable saved mapping when one was used.
    """

    __tablename__ = "import_jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    website_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("websites.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True, index=True
    )
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    stored_path: Mapped[str] = mapped_column(Text, nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Header columns detected at upload (first CSV row), so the
    # mapping UI can be rendered again later without re-reading the
    # file. Stored, not recomputed, because the file never changes.
    columns: Mapped[list | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ImportJobStatus.UPLOADED.value
    )
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    mapping_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("field_mappings.id", ondelete="SET NULL"), nullable=True
    )
    mapping_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    dataset: Mapped["Dataset | None"] = relationship("Dataset", back_populates="import_jobs")
    mapping: Mapped["FieldMapping | None"] = relationship("FieldMapping")
    quality_report: Mapped["DataQualityReport | None"] = relationship(
        "DataQualityReport", back_populates="import_job", cascade="all, delete-orphan",
        uselist=False,
    )
    validation_errors: Mapped[list["ValidationError"]] = relationship(
        "ValidationError", back_populates="import_job", cascade="all, delete-orphan"
    )


class FieldMapping(Base, TimestampMixin):
    """A reusable CSV-column -> canonical-field mapping, saved per
    website. ``mapping`` is ``{csv_column: canonical_field}``."""

    __tablename__ = "field_mappings"
    __table_args__ = (
        UniqueConstraint("website_id", "name", name="uq_field_mapping_website_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    website_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("websites.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    mapping: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class DataQualityReport(Base):
    """One validation/quality report per import job (unique on
    ``import_job_id``). ``missing_by_field`` is
    ``{canonical_field: missing_count}``; ``out_of_order_events`` is
    a warning count, not an error — those rows are still imported."""

    __tablename__ = "data_quality_reports"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    import_job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("import_jobs.id", ondelete="CASCADE"),
        nullable=False, unique=True, index=True,
    )
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True, index=True
    )
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    valid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    missing_by_field: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    duplicate_event_ids: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    out_of_order_events: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    import_job: Mapped["ImportJob"] = relationship("ImportJob", back_populates="quality_report")


class ValidationError(Base):
    """One bad-row finding from validation (quarantine report).
    Codes: missing_required, invalid_timestamp, duplicate_event_id,
    invalid_type, unmapped_required. ``row_number`` is the 1-based
    data-row number (the header row is not counted)."""

    __tablename__ = "validation_errors"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    import_job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("import_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    field: Mapped[str | None] = mapped_column(String(64), nullable=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    import_job: Mapped["ImportJob"] = relationship(
        "ImportJob", back_populates="validation_errors"
    )


class Event(Base):
    """One normalised event in a dataset. ``attributes`` is a JSON
    object (parsed from the CSV column when it holds JSON, otherwise
    ``{"raw": <value>}``). Events are replaced wholesale on every
    (re)run of the import, so re-running a job is idempotent."""

    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_dataset_case", "dataset_id", "case_id"),
        Index("ix_events_dataset_timestamp", "dataset_id", "timestamp"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_id: Mapped[str] = mapped_column(String(255), nullable=False)
    case_id: Mapped[str] = mapped_column(String(255), nullable=False)
    activity: Mapped[str] = mapped_column(String(255), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    page_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    resource: Mapped[str | None] = mapped_column(String(512), nullable=True)
    attributes: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="events")

"""Data-management schemas (Phase 4).

Response shapes are the contract: ImportJobOut always carries the
job lifecycle (status/progress/error_message) plus the quality
summary when a report exists; DatasetOut carries the dataset
lifecycle and counts; EventOut is the normalised canonical event.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PageResponse


class QualityReportOut(BaseModel):
    """A DataQualityReport: counts from validation (dry-run) or the
    final import run. ``out_of_order_events`` is a warning count —
    those rows were still imported."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    import_job_id: UUID
    dataset_id: UUID | None
    total_rows: int
    valid_rows: int
    invalid_rows: int
    missing_by_field: dict[str, int]
    duplicate_event_ids: int
    out_of_order_events: int
    created_at: datetime


class ValidationErrorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    import_job_id: UUID
    row_number: int
    field: str | None
    code: str
    message: str
    created_at: datetime


class ImportJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    website_id: UUID
    organization_id: UUID
    dataset_id: UUID | None
    filename: str
    stored_path: str
    file_size_bytes: int
    columns: list[str] | None = None
    status: str
    progress: int
    error_message: str | None
    mapping_id: UUID | None
    created_by: UUID | None
    created_at: datetime
    updated_at: datetime
    quality_report: QualityReportOut | None = None


class MappingRequest(BaseModel):
    """POST /imports/{job_id}/mapping body. Either ``mapping`` or
    ``saved_mapping_id`` is required. ``save_as_name`` stores the
    (effective) mapping as a reusable saved mapping for the website."""

    mapping: dict[str, str] | None = None
    saved_mapping_id: UUID | None = None
    save_as_name: str | None = Field(default=None, min_length=1, max_length=255)


class MappingResponse(BaseModel):
    """Mapping endpoint result: the job plus the dry-run report."""

    job: ImportJobOut
    quality_report: QualityReportOut


class FieldMappingCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    mapping: dict[str, str]


class FieldMappingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    website_id: UUID
    organization_id: UUID
    name: str
    mapping: dict[str, str]
    created_by: UUID | None
    created_at: datetime
    updated_at: datetime


class DatasetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    website_id: UUID
    organization_id: UUID
    name: str
    status: str
    source_filename: str | None
    row_count: int
    valid_rows: int
    invalid_rows: int
    created_by: UUID | None
    created_at: datetime
    updated_at: datetime


class EventOut(BaseModel):
    """One normalised canonical event."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    event_id: str
    case_id: str
    activity: str
    timestamp: datetime
    page_url: str | None
    resource: str | None
    attributes: dict | None
    created_at: datetime


class DatasetDetailOut(DatasetOut):
    """Dataset detail: the dataset plus its latest quality summary
    and a sample of its first 20 events (by timestamp)."""

    quality_report: QualityReportOut | None = None
    events_sample: list[EventOut] = []


ImportJobListResponse = PageResponse[ImportJobOut]
DatasetListResponse = PageResponse[DatasetOut]
FieldMappingListResponse = PageResponse[FieldMappingOut]
ValidationErrorListResponse = PageResponse[ValidationErrorOut]
EventListResponse = PageResponse[EventOut]

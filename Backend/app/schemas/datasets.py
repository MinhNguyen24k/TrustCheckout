"""Pydantic schemas for Data Management (Phase 4, Workflow 5)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class QualityReport(BaseModel):
    total_rows: int
    valid_rows: int
    invalid_rows: int
    duplicate_rows: int
    error_breakdown: dict[str, int]
    failure_reason: str | None


class ImportJobResponse(BaseModel):
    id: str
    organization_id: str
    website_id: str
    dataset_id: str | None
    name: str
    source_filename: str
    status: str
    detected_columns: list[str]
    quality_report: QualityReport
    created_at: str | None
    updated_at: str | None
    mapping: dict[str, str] | None = None


class ImportUploadResponse(BaseModel):
    """Upload response: the job plus what the file contains, so the
    caller can build the mapping UI without a second round trip."""

    import_job: ImportJobResponse
    columns: list[str]
    suggested_mapping: dict[str, str]


class MappingPreviewRequest(BaseModel):
    mapping: dict[str, str] = Field(
        ...,
        description="Source column name -> canonical field "
        "(event_id, case_id, activity, timestamp, page_url, resource, attributes)",
    )


class PreviewErrorItem(BaseModel):
    row_number: int
    event_id: str | None
    code: str
    field: str | None
    message: str


class ImportPreviewResponse(BaseModel):
    import_job: ImportJobResponse
    quality_report: QualityReport
    # First errors in row order (at most 100 in the response; the full
    # stored list is available from GET .../imports/{id}/errors).
    errors: list[PreviewErrorItem]


class DatasetResponse(BaseModel):
    id: str
    organization_id: str
    website_id: str
    import_job_id: str | None
    name: str
    source_filename: str
    total_events: int
    created_at: str | None
    updated_at: str | None


class ConfirmImportRequest(BaseModel):
    name: str | None = Field(default=None, max_length=200)


class ConfirmImportResponse(BaseModel):
    import_job: ImportJobResponse
    dataset: DatasetResponse


class EventResponse(BaseModel):
    id: str
    dataset_id: str
    organization_id: str
    website_id: str
    event_id: str
    case_id: str
    activity: str
    timestamp: str | None
    page_url: str | None
    resource: str | None
    attributes: dict


class ImportErrorResponse(BaseModel):
    id: str
    import_job_id: str
    row_number: int
    event_id: str | None
    code: str
    field: str | None
    message: str

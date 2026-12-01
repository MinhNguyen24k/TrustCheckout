"""Website-audit schemas (Phase 5).

Response shapes are the contract: AuditJobOut always carries the job
lifecycle (status/progress/error_message) plus the frozen config
snapshot and the collected/failed page counts; the start endpoint
returns the small 202 shape from the job API pattern
(``{job_id, status: "queued"}``).
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PageResponse


class AuditCreate(BaseModel):
    """POST /websites/{website_id}/audits body. All fields optional;
    caps are enforced in the service layer (400 ``validation_error``
    when exceeded), not by pydantic, so the error shape stays the
    contract one."""

    start_url: str | None = Field(default=None, min_length=1, max_length=2048)
    max_pages: int = 20
    max_depth: int = 2
    allowed_page_types: list[str] | None = None
    per_page_timeout_seconds: int = 30


class AuditStartResponse(BaseModel):
    """202 response for starting an audit (job API pattern)."""

    job_id: UUID
    status: str = "queued"


class AuditJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    website_id: UUID
    created_by: UUID | None
    status: str
    progress: int
    config: dict
    started_at: datetime | None
    finished_at: datetime | None
    error_message: str | None
    pages_collected: int
    pages_failed: int
    robots_respected: bool
    created_at: datetime
    updated_at: datetime
    # Counts computed at read time (not stored on the job row).
    pages_total: int = 0
    findings_count: int = 0
    evidence_count: int = 0


class AuditPageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    audit_id: UUID
    website_id: UUID
    url: str
    title: str | None
    status_code: int | None
    status: str
    error: str | None
    load_ms: int | None
    has_meta_description: bool
    forms_count: int
    buttons_count: int
    collected_at: datetime | None


class AuditFindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    audit_id: UUID
    page_id: UUID
    check_code: str
    message: str
    evidence_id: UUID | None
    created_at: datetime


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    audit_id: UUID
    page_id: UUID | None
    finding_id: UUID | None
    kind: str
    stored_path: str
    selector: str | None
    excerpt_text: str | None
    captured_at: datetime


AuditJobListResponse = PageResponse[AuditJobOut]
AuditPageListResponse = PageResponse[AuditPageOut]
AuditFindingListResponse = PageResponse[AuditFindingOut]
EvidenceListResponse = PageResponse[EvidenceOut]

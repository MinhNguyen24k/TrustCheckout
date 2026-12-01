"""Website / verification schemas (Phase 2).

URL validation happens here (scheme, credentials, localhost/private
IP literals — no DNS lookup at creation; see app/security/ssrf.py)
and again, with DNS resolution, at verification fetch time. The URL
itself is NOT changed in Phase 2 (PATCH accepts name/category/
description only), so there is no ``url`` field on WebsiteUpdate.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import PageResponse
from app.security.ssrf import SSRFError, validate_website_url


class WebsiteCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1, max_length=2048)
    business_category: str | None = Field(default=None, max_length=255)
    description: str | None = None

    @field_validator("url")
    @classmethod
    def url_must_be_fetchable(cls, value: str) -> str:
        try:
            validate_website_url(value.strip())
        except SSRFError as exc:
            raise ValueError(str(exc)) from exc
        return value.strip()


class WebsiteUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    business_category: str | None = Field(default=None, max_length=255)
    description: str | None = None


class WebsiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    name: str
    url: str
    domain: str
    business_category: str | None
    description: str | None
    status: str
    verified_at: datetime | None
    created_at: datetime
    updated_at: datetime


class VerificationStartRequest(BaseModel):
    method: Literal["meta_tag", "well_known_file"] = "meta_tag"


class VerificationInstructions(BaseModel):
    meta_tag: str
    well_known_url: str


class VerificationStartResponse(BaseModel):
    website_id: UUID
    method: str
    token: str
    instructions: VerificationInstructions
    expires_at: datetime | None


class VerificationCheckResponse(BaseModel):
    website_id: UUID
    status: str
    verified_at: datetime | None = None
    attempts: int
    last_error: str | None = None


class VerificationOut(BaseModel):
    """Current verification record. The token is deliberately NOT
    included — it is returned only by the start endpoint."""

    model_config = ConfigDict(from_attributes=True)

    website_id: UUID
    method: str
    status: str
    attempts: int
    last_error: str | None
    verified_at: datetime | None
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime


WebsiteListResponse = PageResponse[WebsiteOut]

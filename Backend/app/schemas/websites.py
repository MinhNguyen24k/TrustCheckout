"""Pydantic schemas for websites and verification (Phase 2, Workflow 2)."""

from __future__ import annotations

from pydantic import BaseModel, Field, HttpUrl

from app.models.website import VerificationMethod


class WebsiteCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    url: HttpUrl
    category: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)


class WebsiteUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    url: HttpUrl | None = None
    category: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)


class WebsiteResponse(BaseModel):
    id: str
    organization_id: str
    name: str
    url: str
    domain: str
    category: str | None
    description: str | None
    status: str
    verified_at: str | None


class VerificationCreate(BaseModel):
    method: VerificationMethod = VerificationMethod.META_TAG


class VerificationResponse(BaseModel):
    method: str
    token: str
    instructions: str
    attempts: int
    verified_at: str | None


class VerificationAttemptRequest(BaseModel):
    """Optional: which method to verify with. Defaults to the latest
    verification row's method."""

    method: VerificationMethod | None = None


class VerificationAttemptResponse(BaseModel):
    website_id: str
    status: str
    verified: bool
    detail: str
    attempts: int

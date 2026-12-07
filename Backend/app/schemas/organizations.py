"""Pydantic schemas for organizations and memberships (Phase 2)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.models.identity import Role


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class OrganizationResponse(BaseModel):
    id: str
    name: str
    slug: str
    description: str | None
    role: str  # the caller's role in this organization


class MemberAddRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: Role = Role.VIEWER


class MemberRoleUpdate(BaseModel):
    role: Role


class MemberResponse(BaseModel):
    user_id: str
    email: str
    name: str
    role: str
    joined_at: str | None

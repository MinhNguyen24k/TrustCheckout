"""Organization / membership schemas (Phase 2)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PageResponse
from app.security.permissions import Role


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    created_at: datetime
    updated_at: datetime


class MemberOut(BaseModel):
    """One membership row. ``user_id`` is the member's user id."""

    model_config = ConfigDict(from_attributes=True)

    user_id: UUID
    email: str
    full_name: str
    role: str
    joined_at: datetime


class MemberRoleUpdate(BaseModel):
    role: Role


OrganizationListResponse = PageResponse[OrganizationOut]
MemberListResponse = PageResponse[MemberOut]

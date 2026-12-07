"""Pydantic schemas for Settings, roles and the activity log
(Phase 11, Workflow 11).
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class NotificationsUpdate(BaseModel):
    audit_completed: bool | None = None
    risk_computed: bool | None = None
    recommendation_approved: bool | None = None


class UpdateSettingsRequest(BaseModel):
    timezone: str | None = None
    session_timeout_minutes: int | None = Field(default=None, ge=1, le=1440)
    default_language: str | None = None
    notifications: NotificationsUpdate | None = None


class SettingsResponse(BaseModel):
    organization_id: str
    timezone: str
    session_timeout_minutes: int
    default_language: str
    notifications: dict
    # Which notification preferences actually send an email when
    # enabled (SMTP configured). All three do since batch #14.
    notifications_sent_by_email: dict
    updated_at: str | None


class RoleResponse(BaseModel):
    role: str
    permissions: list[str]


class RolesResponse(BaseModel):
    roles: list[RoleResponse]
    note: str


class ActivityLogResponse(BaseModel):
    id: str
    organization_id: str
    actor_id: str | None
    # Human-readable display fields (batch #14; None when the
    # referenced row is gone — the frontend falls back to the raw
    # ids). ``summary`` is {"vi": ..., "en": ...} or None when the
    # action has no known summary shape.
    actor_name: str | None = None
    actor_email: str | None = None
    object_label: str | None = None
    summary: dict | None = None
    action: str
    entity_type: str
    entity_id: str | None
    detail: dict
    created_at: str | None


class ActivityLogListResponse(BaseModel):
    items: list[ActivityLogResponse]
    total: int
    page: int
    page_size: int
    pages: int

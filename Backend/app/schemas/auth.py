"""Auth schemas (Phase 2). Passwords are write-only: no schema ever
returns a password hash or a plaintext password.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    full_name: str = Field(min_length=1, max_length=255)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class RefreshRequest(BaseModel):
    """Optional body fallback; the refresh token normally comes from
    the ``tc_refresh`` HttpOnly cookie."""

    refresh_token: str | None = None


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=1)


class ResendVerificationRequest(BaseModel):
    email: EmailStr


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str
    is_email_verified: bool
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class RegisterResponse(BaseModel):
    user: UserOut
    # Dev-only: present only when no SMTP is configured (see
    # docs/decisions/phase2-auth.md). Never present in production.
    verification_url: str | None = None


class ResendVerificationResponse(BaseModel):
    ok: bool = True
    verification_url: str | None = None


class VerifyEmailResponse(BaseModel):
    ok: bool = True
    email: str


class RefreshResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LogoutResponse(BaseModel):
    ok: bool = True

"""Pydantic schemas for auth endpoints (Phase 2)."""

from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=100)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=100)


class GoogleLoginRequest(BaseModel):
    id_token: str = Field(min_length=10, max_length=5000)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class ResendVerificationRequest(BaseModel):
    email: EmailStr


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=8, max_length=100)


class UserResponse(BaseModel):
    id: str
    name: str
    email: str
    email_verified: bool
    provider: str  # "email" or "google"
    # Platform superadmin (manages the whole platform via /admin).
    # Separate from the per-organization roles.
    is_platform_admin: bool = False


class AuthResponse(BaseModel):
    """Returned by register/login/google/refresh. Tokens are also set as
    HttpOnly cookies — the JSON body carries no token, so JavaScript
    cannot read them from the response either."""

    user: UserResponse


class RegisterResponse(AuthResponse):
    """Register returns the user only. The verification token is exposed
    in ``dev_verification_url`` ONLY when ENV=dev and
    DEV_EXPOSE_VERIFICATION_TOKEN=true (a test hook, never in prod)."""

    dev_verification_url: str | None = None
    message: str = "Account created. Verify your email before signing in."

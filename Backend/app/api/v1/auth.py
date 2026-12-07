"""Auth API — /api/v1/auth (Phase 2, Workflow 1).

Cookies: the access JWT (15 min) and refresh token (30 days) are set as
HttpOnly cookies (``tc_access`` / ``tc_refresh``), Secure in prod,
SameSite=Lax. JavaScript never sees a token. A Bearer token is also
accepted for non-browser clients.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.security import ACCESS_COOKIE, REFRESH_COOKIE
from app.models.identity import User
from app.schemas.auth import (
    AuthResponse,
    GoogleLoginRequest,
    LoginRequest,
    RegisterRequest,
    RegisterResponse,
    ResendVerificationRequest,
    UserResponse,
    VerifyEmailRequest,
)
from app.services import auth_service, email_service

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_auth_cookies(response: Response, settings: Settings, access: str, refresh: str) -> None:
    secure = settings.env == "prod"
    response.set_cookie(
        ACCESS_COOKIE,
        access,
        httponly=True,
        secure=secure,
        samesite="lax",
        max_age=settings.jwt_access_token_expires_minutes * 60,
        path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        httponly=True,
        secure=secure,
        samesite="lax",
        max_age=settings.jwt_refresh_token_expires_days * 24 * 3600,
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/")


def _to_user_response(user: User) -> UserResponse:
    return UserResponse(**auth_service.user_response(user))


@router.post("/register", response_model=RegisterResponse, status_code=201)
async def register(
    payload: RegisterRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    user, token = await auth_service.register(
        db, settings, payload.name, payload.email, payload.password
    )
    # Real email is the path when a mailer is configured (Brevo or
    # SMTP). The dev hook below is a dev-only fallback and is never
    # exposed alongside a configured mailer: the token is a
    # credential until used.
    if settings.email_configured():
        # Best effort — a mail failure must not break registration
        # (email_service never raises; it logs the failure).
        await email_service.send_verification_email(db, settings, user, token)
        dev_url = None
    elif settings.env == "dev" and settings.dev_expose_verification_token:
        dev_url = f"/api/v1/auth/verify-email?token={token}"
    else:
        dev_url = None
    return RegisterResponse(user=_to_user_response(user), dev_verification_url=dev_url)


@router.post("/verify-email", response_model=AuthResponse)
async def verify_email(
    payload: Annotated[VerifyEmailRequest | None, Body()] = None,
    token: Annotated[str | None, Query(min_length=10, max_length=128)] = None,
    settings: Annotated[Settings, Depends(get_settings)] = None,
    db: Annotated[AsyncSession, Depends(get_db)] = None,
):
    """Verify an email address. The token may be sent as a JSON body
    (``{"token": ...}``) or as a ``?token=...`` query parameter — the
    dev verification URL uses the query form, so both must work."""
    raw_token = token or (payload.token if payload is not None else None)
    if not raw_token:
        raise HTTPException(status_code=422, detail="token is required")
    user = await auth_service.verify_email(db, raw_token)
    if settings is not None and settings.email_configured():
        # Confirmation mail; best effort, never breaks verification.
        await email_service.send_verification_confirmed_email(db, settings, user)
    return AuthResponse(user=_to_user_response(user))


@router.post("/resend-verification")
async def resend_verification(
    payload: ResendVerificationRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Send a fresh verification email to an unverified account.

    Always answers 200 with the same message, whether or not an
    unverified account exists for the address — the endpoint must
    not reveal whether an address is registered. Best effort: a
    mail failure must not break the response (email_service never
    raises; it logs the failure)."""
    result = await auth_service.resend_verification(db, settings, payload.email)
    if result is not None and settings.email_configured():
        user, token = result
        await email_service.send_verification_email(db, settings, user, token)
    return {
        "detail": "If an unverified account exists for this email, "
        "a new verification email has been sent."
    }


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    user, access, refresh = await auth_service.login(
        db,
        settings,
        payload.email,
        payload.password,
        user_agent=request.headers.get("user-agent"),
        ip=request.client.host if request.client else None,
    )
    _set_auth_cookies(response, settings, access, refresh)
    return AuthResponse(user=_to_user_response(user))


@router.post("/google", response_model=AuthResponse)
async def login_google(
    payload: GoogleLoginRequest,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if not settings.google_client_id:
        raise HTTPException(
            status_code=503,
            detail="Google login is not configured (GOOGLE_CLIENT_ID is empty). "
            "Set it in the environment to enable Google sign-in.",
        )
    user, access, refresh = await auth_service.login_with_google(
        db,
        settings,
        payload.id_token,
        user_agent=request.headers.get("user-agent"),
        ip=request.client.host if request.client else None,
    )
    _set_auth_cookies(response, settings, access, refresh)
    return AuthResponse(user=_to_user_response(user))


@router.post("/refresh", response_model=AuthResponse)
async def refresh(
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    refresh_token = request.cookies.get(REFRESH_COOKIE)
    if not refresh_token:
        raise HTTPException(status_code=401, detail="No refresh token provided")
    user, access, new_refresh = await auth_service.refresh(db, settings, refresh_token)
    _set_auth_cookies(response, settings, access, new_refresh)
    return AuthResponse(user=_to_user_response(user))


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await auth_service.logout(db, request.cookies.get(REFRESH_COOKIE))
    _clear_auth_cookies(response)
    return {"status": "ok"}


@router.post("/logout-all")
async def logout_all(
    response: Response,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    revoked = await auth_service.logout_all(db, user)
    _clear_auth_cookies(response)
    return {"status": "ok", "sessions_revoked": revoked}


@router.get("/me", response_model=UserResponse)
async def me(user: Annotated[User, Depends(get_current_user)]):
    return _to_user_response(user)

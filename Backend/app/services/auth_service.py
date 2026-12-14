"""Auth service — register / login / refresh / logout / Google (Phase 2).

Email verification is a real token flow: a random token is generated,
only its SHA-256 hash is stored, it expires after 24 hours, and
``POST /auth/verify-email`` marks the address verified. There is no
email sender in Phase 2 — sending real email (SMTP / provider) is a
later operational step and is labelled as such in the README. Until
then, in dev only, the register response carries a
``dev_verification_url`` test hook (see Settings).
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from google.auth import exceptions as google_auth_exceptions
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import (
    create_access_token,
    generate_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.identity import EmailVerification, PasswordReset, Session, User

logger = logging.getLogger(__name__)

VERIFICATION_TTL = timedelta(hours=24)
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def normalize_email(email: str) -> str:
    return email.strip().lower()


def user_response(user: User) -> dict:
    provider = "google" if user.google_sub else "email"
    return {
        "id": str(user.id),
        "name": user.name,
        "email": user.email,
        "email_verified": user.is_verified,
        "provider": provider,
        # The frontend shows the /admin section only when this is
        # true; the backend enforces it on every admin endpoint
        # regardless of what the frontend shows.
        "is_platform_admin": bool(user.is_platform_admin),
    }


async def _create_session(
    db: AsyncSession, settings: Settings, user: User, user_agent: str | None, ip: str | None
) -> tuple[str, str]:
    """Create a refresh session row; return (access_jwt, refresh_token)."""
    refresh_token = generate_token()
    session = Session(
        user_id=user.id,
        refresh_token_hash=hash_token(refresh_token),
        expires_at=datetime.now(UTC) + timedelta(days=settings.jwt_refresh_token_expires_days),
        user_agent=user_agent,
        ip_address=ip,
    )
    db.add(session)
    await db.flush()
    return create_access_token(settings, user.id), refresh_token


async def register(
    db: AsyncSession, settings: Settings, name: str, email: str, password: str
) -> tuple[User, str]:
    email = normalize_email(email)
    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user = User(
        email=email,
        name=name.strip(),
        password_hash=hash_password(password),
    )
    db.add(user)
    await db.flush()
    token = generate_token()
    db.add(
        EmailVerification(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=datetime.now(UTC) + VERIFICATION_TTL,
        )
    )
    await db.commit()
    # Dev hook only: log the verification URL so the flow can be exercised
    # without an email sender. In prod this must be an email, never a log.
    if settings.env == "dev" and settings.dev_expose_verification_token:
        logger.info("DEV verification URL for %s: /api/v1/auth/verify-email token=%s", email, token)
    return user, token


async def verify_email(db: AsyncSession, token: str) -> User:
    result = await db.execute(
        select(EmailVerification).where(EmailVerification.token_hash == hash_token(token))
    )
    row = result.scalar_one_or_none()
    if row is None or row.used_at is not None:
        raise HTTPException(status_code=400, detail="Invalid or already-used verification token")
    expires = row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires < datetime.now(UTC):
        raise HTTPException(status_code=400, detail="Verification token has expired")
    user = await db.get(User, row.user_id)
    if user is None:
        raise HTTPException(status_code=400, detail="Invalid verification token")
    row.used_at = datetime.now(UTC)
    user.email_verified_at = datetime.now(UTC)
    await db.commit()
    return user


async def resend_verification(
    db: AsyncSession, settings: Settings, email: str
) -> tuple[User, str] | None:
    """Issue a fresh verification token for an unverified account.

    Returns ``(user, token)``, or None when there is nothing to
    send (no such account, or already verified) — the caller
    answers the same generic 200 either way, so the endpoint
    never reveals whether an address is registered. Old unused
    tokens are left alone; they expire on their own after 24 hours.
    """
    email = normalize_email(email)
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if user is None or user.email_verified_at is not None:
        return None
    token = generate_token()
    db.add(
        EmailVerification(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=datetime.now(UTC) + VERIFICATION_TTL,
        )
    )
    await db.commit()
    if settings.env == "dev" and settings.dev_expose_verification_token:
        logger.info("DEV verification URL for %s: /api/v1/auth/verify-email token=%s", email, token)
    return user, token


PASSWORD_RESET_TTL = timedelta(hours=1)


async def request_password_reset(
    db: AsyncSession, settings: Settings, email: str
) -> tuple[User, str] | None:
    """Issue a password-reset token (batch #26.3, forgot password).

    Returns ``(user, token)``, or None when there is nothing to
    send: no such account, or a Google-only account with no
    password to reset (those users sign in with Google). The
    caller answers the same generic 200 either way, so the
    endpoint never reveals whether an address is registered.
    The token is single-use and expires after 1 hour; only its
    SHA-256 hash is stored, mirroring email verification.
    """
    email = normalize_email(email)
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if user is None or user.password_hash is None:
        return None
    token = generate_token()
    db.add(
        PasswordReset(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=datetime.now(UTC) + PASSWORD_RESET_TTL,
        )
    )
    await db.commit()
    if settings.env == "dev" and settings.dev_expose_verification_token:
        logger.info("DEV password-reset URL for %s: /reset-password?token=%s", email, token)
    return user, token


async def reset_password(db: AsyncSession, token: str, new_password: str) -> User:
    """Consume a reset token and set a new password.

    Rejects unknown, already-used and expired tokens with 400.
    Marks the token used and revokes every refresh session, so
    the session cannot be renewed (the stateless access JWT still
    works until its 15-minute expiry — same as logout-all).
    """
    result = await db.execute(
        select(PasswordReset).where(PasswordReset.token_hash == hash_token(token))
    )
    row = result.scalar_one_or_none()
    if row is None or row.used_at is not None:
        raise HTTPException(status_code=400, detail="Invalid or already-used reset token")
    expires = row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires < datetime.now(UTC):
        raise HTTPException(status_code=400, detail="Reset token has expired")
    user = await db.get(User, row.user_id)
    if user is None:
        raise HTTPException(status_code=400, detail="Invalid reset token")
    row.used_at = datetime.now(UTC)
    user.password_hash = hash_password(new_password)
    if user.email_verified_at is None:
        # Using the reset link proves inbox ownership — the same
        # proof as clicking a verification link (batch #26.4). The
        # address is verified from here on, so the user can sign
        # in right away instead of needing a separate
        # verification email first.
        user.email_verified_at = datetime.now(UTC)
    # logout_all commits: the token use and the new password go
    # with it (same session). The commit below is a no-op guard.
    await logout_all(db, user, reason="password_reset")
    await db.commit()
    return user


async def create_session(
    db: AsyncSession,
    settings: Settings,
    user: User,
    user_agent: str | None,
    ip: str | None,
) -> tuple[str, str]:
    """Create a refresh session for an already-authenticated user
    (e.g. right after a password reset, batch #26.4, so the user
    is signed in immediately). Returns (access_jwt, refresh_token).
    The caller commits."""
    return await _create_session(db, settings, user, user_agent, ip)


async def login(
    db: AsyncSession,
    settings: Settings,
    email: str,
    password: str,
    user_agent: str | None,
    ip: str | None,
) -> tuple[User, str, str]:
    email = normalize_email(email)
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if user is None or user.password_hash is None:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is inactive")
    if not user.is_verified:
        raise HTTPException(status_code=403, detail="Email address is not verified")
    access, refresh = await _create_session(db, settings, user, user_agent, ip)
    await db.commit()
    return user, access, refresh


REFRESH_ROTATION_GRACE = timedelta(seconds=120)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


async def refresh(
    db: AsyncSession, settings: Settings, refresh_token: str
) -> tuple[User, str, str]:
    """Rotate a refresh token. The old session is revoked; a new one is
    created.

    Batch 26.86 grace window: if this token was revoked by a
    rotation within the last 120 seconds, mint a fresh session
    instead of rejecting. That covers the two ways a legitimate
    browser ends up presenting the previous token — the rotation
    response (with the new cookie) was lost to a timeout/restart,
    or another tab rotated first while this request was in flight.
    Without it the user was stranded on "Authentication required"
    with a dead refresh cookie. Tokens revoked by logout,
    logout-all or password reset never get grace, and neither do
    rotations older than the window."""
    result = await db.execute(
        select(Session)
        .where(Session.refresh_token_hash == hash_token(refresh_token))
        .with_for_update()
    )
    session = result.scalar_one_or_none()
    now = datetime.now(UTC)
    if session is None:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")
    in_grace = (
        session.revoked_at is not None
        and session.revoked_reason == "rotated"
        and _aware(session.expires_at) > now
        and now - _aware(session.revoked_at) <= REFRESH_ROTATION_GRACE
    )
    if not session.is_usable and not in_grace:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")
    user = await db.get(User, session.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")
    if session.revoked_at is None:
        session.revoked_at = now
        session.revoked_reason = "rotated"
    access, new_refresh = await _create_session(db, settings, user, None, None)
    await db.commit()
    return user, access, new_refresh


async def logout(db: AsyncSession, refresh_token: str | None) -> None:
    if not refresh_token:
        return
    result = await db.execute(
        select(Session).where(Session.refresh_token_hash == hash_token(refresh_token))
    )
    session = result.scalar_one_or_none()
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        session.revoked_reason = "logout"
        await db.commit()


async def logout_all(db: AsyncSession, user: User, reason: str = "logout_all") -> int:
    """Revoke every session of a user (Workflow 1: sessions can be
    invalidated). Returns the number revoked."""
    result = await db.execute(
        select(Session).where(Session.user_id == user.id, Session.revoked_at.is_(None))
    )
    sessions = result.scalars().all()
    now = datetime.now(UTC)
    for session in sessions:
        session.revoked_at = now
        session.revoked_reason = reason
    await db.commit()
    return len(sessions)


def verify_google_id_token(id_token: str, settings: Settings) -> dict:
    """Verify a Google ID token server-side. Raises ValueError when the
    token is invalid or Google OAuth is not configured. Separated from
    the endpoint so tests can monkeypatch it without touching Google."""
    if not settings.google_client_id:
        raise ValueError("Google OAuth is not configured (GOOGLE_CLIENT_ID is empty)")
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token as google_id_token

    claims = google_id_token.verify_oauth2_token(
        id_token, google_requests.Request(), settings.google_client_id
    )
    if not claims.get("email_verified", False):
        raise ValueError("Google account email is not verified")
    return claims


async def login_with_google(
    db: AsyncSession, settings: Settings, id_token: str, user_agent: str | None, ip: str | None
) -> tuple[User, str, str]:
    try:
        claims = verify_google_id_token(id_token, settings)
    except google_auth_exceptions.TransportError as exc:
        # Cert fetch / network failure talking to Google: transient,
        # not the user's fault — 503, not 401 and never a bare 500.
        raise HTTPException(
            status_code=503,
            detail="Google verification is temporarily unavailable; please try again.",
        ) from exc
    except (ValueError, google_auth_exceptions.GoogleAuthError) as exc:
        # Bad/expired token, wrong audience or wrong issuer.
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    google_sub = str(claims["sub"])
    email = normalize_email(str(claims["email"]))
    name = str(claims.get("name") or email.split("@")[0])

    result = await db.execute(select(User).where(User.google_sub == google_sub))
    user = result.scalar_one_or_none()
    if user is None:
        # Link by email if an email account already exists for it.
        result = await db.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()
        if user is not None:
            user.google_sub = google_sub
            user.email_verified_at = user.email_verified_at or datetime.now(UTC)
        else:
            user = User(
                email=email,
                name=name,
                password_hash=None,
                google_sub=google_sub,
                email_verified_at=datetime.now(UTC),
            )
            db.add(user)
        await db.flush()
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is inactive")
    access, refresh = await _create_session(db, settings, user, user_agent, ip)
    await db.commit()
    return user, access, refresh


def slugify(name: str) -> str:
    slug = _SLUG_RE.sub("-", name.strip().lower()).strip("-") or "org"
    return f"{slug[:60]}-{uuid.uuid4().hex[:6]}"

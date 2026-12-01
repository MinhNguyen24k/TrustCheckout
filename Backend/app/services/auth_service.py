"""Auth service (Phase 2): register / login / refresh / logout /
email verification.

Decision recorded in docs/decisions/phase2-auth.md: login is allowed
for unverified users (they can read /me and see
``is_email_verified: false``), but creating organizations or websites
requires a verified email — enforced by ``require_verified_email``
and called from the organization/website services.
"""

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import ensure_aware
from app.core.exceptions import conflict, forbidden, unauthorized, validation_error
from app.models.user import User
from app.repositories.user import (
    EmailVerificationTokenRepository,
    SessionRepository,
    UserRepository,
)
from app.security.password import hash_password, verify_password
from app.security.tokens import (
    create_access_token,
    generate_email_verification_token,
    generate_refresh_token,
    hash_email_verification_token,
    hash_refresh_token,
)

settings = get_settings()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def build_verification_url(token: str) -> str:
    return f"{settings.frontend_url}/verify-email?token={token}"


def _dev_verification_url(token: str) -> str | None:
    """The verification link is returned ONLY while no SMTP is
    configured (dev). Once real email exists this returns None and
    the link is sent by email instead — never in an API response."""
    if settings.smtp_configured:
        return None
    return build_verification_url(token)


def require_verified_email(user: User) -> None:
    if not user.is_email_verified:
        raise forbidden("Email address must be verified before this action")


def register_user(db: Session, *, email: str, password: str, full_name: str) -> tuple[User, str | None]:
    users = UserRepository(db)
    if users.get_by_email(email) is not None:
        raise conflict("An account with this email already exists")
    try:
        password_hash = hash_password(password)
    except ValueError as exc:
        raise validation_error(str(exc)) from exc
    user = users.create(email=email, password_hash=password_hash, full_name=full_name)
    token, token_hash, expires_at = generate_email_verification_token()
    EmailVerificationTokenRepository(db).create(
        user_id=user.id, token_hash=token_hash, expires_at=expires_at
    )
    db.commit()
    return user, _dev_verification_url(token)


def login_user(
    db: Session, *, email: str, password: str, user_agent: str | None = None,
) -> tuple[User, str, str]:
    """Authenticate and open a session. Returns (user, access_token, refresh_token)."""
    user = UserRepository(db).get_by_email(email)
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        # Deliberately generic: do not reveal whether the email exists.
        raise unauthorized("Invalid email or password")
    refresh_token, refresh_hash, expires_at = generate_refresh_token()
    SessionRepository(db).create(
        user_id=user.id, refresh_token_hash=refresh_hash,
        expires_at=expires_at, user_agent=user_agent,
    )
    db.commit()
    return user, create_access_token(user.id), refresh_token


def refresh_session(db: Session, *, refresh_token: str) -> tuple[User, str, str]:
    """Rotate a refresh token. Returns (user, new_access_token, new_refresh_token)."""
    sessions = SessionRepository(db)
    session = sessions.get_by_refresh_hash(hash_refresh_token(refresh_token))
    if session is None or session.is_revoked or ensure_aware(session.expires_at) < _utcnow():
        raise unauthorized("Invalid or expired refresh token")
    user = UserRepository(db).get_by_id(session.user_id)
    if user is None or not user.is_active:
        raise unauthorized("Invalid or expired refresh token")
    sessions.revoke(session, _utcnow())
    new_refresh, new_hash, expires_at = generate_refresh_token()
    sessions.create(user_id=user.id, refresh_token_hash=new_hash, expires_at=expires_at)
    db.commit()
    return user, create_access_token(user.id), new_refresh


def logout_session(db: Session, *, refresh_token: str | None) -> None:
    """Revoke the session behind ``refresh_token`` (if any). Always succeeds."""
    if refresh_token:
        session = SessionRepository(db).get_by_refresh_hash(hash_refresh_token(refresh_token))
        if session is not None and not session.is_revoked:
            SessionRepository(db).revoke(session, _utcnow())
    db.commit()


def verify_email(db: Session, *, token: str) -> User:
    tokens = EmailVerificationTokenRepository(db)
    record = tokens.get_by_hash(hash_email_verification_token(token))
    if record is None:
        raise validation_error("Invalid verification token")
    if record.used_at is not None:
        raise validation_error("Verification token has already been used")
    if ensure_aware(record.expires_at) < _utcnow():
        raise validation_error("Verification token has expired")
    user = UserRepository(db).get_by_id(record.user_id)
    if user is None:
        raise validation_error("Invalid verification token")
    tokens.mark_used(record, _utcnow())
    UserRepository(db).mark_email_verified(user)
    db.commit()
    return user


def resend_verification(db: Session, *, email: str) -> str | None:
    """Create a fresh verification token for ``email``.

    Returns the dev-only verification URL, or None. The caller always
    answers ``{ok: true}`` so the endpoint never reveals whether the
    email exists or is already verified.
    """
    user = UserRepository(db).get_by_email(email)
    if user is None or user.is_email_verified:
        return None
    tokens = EmailVerificationTokenRepository(db)
    tokens.delete_unused_for_user(user.id)
    token, token_hash, expires_at = generate_email_verification_token()
    tokens.create(user_id=user.id, token_hash=token_hash, expires_at=expires_at)
    db.commit()
    return _dev_verification_url(token)

"""Tokens (Phase 2).

- Access token: short-lived JWT, HS256, signed with ``jwt_secret``.
  ``sub`` is the user UUID. Never stored server-side.
- Refresh token: opaque random token (``secrets.token_urlsafe(32)``).
  Only its SHA-256 hash is stored, in the ``sessions`` table.
- Email-verification token: same opaque pattern, SHA-256 hash stored
  in ``email_verification_tokens``.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt

from app.core.config import get_settings

settings = get_settings()


def _utcnow() -> datetime:
    return datetime.now(UTC)


# --- Access token (JWT) -------------------------------------------------


def create_access_token(user_id: uuid.UUID, expires_minutes: int | None = None) -> str:
    """Encode a short-lived access JWT for ``user_id``."""
    minutes = (
        expires_minutes
        if expires_minutes is not None
        else settings.access_token_expire_minutes
    )
    now = _utcnow()
    payload = {
        "sub": str(user_id),
        "type": "access",
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> uuid.UUID:
    """Decode an access JWT and return the user id.

    Raises ``ValueError`` for expired, malformed, wrong-type or
    wrong-signature tokens — callers map that to 401.
    """
    try:
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
    except jwt.PyJWTError as exc:
        raise ValueError(f"Invalid access token: {exc}") from exc
    if payload.get("type") != "access":
        raise ValueError("Token is not an access token")
    try:
        return uuid.UUID(str(payload["sub"]))
    except (KeyError, ValueError, AttributeError) as exc:
        raise ValueError("Access token has no valid subject") from exc


# --- Opaque tokens (refresh + email verification) ------------------------


def _hash_opaque_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_refresh_token() -> tuple[str, str, datetime]:
    """Return (token, token_hash, expires_at) for a new refresh token."""
    token = secrets.token_urlsafe(32)
    expires_at = _utcnow() + timedelta(days=settings.refresh_token_expire_days)
    return token, _hash_opaque_token(token), expires_at


def hash_refresh_token(token: str) -> str:
    return _hash_opaque_token(token)


def generate_email_verification_token() -> tuple[str, str, datetime]:
    """Return (token, token_hash, expires_at) for email verification."""
    token = secrets.token_urlsafe(32)
    expires_at = _utcnow() + timedelta(hours=settings.email_verification_expire_hours)
    return token, _hash_opaque_token(token), expires_at


def hash_email_verification_token(token: str) -> str:
    return _hash_opaque_token(token)

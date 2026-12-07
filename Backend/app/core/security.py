"""Authentication primitives — Phase 2.

Password hashing: Argon2id (argon2-cffi). Chosen over bcrypt because it is
memory-hard, has no 72-byte password limit, and is the current OWASP
recommendation for new applications. The hasher parameters are the
argon2-cffi defaults (time_cost=3, memory_cost=64 MiB, parallelism=4).

Tokens:
- Access JWT (HS256, 15 min, signed with SECRET_KEY). Carried in the
  HttpOnly cookie ``tc_access`` (and accepted as a Bearer token for
  non-browser clients). It contains only the user id and a token id.
- Refresh tokens are opaque random strings. Only their SHA-256 hash is
  stored, in the ``sessions`` table, so a database leak does not yield
  usable refresh tokens. Rotation: every refresh revokes the old session
  row and creates a new one.
- Email-verification and website-verification tokens are opaque random
  strings; only their SHA-256 hash is stored (email verification), except
  the website token, which is a *public proof string* the user publishes
  on their own site (like a Search Console token) and is therefore stored
  in plain text in ``website_verifications`` by design.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import Settings

_hasher = PasswordHasher()

ACCESS_COOKIE = "tc_access"
REFRESH_COOKIE = "tc_refresh"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def hash_token(token: str) -> str:
    """SHA-256 hex of an opaque token. Used for refresh + verification tokens."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def create_access_token(settings: Settings, user_id: uuid.UUID) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "type": "access",
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_access_token_expires_minutes),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(settings: Settings, token: str) -> uuid.UUID | None:
    """Return the user id for a valid access JWT, else None. Never raises."""
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None
    if payload.get("type") != "access":
        return None
    try:
        return uuid.UUID(str(payload["sub"]))
    except (ValueError, TypeError):
        return None

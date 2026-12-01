"""Password hashing (Phase 2).

bcrypt via the ``bcrypt`` package (``gensalt`` / ``hashpw`` /
``checkpw``), exactly as the contract requires. Passwords are never
stored or logged in plaintext; only the hash leaves this module.
bcrypt rejects inputs longer than 72 bytes — that is surfaced as a
``ValueError`` so the caller returns a validation error, not a 500.
"""

import bcrypt

MAX_PASSWORD_BYTES = 72


def hash_password(password: str) -> str:
    """Hash a plaintext password. Returns the bcrypt hash string."""
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        raise ValueError("Password must be at most 72 bytes")
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time-ish check of a password against a stored hash."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        # Malformed stored hash: never authenticate, never leak why.
        return False

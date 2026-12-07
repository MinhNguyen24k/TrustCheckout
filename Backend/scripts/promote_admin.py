"""Promote a user to platform superadmin (local path).

Since 2026-12-05 there are two other ways to grant the flag:
the admin panel API (``PATCH /api/v1/admin/users/{id}/platform-admin``,
by an existing superadmin) and the ``PLATFORM_ADMIN_EMAILS`` env var
(verified users listed there are promoted on app startup — the
deploy bootstrap, since PaaS deploys do not reliably offer a
server shell). This script stays for local use: it is the only
way to create the FIRST superadmin before any admin exists.

Run it from ``Backend/`` (so the ``.env`` there is read):

    python scripts/promote_admin.py user@example.com

The user must already exist, be email-verified and active.
Promoting is idempotent: running it twice prints "already a
platform admin" and exits 0.

Exit codes: 0 promoted (or already admin), 1 user not found,
2 user is not verified or not active.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings  # noqa: E402
from app.models.identity import User  # noqa: E402


class PromoteError(Exception):
    """A promotion that cannot happen; ``exit_code`` is the CLI exit code."""

    def __init__(self, message: str, exit_code: int) -> None:
        super().__init__(message)
        self.exit_code = exit_code


async def promote_admin(database_url: str, email: str) -> str:
    """Set ``is_platform_admin`` for one verified, active user.

    Returns a human-readable result message. Raises
    :class:`PromoteError` when the user cannot be promoted.
    """
    engine = create_async_engine(database_url)
    try:
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with factory() as session:
            result = await session.execute(
                select(User).where(func.lower(User.email) == email.strip().lower())
            )
            user = result.scalar_one_or_none()
            if user is None:
                raise PromoteError(f"No user with email {email}", 1)
            if not user.is_verified:
                raise PromoteError(f"User {email} has not verified their email address", 2)
            if not user.is_active:
                raise PromoteError(f"User {email} is inactive", 2)
            if user.is_platform_admin:
                return f"{user.email} is already a platform admin."
            user.is_platform_admin = True
            await session.commit()
            return f"Promoted {user.email} to platform admin."
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Promote an existing verified user to platform superadmin."
    )
    parser.add_argument("email", help="Email address of the user to promote")
    args = parser.parse_args(argv)
    settings = get_settings()
    try:
        message = asyncio.run(promote_admin(settings.database_url, args.email))
    except PromoteError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return exc.exit_code
    print(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

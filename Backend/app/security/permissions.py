"""Roles and permissions (Phase 2).

Roles: Owner, Admin, Analyst, Viewer. Permissions are enforced in
the SERVICE layer (not only in routes) via ``require_permission``,
and in routes via the ``require_org_role`` dependency factory in
``app/api/v1/deps.py``. Tenant isolation (membership) is separate
from roles: a non-member gets 404, a member without the role gets 403.

Phase 4 adds ``datasets:read`` / ``datasets:manage`` and
``imports:read`` / ``imports:manage``: Owner, Admin and Analyst may
write (upload, map, confirm, archive); Viewer is read-only.
Phase 5 adds ``audits:read`` / ``audits:manage`` the same way:
Owner, Admin and Analyst may start/cancel audits; Viewer may only
read audit results.
"""

import enum

from app.core.exceptions import forbidden


class Role(str, enum.Enum):
    OWNER = "owner"
    ADMIN = "admin"
    ANALYST = "analyst"
    VIEWER = "viewer"


# Higher rank includes everything below it in practice, but the
# permission map below is the authoritative definition — do not infer
# permissions from rank alone.
ROLE_RANK: dict[Role, int] = {
    Role.VIEWER: 0,
    Role.ANALYST: 1,
    Role.ADMIN: 2,
    Role.OWNER: 3,
}

PERMISSIONS: dict[Role, frozenset[str]] = {
    Role.OWNER: frozenset(
        {
            "members:read",
            "members:manage",
            "members:manage_owner",  # only Owner may touch Owner roles/membership
            "websites:read",
            "websites:manage",
            "verification:manage",
            "organizations:read",
            "datasets:read",
            "datasets:manage",
            "imports:read",
            "imports:manage",
            "audits:read",
            "audits:manage",
        }
    ),
    Role.ADMIN: frozenset(
        {
            "members:read",
            "members:manage",
            "websites:read",
            "websites:manage",
            "verification:manage",
            "organizations:read",
            "datasets:read",
            "datasets:manage",
            "imports:read",
            "imports:manage",
            "audits:read",
            "audits:manage",
        }
    ),
    Role.ANALYST: frozenset(
        {
            "members:read",
            "websites:read",
            "websites:manage",
            "verification:manage",
            "organizations:read",
            "datasets:read",
            "datasets:manage",
            "imports:read",
            "imports:manage",
            "audits:read",
            "audits:manage",
        }
    ),
    Role.VIEWER: frozenset(
        {
            "members:read",
            "websites:read",
            "organizations:read",
            "datasets:read",
            "imports:read",
            "audits:read",
        }
    ),
}


def parse_role(value: str) -> Role:
    """Parse a role string; raises ValueError for unknown roles."""
    return Role(value.lower())


def has_permission(role: Role, permission: str) -> bool:
    return permission in PERMISSIONS.get(role, frozenset())


def require_permission(role: Role, permission: str) -> None:
    """Raise 403 (AppError) unless ``role`` grants ``permission``."""
    if not has_permission(role, permission):
        raise forbidden(f"Role '{role.value}' may not perform this action")


def require_role(role: Role, *allowed: Role) -> None:
    """Raise 403 unless ``role`` is one of ``allowed``."""
    if role not in allowed:
        raise forbidden(
            f"Role '{role.value}' may not perform this action "
            f"(requires one of: {', '.join(r.value for r in allowed)})"
        )

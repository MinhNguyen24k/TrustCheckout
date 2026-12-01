"""Shared schema helpers (Phase 2)."""

from pydantic import BaseModel


class PageResponse[T](BaseModel):
    """List envelope fixed by the contract: {items, total, skip, limit}."""

    items: list[T]
    total: int
    skip: int = 0
    limit: int = 20

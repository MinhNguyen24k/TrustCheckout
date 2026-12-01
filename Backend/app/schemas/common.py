"""Shared schema helpers (Phase 2)."""

from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class PageResponse(BaseModel, Generic[T]):
    """List envelope fixed by the contract: {items, total, skip, limit}."""

    items: list[T]
    total: int
    skip: int = 0
    limit: int = 20

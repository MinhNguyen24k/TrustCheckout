"""Shared pagination helpers (Phase 2). List endpoints accept
``page`` / ``page_size`` and return ``items`` + ``total`` + ``page`` +
``page_size`` + ``pages``."""

from __future__ import annotations

import math
from typing import Annotated

from fastapi import Query


def page_params(
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> tuple[int, int]:
    return page, page_size


def paginate(items: list, total: int, page: int, page_size: int) -> dict:
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, math.ceil(total / page_size)),
    }

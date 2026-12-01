"""Health response schema (Phase 1)."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Minimal health payload returned by ``GET /health``."""

    status: str
    service: str

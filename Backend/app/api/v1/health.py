"""Health endpoints (Phase 1 — the only implemented API).

``GET /health`` is the plain liveness probe used by Docker Compose.
``GET /api/v1/health`` is the versioned equivalent for clients and
monitoring. Neither endpoint touches the database, Redis, or any
external service yet; dependency checks are added in later phases
once those connections exist.
"""

from fastapi import APIRouter

from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness probe")
def read_health() -> HealthResponse:
    return HealthResponse(status="ok", service="trustcheckout-backend")


@router.get(
    "/api/v1/health",
    response_model=HealthResponse,
    summary="Versioned health endpoint",
)
def read_api_v1_health() -> HealthResponse:
    return HealthResponse(status="ok", service="trustcheckout-backend")

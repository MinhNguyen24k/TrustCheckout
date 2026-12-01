"""TrustCheckout Backend — FastAPI modular monolith (Phase 1 skeleton).

Phase 1 scope: skeleton only. The only implemented behaviour is the
health endpoints. There is no authentication, no business logic, no
database access and no background jobs yet. Those arrive in later
phases, one vertical slice at a time, behind the acceptance criteria
in the Phase 0 document.

Layered structure (API -> Service -> Domain/Engines -> Repository ->
Database) is prepared here as empty packages with docstrings so that
later phases add code in the right place instead of in route handlers.
"""

from fastapi import FastAPI

from app.api.v1.health import router as health_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title="TrustCheckout API",
    description=(
        "E-Commerce Trust & Checkout Intelligence Platform — "
        "Phase 1 skeleton. Health endpoints only."
    ),
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.include_router(health_router)


@app.get("/", tags=["meta"], summary="Service metadata (skeleton)")
def read_root() -> dict:
    """Return service identity. Not a business endpoint."""
    return {
        "service": "trustcheckout-backend",
        "version": "0.1.0",
        "phase": "1-skeleton",
        "status": "skeleton",
        "docs": "/docs",
        "health": "/api/v1/health",
        "environment": settings.environment,
    }

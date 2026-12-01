"""TrustCheckout Backend — FastAPI modular monolith.

Phase 2 scope: identity & website management on top of the Phase 1
skeleton — JWT + HttpOnly-cookie auth, organizations with RBAC and
tenant isolation, website CRUD and ownership verification. Layered
structure: API -> Service -> Repository -> Database; route handlers
are thin and contain no business logic.
"""

from fastapi import FastAPI

from app.api.v1 import auth as auth_router
from app.api.v1 import organizations as organizations_router
from app.api.v1 import websites as websites_router
from app.api.v1.health import router as health_router
from app.core.config import get_settings
from app.core.exceptions import AppError, app_error_handler

settings = get_settings()

app = FastAPI(
    title="TrustCheckout API",
    description=(
        "E-Commerce Trust & Checkout Intelligence Platform — "
        "Phase 2: identity & website management."
    ),
    version="0.2.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_exception_handler(AppError, app_error_handler)

app.include_router(health_router)
app.include_router(auth_router.router, prefix=settings.api_v1_prefix)
app.include_router(organizations_router.router, prefix=settings.api_v1_prefix)
app.include_router(websites_router.router, prefix=settings.api_v1_prefix)


@app.get("/", tags=["meta"], summary="Service metadata")
def read_root() -> dict:
    """Return service identity. Not a business endpoint."""
    return {
        "service": "trustcheckout-backend",
        "version": "0.2.0",
        "phase": "2-identity-website",
        "status": "phase-2",
        "docs": "/docs",
        "health": "/api/v1/health",
        "environment": settings.environment,
    }

"""Business Overview API — GET /api/v1/organizations/{org_id}/overview
(Phase 3). Read-only aggregation over real Phase 2 data. Any member
(including Viewer) may read it; non-members get 404, unauthenticated
callers get 401 (both enforced by ``require_permission``).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import require_permission
from app.schemas.overview import OverviewResponse
from app.services import overview_service as service

router = APIRouter(prefix="/organizations/{org_id}/overview", tags=["overview"])


@router.get("", response_model=OverviewResponse)
async def get_overview(
    org_and_member: Annotated[tuple, Depends(require_permission("overview.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    return OverviewResponse(**await service.get_overview(db, org))

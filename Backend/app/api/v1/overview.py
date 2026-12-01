"""Overview routes (Phase 3). Thin handlers over
app/services/overview_service.py. Read-only: every role may read,
but only members of the owning organisation may read at all
(non-members get 404, unauthenticated callers get 401).
"""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.overview import OrganizationOverview, WebsiteOverview
from app.services import overview_service

router = APIRouter(tags=["overview"])


@router.get(
    "/websites/{website_id}/overview",
    response_model=WebsiteOverview,
    summary="Website-scoped business overview",
)
def website_overview(
    website_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> WebsiteOverview:
    return overview_service.get_website_overview(db, website_id=website_id, user=user)


@router.get(
    "/organizations/{org_id}/overview",
    response_model=OrganizationOverview,
    summary="Organisation-scoped business overview",
)
def organization_overview(
    org_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> OrganizationOverview:
    return overview_service.get_organization_overview(db, org_id=org_id, user=user)

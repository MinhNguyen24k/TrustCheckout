"""In-app notifications API (batch 26.41).

- GET /notifications — the current user's latest notifications and
  unread count (the header bell).
- POST /notifications/{id}/read — mark one read (own rows only).
- POST /notifications/read-all — mark all read.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.identity import User
from app.schemas.notifications import NotificationListResponse, NotificationResponse
from app.services import notification_service

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListResponse)
async def list_notifications(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    items, unread = await notification_service.list_notifications(db, user.id)
    return NotificationListResponse(
        items=[NotificationResponse.model_validate(item, from_attributes=True) for item in items],
        unread_count=unread,
    )


@router.post("/read-all")
async def mark_all_read(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    marked = await notification_service.mark_all_read(db, user.id)
    return {"marked_read": marked}


@router.post("/{notification_id}/read")
async def mark_read(
    notification_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    marked = await notification_service.mark_read(db, user.id, notification_id)
    return {"marked_read": 1 if marked else 0}

"""In-app notifications (batch 26.41).

Rows in ``user_notifications`` shown by the bell in the web header.
Creation happens inside the caller's transaction (the assignment and
its notification commit together); the matching email is sent
afterwards, best effort.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notifications import UserNotification

TYPE_RECOMMENDATION_ASSIGNED = "recommendation_assigned"


async def create_recommendation_assignment_notification(db: AsyncSession, rec, website) -> None:
    """Queue an in-app notification for the recommendation's new
    assignee. Caller commits. Language follows the org's
    ``default_language``, same as the assignment email."""
    if rec.assignee_id is None:
        return
    from app.services.email_service import _org_language
    from app.services.recommendation_service import localise_recommendation_texts

    language = await _org_language(db, rec.organization_id)
    rec_title = localise_recommendation_texts(rec, language).get("title", rec.title)
    website_url = website.url if website is not None else str(rec.website_id)
    if language == "vi":
        title = "Bạn được giao một khuyến nghị"
        body = f"{rec_title} — {website_url}"
        if rec.due_date is not None:
            body += f" · Hạn hoàn thành: {rec.due_date.isoformat()}"
    else:
        title = "A recommendation was assigned to you"
        body = f"{rec_title} — {website_url}"
        if rec.due_date is not None:
            body += f" · Due date: {rec.due_date.isoformat()}"
    db.add(
        UserNotification(
            user_id=rec.assignee_id,
            organization_id=rec.organization_id,
            type=TYPE_RECOMMENDATION_ASSIGNED,
            title=title[:300],
            body=body[:1000],
            link="/app/recommendations",
            entity_type="recommendation",
            entity_id=rec.id,
        )
    )
    await db.flush()


async def list_notifications(
    db: AsyncSession, user_id: uuid.UUID, limit: int = 50
) -> tuple[list[UserNotification], int]:
    rows = await db.execute(
        select(UserNotification)
        .where(UserNotification.user_id == user_id)
        .order_by(UserNotification.created_at.desc(), UserNotification.id.desc())
        .limit(limit)
    )
    unread = await db.execute(
        select(func.count())
        .select_from(UserNotification)
        .where(UserNotification.user_id == user_id, UserNotification.read_at.is_(None))
    )
    return list(rows.scalars().all()), int(unread.scalar_one())


async def mark_read(db: AsyncSession, user_id: uuid.UUID, notification_id: uuid.UUID) -> bool:
    result = await db.execute(
        update(UserNotification)
        .where(
            UserNotification.id == notification_id,
            UserNotification.user_id == user_id,
            UserNotification.read_at.is_(None),
        )
        .values(read_at=datetime.now(UTC))
    )
    await db.commit()
    return bool(result.rowcount)


async def mark_all_read(db: AsyncSession, user_id: uuid.UUID) -> int:
    result = await db.execute(
        update(UserNotification)
        .where(UserNotification.user_id == user_id, UserNotification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )
    await db.commit()
    return int(result.rowcount or 0)

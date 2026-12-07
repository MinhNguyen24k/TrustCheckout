"""Website service — CRUD + verification workflow (Phase 2, Workflow 2).

All queries are organization-scoped: a website row is only ever read,
updated or archived when its ``organization_id`` matches the caller's
organization. There is no scanning here — that is Phase 5.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from urllib.parse import urlparse

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import generate_token
from app.models.website import VerificationMethod, Website, WebsiteStatus, WebsiteVerification
from app.services import billing_service
from app.services import website_verification as verifier


def normalize_url(raw: str) -> tuple[str, str]:
    """Return (normalized_url, domain). Raises ValueError on bad input."""
    parsed = urlparse(raw.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("URL must be an http:// or https:// URL with a hostname")
    host = parsed.hostname.lower()
    if host in {"localhost"} or host.endswith(".local"):
        raise ValueError("Localhost URLs cannot be registered")
    path = parsed.path.rstrip("/") or ""
    normalized = f"{parsed.scheme}://{host}"
    if parsed.port and parsed.port not in {80, 443}:
        normalized += f":{parsed.port}"
    normalized += path
    if parsed.query:
        normalized += f"?{parsed.query}"
    return normalized, host


async def create_website(
    db: AsyncSession,
    organization_id: uuid.UUID,
    name: str,
    url: str,
    category: str | None,
    description: str | None,
) -> tuple[Website, WebsiteVerification]:
    try:
        normalized_url, domain = normalize_url(url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # Duplicate domain is a 409 even when the org is also at its
    # website quota: the caller must hear "already registered", not
    # a misleading quota error. So the duplicate check runs first.
    existing = await db.execute(
        select(Website).where(
            Website.organization_id == organization_id,
            Website.domain == domain,
            Website.status != WebsiteStatus.ARCHIVED,
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=409, detail="This domain is already registered in this organization"
        )
    # Phase B: the current plan's website quota (Free: 1 website).
    await billing_service.check_website_limit(db, organization_id)
    website = Website(
        organization_id=organization_id,
        name=name.strip(),
        url=normalized_url,
        domain=domain,
        category=category,
        description=description,
        status=WebsiteStatus.PENDING_VERIFICATION,
    )
    db.add(website)
    await db.flush()
    verification = WebsiteVerification(
        website_id=website.id, method=VerificationMethod.META_TAG, token=generate_token()
    )
    db.add(verification)
    await db.commit()
    await db.refresh(website)
    return website, verification


async def get_website(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID
) -> Website:
    website = await db.get(Website, website_id)
    if website is None or website.organization_id != organization_id:
        raise HTTPException(status_code=404, detail="Website not found")
    return website


async def list_websites(
    db: AsyncSession,
    organization_id: uuid.UUID,
    page: int,
    page_size: int,
    status: WebsiteStatus | None = None,
    query: str | None = None,
) -> tuple[list[Website], int]:
    stmt = select(Website).where(Website.organization_id == organization_id)
    if status is not None:
        stmt = stmt.where(Website.status == status)
    if query:
        like = f"%{query.strip().lower()}%"
        stmt = stmt.where(
            (Website.name.ilike(like)) | (Website.domain.ilike(like)) | (Website.url.ilike(like))
        )
    count = await db.execute(select(func.count()).select_from(stmt.subquery()))
    total = int(count.scalar_one())
    rows = await db.execute(
        stmt.order_by(Website.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return list(rows.scalars().all()), total


async def update_website(
    db: AsyncSession,
    website: Website,
    name: str | None,
    url: str | None,
    category: str | None,
    description: str | None,
) -> Website:
    if name is not None:
        website.name = name.strip()
    if category is not None:
        website.category = category
    if description is not None:
        website.description = description
    if url is not None:
        try:
            normalized_url, domain = normalize_url(url)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if domain != website.domain:
            existing = await db.execute(
                select(Website).where(
                    Website.organization_id == website.organization_id,
                    Website.domain == domain,
                    Website.id != website.id,
                    Website.status != WebsiteStatus.ARCHIVED,
                )
            )
            if existing.scalar_one_or_none() is not None:
                raise HTTPException(
                    status_code=409, detail="This domain is already registered in this organization"
                )
            website.domain = domain
            # A new domain must be verified again.
            website.status = WebsiteStatus.PENDING_VERIFICATION
            website.verified_at = None
        website.url = normalized_url
    await db.commit()
    await db.refresh(website)
    return website


async def set_website_status(db: AsyncSession, website: Website, status: WebsiteStatus) -> Website:
    website.status = status
    await db.commit()
    await db.refresh(website)
    return website


async def get_latest_verification(
    db: AsyncSession, website: Website, method: VerificationMethod | None = None
) -> WebsiteVerification | None:
    """Latest verification row, optionally for one method."""
    stmt = select(WebsiteVerification).where(WebsiteVerification.website_id == website.id)
    if method is not None:
        stmt = stmt.where(WebsiteVerification.method == method)
    result = await db.execute(stmt.order_by(WebsiteVerification.created_at.desc()))
    return result.scalars().first()


async def get_or_create_verification(
    db: AsyncSession, website: Website, method: VerificationMethod | None = None
) -> WebsiteVerification:
    """Return the latest unverified verification row (for its own method),
    or create a new one. ``method=None`` reuses the latest row's method,
    defaulting to META_TAG when no row exists yet."""
    latest = await get_latest_verification(db, website, method)
    if latest is not None and latest.verified_at is None:
        return latest
    verification = WebsiteVerification(
        website_id=website.id,
        method=method or (latest.method if latest is not None else VerificationMethod.META_TAG),
        token=generate_token(),
    )
    db.add(verification)
    await db.commit()
    await db.refresh(verification)
    return verification


def verification_instructions(website: Website, verification: WebsiteVerification) -> str:
    if verification.method == VerificationMethod.META_TAG:
        return (
            f"Add this tag inside the <head> of {website.url}:\n"
            f'<meta name="trustcheckout-verification" content="{verification.token}">'
        )
    return (
        f"Publish a file at {website.url.rstrip('/')}"
        f"/.well-known/trustcheckout-verification.txt containing exactly:\n{verification.token}"
    )


async def attempt_verification(
    db: AsyncSession, website: Website, verification: WebsiteVerification
) -> tuple[bool, str]:
    """Run one verification attempt against the live site. Never raises
    for a failed fetch — the failure is recorded on the row."""
    verification.attempts += 1
    verification.last_attempt_at = datetime.now(UTC)
    if verification.method == VerificationMethod.META_TAG:
        ok, detail = await verifier.verify_meta_tag(website.url, verification.token)
    else:
        ok, detail = await verifier.verify_file(website.url, verification.token)
    if ok:
        verification.verified_at = datetime.now(UTC)
        verification.last_error = None
        website.status = WebsiteStatus.VERIFIED
        website.verified_at = datetime.now(UTC)
    else:
        verification.last_error = detail
        website.status = WebsiteStatus.VERIFICATION_FAILED
    await db.commit()
    await db.refresh(website)
    await db.refresh(verification)
    return ok, detail


def website_response(website: Website) -> dict:
    return {
        "id": str(website.id),
        "organization_id": str(website.organization_id),
        "name": website.name,
        "url": website.url,
        "domain": website.domain,
        "category": website.category,
        "description": website.description,
        "status": website.status.value,
        "verified_at": website.verified_at.isoformat() if website.verified_at else None,
    }

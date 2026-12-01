"""Website service (Phase 2): CRUD, archive/restore, verification.

Rules from the contract:
- URL is validated at creation (http/https, no credentials, no
  localhost/private IP literal) and normalised (lowercase host,
  no trailing slash, no default port, no fragment).
- The domain duplicate rule is GLOBAL: a domain already registered
  by ANY organization returns 409, to prevent duplicate scanning.
- Verification: ``meta_tag`` primary, ``well_known_file`` fallback.
  Fetching uses the SSRF guard (resolve + reject private targets,
  timeout 10 s, max 3 redirects, max 1 MB). After 5 failed attempts
  the website status becomes ``verification_failed``.
- Restore from archive returns the website to ``pending_verification``
  and it must be re-verified (``verified_at`` is cleared).
"""

import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.core.database import ensure_aware
from app.core.exceptions import conflict, not_found
from app.models.organization import OrganizationMember
from app.models.user import User
from app.models.website import (
    VerificationMethod,
    Website,
    WebsiteStatus,
    WebsiteVerification,
)
from app.repositories.organization import log_activity
from app.repositories.website import WebsiteRepository, WebsiteVerificationRepository
from app.security.permissions import Role, require_permission
from app.security.ssrf import (
    WELL_KNOWN_PATH,
    FetchError,
    SSRFError,
    extract_domain,
    fetch_url_content,
    meta_tag_matches,
    normalize_url,
    well_known_file_matches,
)
from app.services.auth_service import require_verified_email
from app.services.organization_service import get_membership_or_404

VERIFICATION_TOKEN_EXPIRE_DAYS = 7
MAX_VERIFICATION_ATTEMPTS = 5


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _get_website_for_user(
    db: Session, website_id: uuid.UUID, user: User
) -> tuple[Website, OrganizationMember]:
    """Load a website and the caller's membership of its org.

    404 for a missing website AND for a website in an org the caller
    is not a member of (tenant isolation).
    """
    website = WebsiteRepository(db).get_by_id(website_id)
    if website is None:
        raise not_found("Website not found")
    member = get_membership_or_404(db, website.organization_id, user.id)
    return website, member


def create_website(
    db: Session, *, org_id: uuid.UUID, user: User, name: str, url: str,
    business_category: str | None = None, description: str | None = None,
) -> Website:
    member = get_membership_or_404(db, org_id, user.id)
    require_verified_email(user)
    require_permission(Role(member.role), "websites:manage")
    normalized = normalize_url(url)
    domain = extract_domain(normalized)
    websites = WebsiteRepository(db)
    if websites.get_by_domain(domain) is not None:
        raise conflict(f"Domain '{domain}' is already registered")
    website = websites.create(
        organization_id=org_id, name=name, url=normalized, domain=domain,
        business_category=business_category, description=description,
    )
    log_activity(db, organization_id=org_id, user_id=user.id,
                 action="website.created", entity_type="website", entity_id=website.id)
    db.commit()
    return website


def list_websites(
    db: Session, *, org_id: uuid.UUID, user: User, status: str | None = None,
    skip: int = 0, limit: int = 20,
) -> tuple[list[Website], int]:
    get_membership_or_404(db, org_id, user.id)
    return WebsiteRepository(db).list_for_org(org_id, status=status, skip=skip, limit=limit)


def get_website(db: Session, *, website_id: uuid.UUID, user: User) -> Website:
    website, _member = _get_website_for_user(db, website_id, user)
    return website


def update_website(
    db: Session, *, website_id: uuid.UUID, user: User,
    name: str | None = None, business_category: str | None = None,
    description: str | None = None,
) -> Website:
    website, member = _get_website_for_user(db, website_id, user)
    require_permission(Role(member.role), "websites:manage")
    fields: dict[str, object] = {}
    if name is not None:
        fields["name"] = name
    if business_category is not None:
        fields["business_category"] = business_category
    if description is not None:
        fields["description"] = description
    if fields:
        WebsiteRepository(db).update(website, **fields)
        log_activity(db, organization_id=website.organization_id, user_id=user.id,
                     action="website.updated", entity_type="website", entity_id=website.id)
        db.commit()
    return website


def archive_website(db: Session, *, website_id: uuid.UUID, user: User) -> Website:
    website, member = _get_website_for_user(db, website_id, user)
    require_permission(Role(member.role), "websites:manage")
    if website.status == WebsiteStatus.ARCHIVED.value:
        raise conflict("Website is already archived")
    WebsiteRepository(db).update(website, status=WebsiteStatus.ARCHIVED.value)
    log_activity(db, organization_id=website.organization_id, user_id=user.id,
                 action="website.archived", entity_type="website", entity_id=website.id)
    db.commit()
    return website


def restore_website(db: Session, *, website_id: uuid.UUID, user: User) -> Website:
    website, member = _get_website_for_user(db, website_id, user)
    require_permission(Role(member.role), "websites:manage")
    if website.status != WebsiteStatus.ARCHIVED.value:
        raise conflict("Only an archived website can be restored")
    WebsiteRepository(db).update(
        website,
        status=WebsiteStatus.PENDING_VERIFICATION.value,
        verified_at=None,
    )
    log_activity(db, organization_id=website.organization_id, user_id=user.id,
                 action="website.restored", entity_type="website", entity_id=website.id)
    db.commit()
    return website


def start_verification(
    db: Session, *, website_id: uuid.UUID, user: User,
    method: VerificationMethod = VerificationMethod.META_TAG,
) -> tuple[WebsiteVerification, str, dict[str, str]]:
    """Start (or restart) verification. Returns (record, token, instructions)."""
    website, member = _get_website_for_user(db, website_id, user)
    require_permission(Role(member.role), "verification:manage")
    if website.status == WebsiteStatus.ARCHIVED.value:
        raise conflict("Archived websites cannot be verified")
    token = secrets.token_urlsafe(32)
    expires_at = _utcnow() + timedelta(days=VERIFICATION_TOKEN_EXPIRE_DAYS)
    record = WebsiteVerificationRepository(db).upsert_start(
        website_id=website.id, method=method, token=token, expires_at=expires_at
    )
    if website.status == WebsiteStatus.VERIFICATION_FAILED.value:
        WebsiteRepository(db).update(
            website, status=WebsiteStatus.PENDING_VERIFICATION.value
        )
    parsed = urlparse(website.url)
    origin = f"{parsed.scheme}://{website.domain}"
    instructions = {
        "meta_tag": f'<meta name="trustcheckout-verification" content="{token}">',
        "well_known_url": f"{origin}{WELL_KNOWN_PATH}",
    }
    log_activity(db, organization_id=website.organization_id, user_id=user.id,
                 action="website.verification_started",
                 entity_type="website", entity_id=website.id)
    db.commit()
    return record, token, instructions


def check_verification(
    db: Session, *, website_id: uuid.UUID, user: User,
    fetcher: Callable[[str], str] | None = None,
) -> WebsiteVerification:
    """Fetch the site and compare the published token.

    ``fetcher`` is an injectable ``url -> body`` callable used by
    tests to avoid real network access; production uses
    ``fetch_url_content`` (SSRF-guarded httpx).
    """
    website, member = _get_website_for_user(db, website_id, user)
    require_permission(Role(member.role), "verification:manage")
    if website.status == WebsiteStatus.ARCHIVED.value:
        raise conflict("Archived websites cannot be verified")
    records = WebsiteVerificationRepository(db)
    record = records.get_by_website(website.id)
    if record is None:
        raise not_found("Verification has not been started for this website")
    fetch = fetcher or fetch_url_content
    if record.method == VerificationMethod.WELL_KNOWN_FILE.value:
        parsed = urlparse(website.url)
        target_url = f"{parsed.scheme}://{website.domain}{WELL_KNOWN_PATH}"

        def match(body: str) -> bool:
            return well_known_file_matches(body, record.token)
    else:
        target_url = website.url

        def match(body: str) -> bool:
            return meta_tag_matches(body, record.token)
    error: str | None = None
    matched = False
    try:
        if record.expires_at is not None and ensure_aware(record.expires_at) < _utcnow():
            raise FetchError("Verification token has expired; start verification again")
        body = fetch(target_url)
        matched = match(body)
        if not matched:
            error = (
                "Verification token not found at the expected location "
                "(meta tag on the homepage, or the well-known file)"
            )
    except (SSRFError, FetchError) as exc:
        error = str(exc)
    except Exception as exc:  # noqa: BLE001 - network errors from a custom fetcher
        error = f"Verification fetch failed: {exc}"
    if matched:
        records.record_attempt(record, success=True, verified_at=_utcnow())
        WebsiteRepository(db).update(
            website,
            status=WebsiteStatus.VERIFIED.value,
            verified_at=_utcnow(),
        )
        log_activity(db, organization_id=website.organization_id, user_id=user.id,
                     action="website.verified", entity_type="website", entity_id=website.id)
    else:
        records.record_attempt(record, success=False, error=error)
        db.refresh(record)
        if record.attempts >= MAX_VERIFICATION_ATTEMPTS:
            WebsiteRepository(db).update(
                website, status=WebsiteStatus.VERIFICATION_FAILED.value
            )
        log_activity(db, organization_id=website.organization_id, user_id=user.id,
                     action="website.verification_failed",
                     entity_type="website", entity_id=website.id)
    db.commit()
    return record


def get_verification(
    db: Session, *, website_id: uuid.UUID, user: User
) -> WebsiteVerification:
    website, _member = _get_website_for_user(db, website_id, user)
    record = WebsiteVerificationRepository(db).get_by_website(website.id)
    if record is None:
        raise not_found("Verification has not been started for this website")
    return record

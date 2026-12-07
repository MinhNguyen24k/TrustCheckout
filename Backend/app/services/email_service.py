"""Email service — real SMTP outgoing mail (stdlib ``smtplib``).

Templates live as plain-text files under
``Backend/app/templates/email/<template>.<lang>.txt``; the first
line is ``Subject: ...``, a blank line, then the body.
``{placeholders}`` are filled from real records only — never fake
data, never a secret.

Failure semantics (the important contract): sending email must
never fail the operation that triggered it. Register still
registers, a verified IPN still activates the subscription, an
audit still completes. Every attempt is recorded in the
``email_log`` table (sent / failed + short error, no body), and
the failure is logged. Callers must invoke the ``send_*`` helpers
*after* their own transaction has committed — the helpers commit
the log row themselves.

When email is not configured (``Settings.email_configured()`` is
False) the helpers do nothing and return False: no log row, no
error. The dev verification-URL hook is the only fallback, and
only in dev (see ``app.api.v1.auth``).
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
import uuid
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.audit import AuditJob
from app.models.billing import PaymentOrder, Plan
from app.models.email import EmailLog, EmailLogStatus
from app.models.findings import DetectionRun, Finding
from app.models.identity import OrganizationMember, User
from app.models.reports import OrganizationSettings
from app.models.website import Website

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates" / "email"

# Template names — one <name>.<lang>.txt file per language.
TEMPLATE_VERIFY = "verify"
TEMPLATE_VERIFICATION_CONFIRMED = "verification_confirmed"
TEMPLATE_PAYMENT_RECEIPT = "payment_receipt"
TEMPLATE_AUDIT_COMPLETED = "audit_completed"
TEMPLATE_RISK_COMPUTED = "risk_computed"
TEMPLATE_RECOMMENDATION_APPROVED = "recommendation_approved"

# Risk-band labels per language, for notification subjects/bodies.
BAND_LABELS: dict[str, dict[str, str]] = {
    "vi": {
        "low": "thấp",
        "medium": "trung bình",
        "high": "cao",
        "critical": "nghiêm trọng",
    },
    "en": {
        "low": "low",
        "medium": "medium",
        "high": "high",
        "critical": "critical",
    },
}

SUPPORTED_LANGUAGES = ("vi", "en")
# A new account has no language preference yet; the product's
# primary market is Vietnam, so verification mail defaults to
# Vietnamese. Org mail uses the org's ``default_language``.
DEFAULT_LANGUAGE = "vi"


def verification_url(settings: Settings, token: str) -> str:
    """The frontend link a verification email points at."""
    return f"{settings.frontend_base_url.rstrip('/')}/verify-email?token={token}"


def render_template(template: str, language: str, context: dict) -> tuple[str, str]:
    """Render a template to (subject, body).

    Falls back to English when the requested language has no file.
    Raises ValueError for an unknown template or a missing
    placeholder — a programming error, never a user error.
    """
    lang = language if language in SUPPORTED_LANGUAGES else "en"
    path = TEMPLATES_DIR / f"{template}.{lang}.txt"
    if not path.exists():
        path = TEMPLATES_DIR / f"{template}.en.txt"
    if not path.exists():
        raise ValueError(f"Unknown email template: {template}")
    raw = path.read_text(encoding="utf-8")
    header, _, body = raw.partition("\n\n")
    if not header.startswith("Subject: "):
        raise ValueError(f"Email template {template} has no 'Subject: ' first line")
    subject = header[len("Subject: ") :].strip()
    try:
        return subject.format(**context), body.strip().format(**context)
    except KeyError as exc:
        raise ValueError(f"Email template {template} is missing context key {exc}") from exc


def _send_via_smtp(settings: Settings, to: str, subject: str, body: str) -> None:
    """Blocking SMTP send. Port 465 uses implicit TLS; anything else
    uses STARTTLS when ``smtp_use_tls`` is set. Raises on failure —
    callers convert that into a failed ``email_log`` row."""
    message = EmailMessage()
    message["From"] = formataddr(("TrustCheckout", settings.smtp_from))
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    if settings.smtp_port == 465:
        smtp: smtplib.SMTP = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_seconds
        )
    else:
        smtp = smtplib.SMTP(
            settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_seconds
        )
    try:
        smtp.ehlo()
        if settings.smtp_port != 465 and settings.smtp_use_tls:
            smtp.starttls()
            smtp.ehlo()
        if settings.smtp_username:
            # The password is used only here, in memory, for this one
            # SMTP login. It is never logged or stored.
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)
    finally:
        try:
            smtp.quit()
        except Exception:
            pass


async def send_email(
    db: AsyncSession,
    settings: Settings,
    *,
    to: str,
    template: str,
    language: str,
    context: dict,
    user_id: uuid.UUID | None = None,
    organization_id: uuid.UUID | None = None,
) -> bool:
    """Send one templated email. Returns True when sent.

    Never raises: an SMTP failure is recorded as a failed
    ``email_log`` row and logged. Does nothing (returns False, no
    log row) when email is not configured. Must be called after the
    caller's own transaction committed — the log row is committed
    here.
    """
    if not settings.email_configured():
        return False
    try:
        subject, body = render_template(template, language, context)
    except ValueError:
        logger.exception("Email template %s could not be rendered", template)
        return False
    error: str | None = None
    try:
        await asyncio.to_thread(_send_via_smtp, settings, to, subject, body)
    except Exception as exc:  # noqa: BLE001 — any SMTP failure must not break the caller
        error = str(exc)[:1000]
        logger.warning("Failed to send %s email to %s: %s", template, to, error)
    db.add(
        EmailLog(
            organization_id=organization_id,
            user_id=user_id,
            recipient=to,
            template=template,
            subject=subject,
            status=EmailLogStatus.SENT if error is None else EmailLogStatus.FAILED,
            error=error,
        )
    )
    await db.commit()
    return error is None


async def send_verification_email(
    db: AsyncSession, settings: Settings, user: User, token: str
) -> bool:
    return await send_email(
        db,
        settings,
        to=user.email,
        template=TEMPLATE_VERIFY,
        language=DEFAULT_LANGUAGE,
        context={
            "name": user.name,
            "verify_url": verification_url(settings, token),
        },
        user_id=user.id,
    )


async def send_verification_confirmed_email(
    db: AsyncSession, settings: Settings, user: User
) -> bool:
    return await send_email(
        db,
        settings,
        to=user.email,
        template=TEMPLATE_VERIFICATION_CONFIRMED,
        language=DEFAULT_LANGUAGE,
        context={
            "name": user.name,
            "email": user.email,
            "app_url": settings.frontend_base_url.rstrip("/"),
        },
        user_id=user.id,
    )


async def send_payment_receipt_email(
    db: AsyncSession, settings: Settings, order: PaymentOrder, plan: Plan, user: User
) -> bool:
    """Payment receipt to the user who placed the order. Language is
    the org's ``default_language`` when the org has one."""
    language = await _org_language(db, order.organization_id)
    paid_at = order.paid_at.isoformat() if order.paid_at else ""
    return await send_email(
        db,
        settings,
        to=user.email,
        template=TEMPLATE_PAYMENT_RECEIPT,
        language=language,
        context={
            "name": user.name,
            "plan_name": plan.name,
            "amount_vnd": f"{order.amount_vnd:,}".replace(",", "."),
            "txn_ref": order.txn_ref,
            "paid_at": paid_at,
            "app_url": settings.frontend_base_url.rstrip("/"),
        },
        user_id=user.id,
        organization_id=order.organization_id,
    )


async def _org_language(db: AsyncSession, organization_id: uuid.UUID) -> str:
    row = await db.execute(
        select(OrganizationSettings).where(OrganizationSettings.organization_id == organization_id)
    )
    settings_row = row.scalar_one_or_none()
    if settings_row is not None and settings_row.default_language in SUPPORTED_LANGUAGES:
        return settings_row.default_language
    return "en"


def _format_score(value: float | None) -> str:
    """A score with at most 4 decimals and no trailing zeros
    (16.9792, 0, 69.4583); ``—`` when there is no value."""
    if value is None:
        return "—"
    return f"{value:.4f}".rstrip("0").rstrip(".") or "0"


def _components_text(components: dict | None) -> str:
    """The four TRS components as one short line (``S: 0, V: 0,
    U: 54.3333, E: —``). The stored dict also carries
    ``weights_used`` — that is bookkeeping, not a component, so it
    is left out."""
    if not components:
        return "—"
    labels = (
        ("severity", "S"),
        ("visibility", "V"),
        ("user_control", "U"),
        ("evidence_confidence", "E"),
    )
    return (
        ", ".join(
            f"{short}: {_format_score(components.get(key))}"
            for key, short in labels
            if key in components
        )
        or "—"
    )


async def _notify_org_members(
    db: AsyncSession,
    settings: Settings,
    organization_id: uuid.UUID,
    *,
    toggle: str,
    template: str,
    context_for,
) -> bool:
    """Send one templated mail to EVERY member of the org — but only
    when the org opted in (the ``toggle`` attribute on
    ``OrganizationSettings``). Language is the org's
    ``default_language`` for every recipient (users have no stored
    language preference). ``context_for(member, language)`` builds
    the template context; only the recipient's name varies between
    members. Returns True when at least one mail was sent. Best
    effort: never raises."""
    try:
        row = await db.execute(
            select(OrganizationSettings).where(
                OrganizationSettings.organization_id == organization_id
            )
        )
        org_settings = row.scalar_one_or_none()
        if org_settings is None or not getattr(org_settings, toggle, False):
            return False
        language = (
            org_settings.default_language
            if org_settings.default_language in SUPPORTED_LANGUAGES
            else "en"
        )
        members = await db.execute(
            select(User)
            .join(OrganizationMember, OrganizationMember.user_id == User.id)
            .where(OrganizationMember.organization_id == organization_id)
            .order_by(OrganizationMember.created_at.asc())
        )
        sent_any = False
        for member in members.scalars().all():
            sent = await send_email(
                db,
                settings,
                to=member.email,
                template=template,
                language=language,
                context=context_for(member, language),
                user_id=member.id,
                organization_id=organization_id,
            )
            sent_any = sent_any or sent
        return sent_any
    except Exception:
        logger.exception("Org notification %s failed for org %s", template, organization_id)
        return False


async def notify_audit_completed(db: AsyncSession, settings: Settings, job: AuditJob) -> bool:
    """Notify the org's members that an audit finished — but only
    when the org opted in (``notify_audit_completed``). Returns True
    when at least one email was sent. Best effort: never raises."""
    try:
        website = await db.get(Website, job.website_id)
        website_url = website.url if website is not None else str(job.website_id)
        runs = await db.execute(select(DetectionRun).where(DetectionRun.audit_job_id == job.id))
        run_ids = [run.id for run in runs.scalars().all()]
        findings_count = 0
        if run_ids:
            count = await db.execute(
                select(func.count())
                .select_from(Finding)
                .where(Finding.detection_run_id.in_(run_ids))
            )
            findings_count = int(count.scalar_one())
        audit_url = f"{settings.frontend_base_url.rstrip('/')}/app/audits/{job.id}"

        def context(member: User, language: str) -> dict:
            return {
                "name": member.name,
                "website_url": website_url,
                "status": job.status.value,
                "pages_collected": job.pages_collected,
                "pages_failed": job.pages_failed,
                "findings_count": findings_count,
                "audit_url": audit_url,
            }

        return await _notify_org_members(
            db,
            settings,
            job.organization_id,
            toggle="notify_audit_completed",
            template=TEMPLATE_AUDIT_COMPLETED,
            context_for=context,
        )
    except Exception:
        logger.exception("Audit-completed notification failed for audit %s", job.id)
        return False


def _risk_score_text(score: float | None, band: str | None, language: str) -> str:
    """The score fragment for the risk-computed subject/body:
    ``16.9792 (thấp)`` or, when there is no score,
    ``chưa đủ dữ liệu`` / ``insufficient data``."""
    if score is None:
        return "chưa đủ dữ liệu" if language == "vi" else "insufficient data"
    labels = BAND_LABELS.get(language, BAND_LABELS["en"])
    band_label = labels.get(band or "", band or "")
    return f"{_format_score(score)} ({band_label})" if band_label else _format_score(score)


async def notify_risk_computed(db: AsyncSession, settings: Settings, assessment, website) -> bool:
    """Notify the org's members that a risk score was computed for a
    website — only when the org opted in (``notify_risk_computed``).
    Returns True when at least one email was sent. Best effort:
    never raises. ``assessment`` is a ``RiskAssessment`` row and
    ``website`` its ``Website`` (or None)."""
    try:
        website_url = website.url if website is not None else str(assessment.website_id)

        def context(member: User, language: str) -> dict:
            return {
                "name": member.name,
                "website_url": website_url,
                "score_text": _risk_score_text(assessment.score, assessment.band, language),
                "components_text": _components_text(assessment.components),
                "risk_url": f"{settings.frontend_base_url.rstrip('/')}/app/risk",
            }

        return await _notify_org_members(
            db,
            settings,
            assessment.organization_id,
            toggle="notify_risk_computed",
            template=TEMPLATE_RISK_COMPUTED,
            context_for=context,
        )
    except Exception:
        logger.exception("Risk-computed notification failed for assessment %s", assessment.id)
        return False


async def notify_recommendation_approved(
    db: AsyncSession, settings: Settings, rec, website
) -> bool:
    """Notify the org's members that a recommendation was approved —
    only when the org opted in (``notify_recommendation_approved``).
    The title is rendered in the org's language with the same
    localiser the recommendations API uses. Returns True when at
    least one email was sent. Best effort: never raises. ``rec`` is
    a ``Recommendation`` row and ``website`` its ``Website`` (or
    None)."""
    try:
        from app.services.recommendation_service import localise_recommendation_texts

        website_url = website.url if website is not None else str(rec.website_id)

        def context(member: User, language: str) -> dict:
            title = localise_recommendation_texts(rec, language).get("title", rec.title)
            return {
                "name": member.name,
                "title": title,
                "bps_score": _format_score(rec.bps_score),
                "website_url": website_url,
                "recommendation_url": (
                    f"{settings.frontend_base_url.rstrip('/')}/app/recommendations"
                ),
            }

        return await _notify_org_members(
            db,
            settings,
            rec.organization_id,
            toggle="notify_recommendation_approved",
            template=TEMPLATE_RECOMMENDATION_APPROVED,
            context_for=context,
        )
    except Exception:
        logger.exception(
            "Recommendation-approved notification failed for recommendation %s", rec.id
        )
        return False

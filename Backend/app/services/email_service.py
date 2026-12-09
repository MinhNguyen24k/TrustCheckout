"""Email service — Brevo / Mailjet HTTP APIs (preferred) or real SMTP mail.

Three transports, one contract. Brevo's transactional API
(``POST https://api.brevo.com/v3/smtp/email``) and Mailjet's Send
API v3.1 (``POST https://api.mailjet.com/v3.1/send``) both run
over HTTPS (port 443), so they work on hosts that block outbound
SMTP — Render's free tier blocks ports 25/465/587 and Gmail SMTP
fails there with ``[Errno 101] Network is unreachable``. Brevo is
tried first when ``Settings.brevo_api_key`` is set, then Mailjet
when its key pair is set; SMTP (stdlib ``smtplib``) stays as the
local-dev fallback. Templates are plain text, so only Brevo's
``textContent`` / Mailjet's ``TextPart`` body is sent.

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

import httpx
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

# Brevo transactional-email API (developers.brevo.com/docs/
# send-a-transactional-email). API key goes in the ``api-key``
# header; the sender must be registered + verified in Brevo.
BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
# Mailjet Send API v3.1 (dev.mailjet.com/docs/email-api/send-api-
# v31/send-basic-email). Basic auth with API key + secret key;
# the sender must be a validated Mailjet sender address.
MAILJET_API_URL = "https://api.mailjet.com/v3.1/send"

# Template names — one <name>.<lang>.txt file per language.
TEMPLATE_VERIFY = "verify"
TEMPLATE_VERIFICATION_CONFIRMED = "verification_confirmed"
TEMPLATE_PASSWORD_RESET = "reset_password"
TEMPLATE_PAYMENT_RECEIPT = "payment_receipt"
TEMPLATE_AUDIT_COMPLETED = "audit_completed"
TEMPLATE_RISK_COMPUTED = "risk_computed"
TEMPLATE_RECOMMENDATION_APPROVED = "recommendation_approved"
TEMPLATE_RECOMMENDATION_ASSIGNED = "recommendation_assigned"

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


def password_reset_url(settings: Settings, token: str) -> str:
    """The frontend link a password-reset email points at."""
    return f"{settings.frontend_base_url.rstrip('/')}/reset-password?token={token}"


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


def _sender_email(settings: Settings) -> str:
    """Sender address for any transport: the first configured
    sender field wins. In practice all three hold the same Gmail
    (validated separately in each provider)."""
    return settings.brevo_sender_email or settings.mailjet_sender_email or settings.smtp_from


def _send_via_brevo(settings: Settings, to: str, subject: str, body: str) -> None:
    """Blocking Brevo HTTP API send (HTTPS 443 — works where
    outbound SMTP is blocked). Raises on failure — callers
    convert that into a failed ``email_log`` row. Only
    ``textContent`` is sent: templates are plain text. The API
    key is used only here, in memory, for this one call. It is
    never logged or stored."""
    response = httpx.post(
        BREVO_API_URL,
        headers={
            "accept": "application/json",
            "api-key": settings.brevo_api_key,
            "content-type": "application/json",
        },
        json={
            "sender": {"name": "TrustCheckout", "email": _sender_email(settings)},
            "to": [{"email": to}],
            "subject": subject,
            "textContent": body,
        },
        timeout=settings.smtp_timeout_seconds,
    )
    response.raise_for_status()


def _send_via_mailjet(settings: Settings, to: str, subject: str, body: str) -> None:
    """Blocking Mailjet Send API v3.1 send (HTTPS 443 — works
    where outbound SMTP is blocked). Auth is Basic with the API
    key as username and the secret key as password. Raises on
    failure — callers convert that into a failed ``email_log``
    row. Only ``TextPart`` is sent: templates are plain text.
    The API answers HTTP 200 even when a message fails, so the
    per-message ``Status`` must be checked too: ``"error"``
    carries an ``Errors`` list with ``ErrorMessage``."""
    response = httpx.post(
        MAILJET_API_URL,
        auth=(settings.mailjet_api_key, settings.mailjet_secret_key),
        json={
            "Messages": [
                {
                    "From": {"Email": _sender_email(settings), "Name": "TrustCheckout"},
                    "To": [{"Email": to}],
                    "Subject": subject,
                    "TextPart": body,
                }
            ]
        },
        timeout=settings.smtp_timeout_seconds,
    )
    response.raise_for_status()
    try:
        messages = response.json().get("Messages", [])
    except ValueError:
        raise RuntimeError("Mailjet answered 200 without a Messages list") from None
    if not messages or messages[0].get("Status") != "success":
        errors = (messages[0].get("Errors") if messages else None) or []
        detail = "; ".join(
            str(err.get("ErrorMessage", err)) for err in errors if isinstance(err, dict)
        )
        raise RuntimeError(f"Mailjet rejected the message: {detail or 'unknown error'}")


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

    Never raises: a delivery failure is recorded as a failed
    ``email_log`` row and logged. Does nothing (returns False, no
    log row) when email is not configured. Must be called after the
    caller's own transaction committed — the log row is committed
    here. Transport priority: Brevo (when ``brevo_api_key`` is
    set), then Mailjet (when its key pair is set), then SMTP —
    SMTP is only the local-dev fallback.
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
        if settings.brevo_api_key:
            await asyncio.to_thread(_send_via_brevo, settings, to, subject, body)
        elif settings.mailjet_api_key and settings.mailjet_secret_key:
            await asyncio.to_thread(_send_via_mailjet, settings, to, subject, body)
        else:
            await asyncio.to_thread(_send_via_smtp, settings, to, subject, body)
    except Exception as exc:  # noqa: BLE001 — any delivery failure must not break the caller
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


async def send_password_reset_email(
    db: AsyncSession, settings: Settings, user: User, token: str
) -> bool:
    """Password-reset email (batch #26.3). The link expires after
    1 hour and works once; see ``auth_service.reset_password``."""
    return await send_email(
        db,
        settings,
        to=user.email,
        template=TEMPLATE_PASSWORD_RESET,
        language=DEFAULT_LANGUAGE,
        context={
            "name": user.name,
            "reset_url": password_reset_url(settings, token),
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


async def notify_recommendation_assigned(
    db: AsyncSession, settings: Settings, rec, website
) -> bool:
    """Email the new assignee that a recommendation was assigned to
    them (batch 26.41). Unlike the org-wide notifications above this
    is a direct transactional mail to the one person handed the
    work, so it is not gated by an org opt-in toggle — without it
    the assignee had no way to know. Language is the org's
    ``default_language``. Returns True when the mail was sent. Best
    effort: never raises. ``rec`` is a ``Recommendation`` row whose
    ``assignee_id`` is already the new assignee and ``website`` its
    ``Website`` (or None)."""
    try:
        if rec.assignee_id is None:
            return False
        assignee = await db.get(User, rec.assignee_id)
        if assignee is None:
            return False
        from app.services.recommendation_service import localise_recommendation_texts

        language = await _org_language(db, rec.organization_id)
        title = localise_recommendation_texts(rec, language).get("title", rec.title)
        website_url = website.url if website is not None else str(rec.website_id)
        if rec.due_date is not None:
            due_date_line = (
                f"Hạn hoàn thành: {rec.due_date.isoformat()}"
                if language == "vi"
                else f"Due date: {rec.due_date.isoformat()}"
            )
        else:
            due_date_line = ""
        return await send_email(
            db,
            settings,
            to=assignee.email,
            template=TEMPLATE_RECOMMENDATION_ASSIGNED,
            language=language,
            context={
                "name": assignee.name,
                "title": title,
                "website_url": website_url,
                "due_date_line": due_date_line,
                "recommendation_url": (
                    f"{settings.frontend_base_url.rstrip('/')}/app/recommendations"
                ),
            },
            user_id=assignee.id,
            organization_id=rec.organization_id,
        )
    except Exception:
        logger.exception(
            "Recommendation-assigned notification failed for recommendation %s", rec.id
        )
        return False

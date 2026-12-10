"""Process Mining premium features (batch 26.44).

NEW capabilities gated by the
``plans.process_mining_premium_enabled`` switch (admin-editable,
batch 26.45: on unlocks every premium feature, off locks them
all). The existing mining views (DFG, variants, bottlenecks,
conformance, case-times, insights, compare) are available on
every plan and never call the gate here. Premium features:
automatic event collection (tracking snippet +
``POST /api/v1/tracking/events``; since batch 26.53 the snippet
also sends a cleaned DOM snapshot of the open page so Premium
scans it for dark patterns itself — no browser extension needed
for the customer's own website), process alerts, journey
segments + dropped-session timelines, standard-step configuration
(SLA / cost / owner), simulation, automatic remediation tasks
and dark-pattern impact.

Honesty rules: every number comes from stored events or from
values the organization itself configured. Estimates (simulation,
revenue at risk) are labelled ``is_estimate`` with a note; a
missing input (e.g. no ``cost_per_case``, no revenue attribute)
yields ``null``, never an invented figure.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import statistics
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.data import Dataset, Event
from app.models.findings import (
    DetectionRun,
    DetectionRunStatus,
    Finding,
    FindingStatus,
    PatternCategory,
    Severity,
)
from app.models.identity import OrganizationMember, Role
from app.models.notifications import UserNotification
from app.models.process_premium import ProcessAlert, ProcessStepConfig, TrackingKey
from app.models.recommendations import (
    TERMINAL_STATUSES,
    Recommendation,
    RecommendationHistory,
    RecommendationSource,
    RecommendationStatus,
)
from app.models.website import Website, WebsiteStatus
from app.services import (
    billing_service,
    detection_engine,
    notification_service,
    recommendation_service,
    website_service,
)
from app.services.import_validation import normalize_activity
from app.services.journey_service import FUNNEL_STEPS, _as_utc, sessionize
from app.services.process_mining_service import (
    _normalized_event,
    analyse_bottlenecks,
    build_traces,
    dark_pattern_links,
)

# Premium feature keys. The single source of truth for the
# overview response's feature booleans: the plan switch turns
# every one of them on or off together (batch 26.45).
PREMIUM_FEATURES: tuple[str, ...] = (
    "tracking",
    "alerts",
    "journey_segments",
    "step_config",
    "simulation",
    "remediation",
    "dark_pattern_impact",
)

# The automatically-collected events live in one dataset per
# website, recognisable by this source marker.
AUTO_DATASET_NAME = "Automatic tracking"
AUTO_DATASET_SOURCE = "trustcheckout-tracking"
MAX_TRACKING_EVENTS_PER_REQUEST = 100
# Batch 26.53: DOM snapshots from the snippet are analysed up to
# this many characters; anything beyond is truncated, never a
# reason to reject the events in the same request.
MAX_SNAPSHOT_HTML_CHARS = 400_000
SNAPSHOT_SCAN_SOURCE = "tracking"

# Alert thresholds. Every alert's ``detail`` repeats the threshold
# that fired, so the reason is never a black box.
ALERT_THRESHOLDS: dict = {
    "bottleneck_share_min": 0.30,
    "sla_breach": "median wait into the step exceeds the configured sla_minutes",
    "refund_rate_min": 0.10,
    "refund_min_completed_cases": 5,
    "step_dropoff_rate_min": 0.50,
    "step_dropoff_min_cases": 10,
}

# Journey-segment dimensions -> attribute keys tried, in order.
SEGMENT_DIMENSIONS: dict[str, tuple[str, ...]] = {
    "device": ("device", "device_type"),
    "source": ("source", "utm_source", "channel"),
    "region": ("region", "country", "province", "city"),
    "product": ("product", "product_id", "product_name", "sku"),
}

REVENUE_ATTRIBUTE_KEYS = ("revenue", "amount", "value")
ORDER_COMPLETED = "Order Completed"
REFUND_COMPLETED = "Refund Completed"
# Fulfilment/support events belong to the order lifecycle, not the
# customer journey. Including them in 30-minute journey
# sessionization split one order spanning days into many fragments
# and wrongly listed delivered orders as dropped sessions.
POST_PURCHASE_ACTIVITIES = frozenset(
    {
        "Order Confirmed",
        "Order Packed",
        "Order Shipped",
        "Order Delivered",
        "Delivery Failed",
        REFUND_COMPLETED,
        "Support Requested",
    }
)


def features_for_enabled(enabled: bool) -> dict[str, bool]:
    return {feature: enabled for feature in PREMIUM_FEATURES}


async def premium_enabled(db: AsyncSession, organization_id: uuid.UUID) -> bool:
    plan, _ = await billing_service.get_current_plan(db, organization_id)
    return plan.process_mining_premium_enabled


async def require_premium(db: AsyncSession, organization_id: uuid.UUID) -> bool:
    """403 while the plan's premium switch is off; returns True."""
    await billing_service.check_process_mining_premium(db, organization_id)
    return True


# ---------------------------------------------------------------------------
# Serialisers
# ---------------------------------------------------------------------------


def step_config_response(config: ProcessStepConfig) -> dict:
    return {
        "id": str(config.id),
        "activity": config.activity,
        "sla_minutes": config.sla_minutes,
        "cost_per_case": config.cost_per_case,
        "owner_user_id": str(config.owner_user_id) if config.owner_user_id else None,
        "sort_order": config.sort_order,
        "is_standard": config.is_standard,
    }


def alert_response(alert: ProcessAlert) -> dict:
    return {
        "id": str(alert.id),
        "type": alert.type,
        "severity": alert.severity,
        "title": alert.title,
        "detail": alert.detail or {},
        "status": alert.status,
        "created_at": alert.created_at,
    }


async def _step_configs(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID
) -> list[ProcessStepConfig]:
    rows = await db.execute(
        select(ProcessStepConfig)
        .where(
            ProcessStepConfig.organization_id == organization_id,
            ProcessStepConfig.website_id == website_id,
        )
        .order_by(ProcessStepConfig.sort_order, ProcessStepConfig.activity)
    )
    return list(rows.scalars().all())


async def _recent_alerts(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID, limit: int = 50
) -> list[ProcessAlert]:
    rows = await db.execute(
        select(ProcessAlert)
        .where(
            ProcessAlert.organization_id == organization_id,
            ProcessAlert.website_id == website_id,
        )
        .order_by(ProcessAlert.created_at.desc(), ProcessAlert.id.desc())
        .limit(limit)
    )
    return list(rows.scalars().all())


async def _active_tracking_key(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID
) -> TrackingKey | None:
    rows = await db.execute(
        select(TrackingKey)
        .where(
            TrackingKey.organization_id == organization_id,
            TrackingKey.website_id == website_id,
            TrackingKey.revoked_at.is_(None),
        )
        .order_by(TrackingKey.created_at.desc())
    )
    return rows.scalars().first()


async def _auto_dataset(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID
) -> Dataset | None:
    rows = await db.execute(
        select(Dataset)
        .where(
            Dataset.organization_id == organization_id,
            Dataset.website_id == website_id,
            Dataset.source_filename == AUTO_DATASET_SOURCE,
        )
        .order_by(Dataset.created_at)
    )
    return rows.scalars().first()


async def _website_events(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID
) -> list[Event]:
    rows = await db.execute(
        select(Event)
        .where(Event.organization_id == organization_id, Event.website_id == website_id)
        .order_by(Event.case_id, Event.timestamp, Event.event_id)
    )
    return [_normalized_event(event) for event in rows.scalars().all()]


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------


def tracking_connection_status(
    *, premium_enabled: bool, key: TrackingKey | None
) -> str:
    """Evidence-based website connection state (batch 26.54).

    A created key only means the customer can connect; the
    website is connected once this key has successfully sent
    data (``last_used_at`` is set by authenticated ingest).
    Elapsed time since then never downgrades the state: a quiet
    website is not proof of disconnection.
    """
    if not premium_enabled:
        return "premium_inactive"
    if key is None:
        return "no_key"
    if key.last_used_at is None:
        return "awaiting_connection"
    return "connected"


async def premium_overview(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID
) -> dict:
    """Switch state, feature booleans and current premium state.
    Readable on every plan (so the UI can show what an upgrade
    unlocks);
    never exposes the plain tracking key or its hash."""
    website = await website_service.get_website(db, organization_id, website_id)
    enabled = await premium_enabled(db, organization_id)
    key = await _active_tracking_key(db, organization_id, website_id)
    last_event_at = None
    dataset = await _auto_dataset(db, organization_id, website_id)
    if dataset is not None:
        row = await db.execute(
            select(func.max(Event.timestamp)).where(Event.dataset_id == dataset.id)
        )
        last_event_at = row.scalar_one_or_none()
    status_row = (
        await db.execute(
            select(
                func.count(Event.id),
                func.count(func.distinct(Event.case_id)),
                func.max(Event.timestamp),
            ).where(
                Event.organization_id == organization_id,
                Event.website_id == website_id,
            )
        )
    ).one()
    return {
        "organization_id": str(organization_id),
        "website_id": str(website_id),
        "premium_enabled": enabled,
        "features": features_for_enabled(enabled),
        "website_verified": website.status == WebsiteStatus.VERIFIED,
        "data_status": {
            "event_count": int(status_row[0] or 0),
            "case_count": int(status_row[1] or 0),
            "latest_event_at": status_row[2],
        },
        "tracking_key": {
            "connection_status": tracking_connection_status(
                premium_enabled=enabled, key=key
            ),
            "key_prefix": key.key_prefix if key else None,
            "key_created_at": key.created_at if key else None,
            "last_received_at": key.last_used_at if key else None,
            "last_used_at": key.last_used_at if key else None,
            "last_event_at": last_event_at,
        },
        "recent_alerts": [
            alert_response(a) for a in await _recent_alerts(db, organization_id, website_id, 10)
        ],
        "step_configs": [
            step_config_response(c) for c in await _step_configs(db, organization_id, website_id)
        ],
    }


# ---------------------------------------------------------------------------
# Tracking key + snippet (premium)
# ---------------------------------------------------------------------------


def _hash_key(plain_key: str) -> str:
    return hashlib.sha256(plain_key.encode("utf-8")).hexdigest()


def build_snippet(plain_key: str, endpoint: str) -> str:
    """The embed snippet. Sends one ``page_view`` on load and
    exposes ``window.trustcheckout.track(activity, attributes)``.
    The case id is kept in sessionStorage so one visit is one
    case; event ids are unique per call for ingest dedupe.

    Batch 26.53: on load it also sends a cleaned DOM snapshot of
    the open page (once per URL per session) so Premium scans
    the customer's own pages for dark patterns without the
    browser extension. Cleaning removes scripts/styles and form
    values — the ``checked`` state stays, preselection detection
    needs it — and any attribute containing the key itself."""
    return (
        "<script>\n"
        "(function () {\n"
        f"  var KEY = {json.dumps(plain_key)};\n"
        f"  var ENDPOINT = {json.dumps(endpoint)};\n"
        "  function caseId() {\n"
        "    try {\n"
        '      var stored = sessionStorage.getItem("tc_case_id");\n'
        "      if (!stored) {\n"
        '        stored = "case-" + Date.now().toString(36) + "-" +\n'
        "          Math.random().toString(36).slice(2, 10);\n"
        '        sessionStorage.setItem("tc_case_id", stored);\n'
        "      }\n"
        "      return stored;\n"
        "    } catch (e) {\n"
        '      return "case-" + Date.now().toString(36);\n'
        "    }\n"
        "  }\n"
        "  function send(payload) {\n"
        "    fetch(ENDPOINT, {\n"
        '      method: "POST",\n'
        '      headers: { "Content-Type": "application/json",\n'
        '                 "X-TrustCheckout-Key": KEY },\n'
        "      body: JSON.stringify(payload),\n"
        "      keepalive: true\n"
        "    }).catch(function () {});\n"
        "  }\n"
        "  function track(activity, attributes) {\n"
        "    send({ events: [{\n"
        '      event_id: "evt-" + Date.now().toString(36) + "-" +\n'
        "        Math.random().toString(36).slice(2, 12),\n"
        "      case_id: caseId(),\n"
        "      activity: activity,\n"
        "      timestamp: new Date().toISOString(),\n"
        "      page_url: location.href,\n"
        "      attributes: attributes || {}\n"
        "    }] });\n"
        "  }\n"
        "  function snapshotHtml() {\n"
        "    var clone = document.documentElement.cloneNode(true);\n"
        '    clone.querySelectorAll("script,style,noscript,iframe,link,meta,svg")\n'
        "      .forEach(function (el) { el.remove(); });\n"
        '    clone.querySelectorAll("input,textarea,select")\n'
        "      .forEach(function (el) {\n"
        '        el.removeAttribute("value");\n'
        '        if (el.tagName === "TEXTAREA") el.textContent = "";\n'
        "      });\n"
        '    document.querySelectorAll("input[type=checkbox],input[type=radio]")\n'
        "      .forEach(function (el, i) {\n"
        '        var copy = clone.querySelectorAll(\n'
        '          "input[type=checkbox],input[type=radio]")[i];\n'
        "        if (!copy) return;\n"
        '        if (el.checked) copy.setAttribute("checked", "");\n'
        '        else copy.removeAttribute("checked");\n'
        "      });\n"
        '    clone.querySelectorAll("*").forEach(function (el) {\n'
        "      Array.prototype.slice.call(el.attributes).forEach(function (attr) {\n"
        "        if (attr.name.indexOf(\"on\") === 0 ||\n"
        "            attr.value.indexOf(KEY) !== -1) {\n"
        "          el.removeAttribute(attr.name);\n"
        "        }\n"
        "      });\n"
        "    });\n"
        "    return clone.outerHTML.slice(0, 350000);\n"
        "  }\n"
        "  function scanPage() {\n"
        "    try {\n"
        "      send({ events: [], page_snapshot: {\n"
        "        page_url: location.href,\n"
        "        title: document.title || null,\n"
        "        html: snapshotHtml()\n"
        "      } });\n"
        "    } catch (e) {}\n"
        "  }\n"
        "  window.trustcheckout = { track: track, scanPage: scanPage };\n"
        '  track("page_view", {});\n'
        "  try {\n"
        '    var scanFlag = "tc_scanned_" + location.pathname;\n'
        "    if (!sessionStorage.getItem(scanFlag)) {\n"
        '      sessionStorage.setItem(scanFlag, "1");\n'
        "      if (document.readyState === \"complete\") scanPage();\n"
        '      else window.addEventListener("load", scanPage);\n'
        "    }\n"
        "  } catch (e) { scanPage(); }\n"
        "})();\n"
        "</script>"
    )


async def create_tracking_key(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    user_id: uuid.UUID,
    endpoint: str,
) -> dict:
    """Create/rotate the website's tracking key (premium). Any
    previously active key is revoked. The plain key is returned
    exactly once — only its hash is stored."""
    await website_service.get_website(db, organization_id, website_id)
    await require_premium(db, organization_id)
    now = datetime.now(UTC)
    rows = await db.execute(
        select(TrackingKey).where(
            TrackingKey.organization_id == organization_id,
            TrackingKey.website_id == website_id,
            TrackingKey.revoked_at.is_(None),
        )
    )
    for old in rows.scalars().all():
        old.revoked_at = now
    plain_key = "tc_live_" + secrets.token_urlsafe(32)
    key = TrackingKey(
        organization_id=organization_id,
        website_id=website_id,
        key_hash=_hash_key(plain_key),
        key_prefix=plain_key[:16],
        created_by_id=user_id,
    )
    db.add(key)
    await db.commit()
    return {
        "tracking_key": plain_key,
        "key_prefix": key.key_prefix,
        "snippet": build_snippet(plain_key, endpoint),
        "endpoint": endpoint,
    }


async def revoke_tracking_key(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID
) -> dict:
    """Revoke the active key. Deliberately NOT premium-gated: an
    organization that downgraded must still be able to switch a
    leaked key off."""
    await website_service.get_website(db, organization_id, website_id)
    key = await _active_tracking_key(db, organization_id, website_id)
    if key is None:
        return {"revoked": False}
    key.revoked_at = datetime.now(UTC)
    await db.commit()
    return {"revoked": True}


# ---------------------------------------------------------------------------
# Public ingest (premium)
# ---------------------------------------------------------------------------


def _host_matches(host: str | None, domain: str) -> bool:
    if not host:
        return True  # absent header/URL: nothing to check
    host = host.strip().lower().rstrip(".")
    domain = domain.strip().lower().rstrip(".")
    return host == domain or host.endswith("." + domain)


def _url_host(value: str | None) -> str | None:
    if not value:
        return None
    return urlparse(value).hostname


def _clean_snapshot_html(html: str, plain_key: str) -> str:
    """Server-side safety net over the snippet's own cleaning:
    the plain key never reaches the engine or a finding, script
    and style blocks are dropped, and analysis is size-capped.
    The HTML itself is never stored."""
    cleaned = html.replace(plain_key, "")
    cleaned = re.sub(
        r"<(script|style)\b[^>]*>.*?</\1\s*>", "", cleaned, flags=re.IGNORECASE | re.DOTALL
    )
    return cleaned[:MAX_SNAPSHOT_HTML_CHARS]


async def _scan_page_snapshot(
    db: AsyncSession, key: TrackingKey, website: Website, snapshot, plain_key: str
) -> dict:
    """Run the detection engine over one snippet DOM snapshot
    (batch 26.53) and store new findings as ``unreviewed``.

    Dedupe is by (website, page_url, rule, matched evidence)
    across every source — audit, browser extension and tracking
    — so re-scanning a page never duplicates a finding and never
    resets a confirmed/dismissed/false-positive decision. A
    DetectionRun (source ``tracking``) is only created when at
    least one new finding is stored. Raises ValueError for a
    snapshot whose page_url is off the declared domain; the
    caller turns any scan failure into a response note so event
    collection is never broken by scanning."""
    page_url = snapshot.page_url.split("#", 1)[0]
    page_host = _url_host(page_url)
    if not page_host or not _host_matches(page_host, website.domain):
        raise ValueError("page_snapshot page_url host does not match the website domain")
    html = _clean_snapshot_html(snapshot.html, plain_key)
    matches = detection_engine.analyze_page(html, page_url, snapshot.title)

    existing_rows = await db.execute(
        select(Finding.rule_id, Finding.matched_text)
        .join(DetectionRun, Finding.detection_run_id == DetectionRun.id)
        .where(
            Finding.organization_id == key.organization_id,
            DetectionRun.website_id == website.id,
            Finding.page_url == page_url,
        )
    )
    existing = {(row[0], row[1]) for row in existing_rows.all()}
    fresh = [m for m in matches if (m.rule.rule_id, m.matched_text) not in existing]
    result = {
        "page_url": page_url,
        "findings_created": 0,
        "findings_existing": len(matches) - len(fresh),
        "error": None,
    }
    if not fresh:
        return result
    now = datetime.now(UTC)
    run = DetectionRun(
        organization_id=key.organization_id,
        audit_job_id=None,
        website_id=website.id,
        source=SNAPSHOT_SCAN_SOURCE,
        rules_version=detection_engine.RULES_VERSION,
        status=DetectionRunStatus.COMPLETED,
        pages_scanned=1,
        findings_created=len(fresh),
        started_at=now,
        finished_at=now,
        triggered_by_id=None,
    )
    db.add(run)
    await db.flush()
    for match in fresh:
        db.add(
            Finding(
                organization_id=key.organization_id,
                detection_run_id=run.id,
                audit_job_id=None,
                audit_page_id=None,
                evidence_id=None,
                page_url=page_url,
                category=PatternCategory(match.rule.category),
                severity=Severity(match.rule.severity),
                rule_id=match.rule.rule_id,
                rule_name=match.rule.name,
                title=match.rule.title,
                explanation=match.rule.explanation,
                matched_text=match.matched_text,
                selector=match.selector,
                confidence=match.confidence,
                status=FindingStatus.UNREVIEWED,
            )
        )
    result["findings_created"] = len(fresh)
    return result


async def ingest_tracking_events(
    db: AsyncSession,
    plain_key: str | None,
    events: list,
    origin: str | None,
    referer: str | None,
    page_snapshot=None,
) -> dict:
    """Store snippet events into the website's automatic dataset.

    Checks, in order: key exists and is active (401), the
    organization's plan has premium on (403), every present
    Origin / Referer host matches the website domain or a
    subdomain, and every event carries a page_url on that domain
    (403). Website ownership verification is deliberately not
    required; the secret key plus domain checks limit accidental
    or casual fake data, although a leaked snippet key can still
    be abused with spoofed headers, so keys can be rotated or
    revoked. Activities are
    normalised with the same ``normalize_activity`` as CSV
    import; ``event_id`` duplicates (already stored for this
    website, or repeated in the batch) are counted, not stored.

    Batch 26.53: an optional ``page_snapshot`` (cleaned DOM of
    the open page) is scanned for dark patterns after the events
    commit. Scanning is best-effort — a scan failure is reported
    in ``dark_pattern_scan.error`` and never rejects the events,
    and no synthetic scan event enters Process Mining data.
    """
    if not plain_key:
        raise HTTPException(status_code=401, detail="Missing X-TrustCheckout-Key header")
    if not events and page_snapshot is None:
        raise HTTPException(
            status_code=422, detail="Send at least one event or a page_snapshot"
        )
    if len(events) > MAX_TRACKING_EVENTS_PER_REQUEST:
        raise HTTPException(
            status_code=422,
            detail=f"At most {MAX_TRACKING_EVENTS_PER_REQUEST} events per request",
        )
    rows = await db.execute(
        select(TrackingKey).where(
            TrackingKey.key_hash == _hash_key(plain_key),
            TrackingKey.revoked_at.is_(None),
        )
    )
    key = rows.scalars().first()
    if key is None:
        raise HTTPException(status_code=401, detail="Invalid or revoked tracking key")
    website = await db.get(Website, key.website_id)
    if website is None or website.organization_id != key.organization_id:
        raise HTTPException(status_code=401, detail="Invalid or revoked tracking key")
    await require_premium(db, key.organization_id)
    for header_value in (origin, referer):
        if not _host_matches(_url_host(header_value), website.domain):
            raise HTTPException(
                status_code=403,
                detail="Origin/Referer host does not match the website domain",
            )
    for event in events:
        page_host = _url_host(event.page_url)
        if not page_host or not _host_matches(page_host, website.domain):
            raise HTTPException(
                status_code=403,
                detail="page_url host does not match the website domain",
            )

    # A snapshot-only request creates no dataset and no event:
    # scanning must not inflate Process Mining data.
    dataset = await _auto_dataset(db, key.organization_id, website.id) if events else None
    if events and dataset is None:
        dataset = Dataset(
            organization_id=key.organization_id,
            website_id=website.id,
            name=AUTO_DATASET_NAME,
            source_filename=AUTO_DATASET_SOURCE,
            total_events=0,
        )
        db.add(dataset)
        await db.flush()

    incoming_ids = [event.event_id for event in events]
    seen: set = set()
    if incoming_ids:
        existing_rows = await db.execute(
            select(Event.event_id).where(
                Event.website_id == website.id, Event.event_id.in_(incoming_ids)
            )
        )
        seen = {row[0] for row in existing_rows.all()}
    accepted = 0
    duplicates = 0
    now = datetime.now(UTC)
    for event in events:
        if event.event_id in seen:
            duplicates += 1
            continue
        seen.add(event.event_id)
        timestamp = event.timestamp or now
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        db.add(
            Event(
                organization_id=key.organization_id,
                dataset_id=dataset.id,
                website_id=website.id,
                event_id=event.event_id,
                case_id=event.case_id,
                activity=normalize_activity(event.activity),
                timestamp=timestamp.astimezone(UTC),
                page_url=event.page_url,
                resource=event.resource,
                attributes=dict(event.attributes or {}),
            )
        )
        accepted += 1
    if dataset is not None:
        dataset.total_events += accepted
    key.last_used_at = now
    await db.commit()

    scan = None
    if page_snapshot is not None:
        try:
            scan = await _scan_page_snapshot(db, key, website, page_snapshot, plain_key)
            await db.commit()
        except Exception as exc:  # noqa: BLE001 — scanning never breaks ingest
            await db.rollback()
            scan = {
                "page_url": page_snapshot.page_url.split("#", 1)[0],
                "findings_created": 0,
                "findings_existing": 0,
                "error": str(exc)[:300] or exc.__class__.__name__,
            }
    return {
        "accepted": accepted,
        "duplicates": duplicates,
        "dataset_id": str(dataset.id) if dataset is not None else None,
        "dark_pattern_scan": scan,
    }


# ---------------------------------------------------------------------------
# Alerts (premium)
# ---------------------------------------------------------------------------


def _alert_candidates(events: list[Event], configs: list[ProcessStepConfig]) -> list[dict]:
    """Alert conditions over the real events. Each candidate
    carries the numbers and the threshold that fired."""
    candidates: list[dict] = []
    if not events:
        return candidates
    traces = build_traces(events, None)

    bottlenecks = analyse_bottlenecks(traces)
    biggest = bottlenecks["biggest_total_transition"]
    if (
        biggest
        and bottlenecks["total_wait_seconds"] > 0
        and (biggest["share_of_total_wait"] or 0) >= ALERT_THRESHOLDS["bottleneck_share_min"]
    ):
        share = biggest["share_of_total_wait"]
        candidates.append(
            {
                "type": "bottleneck_share",
                "severity": "high" if share >= 0.5 else "medium",
                "title": (
                    f"Bottleneck {biggest['from_activity']} → {biggest['to_activity']} "
                    f"holds {share:.0%} of total waiting time"
                ),
                "detail": {
                    "from_activity": biggest["from_activity"],
                    "to_activity": biggest["to_activity"],
                    "share_of_total_wait": share,
                    "total_seconds": biggest["total_seconds"],
                    "median_seconds": biggest["median_seconds"],
                    "transition_count": biggest["count"],
                    "threshold_share_min": ALERT_THRESHOLDS["bottleneck_share_min"],
                },
                "suffix": f"{biggest['from_activity']}->{biggest['to_activity']}",
            }
        )

    # SLA: median wait *into* the configured step.
    waits_into: dict[str, list[float]] = {}
    for trace in traces:
        for first, second in zip(trace.events, trace.events[1:]):
            gap = (_as_utc(second.timestamp) - _as_utc(first.timestamp)).total_seconds()
            waits_into.setdefault(second.activity, []).append(gap)
    for config in configs:
        if config.sla_minutes is None:
            continue
        waits = waits_into.get(config.activity, [])
        if not waits:
            continue
        median_minutes = statistics.median(waits) / 60
        if median_minutes > config.sla_minutes:
            breaches = sum(1 for w in waits if w / 60 > config.sla_minutes)
            candidates.append(
                {
                    "type": "sla_breach",
                    "severity": "high" if median_minutes > 2 * config.sla_minutes else "medium",
                    "title": (
                        f"Step {config.activity} median wait {median_minutes:.1f} min "
                        f"exceeds SLA {config.sla_minutes:g} min"
                    ),
                    "detail": {
                        "activity": config.activity,
                        "sla_minutes": config.sla_minutes,
                        "median_wait_minutes": median_minutes,
                        "observations": len(waits),
                        "breach_count": breaches,
                        "breach_share": breaches / len(waits),
                        "threshold": ALERT_THRESHOLDS["sla_breach"],
                    },
                    "suffix": config.activity,
                }
            )

    completed_cases = {t.case_id for t in traces if ORDER_COMPLETED in t.activities}
    # Only refunds belonging to completed orders enter the rate;
    # a refund-only record must not inflate it.
    refund_cases = completed_cases & {
        t.case_id for t in traces if REFUND_COMPLETED in t.activities
    }
    if len(completed_cases) >= ALERT_THRESHOLDS["refund_min_completed_cases"]:
        refund_rate = len(refund_cases) / len(completed_cases)
        if refund_rate >= ALERT_THRESHOLDS["refund_rate_min"]:
            candidates.append(
                {
                    "type": "refund_rate",
                    "severity": "high" if refund_rate >= 0.25 else "medium",
                    "title": f"Refund rate {refund_rate:.0%} of completed orders",
                    "detail": {
                        "refund_cases": len(refund_cases),
                        "completed_cases": len(completed_cases),
                        "refund_rate": refund_rate,
                        "threshold_rate_min": ALERT_THRESHOLDS["refund_rate_min"],
                        "threshold_min_completed_cases": ALERT_THRESHOLDS[
                            "refund_min_completed_cases"
                        ],
                    },
                    "suffix": REFUND_COMPLETED,
                }
            )

    # Ordered purchase sessions, matching Customer Journey: merely
    # containing a later step out of order is not funnel progress.
    journey_events = [e for e in events if e.activity not in POST_PURCHASE_ACTIVITIES]
    sessions = sessionize(journey_events, 30)
    reached = [
        sum(1 for session in sessions if session.funnel_steps_reached() > index)
        for index in range(len(FUNNEL_STEPS))
    ]
    for index, (current, following) in enumerate(zip(FUNNEL_STEPS, FUNNEL_STEPS[1:])):
        base = reached[index]
        if base < ALERT_THRESHOLDS["step_dropoff_min_cases"]:
            continue
        drop_rate = 1 - reached[index + 1] / base
        if drop_rate >= ALERT_THRESHOLDS["step_dropoff_rate_min"]:
            candidates.append(
                {
                    "type": "step_dropoff",
                    "severity": "high" if drop_rate >= 0.75 else "medium",
                    "title": (
                        f"{drop_rate:.0%} of sessions drop between {current} and {following}"
                    ),
                    "detail": {
                        "from_activity": current,
                        "to_activity": following,
                        "sessions_reached_from": base,
                        "sessions_reached_to": reached[index + 1],
                        "drop_rate": drop_rate,
                        "basis": "ordered purchase sessions (30-minute gap)",
                        "threshold_rate_min": ALERT_THRESHOLDS["step_dropoff_rate_min"],
                        "threshold_min_cases": ALERT_THRESHOLDS["step_dropoff_min_cases"],
                    },
                    "suffix": f"{current}->{following}",
                }
            )
    return candidates


async def evaluate_alerts(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID
) -> dict:
    """Evaluate alert conditions over all the website's events
    (premium). New alerts are stored once per day/type/step
    (dedupe_key) and notified to the org's owners/admins via the
    in-app bell; re-evaluating the same day creates nothing new."""
    website = await website_service.get_website(db, organization_id, website_id)
    await require_premium(db, organization_id)
    events = await _website_events(db, organization_id, website_id)
    configs = await _step_configs(db, organization_id, website_id)
    today = datetime.now(UTC).date().isoformat()
    candidates = _alert_candidates(events, configs)

    existing_rows = await db.execute(
        select(ProcessAlert.dedupe_key).where(
            ProcessAlert.organization_id == organization_id,
            ProcessAlert.website_id == website_id,
        )
    )
    existing_keys = {row[0] for row in existing_rows.all()}

    # An open alert whose condition no longer holds is stale;
    # resolve it so the one-action conclusion never counts it.
    current_conditions = {
        f"{candidate['type']}:{candidate['suffix']}" for candidate in candidates
    }
    open_rows = await db.execute(
        select(ProcessAlert).where(
            ProcessAlert.organization_id == organization_id,
            ProcessAlert.website_id == website_id,
            ProcessAlert.status == "open",
        )
    )
    for alert in open_rows.scalars().all():
        condition = alert.dedupe_key.split(":", 1)[1] if ":" in alert.dedupe_key else ""
        if condition not in current_conditions:
            alert.status = "resolved"

    created: list[ProcessAlert] = []
    for candidate in candidates:
        dedupe_key = f"{today}:{candidate['type']}:{candidate['suffix']}"[:300]
        if dedupe_key in existing_keys:
            continue
        alert = ProcessAlert(
            organization_id=organization_id,
            website_id=website_id,
            type=candidate["type"],
            severity=candidate["severity"],
            title=candidate["title"][:300],
            detail=candidate["detail"],
            dedupe_key=dedupe_key,
            status="open",
        )
        db.add(alert)
        created.append(alert)
    if created:
        await db.flush()
        member_rows = await db.execute(
            select(OrganizationMember).where(
                OrganizationMember.organization_id == organization_id,
                OrganizationMember.role.in_([Role.OWNER, Role.ADMIN]),
            )
        )
        recipients = [m.user_id for m in member_rows.scalars().all()]
        for alert in created:
            for user_id in recipients:
                db.add(
                    UserNotification(
                        user_id=user_id,
                        organization_id=organization_id,
                        type="process_alert",
                        title=alert.title[:300],
                        body=f"{website.url} · {alert.type}"[:1000],
                        link="/app/process-mining",
                        entity_type="process_alert",
                        entity_id=alert.id,
                    )
                )
    await db.commit()
    for alert in created:
        await db.refresh(alert)
    return {
        "created": [alert_response(a) for a in created],
        "alerts": [
            alert_response(a) for a in await _recent_alerts(db, organization_id, website_id)
        ],
        "thresholds": ALERT_THRESHOLDS,
    }


async def list_alerts(db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID) -> dict:
    await website_service.get_website(db, organization_id, website_id)
    await require_premium(db, organization_id)
    return {
        "alerts": [
            alert_response(a) for a in await _recent_alerts(db, organization_id, website_id)
        ],
        "thresholds": ALERT_THRESHOLDS,
    }


# ---------------------------------------------------------------------------
# Step configuration (premium)
# ---------------------------------------------------------------------------


async def replace_step_configs(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID, items: list
) -> dict:
    """Replace the standard-step configuration (premium).
    Activities are normalised like event activities; duplicates
    after normalisation and owners outside the organization are
    422. An omitted ``sort_order`` keeps the submitted order."""
    await website_service.get_website(db, organization_id, website_id)
    await require_premium(db, organization_id)
    activities = [normalize_activity(item.activity) for item in items]
    if len(set(activities)) != len(activities):
        raise HTTPException(status_code=422, detail="Duplicate activity in step configuration")
    owner_ids = {item.owner_user_id for item in items if item.owner_user_id is not None}
    if owner_ids:
        member_rows = await db.execute(
            select(OrganizationMember.user_id).where(
                OrganizationMember.organization_id == organization_id,
                OrganizationMember.user_id.in_(owner_ids),
            )
        )
        member_ids = {row[0] for row in member_rows.all()}
        if owner_ids - member_ids:
            raise HTTPException(
                status_code=422,
                detail="Step owner must be a member of this organization",
            )
    await db.execute(
        delete(ProcessStepConfig).where(
            ProcessStepConfig.organization_id == organization_id,
            ProcessStepConfig.website_id == website_id,
        )
    )
    for index, (item, activity) in enumerate(zip(items, activities)):
        db.add(
            ProcessStepConfig(
                organization_id=organization_id,
                website_id=website_id,
                activity=activity,
                sla_minutes=item.sla_minutes,
                cost_per_case=item.cost_per_case,
                owner_user_id=item.owner_user_id,
                sort_order=item.sort_order if "sort_order" in item.model_fields_set else index,
                is_standard=item.is_standard,
            )
        )
    await db.commit()
    return {
        "step_configs": [
            step_config_response(c) for c in await _step_configs(db, organization_id, website_id)
        ]
    }


# ---------------------------------------------------------------------------
# Journey segments (premium)
# ---------------------------------------------------------------------------


def _session_attribute(session, keys: tuple[str, ...]) -> str | None:
    for event in session.events:
        attributes = event.attributes or {}
        for key in keys:
            value = attributes.get(key)
            if value is not None and str(value).strip():
                return str(value).strip()
    return None


async def journey_segments(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    dropped_limit: int = 20,
) -> dict:
    """Sessions (30-minute gap, as in Customer Journey) grouped by
    device/source/region/product attributes, with per-group
    conversion, plus the most recent dropped sessions with their
    event timeline. The timeline is a replay of stored events —
    explicitly not a video/session recording."""
    await website_service.get_website(db, organization_id, website_id)
    await require_premium(db, organization_id)
    events = await _website_events(db, organization_id, website_id)
    journey_events = [e for e in events if e.activity not in POST_PURCHASE_ACTIVITIES]
    sessions = sessionize(journey_events, 30)

    def is_completed(session) -> bool:
        # An order that completed is not a dropped session even if
        # the source data skipped an earlier funnel step.
        return any(event.activity == ORDER_COMPLETED for event in session.events)

    completed = sum(1 for s in sessions if is_completed(s))

    segments: list[dict] = []
    for dimension, keys in SEGMENT_DIMENSIONS.items():
        groups: dict[str, list] = {}
        known = 0
        for session in sessions:
            value = _session_attribute(session, keys)
            if value is not None:
                known += 1
            groups.setdefault(value or "unknown", []).append(session)
        if not known:
            continue  # no data for this dimension — do not invent a breakdown
        for value, group in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            done = sum(1 for s in group if is_completed(s))
            segments.append(
                {
                    "dimension": dimension,
                    "value": value,
                    "sessions": len(group),
                    "completed_sessions": done,
                    "conversion_rate": done / len(group) if group else None,
                }
            )

    dropped = [s for s in sessions if not is_completed(s)]
    dropped.sort(key=lambda s: (_as_utc(s.ended_at), s.case_id), reverse=True)
    dropped_rows = [
        {
            "case_id": session.case_id,
            "session_index": session.session_index,
            "started_at": _as_utc(session.started_at),
            "ended_at": _as_utc(session.ended_at),
            "last_activity": session.events[-1].activity if session.events else None,
            "funnel_steps_reached": session.funnel_steps_reached(),
            "timeline": [
                {
                    "event_id": event.event_id,
                    "activity": event.activity,
                    "timestamp": _as_utc(event.timestamp),
                    "page_url": event.page_url,
                    "attributes": event.attributes or {},
                }
                for event in session.events
            ],
        }
        for session in dropped[:dropped_limit]
    ]
    return {
        "organization_id": str(organization_id),
        "website_id": str(website_id),
        "total_sessions": len(sessions),
        "completed_sessions": completed,
        "conversion_rate": completed / len(sessions) if sessions else None,
        "segments": segments,
        "dropped_sessions": dropped_rows,
        "note": (
            "Sessions use a 30-minute inactivity gap over customer-journey "
            "events only; post-purchase fulfilment/support events are excluded. "
            "Dropped-session "
            "timelines replay the stored events in order; this is not "
            "a video or screen recording. Segments only include "
            "dimensions present in event attributes."
        ),
    }


# ---------------------------------------------------------------------------
# Simulation (premium)
# ---------------------------------------------------------------------------


async def simulate(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    from_activity: str,
    to_activity: str,
    wait_reduction_percent: float,
    remove_repeats: bool,
) -> dict:
    """What-if estimate over the real bottleneck transition.

    ``estimated_saved_seconds`` = wait-reduction saving on the
    transition's total wait, plus (when ``remove_repeats``) the
    observed wait into repeated occurrences of ``to_activity``,
    counted after the reduction so nothing is double-counted.
    Cost saving is only computed when the organization configured
    ``cost_per_case`` for ``to_activity`` — otherwise ``null``.
    """
    await website_service.get_website(db, organization_id, website_id)
    await require_premium(db, organization_id)
    source = normalize_activity(from_activity)
    target = normalize_activity(to_activity)
    events = await _website_events(db, organization_id, website_id)
    traces = build_traces(events, None)
    bottlenecks = analyse_bottlenecks(traces)
    transition = next(
        (
            t
            for t in bottlenecks["transitions"]
            if t["from_activity"] == source and t["to_activity"] == target
        ),
        None,
    )
    count = transition["count"] if transition else 0
    total_wait = transition["total_seconds"] if transition else 0.0
    median_wait = transition["median_seconds"] if transition else None

    repeat_extra = 0
    repeat_wait = 0.0
    for trace in traces:
        seen: Counter = Counter()
        previous = None
        for event in trace.events:
            if event.activity == target and seen[target] >= 1:
                repeat_extra += 1
                if previous is not None:
                    repeat_wait += (
                        _as_utc(event.timestamp) - _as_utc(previous.timestamp)
                    ).total_seconds()
            seen[event.activity] += 1
            previous = event

    fraction = wait_reduction_percent / 100
    wait_saved = total_wait * fraction
    repeat_saved = repeat_wait * (1 - fraction) if remove_repeats else 0.0
    # The result is scoped to this transition's observed wait, so
    # repeat waits from other transitions cannot make the saving
    # exceed that wait or imply a negative remaining wait.
    estimated_saved = min(wait_saved + repeat_saved, float(total_wait))

    configs = await _step_configs(db, organization_id, website_id)
    config = next((c for c in configs if c.activity == target), None)
    cost_per_case = config.cost_per_case if config else None
    if cost_per_case is None:
        estimated_cost_saved = None
    elif total_wait > 0:
        # Assume step cost scales with the share of wait removed.
        estimated_cost_saved = cost_per_case * count * (estimated_saved / total_wait)
    else:
        estimated_cost_saved = 0.0

    return {
        "from_activity": source,
        "to_activity": target,
        "transition_count": count,
        "current_total_wait_seconds": float(total_wait),
        "current_median_seconds": median_wait,
        "wait_reduction_percent": wait_reduction_percent,
        "estimated_saved_seconds": float(estimated_saved),
        "estimated_new_total_wait_seconds": float(max(total_wait - estimated_saved, 0.0)),
        "repeat_extra_occurrences": repeat_extra,
        "estimated_repeat_saved_seconds": float(repeat_saved),
        "cost_per_case": cost_per_case,
        "estimated_cost_saved": estimated_cost_saved,
        "is_estimate": True,
        "note": (
            "Estimate from observed waiting times on this transition; "
            "not a measured result. Cost saving is null unless "
            "cost_per_case is configured for the target step, and "
            "assumes step cost scales with the share of wait removed."
            + ("" if transition else " This transition does not occur in the stored events.")
        ),
    }


# ---------------------------------------------------------------------------
# Remediation (premium)
# ---------------------------------------------------------------------------


async def create_remediation(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    alert_id: uuid.UUID | None,
    due_in_days: int,
) -> tuple[dict, Recommendation, Website]:
    """Create (or return the existing open) recommendation task
    from an alert / current insight (premium).

    Source: the given alert, else the most recent open alert,
    else the biggest bottleneck transition. The assignee is the
    step-config owner for the affected step when configured (and
    still a member). Dedupe is by ``source_key`` against open
    recommendations. The task starts ``approved`` — a manager
    triggering premium remediation is the approval — and the
    assignee is notified by bell here; the API layer sends the
    assignment email after commit (best effort, as elsewhere).
    """
    website = await website_service.get_website(db, organization_id, website_id)
    await require_premium(db, organization_id)
    configs = await _step_configs(db, organization_id, website_id)
    config_by_activity = {c.activity: c for c in configs}

    alert: ProcessAlert | None = None
    if alert_id is not None:
        alert = await db.get(ProcessAlert, alert_id)
        if (
            alert is None
            or alert.organization_id != organization_id
            or alert.website_id != website_id
        ):
            raise HTTPException(status_code=404, detail="Process alert not found")
    else:
        rows = await db.execute(
            select(ProcessAlert)
            .where(
                ProcessAlert.organization_id == organization_id,
                ProcessAlert.website_id == website_id,
                ProcessAlert.status == "open",
            )
            .order_by(ProcessAlert.created_at.desc(), ProcessAlert.id.desc())
            .limit(1)
        )
        alert = rows.scalars().first()

    if alert is not None:
        detail = alert.detail or {}
        step = detail.get("to_activity") or detail.get("activity") or detail.get("from_activity")
        source_key = f"process_alert:{alert.id}"
        source_type = RecommendationSource.BOTTLENECK
        title = f"Remediate process alert: {alert.title}"
        problem = (
            f"Process alert ({alert.type}, severity {alert.severity}) on {website.url}: "
            f"{alert.title}. Evidence: {json.dumps(detail, ensure_ascii=False, default=str)}"
        )
        evidence = {"alert_id": str(alert.id), "alert_type": alert.type, "detail": detail}
    else:
        events = await _website_events(db, organization_id, website_id)
        bottlenecks = analyse_bottlenecks(build_traces(events, None))
        biggest = bottlenecks["biggest_total_transition"]
        if biggest is None:
            raise HTTPException(
                status_code=422,
                detail="No open process alert or bottleneck insight to remediate",
            )
        step = biggest["to_activity"]
        source_key = f"process_bottleneck:{biggest['from_activity']}->{biggest['to_activity']}"
        source_type = RecommendationSource.BOTTLENECK
        title = f"Reduce waiting time {biggest['from_activity']} → {biggest['to_activity']}"
        problem = (
            f"The transition {biggest['from_activity']} → {biggest['to_activity']} "
            f"accumulates {biggest['total_seconds']:.0f}s of waiting over "
            f"{biggest['count']} cases on {website.url}."
        )
        evidence = {"bottleneck": biggest}

    existing_rows = await db.execute(
        select(Recommendation)
        .where(
            Recommendation.organization_id == organization_id,
            Recommendation.website_id == website_id,
            Recommendation.source_key == source_key,
        )
        .order_by(Recommendation.created_at.desc())
    )
    for existing in existing_rows.scalars().all():
        if existing.status not in TERMINAL_STATUSES:
            return (
                {
                    "created": False,
                    "recommendation_id": str(existing.id),
                    "title": existing.title,
                    "status": existing.status.value,
                    "assignee_id": str(existing.assignee_id) if existing.assignee_id else None,
                    "due_date": existing.due_date.isoformat() if existing.due_date else None,
                    "source_key": source_key,
                },
                existing,
                website,
            )

    assignee_id: uuid.UUID | None = None
    config = config_by_activity.get(step) if step else None
    if config is not None and config.owner_user_id is not None:
        member_rows = await db.execute(
            select(OrganizationMember).where(
                OrganizationMember.organization_id == organization_id,
                OrganizationMember.user_id == config.owner_user_id,
            )
        )
        if member_rows.scalar_one_or_none() is not None:
            assignee_id = config.owner_user_id

    due_date = datetime.now(UTC).date() + timedelta(days=due_in_days)
    bps = recommendation_service.compute_bps(None, None, None, None)
    rec = Recommendation(
        organization_id=organization_id,
        website_id=website_id,
        source_type=source_type,
        source_key=source_key[:500],
        title=title[:300],
        problem_description=problem,
        suggested_action=(
            "Investigate the step, remove the cause of the wait/drop-off, "
            "then re-evaluate process alerts to confirm the improvement."
        ),
        expected_outcome=(
            "The alert condition no longer fires on re-evaluation, or the "
            "transition's total waiting time measurably decreases."
        ),
        status=RecommendationStatus.APPROVED,
        # No BPS inputs are claimed for an alert-driven task: all
        # components None, score/priority None (compute_bps).
        priority=bps["priority"],
        bps_score=bps["score"],
        formula_version=bps["formula_version"],
        components=bps["components"],
        evidence=evidence,
        assignee_id=assignee_id,
        due_date=due_date,
        created_by_id=actor_user_id,
    )
    db.add(rec)
    await db.flush()
    db.add(
        RecommendationHistory(
            recommendation_id=rec.id,
            from_status=None,
            to_status=RecommendationStatus.APPROVED.value,
            changed_by_id=actor_user_id,
            note="Created by Process Mining premium remediation",
        )
    )
    if assignee_id is not None:
        await notification_service.create_recommendation_assignment_notification(db, rec, website)
    await db.commit()
    await db.refresh(rec)
    return (
        {
            "created": True,
            "recommendation_id": str(rec.id),
            "title": rec.title,
            "status": rec.status.value,
            "assignee_id": str(rec.assignee_id) if rec.assignee_id else None,
            "due_date": rec.due_date.isoformat() if rec.due_date else None,
            "source_key": source_key,
        },
        rec,
        website,
    )


# ---------------------------------------------------------------------------
# Dark-pattern impact (premium)
# ---------------------------------------------------------------------------


def _revenue_value(attributes: dict) -> float | None:
    for key in REVENUE_ATTRIBUTE_KEYS:
        value = (attributes or {}).get(key)
        if value is None:
            continue
        try:
            parsed = float(str(value).replace(",", ""))
        except (TypeError, ValueError):
            continue
        if parsed >= 0:
            return parsed
    return None


def _average_order_value(events: list[Event]) -> tuple[float | None, int]:
    """(average order value, completed cases with revenue).

    One revenue value per completed case: duplicate completion
    events must not weight one order several times. Only
    ``revenue`` / ``amount`` / ``value`` attributes on Order
    Completed events count; no such data yields ``(None, 0)``."""
    revenue_by_case: dict[str, float] = {}
    for event in events:
        if event.activity != ORDER_COMPLETED or event.case_id in revenue_by_case:
            continue
        value = _revenue_value(event.attributes or {})
        if value is not None:
            revenue_by_case[event.case_id] = value
    revenue_values = list(revenue_by_case.values())
    average = statistics.mean(revenue_values) if revenue_values else None
    return average, len(revenue_values)


async def _website_findings(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID
) -> list[Finding]:
    """Every finding for the website, all statuses."""
    return list(
        (
            await db.execute(
                select(Finding)
                .join(DetectionRun, Finding.detection_run_id == DetectionRun.id)
                .where(
                    Finding.organization_id == organization_id,
                    DetectionRun.website_id == website_id,
                )
            )
        ).scalars()
    )


def _evaluated_findings(findings: list[Finding]) -> list[Finding]:
    """Confirmed + unreviewed (preliminary); dismissed and
    false-positive findings are excluded from evaluation."""
    return [
        finding
        for finding in findings
        if finding.status in (FindingStatus.CONFIRMED, FindingStatus.UNREVIEWED)
    ]


def _matched_step_by_finding(findings: list[Finding]) -> dict[str, str | None]:
    links = dark_pattern_links(findings, {"by_total_wait": []}, {"skipped_steps": []})
    return {link["finding_id"]: link["matched_step"] for link in links}


def _dark_step_cases(traces: list, step: str) -> tuple[int, int]:
    """(cases reaching ``step``, cases dropping after it) using the
    dark-pattern impact definition: a case drops after the step
    when it reached the step and has no Order Completed at or
    after first reaching it (later non-completion events may
    exist). This deliberately differs from the process-comparison
    actual-step drop, which requires the step to be the case's
    last activity."""
    reached = 0
    dropped = 0
    for trace in traces:
        activities = [event.activity for event in trace.events]
        if step not in activities:
            continue
        reached += 1
        first_step = activities.index(step)
        # Completion before reaching the step does not count
        # as progressing beyond it.
        if ORDER_COMPLETED not in activities[first_step:]:
            dropped += 1
    return reached, dropped


async def dark_pattern_impact(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID
) -> dict:
    """Confirmed and unreviewed findings joined to the process step
    their page URL points at (premium): cases reaching that step,
    cases dropping after it (reached the step, never completed the
    order), and an estimated revenue at risk. Unreviewed findings
    are a preliminary assessment, never presented as certain;
    dismissed and false-positive findings are excluded.

    Average order value comes ONLY from ``revenue`` / ``amount`` /
    ``value`` attributes on Order Completed events; with no such
    data it — and the revenue estimate — is ``null``. This is
    co-location of a finding with a step, never proof the pattern
    caused the drop-off."""
    await website_service.get_website(db, organization_id, website_id)
    await require_premium(db, organization_id)
    events = await _website_events(db, organization_id, website_id)
    traces = build_traces(events, None)

    average_order_value, completed_cases_with_revenue = _average_order_value(events)

    all_findings = await _website_findings(db, organization_id, website_id)
    findings = _evaluated_findings(all_findings)
    step_by_finding = _matched_step_by_finding(findings)
    confirmed_findings = [
        finding for finding in findings if finding.status == FindingStatus.CONFIRMED
    ]
    confirmed_mapped = sum(
        1
        for finding in confirmed_findings
        if step_by_finding.get(str(finding.id)) is not None
    )
    evaluated_mapped = sum(
        1 for finding in findings if step_by_finding.get(str(finding.id)) is not None
    )
    summary = {
        "total": len(all_findings),
        "unreviewed": sum(
            1 for finding in all_findings if finding.status == FindingStatus.UNREVIEWED
        ),
        "confirmed": len(confirmed_findings),
        "evaluated": len(findings),
        "dismissed": sum(
            1 for finding in all_findings if finding.status == FindingStatus.DISMISSED
        ),
        "false_positive": sum(
            1
            for finding in all_findings
            if finding.status == FindingStatus.FALSE_POSITIVE
        ),
        "confirmed_mapped_to_step": confirmed_mapped,
        "confirmed_unmapped_to_step": len(confirmed_findings) - confirmed_mapped,
        "evaluated_mapped_to_step": evaluated_mapped,
        "evaluated_unmapped_to_step": len(findings) - evaluated_mapped,
    }

    items: list[dict] = []
    for finding in findings:
        step = step_by_finding.get(str(finding.id))
        if step is None:
            # Unknown, not zero: this page could not be tied to a
            # process step, so reach/drop/revenue cannot be computed.
            reached = None
            dropped = None
        else:
            reached, dropped = _dark_step_cases(traces, step)
        items.append(
            {
                "finding_id": str(finding.id),
                "title": finding.title,
                "category": finding.category.value,
                "severity": finding.severity.value,
                "status": finding.status.value,
                "confidence": finding.confidence,
                "is_preliminary": finding.status == FindingStatus.UNREVIEWED,
                "page_url": finding.page_url,
                "matched_step": step,
                "cases_reached_step": reached,
                "cases_dropped_after_step": dropped,
                "drop_rate_after_step": (
                    dropped / reached if reached and dropped is not None else None
                ),
                "average_order_value": average_order_value,
                "revenue_at_risk_estimate": (
                    dropped * average_order_value
                    if dropped is not None and average_order_value is not None
                    else None
                ),
            }
        )
    items.sort(
        key=lambda i: (
            -(i["cases_dropped_after_step"] or 0),
            i["is_preliminary"],
            i["title"],
        )
    )
    return {
        "organization_id": str(organization_id),
        "website_id": str(website_id),
        "average_order_value": average_order_value,
        "completed_cases_with_revenue": completed_cases_with_revenue,
        "summary": summary,
        "items": items,
        "is_estimate": True,
        "note": (
            "Estimate only: confirmed and unreviewed findings are "
            "co-located with the step their page URL points at; "
            "unreviewed findings are preliminary and this does not "
            "prove a pattern caused the drop-off. Revenue at risk = cases "
            "dropping after the step × average order value from "
            "revenue/amount/value attributes on Order Completed "
            "events; null when no such revenue data exists."
        ),
    }


# ---------------------------------------------------------------------------
# Process comparison: standard vs actual (premium, batch 26.59)
# ---------------------------------------------------------------------------
#
# One coherent comparison of the organization's declared standard
# process (step_configs with is_standard=true, in sort_order order)
# against the actual process in the stored events, with grouped
# issues. Backend returns codes only (issue type, possible-cause
# and recommended-action codes, assumption_code); the frontend
# localizes them. Possible causes are hypotheses to check, never
# proven causes, and predicted impact is a labelled 20% scenario,
# never a causal guarantee.

COMPARISON_SCENARIO_REDUCTION_RATE = 0.20
COMPARISON_ASSUMPTION_CODE = "reduce_issue_20_percent"
COMPARISON_BOTTLENECK_SHARE_MIN = 0.30

_COMPARISON_CAUSES: dict[str, list[str]] = {
    "skipped_standard_step": [
        "standard_unrealistic",
        "standard_complex",
        "execution_not_followed",
        "unclear_information",
    ],
    "unexpected_step": [
        "standard_unrealistic",
        "standard_complex",
        "execution_not_followed",
        "unclear_information",
    ],
    "backward_or_repeat": [
        "customer_backtracking",
        "staff_rework",
        "unclear_information",
        "execution_not_followed",
    ],
    "sla_breach": [
        "capacity_or_handoff",
        "standard_unrealistic",
        "execution_not_followed",
    ],
    "bottleneck": [
        "capacity_or_handoff",
        "standard_complex",
        "unclear_information",
    ],
    "dark_pattern_drop": ["dark_pattern_trust", "unclear_information"],
    "dark_pattern_unmapped": ["dark_pattern_trust", "unclear_information"],
}

_COMPARISON_ACTIONS: dict[str, list[str]] = {
    "skipped_standard_step": [
        "simplify_standard",
        "remove_or_merge_step",
        "enforce_or_train",
        "clarify_information",
    ],
    "unexpected_step": [
        "review_step",
        "simplify_standard",
        "remove_or_merge_step",
        "clarify_information",
    ],
    "backward_or_repeat": [
        "fix_navigation",
        "clarify_information",
        "enforce_or_train",
        "review_step",
    ],
    "sla_breach": ["increase_capacity", "automate_handoff", "review_step"],
    "bottleneck": [
        "automate_handoff",
        "increase_capacity",
        "simplify_standard",
        "review_step",
    ],
    "dark_pattern_drop": [
        "remove_dark_pattern",
        "clarify_information",
        "review_step",
    ],
    "dark_pattern_unmapped": [
        "map_dark_pattern_step",
        "remove_dark_pattern",
        "review_step",
    ],
}


def _priority_label(score: float) -> str:
    if score >= 70:
        return "high"
    if score >= 40:
        return "medium"
    return "low"


def _predicted_impact(
    *,
    total_wait_seconds: float | None = None,
    cost_per_case: float | None = None,
    affected_cases: int | None = None,
    dropped_cases: int | None = None,
    average_order_value: float | None = None,
) -> dict:
    """The labelled 20% scenario. Wait issues save 20% of the
    relevant total wait, and 20% of cost_per_case x affected cases
    when the organization configured a cost for the target step.
    Drop issues recover 20% of the dropped cases, valued at the
    average order value when revenue data exists. Anything not
    computable from stored/configured data stays null."""
    rate = COMPARISON_SCENARIO_REDUCTION_RATE
    estimated_saved = (
        total_wait_seconds * rate if total_wait_seconds is not None else None
    )
    estimated_cost = (
        cost_per_case * affected_cases * rate
        if cost_per_case is not None and affected_cases is not None
        else None
    )
    recovered_cases = dropped_cases * rate if dropped_cases is not None else None
    recovered_revenue = (
        recovered_cases * average_order_value
        if recovered_cases is not None and average_order_value is not None
        else None
    )
    return {
        "scenario_reduction_rate": rate,
        "estimated_saved_seconds": estimated_saved,
        "estimated_cost_saved": estimated_cost,
        "estimated_recovered_cases": recovered_cases,
        "estimated_recovered_revenue": recovered_revenue,
        "assumption_code": COMPARISON_ASSUMPTION_CODE,
    }


def _comparison_issue(
    *,
    issue_type: str,
    priority_score: float,
    evidence: dict,
    predicted_impact: dict,
    activity: str | None = None,
    from_activity: str | None = None,
    to_activity: str | None = None,
    owner_user_id: str | None = None,
    finding_count: int = 0,
    preliminary_finding_count: int = 0,
    confirmed_finding_count: int = 0,
) -> dict:
    score = round(max(0.0, min(100.0, priority_score)), 2)
    label = _priority_label(score)
    if from_activity is not None and to_activity is not None:
        suffix = f"{from_activity}->{to_activity}"
    elif activity is not None:
        suffix = activity
    else:
        suffix = "unmapped"
    return {
        "id": f"{issue_type}:{suffix}",
        "type": issue_type,
        "activity": activity,
        "from_activity": from_activity,
        "to_activity": to_activity,
        "severity": label,
        "priority_score": score,
        "priority_label": label,
        "evidence": evidence,
        "possible_causes": list(_COMPARISON_CAUSES[issue_type]),
        "recommended_actions": list(_COMPARISON_ACTIONS[issue_type]),
        "predicted_impact": predicted_impact,
        "owner_user_id": owner_user_id,
        "finding_count": finding_count,
        "preliminary_finding_count": preliminary_finding_count,
        "confirmed_finding_count": confirmed_finding_count,
    }


async def process_comparison(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID
) -> dict:
    """Standard process vs actual process (premium).

    Standard steps are the step_configs with ``is_standard=true``
    in ``sort_order`` order; ``standard_order`` is that sort_order.
    Actual cases are the stored events grouped by case_id, ordered
    by (timestamp, event_id) via ``build_traces``.

    Definitions: an actual step's cases_dropped_after counts cases
    whose last activity is that step and which never reached Order
    Completed (0 for Order Completed itself); wait into a step is
    measured from the immediately previous event in the same case.
    A transition occurrence is a repeat when its to_activity
    already appeared earlier in the same case (self-loops
    included) and backward when both steps are standard and
    standard_order(to) < standard_order(from); a standard
    transition has standard_order(to) = standard_order(from) + 1.
    Aggregated transition flags mean at least one occurrence
    qualified, while summary backward/repeat counts and the
    backward_or_repeat issue evidence count qualifying occurrences
    only. A skipped-standard-step issue's denominator is the cases
    reaching any later standard step and its numerator those of
    them missing the step; the summary skipped rate's denominator
    is the cases reaching any standard step after the first one.
    Dark-pattern issues group evaluated (confirmed + unreviewed,
    preliminary) findings by matched step and count reach/drop/
    revenue once per step, using the dark-pattern impact drop
    definition (reached the step, no Order Completed at or after
    first reaching it). With no standard process, actual steps are
    not labelled unexpected and no skipped/backward/SLA issues are
    raised; bottleneck and dark-pattern issues still can be.

    Priority scores are deterministic 0-100 evidence weights
    (rates/shares/drop/finding mix per issue type, documented in
    the code); severity equals the priority label (>=70 high,
    >=40 medium, else low) and issues sort by score descending.
    """
    await website_service.get_website(db, organization_id, website_id)
    await require_premium(db, organization_id)
    configs = await _step_configs(db, organization_id, website_id)
    standard_configs = [c for c in configs if c.is_standard]
    standard_by_activity = {c.activity: c for c in standard_configs}
    config_by_activity = {c.activity: c for c in configs}
    has_standard = bool(standard_configs)

    def owner_of(activity: str | None) -> str | None:
        config = standard_by_activity.get(activity) if activity else None
        return str(config.owner_user_id) if config and config.owner_user_id else None

    def cost_of(activity: str | None) -> float | None:
        config = config_by_activity.get(activity) if activity else None
        return config.cost_per_case if config else None

    events = await _website_events(db, organization_id, website_id)
    traces = build_traces(events, None)
    case_count = len(traces)
    average_order_value, completed_cases_with_revenue = _average_order_value(events)

    # --- Actual steps and transitions -----------------------------------
    # Per activity: event/case counts, waits into the step, and the
    # cases whose last activity it is without completing the order.
    activity_events: Counter = Counter()
    activity_cases: dict[str, set[str]] = {}
    waits_into: dict[str, list[float]] = {}
    wait_into_observations: dict[str, list[tuple[str, float]]] = {}
    wait_into_cases: dict[str, set[str]] = {}
    dropped_after: Counter = Counter()
    # Per transition: all occurrences plus the backward/repeat
    # qualifying occurrences (an occurrence can be both).
    transition_waits: dict[tuple[str, str], list[float]] = {}
    transition_cases: dict[tuple[str, str], set[str]] = {}
    qualifying_waits: dict[tuple[str, str], list[float]] = {}
    qualifying_cases: dict[tuple[str, str], set[str]] = {}
    backward_occurrences = 0
    repeat_occurrences = 0
    repeat_keys: set[tuple[str, str]] = set()
    total_wait_all = 0.0

    for trace in traces:
        activities = trace.activities
        completed = ORDER_COMPLETED in activities
        for activity in activities:
            activity_events[activity] += 1
            activity_cases.setdefault(activity, set()).add(trace.case_id)
        if activities and not completed and activities[-1] != ORDER_COMPLETED:
            dropped_after[activities[-1]] += 1
        seen: set[str] = set()
        previous = None
        for event in trace.events:
            if previous is not None:
                gap = (
                    _as_utc(event.timestamp) - _as_utc(previous.timestamp)
                ).total_seconds()
                total_wait_all += gap
                waits_into.setdefault(event.activity, []).append(gap)
                wait_into_observations.setdefault(event.activity, []).append(
                    (trace.case_id, gap)
                )
                wait_into_cases.setdefault(event.activity, set()).add(trace.case_id)
                key = (previous.activity, event.activity)
                transition_waits.setdefault(key, []).append(gap)
                transition_cases.setdefault(key, set()).add(trace.case_id)
                from_config = standard_by_activity.get(previous.activity)
                to_config = standard_by_activity.get(event.activity)
                is_backward = (
                    from_config is not None
                    and to_config is not None
                    and to_config.sort_order < from_config.sort_order
                )
                is_repeat = event.activity in seen
                if is_backward:
                    backward_occurrences += 1
                if is_repeat:
                    repeat_occurrences += 1
                    repeat_keys.add(key)
                if is_backward or is_repeat:
                    qualifying_waits.setdefault(key, []).append(gap)
                    qualifying_cases.setdefault(key, set()).add(trace.case_id)
            seen.add(event.activity)
            previous = event

    def standard_order(activity: str) -> int | None:
        config = standard_by_activity.get(activity)
        return config.sort_order if config else None

    actual_steps = []
    for activity, event_count in activity_events.items():
        reached = len(activity_cases[activity])
        dropped = dropped_after.get(activity, 0)
        waits = waits_into.get(activity, [])
        actual_steps.append(
            {
                "activity": activity,
                "event_count": event_count,
                "case_count": reached,
                "cases_reached": reached,
                "cases_dropped_after": dropped,
                "drop_rate_after": dropped / reached if reached else 0.0,
                "median_wait_into_seconds": (
                    float(statistics.median(waits)) if waits else None
                ),
                "total_wait_into_seconds": float(sum(waits)),
                "is_standard": activity in standard_by_activity,
                "standard_order": standard_order(activity),
            }
        )
    # Standard steps first in standard order, then the rest by
    # volume; the frontend may reorder for display.
    actual_steps.sort(
        key=lambda s: (
            0 if s["is_standard"] else 1,
            s["standard_order"] if s["standard_order"] is not None else 0,
            -s["event_count"],
            s["activity"],
        )
    )
    actual_by_activity = {s["activity"]: s for s in actual_steps}

    transitions = []
    for (from_activity, to_activity), waits in transition_waits.items():
        from_order = standard_order(from_activity)
        to_order = standard_order(to_activity)
        transitions.append(
            {
                "from_activity": from_activity,
                "to_activity": to_activity,
                "count": len(waits),
                "median_wait_seconds": float(statistics.median(waits)),
                "total_wait_seconds": float(sum(waits)),
                "share_of_total_wait": (
                    sum(waits) / total_wait_all if total_wait_all > 0 else 0.0
                ),
                "is_standard_transition": (
                    from_order is not None
                    and to_order is not None
                    and to_order == from_order + 1
                ),
                "is_backward": (
                    from_order is not None
                    and to_order is not None
                    and to_order < from_order
                ),
                # Occurrence-based: at least one occurrence returned
                # to an activity already seen in its case.
                "is_repeat": (from_activity, to_activity) in repeat_keys,
            }
        )
    transitions.sort(
        key=lambda t: (
            -t["count"],
            -t["total_wait_seconds"],
            t["from_activity"],
            t["to_activity"],
        )
    )

    issues: list[dict] = []

    # --- Skipped standard steps ------------------------------------------
    # Case -> set of standard activities it reached, and whether it
    # completed the order at all.
    case_standard_reached: dict[str, set[str]] = {}
    case_completed: dict[str, bool] = {}
    for trace in traces:
        case_standard_reached[trace.case_id] = {
            a for a in trace.activities if a in standard_by_activity
        }
        case_completed[trace.case_id] = ORDER_COMPLETED in trace.activities

    skipped_cases: set[str] = set()
    skipped_denominator_cases: set[str] = set()
    if has_standard:
        later_than_first = {c.activity for c in standard_configs[1:]}
        for case_id, reached_standard in case_standard_reached.items():
            if reached_standard & later_than_first:
                skipped_denominator_cases.add(case_id)
        for index, config in enumerate(standard_configs):
            later = {c.activity for c in standard_configs[index + 1 :]}
            denominator = {
                case_id
                for case_id, reached_standard in case_standard_reached.items()
                if reached_standard & later
            }
            affected = {
                case_id
                for case_id in denominator
                if config.activity not in case_standard_reached[case_id]
            }
            skipped_cases |= affected
            if not affected:
                continue
            dropped = sum(1 for case_id in affected if not case_completed[case_id])
            affected_rate = len(affected) / len(denominator)
            drop_rate = dropped / len(affected)
            issues.append(
                _comparison_issue(
                    issue_type="skipped_standard_step",
                    activity=config.activity,
                    # 70% how often the step is skipped among cases
                    # that got further, 30% how often those cases
                    # never completed the order.
                    priority_score=70 * affected_rate + 30 * drop_rate,
                    evidence={
                        "affected_cases": len(affected),
                        "denominator_cases": len(denominator),
                        "affected_rate": affected_rate,
                        "cases_dropped_after": dropped,
                        "drop_rate_after": drop_rate,
                        "revenue_at_risk_estimate": (
                            dropped * average_order_value
                            if average_order_value is not None
                            else None
                        ),
                        "average_order_value": average_order_value,
                    },
                    predicted_impact=_predicted_impact(
                        dropped_cases=dropped,
                        average_order_value=average_order_value,
                    ),
                    owner_user_id=owner_of(config.activity),
                )
            )

    # --- Unexpected steps --------------------------------------------------
    unexpected_steps = (
        [s for s in actual_steps if not s["is_standard"]] if has_standard else []
    )
    for step in unexpected_steps:
        affected_rate = step["cases_reached"] / case_count if case_count else 0.0
        issues.append(
            _comparison_issue(
                issue_type="unexpected_step",
                activity=step["activity"],
                # Half reach across all cases, half drop after it.
                priority_score=50 * affected_rate + 50 * step["drop_rate_after"],
                evidence={
                    "affected_cases": step["cases_reached"],
                    "denominator_cases": case_count,
                    "affected_rate": affected_rate,
                    "event_count": step["event_count"],
                    "cases_reached": step["cases_reached"],
                    "cases_dropped_after": step["cases_dropped_after"],
                    "drop_rate_after": step["drop_rate_after"],
                    "revenue_at_risk_estimate": (
                        step["cases_dropped_after"] * average_order_value
                        if average_order_value is not None
                        else None
                    ),
                    "average_order_value": average_order_value,
                },
                predicted_impact=_predicted_impact(
                    dropped_cases=step["cases_dropped_after"],
                    average_order_value=average_order_value,
                ),
                owner_user_id=None,
            )
        )

    # --- Backward / repeat transitions -------------------------------------
    for (from_activity, to_activity), waits in qualifying_waits.items():
        affected = len(qualifying_cases[(from_activity, to_activity)])
        affected_rate = affected / case_count if case_count else 0.0
        total_wait = float(sum(waits))
        share = total_wait / total_wait_all if total_wait_all > 0 else 0.0
        issues.append(
            _comparison_issue(
                issue_type="backward_or_repeat",
                from_activity=from_activity,
                to_activity=to_activity,
                # 70% share of cases affected, 30% wait share.
                priority_score=70 * affected_rate + 30 * share,
                evidence={
                    "affected_cases": affected,
                    "denominator_cases": case_count,
                    "affected_rate": affected_rate,
                    "transition_count": len(waits),
                    "median_wait_seconds": float(statistics.median(waits)),
                    "total_wait_seconds": total_wait,
                    "share_of_total_wait": share,
                },
                predicted_impact=_predicted_impact(
                    total_wait_seconds=total_wait,
                    cost_per_case=cost_of(to_activity),
                    affected_cases=affected,
                ),
                owner_user_id=owner_of(to_activity),
            )
        )

    # --- SLA breaches --------------------------------------------------------
    sla_breach_step_count = 0
    if has_standard:
        for config in standard_configs:
            if config.sla_minutes is None:
                continue
            waits = waits_into.get(config.activity, [])
            if not waits:
                continue
            median_seconds = float(statistics.median(waits))
            median_minutes = median_seconds / 60
            if median_minutes <= config.sla_minutes:
                continue
            sla_breach_step_count += 1
            # Distinct cases with at least one breaching wait into
            # the step, over distinct cases with any wait into it.
            breach_cases = {
                case_id
                for case_id, gap in wait_into_observations.get(config.activity, [])
                if gap / 60 > config.sla_minutes
            }
            denominator = len(wait_into_cases.get(config.activity, set()))
            breach_rate = len(breach_cases) / denominator if denominator else 0.0
            excess_ratio = min(1.0, (median_minutes - config.sla_minutes) / config.sla_minutes)
            total_wait = float(sum(waits))
            issues.append(
                _comparison_issue(
                    issue_type="sla_breach",
                    activity=config.activity,
                    # Base 30 for breaching at all, 40% breach rate,
                    # 30% how far the median exceeds the SLA (capped
                    # at double the SLA).
                    priority_score=30 + 40 * breach_rate + 30 * excess_ratio,
                    evidence={
                        "affected_cases": len(breach_cases),
                        "denominator_cases": denominator,
                        "affected_rate": breach_rate,
                        "sla_minutes": config.sla_minutes,
                        "median_wait_minutes": median_minutes,
                        "median_wait_seconds": median_seconds,
                        "total_wait_seconds": total_wait,
                        "breach_cases": len(breach_cases),
                        "breach_rate": breach_rate,
                        "cases_reached": actual_by_activity.get(
                            config.activity, {}
                        ).get("cases_reached", 0),
                    },
                    predicted_impact=_predicted_impact(
                        total_wait_seconds=total_wait,
                        cost_per_case=cost_of(config.activity),
                        affected_cases=len(breach_cases),
                    ),
                    owner_user_id=owner_of(config.activity),
                )
            )

    # --- Bottlenecks ---------------------------------------------------------
    for transition in transitions:
        if transition["share_of_total_wait"] < COMPARISON_BOTTLENECK_SHARE_MIN:
            continue
        key = (transition["from_activity"], transition["to_activity"])
        affected = len(transition_cases[key])
        affected_rate = affected / case_count if case_count else 0.0
        issues.append(
            _comparison_issue(
                issue_type="bottleneck",
                from_activity=transition["from_activity"],
                to_activity=transition["to_activity"],
                # Share of all waiting time, lifted so the 30%
                # threshold itself is already medium priority.
                priority_score=25 + 75 * transition["share_of_total_wait"],
                evidence={
                    "affected_cases": affected,
                    "denominator_cases": case_count,
                    "affected_rate": affected_rate,
                    "transition_count": transition["count"],
                    "median_wait_seconds": transition["median_wait_seconds"],
                    "total_wait_seconds": transition["total_wait_seconds"],
                    "share_of_total_wait": transition["share_of_total_wait"],
                },
                predicted_impact=_predicted_impact(
                    total_wait_seconds=transition["total_wait_seconds"],
                    cost_per_case=cost_of(transition["to_activity"]),
                    affected_cases=affected,
                ),
                owner_user_id=owner_of(transition["to_activity"]),
            )
        )

    # --- Dark-pattern impact, grouped by matched step ------------------------
    findings = _evaluated_findings(
        await _website_findings(db, organization_id, website_id)
    )
    step_by_finding = _matched_step_by_finding(findings)
    findings_by_step: dict[str | None, list[Finding]] = {}
    for finding in findings:
        findings_by_step.setdefault(step_by_finding.get(str(finding.id)), []).append(
            finding
        )
    for step, step_findings in findings_by_step.items():
        confirmed = sum(
            1 for f in step_findings if f.status == FindingStatus.CONFIRMED
        )
        preliminary = len(step_findings) - confirmed
        if step is None:
            issues.append(
                _comparison_issue(
                    issue_type="dark_pattern_unmapped",
                    # Unmapped findings cannot be tied to drop-off,
                    # so they cap at medium: count (to 3) + how
                    # much of the group is confirmed.
                    priority_score=(
                        20
                        + 10 * min(1.0, len(step_findings) / 3)
                        + 20 * (confirmed / len(step_findings))
                    ),
                    evidence={"finding_count": len(step_findings)},
                    predicted_impact=_predicted_impact(),
                    finding_count=len(step_findings),
                    preliminary_finding_count=preliminary,
                    confirmed_finding_count=confirmed,
                )
            )
            continue
        reached, dropped = _dark_step_cases(traces, step)
        drop_rate = dropped / reached if reached else None
        issues.append(
            _comparison_issue(
                issue_type="dark_pattern_drop",
                activity=step,
                # Half drop rate at the step, finding count (to 3),
                # and confirmed share; unreviewed-only groups score
                # lower because they are preliminary.
                priority_score=(
                    50 * (drop_rate or 0.0)
                    + 20 * min(1.0, len(step_findings) / 3)
                    + 30 * (confirmed / len(step_findings))
                ),
                evidence={
                    "affected_cases": dropped,
                    "denominator_cases": reached,
                    "affected_rate": drop_rate,
                    "finding_count": len(step_findings),
                    "cases_reached": reached,
                    "cases_dropped_after": dropped,
                    "drop_rate_after": drop_rate,
                    "revenue_at_risk_estimate": (
                        dropped * average_order_value
                        if average_order_value is not None
                        else None
                    ),
                    "average_order_value": average_order_value,
                },
                predicted_impact=_predicted_impact(
                    dropped_cases=dropped,
                    average_order_value=average_order_value,
                ),
                owner_user_id=owner_of(step),
                finding_count=len(step_findings),
                preliminary_finding_count=preliminary,
                confirmed_finding_count=confirmed,
            )
        )

    issues.sort(key=lambda i: (-i["priority_score"], i["type"], i["id"]))

    return {
        "organization_id": str(organization_id),
        "website_id": str(website_id),
        "has_standard_process": has_standard,
        "has_event_data": bool(events),
        "case_count": case_count,
        "event_count": len(events),
        "average_order_value": average_order_value,
        "completed_cases_with_revenue": completed_cases_with_revenue,
        "standard_steps": [
            {
                "activity": config.activity,
                "sort_order": config.sort_order,
                "sla_minutes": config.sla_minutes,
                "cost_per_case": config.cost_per_case,
                "owner_user_id": (
                    str(config.owner_user_id) if config.owner_user_id else None
                ),
                "is_standard": config.is_standard,
            }
            for config in standard_configs
        ],
        "actual_steps": actual_steps,
        "transitions": transitions,
        "summary": {
            "standard_step_count": len(standard_configs),
            "actual_step_count": len(actual_steps),
            "skipped_standard_cases": len(skipped_cases),
            "skipped_standard_rate": (
                len(skipped_cases) / len(skipped_denominator_cases)
                if skipped_denominator_cases
                else None
            ),
            "unexpected_step_count": len(unexpected_steps),
            "backward_transition_count": backward_occurrences,
            "repeat_transition_count": repeat_occurrences,
            "sla_breach_step_count": sla_breach_step_count,
            "issue_count": len(issues),
            "highest_priority_issue_type": issues[0]["type"] if issues else None,
        },
        "issues": issues,
        "note": (
            "Standard steps are step configurations marked standard, in "
            "sort_order order; actual cases group stored events by case_id "
            "ordered by timestamp and event_id. An actual step's dropped "
            "cases end at that step without Order Completed; wait into a "
            "step is from the previous event in the same case. A repeat "
            "transition returns to an activity already seen in the case; a "
            "backward transition goes to an earlier standard step. Skipped "
            "rates use cases reaching a later standard step as denominator "
            "(summary: cases reaching any standard step after the first). "
            "Dark-pattern issues group confirmed and unreviewed "
            "(preliminary) findings by matched step, count reach, drop and "
            "revenue once per step, and use the dark-pattern impact drop "
            "definition (reached the step, no Order Completed at or after "
            "first reaching it); dismissed and false-positive findings are "
            "excluded. Without a standard process no step is labelled "
            "unexpected and no skipped, backward or SLA issue is raised. "
            "Possible causes are hypotheses to check, not proven causes. "
            "Predicted impact is a scenario assuming the issue is reduced "
            "by 20 percent: saved seconds are 20 percent of the relevant "
            "total wait, cost saved is 20 percent of the configured "
            "cost_per_case times affected cases (null without a configured "
            "cost), and recovered cases are 20 percent of dropped cases "
            "valued at the average order value from Order Completed "
            "revenue attributes (null without revenue data). This is an "
            "estimate for prioritisation, not a causal guarantee."
        ),
    }

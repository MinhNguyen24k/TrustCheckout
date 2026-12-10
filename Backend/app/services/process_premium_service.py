"""Process Mining premium features (batch 26.44).

NEW capabilities gated by ``plans.process_mining_level``
(admin-editable). The existing mining views (DFG, variants,
bottlenecks, conformance, case-times, insights, compare) are
available at every level and never call the gate here.

* level 1 — no premium feature;
* level 2 — automatic event collection (tracking snippet +
  ``POST /api/v1/tracking/events``) and process alerts;
* level 3 — journey segments + dropped-session timelines,
  standard-step configuration (SLA / cost / owner), simulation;
* level 4 — automatic remediation tasks, dark-pattern impact.

Honesty rules: every number comes from stored events or from
values the organization itself configured. Estimates (simulation,
revenue at risk) are labelled ``is_estimate`` with a note; a
missing input (e.g. no ``cost_per_case``, no revenue attribute)
yields ``null``, never an invented figure.
"""

from __future__ import annotations

import hashlib
import json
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
from app.models.findings import DetectionRun, Finding, FindingStatus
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

# Feature -> minimum plan level. The single source of truth for
# the premium gate; the overview response renders booleans from it.
FEATURE_LEVELS: dict[str, int] = {
    "tracking": 2,
    "alerts": 2,
    "journey_segments": 3,
    "step_config": 3,
    "simulation": 3,
    "remediation": 4,
    "dark_pattern_impact": 4,
}

# The automatically-collected events live in one dataset per
# website, recognisable by this source marker.
AUTO_DATASET_NAME = "Automatic tracking"
AUTO_DATASET_SOURCE = "trustcheckout-tracking"
MAX_TRACKING_EVENTS_PER_REQUEST = 100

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


def features_for_level(level: int) -> dict[str, bool]:
    return {feature: level >= required for feature, required in FEATURE_LEVELS.items()}


async def current_level(db: AsyncSession, organization_id: uuid.UUID) -> int:
    plan, _ = await billing_service.get_current_plan(db, organization_id)
    return plan.process_mining_level


async def require_level(db: AsyncSession, organization_id: uuid.UUID, required_level: int) -> int:
    """403 below the required premium level; returns the level."""
    await billing_service.check_process_mining_level(db, organization_id, required_level)
    return await current_level(db, organization_id)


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


async def premium_overview(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID
) -> dict:
    """Level, feature booleans and current premium state. Readable
    at every level (so the UI can show what an upgrade unlocks);
    never exposes the plain tracking key or its hash."""
    website = await website_service.get_website(db, organization_id, website_id)
    level = await current_level(db, organization_id)
    key = await _active_tracking_key(db, organization_id, website_id)
    last_event_at = None
    dataset = await _auto_dataset(db, organization_id, website_id)
    if dataset is not None:
        row = await db.execute(
            select(func.max(Event.timestamp)).where(Event.dataset_id == dataset.id)
        )
        last_event_at = row.scalar_one_or_none()
    return {
        "organization_id": str(organization_id),
        "website_id": str(website_id),
        "level": level,
        "features": features_for_level(level),
        "website_verified": website.status == WebsiteStatus.VERIFIED,
        "tracking_key": {
            "key_prefix": key.key_prefix if key else None,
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
# Tracking key + snippet (level 2)
# ---------------------------------------------------------------------------


def _hash_key(plain_key: str) -> str:
    return hashlib.sha256(plain_key.encode("utf-8")).hexdigest()


def build_snippet(plain_key: str, endpoint: str) -> str:
    """The embed snippet. Sends one ``page_view`` on load and
    exposes ``window.trustcheckout.track(activity, attributes)``.
    The case id is kept in sessionStorage so one visit is one
    case; event ids are unique per call for ingest dedupe."""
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
        "  function track(activity, attributes) {\n"
        "    var payload = { events: [{\n"
        '      event_id: "evt-" + Date.now().toString(36) + "-" +\n'
        "        Math.random().toString(36).slice(2, 12),\n"
        "      case_id: caseId(),\n"
        "      activity: activity,\n"
        "      timestamp: new Date().toISOString(),\n"
        "      page_url: location.href,\n"
        "      attributes: attributes || {}\n"
        "    }] };\n"
        "    fetch(ENDPOINT, {\n"
        '      method: "POST",\n'
        '      headers: { "Content-Type": "application/json",\n'
        '                 "X-TrustCheckout-Key": KEY },\n'
        "      body: JSON.stringify(payload),\n"
        "      keepalive: true\n"
        "    }).catch(function () {});\n"
        "  }\n"
        "  window.trustcheckout = { track: track };\n"
        '  track("page_view", {});\n'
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
    """Create/rotate the website's tracking key (level 2). Any
    previously active key is revoked. The plain key is returned
    exactly once — only its hash is stored."""
    await website_service.get_website(db, organization_id, website_id)
    await require_level(db, organization_id, FEATURE_LEVELS["tracking"])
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
    """Revoke the active key. Deliberately NOT level-gated: an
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
# Public ingest (level 2)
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


async def ingest_tracking_events(
    db: AsyncSession,
    plain_key: str | None,
    events: list,
    origin: str | None,
    referer: str | None,
) -> dict:
    """Store snippet events into the website's automatic dataset.

    Checks, in order: key exists and is active (401), website is
    verified (403), the organization's plan is level 2+ (403),
    and every present Origin / Referer / page_url host matches
    the website domain or a subdomain (403). Activities are
    normalised with the same ``normalize_activity`` as CSV
    import; ``event_id`` duplicates (already stored for this
    website, or repeated in the batch) are counted, not stored.
    """
    if not plain_key:
        raise HTTPException(status_code=401, detail="Missing X-TrustCheckout-Key header")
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
    if website.status != WebsiteStatus.VERIFIED:
        raise HTTPException(
            status_code=403,
            detail="Website is not verified; automatic collection requires a verified website",
        )
    await require_level(db, key.organization_id, FEATURE_LEVELS["tracking"])
    for header_value in (origin, referer):
        if not _host_matches(_url_host(header_value), website.domain):
            raise HTTPException(
                status_code=403,
                detail="Origin/Referer host does not match the website domain",
            )
    for event in events:
        if not _host_matches(_url_host(event.page_url), website.domain):
            raise HTTPException(
                status_code=403,
                detail="page_url host does not match the website domain",
            )

    dataset = await _auto_dataset(db, key.organization_id, website.id)
    if dataset is None:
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
    dataset.total_events += accepted
    key.last_used_at = now
    await db.commit()
    return {"accepted": accepted, "duplicates": duplicates, "dataset_id": str(dataset.id)}


# ---------------------------------------------------------------------------
# Alerts (level 2)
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
    refund_cases = {t.case_id for t in traces if REFUND_COMPLETED in t.activities}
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

    reached = {step: sum(1 for t in traces if step in t.activities) for step in FUNNEL_STEPS}
    for current, following in zip(FUNNEL_STEPS, FUNNEL_STEPS[1:]):
        base = reached[current]
        if base < ALERT_THRESHOLDS["step_dropoff_min_cases"]:
            continue
        drop_rate = 1 - reached[following] / base
        if drop_rate >= ALERT_THRESHOLDS["step_dropoff_rate_min"]:
            candidates.append(
                {
                    "type": "step_dropoff",
                    "severity": "high" if drop_rate >= 0.75 else "medium",
                    "title": (f"{drop_rate:.0%} of cases drop between {current} and {following}"),
                    "detail": {
                        "from_activity": current,
                        "to_activity": following,
                        "cases_reached_from": base,
                        "cases_reached_to": reached[following],
                        "drop_rate": drop_rate,
                        "basis": "cases containing each step (presence, not ordered funnel)",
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
    (level 2). New alerts are stored once per day/type/step
    (dedupe_key) and notified to the org's owners/admins via the
    in-app bell; re-evaluating the same day creates nothing new."""
    website = await website_service.get_website(db, organization_id, website_id)
    await require_level(db, organization_id, FEATURE_LEVELS["alerts"])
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
    await require_level(db, organization_id, FEATURE_LEVELS["alerts"])
    return {
        "alerts": [
            alert_response(a) for a in await _recent_alerts(db, organization_id, website_id)
        ],
        "thresholds": ALERT_THRESHOLDS,
    }


# ---------------------------------------------------------------------------
# Step configuration (level 3)
# ---------------------------------------------------------------------------


async def replace_step_configs(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID, items: list
) -> dict:
    """Replace the standard-step configuration (level 3).
    Activities are normalised like event activities; duplicates
    after normalisation and owners outside the organization are
    422. An omitted ``sort_order`` keeps the submitted order."""
    await website_service.get_website(db, organization_id, website_id)
    await require_level(db, organization_id, FEATURE_LEVELS["step_config"])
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
# Journey segments (level 3)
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
    await require_level(db, organization_id, FEATURE_LEVELS["journey_segments"])
    events = await _website_events(db, organization_id, website_id)
    sessions = sessionize(events, 30)
    completed = sum(1 for s in sessions if s.completed)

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
            done = sum(1 for s in group if s.completed)
            segments.append(
                {
                    "dimension": dimension,
                    "value": value,
                    "sessions": len(group),
                    "completed_sessions": done,
                    "conversion_rate": done / len(group) if group else None,
                }
            )

    dropped = [s for s in sessions if not s.completed]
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
            "Sessions use a 30-minute inactivity gap. Dropped-session "
            "timelines replay the stored events in order; this is not "
            "a video or screen recording. Segments only include "
            "dimensions present in event attributes."
        ),
    }


# ---------------------------------------------------------------------------
# Simulation (level 3)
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
    await require_level(db, organization_id, FEATURE_LEVELS["simulation"])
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
    estimated_saved = wait_saved + repeat_saved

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
# Remediation (level 4)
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
    from an alert / current insight (level 4).

    Source: the given alert, else the most recent open alert,
    else the biggest bottleneck transition. The assignee is the
    step-config owner for the affected step when configured (and
    still a member). Dedupe is by ``source_key`` against open
    recommendations. The task starts ``approved`` — a manager
    triggering level-4 remediation is the approval — and the
    assignee is notified by bell here; the API layer sends the
    assignment email after commit (best effort, as elsewhere).
    """
    website = await website_service.get_website(db, organization_id, website_id)
    await require_level(db, organization_id, FEATURE_LEVELS["remediation"])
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
            note="Created by Process Mining premium remediation (level 4)",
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
# Dark-pattern impact (level 4)
# ---------------------------------------------------------------------------


def _revenue_value(attributes: dict) -> float | None:
    for key in REVENUE_ATTRIBUTE_KEYS:
        value = (attributes or {}).get(key)
        if value is None:
            continue
        try:
            return float(str(value).replace(",", ""))
        except (TypeError, ValueError):
            continue
    return None


async def dark_pattern_impact(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID
) -> dict:
    """Confirmed findings joined to the process step their page
    URL points at (level 4): cases reaching that step, cases
    dropping after it (reached the step, never completed the
    order), and an estimated revenue at risk.

    Average order value comes ONLY from ``revenue`` / ``amount`` /
    ``value`` attributes on Order Completed events; with no such
    data it — and the revenue estimate — is ``null``. This is
    co-location of a confirmed finding with a step, never proof
    the pattern caused the drop-off."""
    await website_service.get_website(db, organization_id, website_id)
    await require_level(db, organization_id, FEATURE_LEVELS["dark_pattern_impact"])
    events = await _website_events(db, organization_id, website_id)
    traces = build_traces(events, None)

    revenue_values = [
        value
        for event in events
        if event.activity == ORDER_COMPLETED
        for value in [_revenue_value(event.attributes or {})]
        if value is not None
    ]
    average_order_value = statistics.mean(revenue_values) if revenue_values else None

    findings = list(
        (
            await db.execute(
                select(Finding)
                .join(DetectionRun, Finding.detection_run_id == DetectionRun.id)
                .where(
                    Finding.organization_id == organization_id,
                    DetectionRun.website_id == website_id,
                    Finding.status == FindingStatus.CONFIRMED,
                )
            )
        ).scalars()
    )
    links = dark_pattern_links(findings, {"by_total_wait": []}, {"skipped_steps": []})
    step_by_finding = {link["finding_id"]: link["matched_step"] for link in links}

    items: list[dict] = []
    for finding in findings:
        step = step_by_finding.get(str(finding.id))
        if step is None:
            reached = 0
            dropped = 0
        else:
            reached_traces = [t for t in traces if step in t.activities]
            reached = len(reached_traces)
            dropped = sum(1 for t in reached_traces if ORDER_COMPLETED not in t.activities)
        items.append(
            {
                "finding_id": str(finding.id),
                "title": finding.title,
                "category": finding.category.value,
                "severity": finding.severity.value,
                "page_url": finding.page_url,
                "matched_step": step,
                "cases_reached_step": reached,
                "cases_dropped_after_step": dropped,
                "drop_rate_after_step": dropped / reached if reached else None,
                "average_order_value": average_order_value,
                "revenue_at_risk_estimate": (
                    dropped * average_order_value if average_order_value is not None else None
                ),
            }
        )
    items.sort(key=lambda i: (-i["cases_dropped_after_step"], i["title"]))
    return {
        "organization_id": str(organization_id),
        "website_id": str(website_id),
        "average_order_value": average_order_value,
        "completed_cases_with_revenue": len(revenue_values),
        "items": items,
        "is_estimate": True,
        "note": (
            "Estimate only: a confirmed finding is co-located with the "
            "step its page URL points at; this does not prove the "
            "pattern caused the drop-off. Revenue at risk = cases "
            "dropping after the step × average order value from "
            "revenue/amount/value attributes on Order Completed "
            "events; null when no such revenue data exists."
        ),
    }

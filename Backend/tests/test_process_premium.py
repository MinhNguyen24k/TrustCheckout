"""Process Mining premium features (batch 26.44).

The premium switch gates only the NEW features (on = all of
them, off = none); the existing mining views working with
premium off is pinned in test_process_mining.py. Numbers asserted
here come from events seeded/ingested in the test itself.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from tests.conftest import (
    authed_org,
    create_website,
    login,
    register_verified,
    set_free_plan_process_mining_premium,
    unique_email,
)

BASE_TIME = datetime(2026, 11, 2, 10, 0, tzinfo=UTC)


def _setup(client, tmp_path, premium_enabled=True, verified=True):
    set_free_plan_process_mining_premium(tmp_path, premium_enabled)
    _, org, owner_email = authed_org(client)
    website = create_website(client, org["id"])["website"]
    if verified:
        _mark_verified(tmp_path, website["id"])
    return org, website, owner_email


def _base(org, website) -> str:
    return f"/api/v1/organizations/{org['id']}/websites/{website['id']}/process-mining/premium"


def _db(tmp_path) -> Session:
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    return Session(engine)


def _mark_verified(tmp_path, website_id: str) -> None:
    from app.models.website import Website, WebsiteStatus

    with _db(tmp_path) as session:
        website = session.get(Website, uuid.UUID(website_id))
        website.status = WebsiteStatus.VERIFIED
        website.verified_at = datetime.now(UTC)
        session.commit()


def _user_id(tmp_path, email: str) -> str:
    from app.models.identity import User

    with _db(tmp_path) as session:
        return str(session.execute(select(User).where(User.email == email)).scalar_one().id)


def _seed_events(tmp_path, org, website, rows: list[dict]) -> None:
    """Insert events directly (dataset + rows). Each row:
    case_id, activity, minutes offset, optional attributes/page_url."""
    from app.models.data import Dataset, Event

    with _db(tmp_path) as session:
        dataset = Dataset(
            organization_id=uuid.UUID(org["id"]),
            website_id=uuid.UUID(website["id"]),
            name="Seeded",
            source_filename="seeded.csv",
            total_events=len(rows),
        )
        session.add(dataset)
        session.flush()
        for index, row in enumerate(rows):
            session.add(
                Event(
                    organization_id=uuid.UUID(org["id"]),
                    dataset_id=dataset.id,
                    website_id=uuid.UUID(website["id"]),
                    event_id=row.get("event_id", f"seed-{index}"),
                    case_id=row["case_id"],
                    activity=row["activity"],
                    timestamp=BASE_TIME + timedelta(minutes=row.get("minutes", 0)),
                    page_url=row.get("page_url", "https://shop.example.com/x"),
                    attributes=row.get("attributes", {}),
                )
            )
        session.commit()


def _funnel_rows(case: str, steps: list[str], start_minute: int = 0, **kwargs) -> list[dict]:
    return [
        {
            "case_id": case,
            "activity": step,
            "minutes": start_minute + index,
            "attributes": kwargs.get("attributes", {}),
        }
        for index, step in enumerate(steps)
    ]


FULL_FUNNEL = [
    "Product Viewed",
    "Added to Cart",
    "Checkout Started",
    "Payment Initiated",
    "Order Completed",
]


def test_overview_and_premium_switch_gates(client, tmp_path):
    org, website, _ = _setup(client, tmp_path, premium_enabled=False)
    base = _base(org, website)
    overview = client.get(f"{base}/overview")
    assert overview.status_code == 200, overview.text
    body = overview.json()
    assert body["premium_enabled"] is False
    assert body["features"] == {
        "tracking": False,
        "alerts": False,
        "journey_segments": False,
        "step_config": False,
        "simulation": False,
        "remediation": False,
        "dark_pattern_impact": False,
    }
    assert body["website_verified"] is True
    assert body["tracking_key"] == {
        "connection_status": "premium_inactive",
        "key_prefix": None,
        "key_created_at": None,
        "last_received_at": None,
        "last_used_at": None,
        "last_event_at": None,
    }
    assert body["recent_alerts"] == []
    assert body["step_configs"] == []
    assert body["data_status"] == {
        "event_count": 0,
        "case_count": 0,
        "latest_event_at": None,
    }
    # Every premium feature is really blocked while premium is off.
    assert client.post(f"{base}/tracking-key").status_code == 403
    assert client.get(f"{base}/alerts").status_code == 403
    assert client.post(f"{base}/alerts/evaluate").status_code == 403
    assert client.put(f"{base}/step-configs", json={"step_configs": []}).status_code == 403
    assert client.get(f"{base}/journey-segments").status_code == 403
    sim = {"from_activity": "Product Viewed", "to_activity": "Added to Cart"}
    assert client.post(f"{base}/simulation", json=sim).status_code == 403
    assert client.post(f"{base}/remediation", json={}).status_code == 403
    assert client.get(f"{base}/dark-pattern-impact").status_code == 403
    assert client.get(f"{base}/process-comparison").status_code == 403

    # Switching premium on unlocks every premium feature at once.
    set_free_plan_process_mining_premium(tmp_path, True)
    overview = client.get(f"{base}/overview").json()
    assert overview["premium_enabled"] is True
    assert overview["tracking_key"]["connection_status"] == "no_key"
    assert all(overview["features"].values())
    assert client.get(f"{base}/alerts").status_code == 200
    assert client.get(f"{base}/journey-segments").status_code == 200
    assert client.get(f"{base}/dark-pattern-impact").status_code == 200
    assert client.get(f"{base}/process-comparison").status_code == 200

    # A Viewer may read the overview but may not write keys/config
    # or trigger alert evaluation/remediation, even with premium on.
    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    add = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": viewer_email, "role": "viewer"},
    )
    assert add.status_code == 201, add.text
    login(client, viewer_email)
    assert client.get(f"{base}/overview").status_code == 200
    assert client.post(f"{base}/tracking-key").status_code == 403
    assert client.put(f"{base}/step-configs", json={"step_configs": []}).status_code == 403
    assert client.post(f"{base}/alerts/evaluate").status_code == 403
    assert client.post(f"{base}/remediation", json={}).status_code == 403


def _ingest(client, key, events, **headers):
    all_headers = {"X-TrustCheckout-Key": key} if key else {}
    all_headers.update(headers)
    return client.post("/api/v1/tracking/events", json={"events": events}, headers=all_headers)


def test_tracking_key_lifecycle_and_ingest(client, tmp_path):
    org, website, _ = _setup(client, tmp_path, premium_enabled=True)
    base = _base(org, website)
    created = client.post(f"{base}/tracking-key")
    assert created.status_code == 201, created.text
    body = created.json()
    key = body["tracking_key"]
    assert key.startswith("tc_live_")
    assert body["key_prefix"] == key[:16]
    assert body["endpoint"].endswith("/api/v1/tracking/events")
    snippet = body["snippet"]
    assert key in snippet
    assert "window.trustcheckout" in snippet
    assert 'track("page_view"' in snippet
    assert "X-TrustCheckout-Key" in snippet

    overview = client.get(f"{base}/overview").json()
    assert overview["tracking_key"]["key_prefix"] == key[:16]
    # Creating a key is not a website connection yet.
    assert overview["tracking_key"]["connection_status"] == "awaiting_connection"
    assert overview["tracking_key"]["key_created_at"] is not None
    assert overview["tracking_key"]["last_received_at"] is None
    assert key not in str(overview)  # plain key never shown again

    events = [
        {
            "event_id": "t1",
            "case_id": "case-1",
            "activity": "page_view",
            "timestamp": "2026-11-02T10:00:00Z",
            "page_url": "https://shop.example.com/product/1",
            "attributes": {"device": "mobile", "source": "google"},
        },
        {
            "event_id": "t2",
            "case_id": "case-1",
            "activity": "add_to_cart",
            "timestamp": "2026-11-02T10:02:00Z",
            "page_url": "https://www.shop.example.com/cart",
            "attributes": {"device": "mobile"},
        },
    ]
    assert _ingest(client, "tc_live_wrong", events).status_code == 401
    assert _ingest(client, None, events).status_code == 401
    bad_origin = _ingest(client, key, events, Origin="https://evil.example.net")
    assert bad_origin.status_code == 403
    bad_page = _ingest(
        client,
        key,
        [{**events[0], "event_id": "tx", "page_url": "https://other.example.net/x"}],
    )
    assert bad_page.status_code == 403

    accepted = _ingest(client, key, events, Origin="https://shop.example.com")
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["accepted"] == 2
    assert accepted.json()["duplicates"] == 0

    again = _ingest(
        client,
        key,
        [
            *events,
            {
                "event_id": "t3",
                "case_id": "case-1",
                "activity": "checkout_started",
                "timestamp": "2026-11-02T10:05:00Z",
                "page_url": "https://shop.example.com/checkout",
                "attributes": {},
            },
        ],
    )
    assert again.json()["accepted"] == 1
    assert again.json()["duplicates"] == 2

    overview = client.get(f"{base}/overview").json()
    assert overview["tracking_key"]["connection_status"] == "connected"
    assert overview["tracking_key"]["last_received_at"] is not None
    assert overview["tracking_key"]["last_used_at"] is not None
    assert overview["tracking_key"]["last_event_at"] is not None

    # Tracked events feed the existing (ungated) mining views,
    # with activities normalised like CSV import.
    dfg = client.get(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/process-mining/dfg"
    ).json()
    assert dfg["totals"]["total_events"] == 3
    assert {a["activity"] for a in dfg["dfg"]["activities"]} == {
        "Product Viewed",
        "Added to Cart",
        "Checkout Started",
    }

    # Rotate: the old key dies, the new one works.
    rotated = client.post(f"{base}/tracking-key").json()
    assert rotated["tracking_key"] != key
    overview = client.get(f"{base}/overview").json()
    # Old events remain, but the new key has not connected yet.
    assert overview["tracking_key"]["connection_status"] == "awaiting_connection"
    assert overview["tracking_key"]["last_received_at"] is None
    assert overview["tracking_key"]["last_event_at"] is not None
    assert _ingest(client, key, events).status_code == 401
    # Revoke: ingest stops; revoking again is a no-op.
    assert client.delete(f"{base}/tracking-key").json() == {"revoked": True}
    assert _ingest(client, rotated["tracking_key"], events).status_code == 401
    assert client.delete(f"{base}/tracking-key").json() == {"revoked": False}


def test_ingest_unverified_allowed_but_premium_off_blocked(client, tmp_path):
    org, website, _ = _setup(client, tmp_path, premium_enabled=True, verified=False)
    base = _base(org, website)
    assert client.get(f"{base}/overview").json()["website_verified"] is False
    key = client.post(f"{base}/tracking-key").json()["tracking_key"]
    event = {
        "event_id": "u1",
        "case_id": "case-u",
        "activity": "page_view",
        "page_url": "https://shop.example.com/",
        "attributes": {},
    }
    # Ownership verification is not required: the secret key and
    # matching page domain are enough to start collecting.
    assert _ingest(client, key, [event]).status_code == 200
    # Missing page_url cannot prove the event came from the
    # declared domain, so it is rejected.
    no_page = {**event, "event_id": "u2", "page_url": None}
    assert _ingest(client, key, [no_page]).status_code == 403

    set_free_plan_process_mining_premium(tmp_path, False)
    # Premium switched off: ingest is blocked, but the key can
    # still be revoked.
    assert _ingest(client, key, [event]).status_code == 403
    assert client.delete(f"{base}/tracking-key").json() == {"revoked": True}


def test_alerts_evaluate_dedupe_and_notification(client, tmp_path):
    org, website, owner_email = _setup(client, tmp_path, premium_enabled=True)
    base = _base(org, website)
    rows: list[dict] = []
    # 20 cases view a product; 9 reach the cart (55% drop), all 9
    # wait 10h into checkout (bottleneck + SLA breach), 5 complete,
    # 1 of the completed also refunds (20% refund rate).
    for index in range(20):
        case = f"a{index:02d}"
        rows.append({"case_id": case, "activity": "Product Viewed", "minutes": index})
        if index < 9:
            rows.append({"case_id": case, "activity": "Added to Cart", "minutes": index + 1})
            rows.append({"case_id": case, "activity": "Checkout Started", "minutes": index + 601})
            rows.append({"case_id": case, "activity": "Payment Initiated", "minutes": index + 602})
        if index < 5:
            rows.append({"case_id": case, "activity": "Order Completed", "minutes": index + 603})
    rows.append({"case_id": "a00", "activity": "Refund Completed", "minutes": 700})
    # A refund-only record is not a completed order and must not
    # inflate the refund rate.
    rows.append({"case_id": "refund-only", "activity": "Refund Completed", "minutes": 701})
    _seed_events(tmp_path, org, website, rows)

    put = client.put(
        f"{base}/step-configs",
        json={
            "step_configs": [
                {
                    "activity": "checkout_started",
                    "sla_minutes": 60,
                    "cost_per_case": 1000,
                    "owner_user_id": _user_id(tmp_path, owner_email),
                }
            ]
        },
    )
    assert put.status_code == 200, put.text
    assert put.json()["step_configs"][0]["activity"] == "Checkout Started"

    evaluated = client.post(f"{base}/alerts/evaluate")
    assert evaluated.status_code == 200, evaluated.text
    body = evaluated.json()
    created_types = {a["type"] for a in body["created"]}
    assert created_types == {"bottleneck_share", "sla_breach", "refund_rate", "step_dropoff"}
    assert body["thresholds"]["bottleneck_share_min"] == 0.30
    by_type = {a["type"]: a for a in body["created"]}
    assert by_type["bottleneck_share"]["detail"]["share_of_total_wait"] >= 0.30
    assert by_type["sla_breach"]["detail"]["sla_minutes"] == 60
    assert by_type["sla_breach"]["detail"]["median_wait_minutes"] == pytest.approx(600)
    assert by_type["refund_rate"]["detail"]["refund_rate"] == pytest.approx(0.2)
    assert by_type["step_dropoff"]["detail"]["drop_rate"] == pytest.approx(0.55)

    # Same day re-evaluation dedupes: nothing new, no new alerts.
    again = client.post(f"{base}/alerts/evaluate").json()
    assert again["created"] == []
    assert len(again["alerts"]) == len(body["alerts"]) == 4
    listed = client.get(f"{base}/alerts").json()
    assert len(listed["alerts"]) == 4

    notes = client.get("/api/v1/notifications").json()
    alert_notes = [n for n in notes["items"] if n["type"] == "process_alert"]
    assert len(alert_notes) == 4


def test_step_config_validation(client, tmp_path):
    org, website, owner_email = _setup(client, tmp_path, premium_enabled=True)
    base = _base(org, website)
    owner_id = _user_id(tmp_path, owner_email)
    put = client.put(
        f"{base}/step-configs",
        json={
            "step_configs": [
                {"activity": "Product Viewed", "sla_minutes": 5},
                {
                    "activity": "Added to Cart",
                    "sla_minutes": 10,
                    "cost_per_case": 500,
                    "owner_user_id": owner_id,
                    "is_standard": True,
                },
            ]
        },
    )
    assert put.status_code == 200, put.text
    configs = put.json()["step_configs"]
    assert [c["activity"] for c in configs] == ["Product Viewed", "Added to Cart"]
    assert [c["sort_order"] for c in configs] == [0, 1]
    assert configs[1]["owner_user_id"] == owner_id
    overview = client.get(f"{base}/overview").json()
    assert len(overview["step_configs"]) == 2

    non_member = client.put(
        f"{base}/step-configs",
        json={"step_configs": [{"activity": "Product Viewed", "owner_user_id": str(uuid.uuid4())}]},
    )
    assert non_member.status_code == 422
    duplicate = client.put(
        f"{base}/step-configs",
        json={
            "step_configs": [
                {"activity": "page_view"},
                {"activity": "Product Viewed"},
            ]
        },
    )
    assert duplicate.status_code == 422
    # Failed replaces leave the previous configuration intact.
    assert len(client.get(f"{base}/overview").json()["step_configs"]) == 2


def test_journey_segments_and_dropped_timeline(client, tmp_path):
    org, website, _ = _setup(client, tmp_path, premium_enabled=True)
    base = _base(org, website)
    rows = []
    rows += _funnel_rows("m1", FULL_FUNNEL, 0, attributes={"device": "mobile", "source": "google"})
    rows += _funnel_rows(
        "m2", ["Product Viewed", "Added to Cart"], 60, attributes={"device": "mobile"}
    )
    rows += _funnel_rows("d1", FULL_FUNNEL, 120, attributes={"device": "desktop"})
    rows += _funnel_rows("d2", ["Product Viewed"], 180, attributes={"device": "desktop"})
    # Post-purchase fulfilment days later must not split m1 into
    # extra journey sessions or list the delivered order as dropped.
    rows += _funnel_rows(
        "m1",
        ["Order Confirmed", "Order Packed", "Order Shipped", "Order Delivered"],
        10_000,
        attributes={"device": "mobile"},
    )
    # A completed order is not dropped even if source data skipped
    # intermediate funnel steps.
    rows += _funnel_rows(
        "m3",
        ["Product Viewed", "Order Completed"],
        240,
        attributes={"device": "mobile"},
    )
    _seed_events(tmp_path, org, website, rows)

    response = client.get(f"{base}/journey-segments")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_sessions"] == 5
    assert body["completed_sessions"] == 3
    assert body["conversion_rate"] == pytest.approx(0.6)
    device = {s["value"]: s for s in body["segments"] if s["dimension"] == "device"}
    assert device["mobile"]["sessions"] == 3
    assert device["mobile"]["completed_sessions"] == 2
    assert device["mobile"]["conversion_rate"] == pytest.approx(2 / 3)
    assert device["desktop"]["conversion_rate"] == pytest.approx(0.5)
    # Dimensions with no attribute data are not invented.
    assert {s["dimension"] for s in body["segments"]} == {"device", "source"}
    dropped = {s["case_id"]: s for s in body["dropped_sessions"]}
    assert set(dropped) == {"m2", "d2"}
    assert dropped["m2"]["last_activity"] == "Added to Cart"
    assert [e["activity"] for e in dropped["m2"]["timeline"]] == [
        "Product Viewed",
        "Added to Cart",
    ]
    assert "video" in body["note"]


def test_simulation_estimate_and_cost_null_without_config(client, tmp_path):
    org, website, _ = _setup(client, tmp_path, premium_enabled=True)
    base = _base(org, website)
    rows = [
        {"case_id": "s1", "activity": "Product Viewed", "minutes": 0},
        {"case_id": "s1", "activity": "Added to Cart", "minutes": 10},
        {"case_id": "s1", "activity": "Added to Cart", "minutes": 20},
        {"case_id": "s1", "activity": "Checkout Started", "minutes": 25},
        {"case_id": "s2", "activity": "Product Viewed", "minutes": 60},
        {"case_id": "s2", "activity": "Added to Cart", "minutes": 90},
    ]
    _seed_events(tmp_path, org, website, rows)
    payload = {
        "from_activity": "Product Viewed",
        "to_activity": "Added to Cart",
        "wait_reduction_percent": 50,
        "remove_repeats": True,
    }
    body = client.post(f"{base}/simulation", json=payload).json()
    # Waits 600s + 1800s = 2400s; 50% reduction saves 1200s; the
    # repeated Added to Cart waited 600s, counted after reduction
    # (300s) so nothing is double-counted.
    assert body["transition_count"] == 2
    assert body["current_total_wait_seconds"] == pytest.approx(2400)
    assert body["current_median_seconds"] == pytest.approx(1200)
    assert body["repeat_extra_occurrences"] == 1
    assert body["estimated_repeat_saved_seconds"] == pytest.approx(300)
    assert body["estimated_saved_seconds"] == pytest.approx(1500)
    assert body["estimated_new_total_wait_seconds"] == pytest.approx(900)
    assert body["is_estimate"] is True
    # No cost configured -> null, never invented.
    assert body["cost_per_case"] is None
    assert body["estimated_cost_saved"] is None

    client.put(
        f"{base}/step-configs",
        json={"step_configs": [{"activity": "Added to Cart", "cost_per_case": 100}]},
    )
    body = client.post(f"{base}/simulation", json=payload).json()
    assert body["cost_per_case"] == 100
    # 100/case * 2 cases * (1500/2400 of wait removed).
    assert body["estimated_cost_saved"] == pytest.approx(125)

    unknown = client.post(
        f"{base}/simulation",
        json={"from_activity": "Order Completed", "to_activity": "Product Viewed"},
    ).json()
    assert unknown["transition_count"] == 0
    assert unknown["estimated_saved_seconds"] == 0
    assert unknown["current_median_seconds"] is None


def test_remediation_creates_assigned_task_once(client, tmp_path):
    org, website, owner_email = _setup(client, tmp_path, premium_enabled=True)
    base = _base(org, website)
    owner_id = _user_id(tmp_path, owner_email)
    rows = []
    for index in range(3):
        case = f"r{index}"
        rows += [
            {"case_id": case, "activity": "Product Viewed", "minutes": index},
            {"case_id": case, "activity": "Added to Cart", "minutes": index + 1},
            {"case_id": case, "activity": "Checkout Started", "minutes": index + 601},
        ]
    _seed_events(tmp_path, org, website, rows)
    client.put(
        f"{base}/step-configs",
        json={"step_configs": [{"activity": "Checkout Started", "owner_user_id": owner_id}]},
    )
    evaluated = client.post(f"{base}/alerts/evaluate").json()
    assert evaluated["created"], evaluated

    created = client.post(f"{base}/remediation", json={"due_in_days": 5})
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["created"] is True
    assert body["status"] == "approved"
    assert body["assignee_id"] == owner_id
    expected_due = (datetime.now(UTC).date() + timedelta(days=5)).isoformat()
    assert body["due_date"] == expected_due

    again = client.post(f"{base}/remediation", json={"due_in_days": 5}).json()
    assert again["created"] is False
    assert again["recommendation_id"] == body["recommendation_id"]

    recommendations = client.get(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/recommendations"
    ).json()
    items = recommendations["items"] if "items" in recommendations else recommendations
    assert any(item["id"] == body["recommendation_id"] for item in items)
    notes = client.get("/api/v1/notifications").json()
    assigned = [n for n in notes["items"] if n["type"] == "recommendation_assigned"]
    assert len(assigned) == 1


def _seed_finding(tmp_path, org, website, status: str, page_url: str) -> str:
    from app.models.findings import (
        DetectionRun,
        DetectionRunStatus,
        Finding,
        FindingStatus,
        PatternCategory,
        Severity,
    )

    with _db(tmp_path) as session:
        run = DetectionRun(
            organization_id=uuid.UUID(org["id"]),
            website_id=uuid.UUID(website["id"]),
            source="browser",
            rules_version="test",
            status=DetectionRunStatus.COMPLETED,
        )
        session.add(run)
        session.flush()
        finding = Finding(
            organization_id=uuid.UUID(org["id"]),
            detection_run_id=run.id,
            page_url=page_url,
            category=PatternCategory.SNEAKING,
            severity=Severity.HIGH,
            rule_id="test-rule",
            rule_name="Test rule",
            title="Hidden fee at checkout",
            explanation="test",
            matched_text="test",
            selector="div",
            confidence=90,
            status=FindingStatus(status),
        )
        session.add(finding)
        session.commit()
        return str(finding.id)


def test_dark_pattern_impact_and_revenue_null(client, tmp_path):
    org, website, _ = _setup(client, tmp_path, premium_enabled=True)
    base = _base(org, website)
    rows = []
    # c1 reaches checkout and completes (revenue 200k); c2 completes
    # without checkout (amount 100k); c3-c5 reach checkout, drop.
    rows += _funnel_rows("c1", FULL_FUNNEL, 0)
    rows[-1]["attributes"] = {"revenue": 200000}
    # Duplicate completion for the same case must not weight its
    # revenue twice in the average order value.
    rows.append(
        {
            "case_id": "c1",
            "activity": "Order Completed",
            "minutes": 10,
            "attributes": {"revenue": 999999},
        }
    )
    rows += [
        {"case_id": "c2", "activity": "Product Viewed", "minutes": 60},
        {
            "case_id": "c2",
            "activity": "Order Completed",
            "minutes": 61,
            "attributes": {"amount": 100000},
        },
    ]
    for index, case in enumerate(("c3", "c4", "c5")):
        rows += _funnel_rows(
            case,
            ["Product Viewed", "Added to Cart", "Checkout Started"],
            120 + index * 60,
        )
    _seed_events(tmp_path, org, website, rows)
    finding_id = _seed_finding(
        tmp_path, org, website, "confirmed", "https://shop.example.com/checkout"
    )
    unreviewed_id = _seed_finding(
        tmp_path, org, website, "unreviewed", "https://shop.example.com/cart"
    )

    body = client.get(f"{base}/dark-pattern-impact").json()
    assert body["average_order_value"] == pytest.approx(150000)
    assert body["completed_cases_with_revenue"] == 2
    assert body["is_estimate"] is True
    assert body["summary"] == {
        "total": 2,
        "unreviewed": 1,
        "confirmed": 1,
        "evaluated": 2,
        "dismissed": 0,
        "false_positive": 0,
        "confirmed_mapped_to_step": 1,
        "confirmed_unmapped_to_step": 0,
        "evaluated_mapped_to_step": 2,
        "evaluated_unmapped_to_step": 0,
    }
    assert len(body["items"]) == 2  # unreviewed included as preliminary
    by_id = {entry["finding_id"]: entry for entry in body["items"]}
    preliminary = by_id[unreviewed_id]
    assert preliminary["status"] == "unreviewed"
    assert preliminary["confidence"] == 90
    assert preliminary["is_preliminary"] is True
    assert preliminary["matched_step"] == "Added to Cart"
    item = by_id[finding_id]
    assert item["status"] == "confirmed"
    assert item["is_preliminary"] is False
    assert item["finding_id"] == finding_id
    assert item["matched_step"] == "Checkout Started"
    assert item["cases_reached_step"] == 4
    assert item["cases_dropped_after_step"] == 3
    assert item["drop_rate_after_step"] == pytest.approx(0.75)
    assert item["revenue_at_risk_estimate"] == pytest.approx(450000)

    # Remove all revenue data: estimates become null, not invented.
    from app.models.data import Event

    with _db(tmp_path) as session:
        for event in session.execute(select(Event)).scalars().all():
            event.attributes = {}
        session.commit()
    body = client.get(f"{base}/dark-pattern-impact").json()
    assert body["average_order_value"] is None
    assert body["completed_cases_with_revenue"] == 0
    by_id = {entry["finding_id"]: entry for entry in body["items"]}
    assert by_id[finding_id]["revenue_at_risk_estimate"] is None
    assert by_id[finding_id]["cases_dropped_after_step"] == 3


def test_dark_pattern_impact_summary_and_demo_url_mapping(client, tmp_path):
    """Batches 26.55/26.57: unreviewed auto-scan findings are
    evaluated preliminarily, dismissed/false-positive findings are
    excluded, and URL mapping uses the page path — the demo hostname
    contains "checkout" but must not map home/product/account pages
    there."""
    org, website, _ = _setup(client, tmp_path, premium_enabled=True)
    base = _base(org, website)
    demo = "https://techshop-demo-trustcheckout.vercel.app"
    unreviewed_id = _seed_finding(
        tmp_path, org, website, "unreviewed", f"{demo}/index.html"
    )
    _seed_finding(tmp_path, org, website, "dismissed", f"{demo}/cart.html")
    _seed_finding(tmp_path, org, website, "false_positive", f"{demo}/checkout.html")
    product_id = _seed_finding(
        tmp_path, org, website, "confirmed", f"{demo}/product.html"
    )
    account_id = _seed_finding(
        tmp_path, org, website, "confirmed", f"{demo}/account.html"
    )

    body = client.get(f"{base}/dark-pattern-impact").json()
    assert body["summary"] == {
        "total": 5,
        "unreviewed": 1,
        "confirmed": 2,
        "evaluated": 3,
        "dismissed": 1,
        "false_positive": 1,
        "confirmed_mapped_to_step": 1,
        "confirmed_unmapped_to_step": 1,
        "evaluated_mapped_to_step": 1,
        "evaluated_unmapped_to_step": 2,
    }
    by_id = {item["finding_id"]: item for item in body["items"]}
    assert set(by_id) == {unreviewed_id, product_id, account_id}
    assert by_id[unreviewed_id]["status"] == "unreviewed"
    assert by_id[unreviewed_id]["is_preliminary"] is True
    assert by_id[unreviewed_id]["matched_step"] is None
    assert by_id[product_id]["matched_step"] == "Product Viewed"
    assert by_id[account_id]["matched_step"] is None
    assert by_id[account_id]["cases_reached_step"] is None
    assert by_id[account_id]["cases_dropped_after_step"] is None
    assert by_id[account_id]["drop_rate_after_step"] is None
    assert by_id[account_id]["revenue_at_risk_estimate"] is None


def test_tracking_ingest_cors_preflight_from_shop_domain(client, tmp_path):
    """The snippet runs on the customer's site: preflight from a
    shop origin is answered and the ingest response carries
    Access-Control-Allow-Origin, while other paths keep the
    frontend-only CORS policy."""
    org, website, _ = _setup(client, tmp_path, premium_enabled=True)
    key = client.post(f"{_base(org, website)}/tracking-key").json()["tracking_key"]
    preflight = client.options(
        "/api/v1/tracking/events",
        headers={
            "Origin": "https://shop.example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-trustcheckout-key",
        },
    )
    assert preflight.status_code == 204
    assert preflight.headers["access-control-allow-origin"] == "https://shop.example.com"
    assert "x-trustcheckout-key" in preflight.headers["access-control-allow-headers"].lower()
    response = _ingest(
        client,
        key,
        [
            {
                "event_id": "cors-1",
                "case_id": "case-cors",
                "activity": "page_view",
                "page_url": "https://shop.example.com/",
                "attributes": {},
            }
        ],
        Origin="https://shop.example.com",
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://shop.example.com"


def test_tracking_snapshot_auto_scans_dark_patterns(client, tmp_path):
    """Batch 26.53: one connection collects events AND scans the
    page snapshot — no extension needed for the customer's own
    website. Findings dedupe across re-scans and a reviewed
    status is never reset; a bad snapshot never rejects events."""
    from app.models.findings import DetectionRun, Finding, FindingStatus

    org, website, _ = _setup(client, tmp_path, premium_enabled=True)
    base = _base(org, website)
    created = client.post(f"{base}/tracking-key").json()
    key = created["tracking_key"]
    assert "page_snapshot" in created["snippet"]
    assert "scanPage" in created["snippet"]

    page_url = "https://shop.example.com/product/1"
    html = (
        "<html><head><title>Tai nghe Pro X</title>"
        "<script>var x = 'Chỉ còn 2 sản phẩm';</script></head><body>"
        f"<p>Chỉ còn 3 sản phẩm trong kho! {key}</p>"
        '<input type="text" value="secret-value">'
        "</body></html>"
    )
    snapshot = {"page_url": page_url, "title": "Tai nghe Pro X", "html": html}
    event = {
        "event_id": "snap-1",
        "case_id": "case-snap",
        "activity": "page_view",
        "page_url": page_url,
        "attributes": {},
    }
    response = client.post(
        "/api/v1/tracking/events",
        json={"events": [event], "page_snapshot": snapshot},
        headers={"X-TrustCheckout-Key": key, "Origin": "https://shop.example.com"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["accepted"] == 1
    scan = body["dark_pattern_scan"]
    assert scan["error"] is None
    assert scan["findings_created"] >= 1
    assert scan["findings_existing"] == 0

    with _db(tmp_path) as session:
        findings = session.execute(select(Finding)).scalars().all()
        runs = session.execute(select(DetectionRun)).scalars().all()
        assert findings and all(f.status == FindingStatus.UNREVIEWED for f in findings)
        assert all(f.page_url == page_url for f in findings)
        assert all(key not in f.matched_text for f in findings)
        assert all("secret-value" not in f.matched_text for f in findings)
        assert len(runs) == 1 and runs[0].source == "tracking"
        finding_count = len(findings)
        # Simulate a human confirming one finding.
        findings[0].status = FindingStatus.CONFIRMED
        session.commit()

    # Snapshot-only re-scan: no new event, no duplicate finding,
    # and the confirmed status survives.
    again = client.post(
        "/api/v1/tracking/events",
        json={"events": [], "page_snapshot": snapshot},
        headers={"X-TrustCheckout-Key": key, "Origin": "https://shop.example.com"},
    )
    assert again.status_code == 200, again.text
    again_body = again.json()
    assert again_body["accepted"] == 0
    assert again_body["dataset_id"] is None
    assert again_body["dark_pattern_scan"]["findings_created"] == 0
    assert again_body["dark_pattern_scan"]["findings_existing"] >= 1
    with _db(tmp_path) as session:
        findings = session.execute(select(Finding)).scalars().all()
        assert len(findings) == finding_count
        assert any(f.status == FindingStatus.CONFIRMED for f in findings)
        assert len(session.execute(select(DetectionRun)).scalars().all()) == 1

    # Off-domain snapshot: events still land, scan reports error.
    bad = client.post(
        "/api/v1/tracking/events",
        json={
            "events": [{**event, "event_id": "snap-2"}],
            "page_snapshot": {**snapshot, "page_url": "https://other.example.net/x"},
        },
        headers={"X-TrustCheckout-Key": key, "Origin": "https://shop.example.com"},
    )
    assert bad.status_code == 200, bad.text
    assert bad.json()["accepted"] == 1
    assert bad.json()["dark_pattern_scan"]["error"]

    # Nothing to ingest at all, and premium-off snapshot, fail.
    empty = client.post(
        "/api/v1/tracking/events", json={}, headers={"X-TrustCheckout-Key": key}
    )
    assert empty.status_code == 422
    set_free_plan_process_mining_premium(tmp_path, False)
    blocked = client.post(
        "/api/v1/tracking/events",
        json={"events": [], "page_snapshot": snapshot},
        headers={"X-TrustCheckout-Key": key, "Origin": "https://shop.example.com"},
    )
    assert blocked.status_code == 403


def _put_step_configs(client, base, configs):
    response = client.put(f"{base}/step-configs", json={"step_configs": configs})
    assert response.status_code == 200, response.text
    return response.json()


def test_process_comparison_standard_vs_actual(client, tmp_path):
    """Batch 26.59: one comparison covering skipped, unexpected,
    backward/repeat, SLA, bottleneck and grouped dark-pattern
    issues, with the 20% scenario impact."""
    org, website, owner_email = _setup(client, tmp_path, premium_enabled=True)
    base = _base(org, website)
    owner_id = _user_id(tmp_path, owner_email)
    _put_step_configs(
        client,
        base,
        [
            {"activity": "Product Viewed", "sort_order": 0},
            {"activity": "Added to Cart", "sort_order": 1},
            {
                "activity": "Checkout Started",
                "sort_order": 2,
                "sla_minutes": 5,
                "cost_per_case": 100,
                "owner_user_id": owner_id,
            },
            {"activity": "Payment Initiated", "sort_order": 3},
            {"activity": "Order Completed", "sort_order": 4},
            # Not standard: excluded from standard_steps, and its
            # owner must not leak into the unexpected-step issue.
            {
                "activity": "Promo Banner",
                "sort_order": 99,
                "is_standard": False,
                "owner_user_id": owner_id,
            },
        ],
    )
    rows = [
        # c1: full funnel, 60-minute wait into checkout, revenue 200k.
        {"case_id": "c1", "activity": "Product Viewed", "minutes": 0},
        {"case_id": "c1", "activity": "Added to Cart", "minutes": 1},
        {"case_id": "c1", "activity": "Checkout Started", "minutes": 61},
        {"case_id": "c1", "activity": "Payment Initiated", "minutes": 62},
        {
            "case_id": "c1",
            "activity": "Order Completed",
            "minutes": 63,
            "attributes": {"revenue": 200000},
        },
        # c2: skips Added to Cart, completes, revenue 100k.
        {"case_id": "c2", "activity": "Product Viewed", "minutes": 100},
        {"case_id": "c2", "activity": "Checkout Started", "minutes": 110},
        {"case_id": "c2", "activity": "Payment Initiated", "minutes": 111},
        {
            "case_id": "c2",
            "activity": "Order Completed",
            "minutes": 112,
            "attributes": {"amount": 100000},
        },
        # c3: unexpected Promo Banner, backtracks Checkout -> Cart,
        # repeats Checkout, ends there without completing.
        {"case_id": "c3", "activity": "Product Viewed", "minutes": 200},
        {"case_id": "c3", "activity": "Added to Cart", "minutes": 201},
        {"case_id": "c3", "activity": "Promo Banner", "minutes": 202},
        {"case_id": "c3", "activity": "Checkout Started", "minutes": 212},
        {"case_id": "c3", "activity": "Added to Cart", "minutes": 213},
        {"case_id": "c3", "activity": "Checkout Started", "minutes": 223},
        # c4: reaches checkout and ends there.
        {"case_id": "c4", "activity": "Product Viewed", "minutes": 300},
        {"case_id": "c4", "activity": "Added to Cart", "minutes": 301},
        {"case_id": "c4", "activity": "Checkout Started", "minutes": 311},
    ]
    _seed_events(tmp_path, org, website, rows)
    # Two evaluated findings at checkout (grouped, revenue counted
    # once), one unmapped, dismissed/false-positive excluded.
    _seed_finding(tmp_path, org, website, "confirmed", "https://shop.example.com/checkout")
    _seed_finding(tmp_path, org, website, "unreviewed", "https://shop.example.com/checkout")
    _seed_finding(tmp_path, org, website, "dismissed", "https://shop.example.com/checkout")
    _seed_finding(tmp_path, org, website, "false_positive", "https://shop.example.com/cart")
    _seed_finding(tmp_path, org, website, "unreviewed", "https://shop.example.com/account")

    response = client.get(f"{base}/process-comparison")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["organization_id"] == org["id"]
    assert body["website_id"] == website["id"]
    assert body["has_standard_process"] is True
    assert body["has_event_data"] is True
    assert body["case_count"] == 4
    assert body["event_count"] == 18
    assert body["average_order_value"] == pytest.approx(150000)
    assert body["completed_cases_with_revenue"] == 2
    assert [s["activity"] for s in body["standard_steps"]] == FULL_FUNNEL
    assert body["standard_steps"][2]["owner_user_id"] == owner_id

    actual = {s["activity"]: s for s in body["actual_steps"]}
    assert [s["activity"] for s in body["actual_steps"]] == FULL_FUNNEL + ["Promo Banner"]
    checkout = actual["Checkout Started"]
    assert checkout["event_count"] == 5
    assert checkout["cases_reached"] == 4
    assert checkout["cases_dropped_after"] == 2
    assert checkout["drop_rate_after"] == pytest.approx(0.5)
    assert checkout["median_wait_into_seconds"] == pytest.approx(600)
    assert checkout["total_wait_into_seconds"] == pytest.approx(6000)
    assert checkout["is_standard"] is True
    assert checkout["standard_order"] == 2
    assert actual["Product Viewed"]["median_wait_into_seconds"] is None
    assert actual["Product Viewed"]["total_wait_into_seconds"] == 0
    assert actual["Order Completed"]["cases_dropped_after"] == 0
    assert actual["Promo Banner"]["is_standard"] is False
    assert actual["Promo Banner"]["standard_order"] is None

    transitions = {
        (t["from_activity"], t["to_activity"]): t for t in body["transitions"]
    }
    cart_checkout = transitions[("Added to Cart", "Checkout Started")]
    assert cart_checkout["count"] == 3
    assert cart_checkout["total_wait_seconds"] == pytest.approx(4800)
    assert cart_checkout["share_of_total_wait"] == pytest.approx(4800 / 6540)
    assert cart_checkout["is_standard_transition"] is True
    assert cart_checkout["is_backward"] is False
    assert cart_checkout["is_repeat"] is True  # c3 repeats checkout
    backtrack = transitions[("Checkout Started", "Added to Cart")]
    assert backtrack["is_backward"] is True
    assert backtrack["is_repeat"] is True
    assert backtrack["is_standard_transition"] is False
    assert transitions[("Product Viewed", "Checkout Started")]["is_standard_transition"] is False

    assert body["summary"] == {
        "standard_step_count": 5,
        "actual_step_count": 6,
        "skipped_standard_cases": 1,
        "skipped_standard_rate": pytest.approx(0.25),
        "unexpected_step_count": 1,
        "backward_transition_count": 1,
        "repeat_transition_count": 2,
        "sla_breach_step_count": 1,
        "issue_count": 8,
        "highest_priority_issue_type": body["issues"][0]["type"],
    }

    issues = body["issues"]
    assert [i["priority_score"] for i in issues] == sorted(
        (i["priority_score"] for i in issues), reverse=True
    )
    for issue in issues:
        assert issue["severity"] == issue["priority_label"]
        assert 0 <= issue["priority_score"] <= 100
        assert issue["predicted_impact"]["scenario_reduction_rate"] == pytest.approx(0.2)
        assert issue["predicted_impact"]["assumption_code"] == "reduce_issue_20_percent"
    by_id = {i["id"]: i for i in issues}
    assert set(by_id) == {
        "skipped_standard_step:Added to Cart",
        "unexpected_step:Promo Banner",
        "backward_or_repeat:Checkout Started->Added to Cart",
        "backward_or_repeat:Added to Cart->Checkout Started",
        "sla_breach:Checkout Started",
        "bottleneck:Added to Cart->Checkout Started",
        "dark_pattern_drop:Checkout Started",
        "dark_pattern_unmapped:unmapped",
    }

    skipped = by_id["skipped_standard_step:Added to Cart"]
    assert skipped["evidence"]["affected_cases"] == 1
    assert skipped["evidence"]["denominator_cases"] == 4
    assert skipped["evidence"]["affected_rate"] == pytest.approx(0.25)
    assert skipped["evidence"]["cases_dropped_after"] == 0  # c2 completed
    assert skipped["predicted_impact"]["estimated_recovered_cases"] == pytest.approx(0)
    assert skipped["predicted_impact"]["estimated_saved_seconds"] is None
    assert skipped["predicted_impact"]["estimated_cost_saved"] is None

    unexpected = by_id["unexpected_step:Promo Banner"]
    assert unexpected["owner_user_id"] is None
    assert unexpected["evidence"]["cases_reached"] == 1
    assert unexpected["evidence"]["cases_dropped_after"] == 0

    repeat = by_id["backward_or_repeat:Added to Cart->Checkout Started"]
    # Qualifying occurrences only, not all 3 transitions.
    assert repeat["evidence"]["transition_count"] == 1
    assert repeat["evidence"]["total_wait_seconds"] == pytest.approx(600)
    assert repeat["predicted_impact"]["estimated_saved_seconds"] == pytest.approx(120)
    assert repeat["predicted_impact"]["estimated_cost_saved"] == pytest.approx(20)
    assert repeat["owner_user_id"] == owner_id
    backward = by_id["backward_or_repeat:Checkout Started->Added to Cart"]
    assert backward["predicted_impact"]["estimated_cost_saved"] is None  # no cost on cart

    sla = by_id["sla_breach:Checkout Started"]
    assert sla["evidence"]["sla_minutes"] == pytest.approx(5)
    assert sla["evidence"]["median_wait_minutes"] == pytest.approx(10)
    assert sla["evidence"]["breach_cases"] == 4
    assert sla["evidence"]["breach_rate"] == pytest.approx(1)
    assert sla["predicted_impact"]["estimated_saved_seconds"] == pytest.approx(1200)
    assert sla["predicted_impact"]["estimated_cost_saved"] == pytest.approx(80)
    assert sla["owner_user_id"] == owner_id

    bottleneck = by_id["bottleneck:Added to Cart->Checkout Started"]
    assert bottleneck["evidence"]["share_of_total_wait"] == pytest.approx(4800 / 6540)
    assert bottleneck["predicted_impact"]["estimated_saved_seconds"] == pytest.approx(960)
    assert bottleneck["predicted_impact"]["estimated_cost_saved"] == pytest.approx(60)

    dark = by_id["dark_pattern_drop:Checkout Started"]
    assert dark["finding_count"] == 2
    assert dark["preliminary_finding_count"] == 1
    assert dark["confirmed_finding_count"] == 1
    assert dark["evidence"]["cases_reached"] == 4
    assert dark["evidence"]["cases_dropped_after"] == 2
    # Revenue at risk counted once per step, not per finding.
    assert dark["evidence"]["revenue_at_risk_estimate"] == pytest.approx(300000)
    assert dark["predicted_impact"]["estimated_recovered_cases"] == pytest.approx(0.4)
    assert dark["predicted_impact"]["estimated_recovered_revenue"] == pytest.approx(60000)
    assert dark["predicted_impact"]["estimated_saved_seconds"] is None
    assert dark["owner_user_id"] == owner_id

    unmapped = by_id["dark_pattern_unmapped:unmapped"]
    assert unmapped["activity"] is None
    assert unmapped["finding_count"] == 1
    assert unmapped["preliminary_finding_count"] == 1
    assert unmapped["predicted_impact"]["estimated_recovered_cases"] is None
    assert unmapped["predicted_impact"]["estimated_recovered_revenue"] is None
    assert "map_dark_pattern_step" in unmapped["recommended_actions"]


def test_process_comparison_without_standard_process(client, tmp_path):
    """No standard process: nothing is labelled unexpected and no
    skipped/backward/SLA issue is raised, but bottleneck and
    dark-pattern issues still show; missing revenue/cost inputs
    keep predicted money null."""
    org, website, _ = _setup(client, tmp_path, premium_enabled=True)
    base = _base(org, website)
    rows = []
    for index, case in enumerate(("c1", "c2")):
        start = index * 100
        rows += [
            {"case_id": case, "activity": "Product Viewed", "minutes": start},
            {"case_id": case, "activity": "Added to Cart", "minutes": start + 50},
            {"case_id": case, "activity": "Checkout Started", "minutes": start + 51},
        ]
    _seed_events(tmp_path, org, website, rows)
    _seed_finding(tmp_path, org, website, "unreviewed", "https://shop.example.com/checkout")

    body = client.get(f"{base}/process-comparison").json()
    assert body["has_standard_process"] is False
    assert body["has_event_data"] is True
    assert body["standard_steps"] == []
    assert body["average_order_value"] is None
    assert all(s["is_standard"] is False for s in body["actual_steps"])
    assert all(s["standard_order"] is None for s in body["actual_steps"])
    assert body["summary"]["unexpected_step_count"] == 0
    assert body["summary"]["skipped_standard_cases"] == 0
    assert body["summary"]["skipped_standard_rate"] is None
    assert body["summary"]["sla_breach_step_count"] == 0
    assert body["summary"]["backward_transition_count"] == 0

    types = {i["type"] for i in body["issues"]}
    assert types == {"bottleneck", "dark_pattern_drop"}
    by_type = {i["type"]: i for i in body["issues"]}
    bottleneck = by_type["bottleneck"]
    assert bottleneck["from_activity"] == "Product Viewed"
    assert bottleneck["predicted_impact"]["estimated_saved_seconds"] == pytest.approx(1200)
    assert bottleneck["predicted_impact"]["estimated_cost_saved"] is None
    dark = by_type["dark_pattern_drop"]
    assert dark["preliminary_finding_count"] == 1
    assert dark["evidence"]["cases_dropped_after"] == 2
    assert dark["evidence"]["revenue_at_risk_estimate"] is None
    assert dark["predicted_impact"]["estimated_recovered_cases"] == pytest.approx(0.4)
    assert dark["predicted_impact"]["estimated_recovered_revenue"] is None


def test_process_comparison_standard_without_events(client, tmp_path):
    """Declared standard process but no events: honest empty
    actual side, null rates/AOV, no issues."""
    org, website, _ = _setup(client, tmp_path, premium_enabled=True)
    base = _base(org, website)
    _put_step_configs(
        client,
        base,
        [
            {"activity": "Product Viewed", "sort_order": 0},
            {"activity": "Checkout Started", "sort_order": 1, "sla_minutes": 5},
        ],
    )

    body = client.get(f"{base}/process-comparison").json()
    assert body["has_standard_process"] is True
    assert body["has_event_data"] is False
    assert body["case_count"] == 0
    assert body["event_count"] == 0
    assert body["average_order_value"] is None
    assert body["completed_cases_with_revenue"] == 0
    assert len(body["standard_steps"]) == 2
    assert body["actual_steps"] == []
    assert body["transitions"] == []
    assert body["issues"] == []
    assert body["summary"] == {
        "standard_step_count": 2,
        "actual_step_count": 0,
        "skipped_standard_cases": 0,
        "skipped_standard_rate": None,
        "unexpected_step_count": 0,
        "backward_transition_count": 0,
        "repeat_transition_count": 0,
        "sla_breach_step_count": 0,
        "issue_count": 0,
        "highest_priority_issue_type": None,
    }
    assert body["note"]

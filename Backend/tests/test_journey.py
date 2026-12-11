"""Customer Journey Analytics API tests (Phase 7, Workflow 6).

The funnel is computed from a real CSV import (upload → preview →
confirm, Phase 4) and the exact counts/rates/times are asserted — no
demo numbers. The 10-case fixture below is the same funnel the
pure-function tests pin: reached 10 → 8 → 6 → 4 → 2.
"""

from __future__ import annotations

from tests.conftest import (
    authed_org,
    buy_plan,
    create_org,
    create_website,
    enable_sepay,
    login,
    login_as,
    register_verified,
    unique_email,
)

MAPPING = {
    "event_id": "event_id",
    "session_id": "case_id",
    "event_type": "activity",
    "timestamp": "timestamp",
    "page_url": "page_url",
}

HEADER = "event_id,session_id,event_type,timestamp,page_url\n"


def _rows_to_csv(rows: list[tuple[str, str, str, str]]) -> bytes:
    lines = [HEADER]
    for event_id, case, activity, ts in rows:
        lines.append(f"{event_id},{case},{activity},{ts},https://shop.example.com/x\n")
    return "".join(lines).encode()


def _import_csv(client, org_id, website_id, rows):
    """Upload + preview + confirm. Returns the dataset body."""
    upload = client.post(
        f"/api/v1/organizations/{org_id}/imports",
        data={"website_id": website_id},
        files={"file": ("events.csv", _rows_to_csv(rows), "text/csv")},
    )
    assert upload.status_code == 201, upload.text
    import_id = upload.json()["import_job"]["id"]
    preview = client.post(
        f"/api/v1/organizations/{org_id}/imports/{import_id}/preview",
        json={"mapping": MAPPING},
    )
    assert preview.status_code == 200, preview.text
    confirm = client.post(f"/api/v1/organizations/{org_id}/imports/{import_id}/confirm", json={})
    assert confirm.status_code == 201, confirm.text
    return confirm.json()["dataset"]


def _ten_case_rows() -> list[tuple[str, str, str, str]]:
    plan = {
        "c01": [
            ("Product Viewed", "10:00"),
            ("Added to Cart", "10:02"),
            ("Checkout Started", "10:05"),
            ("Payment Initiated", "10:07"),
            ("Order Completed", "10:10"),
        ],
        "c02": [
            ("Product Viewed", "11:00"),
            ("Added to Cart", "11:01"),
            ("Checkout Started", "11:03"),
            ("Payment Initiated", "11:04"),
        ],
        "c03": [
            ("Product Viewed", "12:00"),
            ("Added to Cart", "12:03"),
            ("Checkout Started", "12:04"),
        ],
        "c04": [("Product Viewed", "13:00"), ("Added to Cart", "13:05")],
        "c05": [("Product Viewed", "14:00")],
        "c06": [
            ("Product Viewed", "15:00"),
            ("Added to Cart", "15:02"),
            ("Checkout Started", "15:05"),
            ("Payment Initiated", "15:07"),
            ("Order Completed", "15:08"),
        ],
        "c07": [
            ("Product Viewed", "16:00"),
            ("Added to Cart", "16:01"),
            ("Checkout Started", "16:03"),
        ],
        "c08": [("Product Viewed", "17:00"), ("Added to Cart", "17:04")],
        "c09": [("Product Viewed", "18:00")],
        "c10": [
            ("Product Viewed", "19:00"),
            ("Added to Cart", "19:03"),
            ("Checkout Started", "19:04"),
            ("Payment Initiated", "19:05"),
        ],
    }
    rows: list[tuple[str, str, str, str]] = []
    for case, steps in plan.items():
        for i, (activity, hm) in enumerate(steps):
            rows.append((f"{case}-{i}", case, activity, f"2026-11-02T{hm}:00Z"))
    return rows


def _funnel(client, org_id, website_id, **params):
    return client.get(
        f"/api/v1/organizations/{org_id}/websites/{website_id}/journey/funnel",
        params=params,
    )


def _setup_ten_cases(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    dataset = _import_csv(client, org["id"], website["id"], _ten_case_rows())
    return org, website, dataset


def test_funnel_exact_counts_rates_times_and_abandonment(client):
    org, website, _ = _setup_ten_cases(client)
    response = _funnel(client, org["id"], website["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["totals"] == {
        "total_events": 30,
        "total_cases": 10,
        "total_sessions": 10,
        "completed_sessions": 2,
    }
    assert body["funnel_definition"]["steps"] == [
        "Product Viewed",
        "Added to Cart",
        "Checkout Started",
        "Payment Initiated",
        "Order Completed",
    ]
    assert body["scope"]["session_timeout_minutes"] == 30
    assert [s["sessions_reached"] for s in body["funnel"]] == [10, 8, 6, 4, 2]
    assert body["funnel"][1]["conversion_from_previous"] == 0.8
    assert body["funnel"][2]["conversion_from_previous"] == 0.75
    assert body["funnel"][3]["conversion_from_previous"] == 4 / 6
    assert body["funnel"][4]["conversion_from_previous"] == 0.5
    assert body["funnel"][4]["overall_conversion"] == 0.2
    assert [s["dropoff_sessions"] for s in body["funnel"][1:]] == [2, 2, 2, 2]
    assert [t["median_seconds"] for t in body["time_between_steps"]] == [
        150.0,
        120.0,
        90.0,
        120.0,
    ]
    assert body["durations"]["median_session_duration_seconds"] == 270.0
    assert body["durations"]["median_checkout_duration_seconds"] == 240.0
    assert body["abandonment"]["top_abandonment_step"] == "Added to Cart"
    assert body["activity_counts"]["Product Viewed"] == {"sessions": 10, "events": 10}
    assert body["activity_counts"]["Order Completed"] == {"sessions": 2, "events": 2}
    # The overview now counts real journey sessions for this org.
    overview = client.get(f"/api/v1/organizations/{org['id']}/overview")
    assert overview.status_code == 200, overview.text
    assert overview.json()["modules"]["customer_journey"] == {
        "status": "available",
        "phase": 7,
        "label": "Customer Journey Analytics is available.",
        "count": 10,
    }


def test_funnel_dataset_scoped_matches_website_scoped(client):
    org, website, dataset = _setup_ten_cases(client)
    by_website = _funnel(client, org["id"], website["id"], dataset_id=dataset["id"])
    by_dataset = client.get(
        f"/api/v1/organizations/{org['id']}/datasets/{dataset['id']}/journey/funnel"
    )
    assert by_website.status_code == 200, by_website.text
    assert by_dataset.status_code == 200, by_dataset.text
    assert by_dataset.json()["funnel"] == by_website.json()["funnel"]
    assert by_dataset.json()["totals"] == by_website.json()["totals"]
    assert by_dataset.json()["dataset_id"] == dataset["id"]


def test_funnel_empty_website_returns_zeros_and_nulls(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    response = _funnel(client, org["id"], website["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["totals"] == {
        "total_events": 0,
        "total_cases": 0,
        "total_sessions": 0,
        "completed_sessions": 0,
    }
    assert [s["sessions_reached"] for s in body["funnel"]] == [0, 0, 0, 0, 0]
    assert all(s["conversion_from_previous"] is None for s in body["funnel"])
    assert all(s["overall_conversion"] is None for s in body["funnel"])
    assert all(t["median_seconds"] is None for t in body["time_between_steps"])
    assert body["abandonment"]["top_abandonment_step"] is None
    assert body["durations"]["median_checkout_duration_seconds"] is None
    assert body["activity_counts"] == {}


def test_funnel_date_range_filters_events(client):
    org, website, _ = _setup_ten_cases(client)
    response = _funnel(
        client,
        org["id"],
        website["id"],
        start="2026-11-02T13:00:00Z",
        end="2026-11-02T15:59:59Z",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    # Only c04 (13:00), c05 (14:00) and c06 (15:00) fall in the range.
    assert body["totals"]["total_events"] == 8
    assert body["totals"]["total_sessions"] == 3
    assert [s["sessions_reached"] for s in body["funnel"]] == [3, 2, 1, 1, 1]


def test_funnel_rejects_inverted_date_range(client):
    org, website, _ = _setup_ten_cases(client)
    response = _funnel(
        client,
        org["id"],
        website["id"],
        start="2026-11-03T00:00:00Z",
        end="2026-11-02T00:00:00Z",
    )
    assert response.status_code == 422, response.text


def test_session_split_on_timeout_and_override(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    rows = [
        ("s-1", "s1", "Product Viewed", "2026-11-02T10:00:00Z"),
        ("s-2", "s1", "Added to Cart", "2026-11-02T10:05:00Z"),
        ("s-3", "s1", "Product Viewed", "2026-11-02T12:00:00Z"),
        ("s-4", "s1", "Added to Cart", "2026-11-02T12:05:00Z"),
        ("s-5", "s1", "Checkout Started", "2026-11-02T12:08:00Z"),
    ]
    _import_csv(client, org["id"], website["id"], rows)
    default = _funnel(client, org["id"], website["id"])
    assert default.status_code == 200, default.text
    assert default.json()["totals"]["total_sessions"] == 2
    assert [s["sessions_reached"] for s in default.json()["funnel"]] == [2, 2, 1, 0, 0]
    wide = _funnel(client, org["id"], website["id"], session_timeout_minutes=180)
    assert wide.status_code == 200, wide.text
    assert wide.json()["totals"]["total_sessions"] == 1
    assert [s["sessions_reached"] for s in wide.json()["funnel"]] == [1, 1, 1, 0, 0]
    sessions = client.get(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/journey/sessions",
        params={"session_timeout_minutes": 180},
    )
    assert sessions.status_code == 200, sessions.text
    assert sessions.json()["total"] == 1


def test_sessions_list_paginated_newest_first(client):
    org, website, _ = _setup_ten_cases(client)
    response = client.get(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/journey/sessions",
        params={"page": 1, "page_size": 3},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 10
    assert body["pages"] == 4
    assert len(body["items"]) == 3
    # Newest session first: c10 started at 19:00, reached 4 steps.
    assert body["items"][0]["case_id"] == "c10"
    assert body["items"][0]["funnel_steps_reached"] == 4
    assert body["items"][0]["completed"] is False
    assert body["items"][0]["activities"] == [
        "Product Viewed",
        "Added to Cart",
        "Checkout Started",
        "Payment Initiated",
    ]
    # The funnel summary travels with the page, so a client does not
    # need a second request to draw the funnel.
    assert [s["sessions_reached"] for s in body["funnel"]["funnel"]] == [10, 8, 6, 4, 2]
    page4 = client.get(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/journey/sessions",
        params={"page": 4, "page_size": 3},
    )
    assert len(page4.json()["items"]) == 1
    assert page4.json()["items"][0]["case_id"] == "c01"
    assert page4.json()["items"][0]["completed"] is True


def test_funnel_jump_straight_to_order_not_counted_in_funnel(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    rows = [
        ("j-1", "j1", "Product Viewed", "2026-11-02T10:00:00Z"),
        ("j-2", "j1", "Order Completed", "2026-11-02T10:05:00Z"),
    ]
    _import_csv(client, org["id"], website["id"], rows)
    body = _funnel(client, org["id"], website["id"]).json()
    assert [s["sessions_reached"] for s in body["funnel"]] == [1, 0, 0, 0, 0]
    assert body["activity_counts"]["Order Completed"] == {"sessions": 1, "events": 1}


def test_funnel_cross_org_and_wrong_scope_is_404(client, monkeypatch):
    _, org, owner_email = authed_org(client)
    # Phase B: the Free plan allows 1 website; this test needs 2.
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "growth")
    website = create_website(client, org["id"])["website"]
    dataset = _import_csv(client, org["id"], website["id"], _ten_case_rows())
    # Another org's user: the org itself is hidden (404, not 403).
    login_as(client, unique_email("other"))
    create_org(client, "Other Corp")
    assert _funnel(client, org["id"], website["id"]).status_code == 404
    assert (
        client.get(
            f"/api/v1/organizations/{org['id']}/datasets/{dataset['id']}/journey/funnel"
        ).status_code
        == 404
    )
    # Back as the owner: a dataset from a *different* website in the
    # same org is 404 when passed as the scope for this website.
    login(client, owner_email)
    other_website = create_website(client, org["id"], "https://other.example.com")["website"]
    other_dataset = _import_csv(
        client,
        org["id"],
        other_website["id"],
        [("o-1", "o1", "Product Viewed", "2026-11-02T10:00:00Z")],
    )
    response = _funnel(client, org["id"], website["id"], dataset_id=other_dataset["id"])
    assert response.status_code == 404, response.text
    response = client.get(
        f"/api/v1/organizations/{org['id']}/datasets/{other_dataset['id']}/journey/funnel"
    )
    assert response.status_code == 200, response.text
    assert response.json()["totals"]["total_sessions"] == 1


def test_funnel_requires_auth_and_viewer_can_read(client):
    _, org, owner_email = authed_org(client)
    website = create_website(client, org["id"])["website"]
    _import_csv(client, org["id"], website["id"], _ten_case_rows())
    client.post("/api/v1/auth/logout")
    assert _funnel(client, org["id"], website["id"]).status_code == 401
    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    login(client, owner_email)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": viewer_email, "role": "viewer"},
    )
    assert response.status_code == 201, response.text
    login(client, viewer_email)
    response = _funnel(client, org["id"], website["id"])
    assert response.status_code == 200, response.text
    assert response.json()["totals"]["total_sessions"] == 10
    sessions = client.get(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/journey/sessions"
    )
    assert sessions.status_code == 200, sessions.text

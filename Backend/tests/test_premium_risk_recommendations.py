"""Batch 26.78: Premium results feed Risk + Recommendations.

Premium organizations get up to 5 Draft recommendations from the top
Thực trạng hiện tại issues plus a supplementary (non-TRS) risk
summary. Free organizations keep exactly the old behaviour.
"""

from __future__ import annotations

from tests.conftest import set_free_plan_process_mining_premium
from tests.test_process_premium import (
    FULL_FUNNEL,
    _base,
    _put_step_configs,
    _seed_events,
    _setup,
    _user_id,
)


def _seed_standard_and_events(client, tmp_path, org, website, owner_email):
    owner_id = _user_id(tmp_path, owner_email)
    _put_step_configs(
        client,
        _base(org, website),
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
        ],
    )
    rows = []
    for index in range(4):
        start = index * 100
        rows += [
            {"case_id": f"c{index}", "activity": "Product Viewed", "minutes": start},
            {"case_id": f"c{index}", "activity": "Added to Cart", "minutes": start + 1},
            # 60-minute wait into checkout breaches the 5-minute SLA.
            {"case_id": f"c{index}", "activity": "Checkout Started", "minutes": start + 61},
            {"case_id": f"c{index}", "activity": "Payment Initiated", "minutes": start + 62},
            {
                "case_id": f"c{index}",
                "activity": "Order Completed",
                "minutes": start + 63,
                "attributes": {"revenue": 200000},
            },
        ]
    _seed_events(tmp_path, org, website, rows)
    return owner_id


def _generate(client, org, website, lang="vi"):
    response = client.post(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}"
        f"/recommendations/generate?lang={lang}"
    )
    assert response.status_code in (200, 201), response.text
    return response.json()


def test_premium_org_gets_premium_recommendations_and_risk_supplement(
    client, tmp_path
):
    org, website, owner_email = _setup(client, tmp_path, premium_enabled=True)
    owner_id = _seed_standard_and_events(client, tmp_path, org, website, owner_email)

    body = _generate(client, org, website)
    premium = body["inputs"]["premium"]
    assert premium["status"] == "included"
    assert premium["created"] >= 1
    assert premium["created"] <= 5
    premium_rows = [
        row for row in body["created"] if row["source_type"] == "premium_issue"
    ]
    assert len(premium_rows) == premium["created"]
    for row in premium_rows:
        assert row["status"] == "draft"
        assert row["bps_score"] is not None
        assert row["title"].startswith("Cao cấp:")
        assert row["evidence"]["premium_issue"]["priority_score"] >= 40
        assert row["evidence"]["scenario_reduction_rate"] == 0.2
    sla_rows = [
        row
        for row in premium_rows
        if row["evidence"]["premium_issue"]["type"] == "sla_breach"
    ]
    assert sla_rows and sla_rows[0]["assignee_id"] == owner_id

    # Re-generation dedupes instead of duplicating premium rows.
    again = _generate(client, org, website)
    assert again["inputs"]["premium"]["created"] == 0
    assert again["inputs"]["premium"]["skipped"] >= 1

    risk = client.post(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/risk/compute",
        json={},
    )
    assert risk.status_code == 201, risk.text
    supplement = risk.json()["premium_supplementary"]
    assert supplement["status"] == "ready"
    assert supplement["included_in_trs"] is False
    assert supplement["sla_breach_step_count"] == 1
    assert supplement["top_issue"] is not None


def test_free_org_unchanged_no_premium_rows_or_supplement(client, tmp_path):
    org, website, owner_email = _setup(client, tmp_path, premium_enabled=True)
    _seed_standard_and_events(client, tmp_path, org, website, owner_email)
    # Downgrade: Premium off. Generation and risk keep working, with
    # no premium layer at all.
    set_free_plan_process_mining_premium(tmp_path, False)

    body = _generate(client, org, website)
    assert body["inputs"]["premium"]["status"] == "not_premium"
    assert body["inputs"]["premium"]["created"] == 0
    assert all(row["source_type"] != "premium_issue" for row in body["created"])

    risk = client.post(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/risk/compute",
        json={},
    )
    assert risk.status_code == 201, risk.text
    assert risk.json()["premium_supplementary"] is None


def test_premium_without_standard_process_notes_and_still_generates(
    client, tmp_path
):
    org, website, _ = _setup(client, tmp_path, premium_enabled=True)
    _seed_events(
        tmp_path,
        org,
        website,
        [
            {"case_id": "c1", "activity": step, "minutes": index}
            for index, step in enumerate(FULL_FUNNEL)
        ],
    )
    body = _generate(client, org, website)
    assert body["inputs"]["premium"]["status"] == "missing_standard"
    assert body["inputs"]["premium"]["created"] == 0

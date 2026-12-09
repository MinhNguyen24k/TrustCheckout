"""Browser-scan quota per plan (batch #23, task 3).

One browser scan = one page. The quota counts ``DetectionRun``
rows with ``source="browser"`` created in the current UTC calendar
month, per organization: Free 5, Starter 20, Growth 100,
Enterprise unlimited (``None``). Over the limit the scan is
rejected with 403 before anything is stored or scanned, so a
rejected request consumes nothing. Browser scans never consume
the monthly audit quota, and audit runs never count here.
"""

from __future__ import annotations

from tests.conftest import (
    authed_org,
    buy_plan,
    create_org,
    create_website,
    login,
    register_verified,
    unique_email,
)

SMALL_HTML = (
    "<html><head><title>Sale</title></head><body>"
    "<p>Only 2 left in stock — order soon!</p>"
    "</body></html>"
)

ENTITLEMENTS = "/api/v1/organizations/{org_id}/billing/entitlements"


def _scan(client, org_id, website_id, url="https://shop.example.com/checkout"):
    return client.post(
        f"/api/v1/organizations/{org_id}/websites/{website_id}/browser-scans",
        json={"url": url, "html": SMALL_HTML, "title": "Checkout"},
    )


def _scan_n(client, org_id, website_id, n):
    for _ in range(n):
        response = _scan(client, org_id, website_id)
        assert response.status_code == 201, response.text


def _entitlements(client, org_id):
    response = client.get(ENTITLEMENTS.format(org_id=org_id))
    assert response.status_code == 200, response.text
    return response.json()


def test_free_plan_browser_scan_quota_enforced_at_five(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]

    _scan_n(client, org["id"], website["id"], 5)
    entitlements = _entitlements(client, org["id"])
    assert entitlements["browser_scans_used_this_month"] == 5
    assert entitlements["browser_scans_limit"] == 5

    # The 6th scan is rejected, naming the plan and the usage.
    response = _scan(client, org["id"], website["id"])
    assert response.status_code == 403, response.text
    assert "Monthly browser scan limit reached for the Free plan (5/5)" in response.text

    # The rejected request consumed nothing: still 5/5, no extra run.
    entitlements = _entitlements(client, org["id"])
    assert entitlements["browser_scans_used_this_month"] == 5
    response = client.get(f"/api/v1/organizations/{org['id']}/findings")
    assert response.status_code == 200, response.text
    assert len(response.json()["items"]) == 5


def test_entitlements_show_browser_scan_usage_without_touching_audit_quota(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]

    entitlements = _entitlements(client, org["id"])
    assert entitlements["browser_scans_used_this_month"] == 0
    assert entitlements["browser_scans_limit"] == 5

    _scan_n(client, org["id"], website["id"], 2)
    entitlements = _entitlements(client, org["id"])
    assert entitlements["browser_scans_used_this_month"] == 2
    assert entitlements["browser_scans_limit"] == 5
    # Batch 26.28: there is no audit quota in entitlements.
    assert "audits_used_this_month" not in entitlements
    assert "audits_limit" not in entitlements


def test_starter_plan_allows_twenty_browser_scans(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    buy_plan(client, org["id"], "starter")

    entitlements = _entitlements(client, org["id"])
    assert entitlements["plan"]["code"] == "starter"
    assert entitlements["browser_scans_limit"] == 20

    _scan_n(client, org["id"], website["id"], 20)
    response = _scan(client, org["id"], website["id"])
    assert response.status_code == 403, response.text
    assert "Monthly browser scan limit reached for the Starter plan (20/20)" in response.text


def test_enterprise_plan_browser_scans_unlimited(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    buy_plan(client, org["id"], "enterprise")

    entitlements = _entitlements(client, org["id"])
    assert entitlements["plan"]["code"] == "enterprise"
    assert entitlements["browser_scans_limit"] is None

    # Past the Free limit of 5: still allowed, no cap in sight.
    _scan_n(client, org["id"], website["id"], 6)
    entitlements = _entitlements(client, org["id"])
    assert entitlements["browser_scans_used_this_month"] == 6
    assert entitlements["browser_scans_limit"] is None


def test_browser_scan_quota_isolated_per_organization(client):
    client, org_a, owner_a = authed_org(client)
    website_a = create_website(client, org_a["id"])["website"]
    _scan_n(client, org_a["id"], website_a["id"], 5)
    assert _scan(client, org_a["id"], website_a["id"]).status_code == 403

    # A second org (a second user — batch #22: one Free user can
    # own only one org) has its own fresh quota: org A's usage
    # does not leak into it.
    owner_b = unique_email("ownerB")
    register_verified(client, owner_b)
    login(client, owner_b)
    org_b = create_org(client, "Second Org")
    website_b = create_website(client, org_b["id"])["website"]

    assert _scan(client, org_b["id"], website_b["id"]).status_code == 201
    entitlements_b = _entitlements(client, org_b["id"])
    assert entitlements_b["browser_scans_used_this_month"] == 1
    assert entitlements_b["browser_scans_limit"] == 5

    # And org A is still capped (log back in as its owner first —
    # org B's owner is not a member of org A).
    login(client, owner_a)
    entitlements_a = _entitlements(client, org_a["id"])
    assert entitlements_a["browser_scans_used_this_month"] == 5

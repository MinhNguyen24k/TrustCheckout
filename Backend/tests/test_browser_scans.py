"""Browser-scan API tests (batch #13).

A browser scan runs the rule engine over HTML the user supplied —
pasted in the app or captured by the Chrome extension from the page
they are viewing in their own browser. It creates a DetectionRun
(source "browser") + Finding rows, but NO AuditJob, so it never
consumes the monthly audit quota. No real browser or network is
needed: the HTML is submitted directly.
"""

from __future__ import annotations

import os
from pathlib import Path

from tests.conftest import (
    authed_org,
    create_org,
    create_website,
    login,
    register_verified,
    unique_email,
)

FIXTURE = Path(__file__).parent / "fixtures" / "dark_pattern_test_page.html"

SMALL_HTML = (
    "<html><head><title>Sale</title></head><body>"
    "<p>Only 2 left in stock — order soon!</p>"
    "</body></html>"
)


def _scan_url(org_id: str, website_id: str) -> str:
    return f"/api/v1/organizations/{org_id}/websites/{website_id}/browser-scans"


def _scan(client, org_id, website_id, url="https://shop.example.com/checkout", html=SMALL_HTML):
    return client.post(
        _scan_url(org_id, website_id),
        json={"url": url, "html": html, "title": "Checkout"},
    )


def test_browser_scan_happy_path_creates_run_and_finding(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]

    response = _scan(client, org["id"], website["id"])
    assert response.status_code == 201, response.text
    body = response.json()

    run = body["run"]
    assert run["source"] == "browser"
    assert run["audit_job_id"] is None
    assert run["status"] == "completed"
    assert run["pages_scanned"] == 1
    assert run["findings_created"] == 1
    assert run["rules_version"] == "7.0"
    assert run["html_path"] is not None
    # The submitted HTML is stored on disk for reproducibility.
    stored = Path(os.environ["STORAGE_PATH"]) / run["html_path"]
    assert stored.is_file()
    assert "Only 2 left in stock" in stored.read_text(encoding="utf-8")

    findings = body["findings"]
    assert len(findings) == 1
    finding = findings[0]
    assert finding["rule_id"] == "SC-01"
    assert finding["category"] == "scarcity"
    assert finding["status"] == "unreviewed"
    assert finding["source"] == "browser"
    assert finding["audit_job_id"] is None
    assert finding["audit_page_id"] is None
    assert finding["page_url"] == "https://shop.example.com/checkout"


def test_browser_scan_test_page_fires_all_ten_rules(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    html = FIXTURE.read_text(encoding="utf-8")

    response = _scan(client, org["id"], website["id"], html=html)
    assert response.status_code == 201, response.text
    body = response.json()
    rule_ids = sorted(f["rule_id"] for f in body["findings"])
    assert rule_ids == [
        "HC-01",
        "HC-02",
        "PR-01",
        "PR-02",
        "PR-03",
        "SC-01",
        "SC-03",
        "SN-01",
        "SN-02",
        "UR-01",
    ]
    assert body["run"]["findings_created"] == 10


def test_browser_scan_findings_appear_in_list_with_browser_source(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    assert _scan(client, org["id"], website["id"]).status_code == 201

    response = client.get(f"/api/v1/organizations/{org['id']}/findings")
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert len(items) == 1
    assert items[0]["source"] == "browser"
    assert items[0]["rule_id"] == "SC-01"

    # The website filter joins through the run (batch #13) — a
    # browser finding has no audit job, so the old AuditJob join
    # would have silently dropped it.
    response = client.get(
        f"/api/v1/organizations/{org['id']}/findings",
        params={"website_id": website["id"]},
    )
    assert response.status_code == 200, response.text
    assert len(response.json()["items"]) == 1

    # A single finding carries its source too.
    finding_id = items[0]["id"]
    response = client.get(f"/api/v1/organizations/{org['id']}/findings/{finding_id}")
    assert response.status_code == 200, response.text
    assert response.json()["source"] == "browser"


def test_browser_scan_entitlements_have_no_audit_quota(client):
    """Batch 26.28: audits have no monthly limit, so entitlements
    carry no audit quota fields; browser scans still count."""
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]

    def entitlements() -> dict:
        response = client.get(f"/api/v1/organizations/{org['id']}/billing/entitlements")
        assert response.status_code == 200, response.text
        return response.json()

    assert "audits_used_this_month" not in entitlements()
    assert entitlements()["browser_scans_used_this_month"] == 0
    assert _scan(client, org["id"], website["id"]).status_code == 201
    assert _scan(client, org["id"], website["id"]).status_code == 201
    assert entitlements()["browser_scans_used_this_month"] == 2
    assert "audits_limit" not in entitlements()


def test_browser_scan_requires_auth(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    client.cookies.clear()
    response = client.post(
        _scan_url(org["id"], website["id"]),
        json={"url": "https://shop.example.com/", "html": SMALL_HTML},
    )
    assert response.status_code == 401


def test_browser_scan_rejects_bad_url_and_oversized_html(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]

    response = client.post(
        _scan_url(org["id"], website["id"]),
        json={"url": "not a url", "html": SMALL_HTML},
    )
    assert response.status_code == 422

    response = client.post(
        _scan_url(org["id"], website["id"]),
        json={"url": "ftp://shop.example.com/", "html": SMALL_HTML},
    )
    assert response.status_code == 422

    response = client.post(
        _scan_url(org["id"], website["id"]),
        json={"url": "https://shop.example.com/", "html": "<p>" + "x" * (5 * 1024 * 1024)},
    )
    assert response.status_code == 413


def test_browser_scan_website_from_another_org_is_404(client):
    client, org_a, _ = authed_org(client)
    website_a = create_website(client, org_a["id"])["website"]
    # A second user owns the second org; the website belongs to the
    # first. (Batch #22: one Free user can no longer own two orgs,
    # so the second org must belong to another user.)
    owner_b = unique_email("ownerB")
    register_verified(client, owner_b)
    login(client, owner_b)
    org_b = create_org(client, "Second Org")

    response = _scan(client, org_b["id"], website_a["id"])
    assert response.status_code == 404


def test_browser_scan_viewer_is_forbidden(client):
    client, org, owner_email = authed_org(client)
    website = create_website(client, org["id"])["website"]
    # Register the viewer, then have the owner add them as a Viewer
    # member (read-only), then log in as the viewer.
    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    login(client, owner_email)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": viewer_email, "role": "viewer"},
    )
    assert response.status_code == 201, response.text
    login(client, viewer_email)
    response = _scan(client, org["id"], website["id"])
    assert response.status_code == 403


# A 1x1 transparent PNG, as a data URL (batch #20).
PNG_1X1 = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def test_browser_scan_with_screenshot_stores_png_and_serves_it(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]

    response = client.post(
        _scan_url(org["id"], website["id"]),
        json={
            "url": "https://shop.example.com/checkout",
            "html": SMALL_HTML,
            "title": "Checkout",
            "screenshot": PNG_1X1,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()

    run = body["run"]
    assert run["screenshot_url"] is not None
    assert run["screenshot_url"].endswith(f"/browser-scans/{run['id']}/screenshot")
    # The PNG is stored next to the submitted HTML, by run id.
    stored = Path(os.environ["STORAGE_PATH"]) / f"browser-scans/{run['id']}.png"
    assert stored.is_file()
    assert stored.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    findings = body["findings"]
    assert len(findings) == 1
    assert findings[0]["screenshot_url"] == run["screenshot_url"]

    # The screenshot is served back as image/png, org-scoped.
    response = client.get(run["screenshot_url"])
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG\r\n\x1a\n")

    # List + single-get carry the same URL; the review response
    # keeps it too.
    response = client.get(f"/api/v1/organizations/{org['id']}/findings")
    assert response.status_code == 200, response.text
    assert response.json()["items"][0]["screenshot_url"] == run["screenshot_url"]

    finding_id = findings[0]["id"]
    response = client.get(f"/api/v1/organizations/{org['id']}/findings/{finding_id}")
    assert response.status_code == 200, response.text
    assert response.json()["screenshot_url"] == run["screenshot_url"]

    response = client.post(
        f"/api/v1/organizations/{org['id']}/findings/{finding_id}/review",
        json={"status": "confirmed", "note": "Real countdown on the cart page."},
    )
    assert response.status_code == 200, response.text
    assert response.json()["screenshot_url"] == run["screenshot_url"]


def test_browser_scan_without_screenshot_has_no_screenshot_url(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]

    response = _scan(client, org["id"], website["id"])
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["run"]["screenshot_url"] is None
    assert body["findings"][0]["screenshot_url"] is None

    # No screenshot stored: serving it is a 404, not an error —
    # the findings stand on their own.
    response = client.get(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}"
        f"/browser-scans/{body['run']['id']}/screenshot"
    )
    assert response.status_code == 404


def test_browser_scan_screenshot_cross_org_is_404(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    response = client.post(
        _scan_url(org["id"], website["id"]),
        json={
            "url": "https://shop.example.com/checkout",
            "html": SMALL_HTML,
            "screenshot": PNG_1X1,
        },
    )
    assert response.status_code == 201, response.text
    shot_url = response.json()["run"]["screenshot_url"]
    assert shot_url is not None

    # A different user, in their own org, must not reach it.
    other_email = unique_email("other")
    register_verified(client, other_email)
    login(client, other_email)
    other_org = create_org(client, "Other Org")
    response = client.get(shot_url)
    assert response.status_code == 404
    # The same path under the other org's ids is a 404 too.
    other_shot_url = shot_url.replace(
        f"/organizations/{org['id']}/", f"/organizations/{other_org['id']}/"
    )
    response = client.get(other_shot_url)
    assert response.status_code == 404


def test_browser_scan_rejects_oversize_and_malformed_screenshot(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]

    def scan_with_screenshot(value: str):
        return client.post(
            _scan_url(org["id"], website["id"]),
            json={
                "url": "https://shop.example.com/checkout",
                "html": SMALL_HTML,
                "screenshot": value,
            },
        )

    # Not a PNG data URL.
    assert scan_with_screenshot("data:image/jpeg;base64,/9j/").status_code == 422
    # Not valid base64.
    assert scan_with_screenshot("data:image/png;base64,!!!").status_code == 422
    # Valid base64, but not a PNG (decodes to "AAA").
    assert scan_with_screenshot("data:image/png;base64,QUFB").status_code == 422
    # Valid PNG magic, but decoded past the 2 MB cap.
    big = "data:image/png;base64," + "AAAA" * 700_000
    assert scan_with_screenshot(big).status_code == 413

    # The failed attempts created no run and no findings.
    response = client.get(f"/api/v1/organizations/{org['id']}/findings")
    assert response.status_code == 200, response.text
    assert response.json()["items"] == []

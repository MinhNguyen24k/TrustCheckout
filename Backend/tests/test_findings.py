"""Findings API tests (Phase 6, Workflow 4).

A fake collector serves a small site whose pages contain one
pattern per category, so the whole flow — audit (auto-detection on
completion) → list/filter findings → human review → re-run keeping
reviewed findings — is exercised through the real API, service and
rule engine. No real browser or network is needed.
"""

from __future__ import annotations

import uuid

import app.services.website_verification as verifier
from app.services.audit_collector import PageResult
from tests.conftest import (
    authed_org,
    buy_plan,
    create_website,
    enable_sepay,
    login,
    login_as,
    register_verified,
    unique_email,
)
from tests.test_audits import FakeCollector, MissingBrowserCollector, _wait_for_job

SITE = {
    "https://shop.example.com/": (
        "Shop",
        200,
        "<html><head><title>Shop</title></head><body>"
        "<h1>Blue Shoes</h1><p>Comfortable everyday shoes.</p></body></html>",
        [
            "https://shop.example.com/product",
            "https://shop.example.com/cart",
            "https://shop.example.com/checkout",
        ],
    ),
    "https://shop.example.com/product": (
        "Product",
        200,
        "<html><head><title>Product</title></head><body>"
        "<p>Only 2 left in stock — order soon!</p>"
        '<div class="countdown-timer">00:14:59</div>'
        "<p>Limited stock available.</p></body></html>",
        [],
    ),
    "https://shop.example.com/cart": (
        "Cart",
        200,
        "<html><head><title>Cart</title></head><body>"
        "<p>We have added a free gift to your cart — enjoy!</p>"
        "<p>Your free trial will be charged after your free trial ends.</p>"
        "</body></html>",
        [],
    ),
    "https://shop.example.com/checkout": (
        "Checkout",
        200,
        "<html><head><title>Checkout</title></head><body><form>"
        '<label><input type="checkbox" name="insurance" checked>'
        " Add shipping insurance for $4.99</label>"
        '<label><input type="checkbox" name="newsletter" checked>'
        " Subscribe to our newsletter</label>"
        '<select name="delivery"><option>Standard (free)</option>'
        "<option selected>Express delivery — $12.00</option></select>"
        "<p>Shipping fee: $9.99</p>"
        "<p>Taxes are calculated at checkout.</p>"
        "</form></body></html>",
        [],
    ),
}


class FixtureCollector(FakeCollector):
    """The Phase 5 FakeCollector, pointed at this module's SITE."""

    async def fetch(self, url: str, capture_screenshot: bool = False) -> PageResult:
        self.fetched.append(url)
        if url not in SITE:
            return PageResult(
                url=url,
                title="Page",
                status_code=200,
                load_time_ms=12,
                html="<html><head><title>Page</title></head><body>page</body></html>",
                links=[],
            )
        title, status, html, links = SITE[url]
        return PageResult(
            url=url, title=title, status_code=status, load_time_ms=12, html=html, links=links
        )


def _verified_website(client, org_id, monkeypatch=None):
    body = create_website(client, org_id, "https://shop.example.com")
    website_id = body["website"]["id"]
    token = body["verification"]["token"]

    async def fake_fetch(fetch_url: str) -> str:
        return (
            f'<html><head><meta name="trustcheckout-verification" content="{token}"></head></html>'
        )

    if monkeypatch is not None:
        monkeypatch.setattr(verifier, "fetch_url_text", fake_fetch)
    response = client.post(f"/api/v1/organizations/{org_id}/websites/{website_id}/verify")
    assert response.status_code == 200, response.text
    assert response.json()["verified"] is True
    return body["website"]


def _run_audit(client, org_id, website_id, monkeypatch):
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector", lambda settings: FixtureCollector()
    )
    response = client.post(f"/api/v1/organizations/{org_id}/websites/{website_id}/audits", json={})
    assert response.status_code == 202, response.text
    # The inline crawl now runs in the background (2026-12-05):
    # POST returns 202 while the job is still running.
    job = _wait_for_job(client, org_id, website_id, response.json()["job"]["id"])
    assert job["status"] == "completed"
    return job


def _audit_findings_url(org_id, website_id, audit_id):
    return f"/api/v1/organizations/{org_id}/websites/{website_id}/audits/{audit_id}/findings"


def _detect_url(org_id, website_id, audit_id):
    return f"/api/v1/organizations/{org_id}/websites/{website_id}/audits/{audit_id}/detect"


def test_auto_detection_on_audit_completion(client, monkeypatch):
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    job = _run_audit(client, org["id"], website["id"], monkeypatch)

    # Detection ran automatically when the audit finished: one
    # finding per rule per page — 2 scarcity + 1 urgency +
    # 4 sneaking (incl. the 2 hidden-costs rules, now sneaking per
    # Mathur) + 3 forced_action (the preselection rules) = 10.
    findings = client.get(_audit_findings_url(org["id"], website["id"], job["id"])).json()
    assert findings["total"] == 10, findings
    by_rule = {item["rule_id"] for item in findings["items"]}
    assert by_rule == {
        "SC-01",
        "UR-01",
        "SC-03",
        "SN-01",
        "SN-02",
        "HC-01",
        "HC-02",
        "PR-01",
        "PR-02",
        "PR-03",
    }
    for item in findings["items"]:
        assert item["status"] == "unreviewed"
        assert 30 <= item["confidence"] <= 95
        assert item["matched_text"]
        assert item["selector"]
        assert item["explanation"]
        assert item["evidence_id"] is not None
        assert item["evidence_filename"].endswith(".html")
        assert item["page_url"].startswith("https://shop.example.com")

    # The audit report now carries real finding counts, not null.
    report = client.get(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/audits/{job['id']}/report"
    ).json()
    assert report["summary"]["findings"] == {
        "total": 10,
        # by_category lists every PatternCategory value (batch #25:
        # 7 Mathur types + the 2 deprecated ones, all zeroed when
        # absent) — scarcity 2 (SC-01, SC-03), urgency 1 (UR-01),
        # sneaking 4 (SN-01, SN-02, HC-01, HC-02), forced_action 3.
        "by_category": {
            "scarcity": 2,
            "urgency": 1,
            "sneaking": 4,
            "forced_action": 3,
            "misdirection": 0,
            "social_proof": 0,
            "obstruction": 0,
            "hidden_costs": 0,
            "preselection": 0,
        },
        "by_status": {"unreviewed": 10, "confirmed": 0, "dismissed": 0, "false_positive": 0},
        "by_severity": {"low": 2, "medium": 6, "high": 2},
    }
    assert report["summary"]["detection_runs"] == 1

    # The overview's dark-patterns module is a real count now.
    overview = client.get(f"/api/v1/organizations/{org['id']}/overview").json()
    assert overview["modules"]["dark_patterns"] == {
        "status": "available",
        "phase": 6,
        "label": "Dark Pattern Detection (rule-based findings) is available.",
        "count": 10,
    }


def test_finding_filters(client, monkeypatch):
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    job = _run_audit(client, org["id"], website["id"], monkeypatch)
    base = _audit_findings_url(org["id"], website["id"], job["id"])
    assert client.get(f"{base}?category=scarcity").json()["total"] == 2
    assert client.get(f"{base}?category=urgency").json()["total"] == 1
    assert client.get(f"{base}?category=sneaking").json()["total"] == 4
    assert client.get(f"{base}?category=forced_action").json()["total"] == 3
    # Deprecated categories are still queryable but no new finding
    # carries them (batch #25).
    assert client.get(f"{base}?category=preselection").json()["total"] == 0
    assert client.get(f"{base}?category=hidden_costs").json()["total"] == 0
    assert client.get(f"{base}?severity=high").json()["total"] == 2  # SN-02 + PR-01
    assert client.get(f"{base}?severity=low").json()["total"] == 2  # SC-03 + HC-01
    assert client.get(f"{base}?status=confirmed").json()["total"] == 0
    assert client.get(f"{base}?status=unreviewed").json()["total"] == 10

    # Org-wide list supports the same filters plus website/audit.
    org_list = client.get(f"/api/v1/organizations/{org['id']}/findings").json()
    assert org_list["total"] == 10
    assert (
        client.get(f"/api/v1/organizations/{org['id']}/findings?website_id={website['id']}").json()[
            "total"
        ]
        == 10
    )
    assert (
        client.get(f"/api/v1/organizations/{org['id']}/findings?audit_id={uuid.uuid4()}").json()[
            "total"
        ]
        == 0
    )


def test_review_flow_and_invalid_transitions(client, monkeypatch):
    _, org, owner_email = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    job = _run_audit(client, org["id"], website["id"], monkeypatch)
    findings = client.get(_audit_findings_url(org["id"], website["id"], job["id"])).json()["items"]
    target = next(item for item in findings if item["rule_id"] == "PR-01")
    review_url = f"/api/v1/organizations/{org['id']}/findings/{target['id']}/review"

    reviewed = client.post(
        review_url, json={"status": "confirmed", "note": "Checkbox is checked on load."}
    )
    assert reviewed.status_code == 200, reviewed.text
    body = reviewed.json()
    assert body["status"] == "confirmed"
    assert body["review_note"] == "Checkbox is checked on load."
    assert body["reviewed_by_id"] is not None
    assert body["reviewed_at"] is not None

    # A reviewed finding cannot be reviewed again.
    assert client.post(review_url, json={"status": "dismissed"}).status_code == 409
    # An invalid review status is rejected by validation.
    other = next(item for item in findings if item["rule_id"] == "SC-01")
    assert (
        client.post(
            f"/api/v1/organizations/{org['id']}/findings/{other['id']}/review",
            json={"status": "unreviewed"},
        ).status_code
        == 422
    )
    # A false-positive verdict works the same way.
    false_positive = client.post(
        f"/api/v1/organizations/{org['id']}/findings/{other['id']}/review",
        json={"status": "false_positive", "note": "Stock figure is live."},
    )
    assert false_positive.status_code == 200
    assert false_positive.json()["status"] == "false_positive"

    fetched = client.get(f"/api/v1/organizations/{org['id']}/findings/{target['id']}").json()
    assert fetched["status"] == "confirmed"


def test_manual_rerun_supersedes_unreviewed_keeps_reviewed(client, monkeypatch):
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    job = _run_audit(client, org["id"], website["id"], monkeypatch)
    base = _audit_findings_url(org["id"], website["id"], job["id"])
    first = client.get(base).json()["items"]
    confirmed_id = next(item["id"] for item in first if item["rule_id"] == "PR-01")
    client.post(
        f"/api/v1/organizations/{org['id']}/findings/{confirmed_id}/review",
        json={"status": "confirmed"},
    )

    # Manual re-run: a new run, same 10 findings in total, but the
    # reviewed PR-01 finding keeps its id and status.
    rerun = client.post(_detect_url(org["id"], website["id"], job["id"]))
    assert rerun.status_code == 201, rerun.text
    run = rerun.json()["run"]
    assert run["status"] == "completed"
    assert run["pages_scanned"] == 4
    assert run["findings_created"] == 9  # PR-01 was already reviewed, not re-created
    after = client.get(base).json()
    assert after["total"] == 10
    kept = next(item for item in after["items"] if item["id"] == confirmed_id)
    assert kept["status"] == "confirmed"
    assert kept["detection_run_id"] != run["id"]  # the old run still owns it
    new_ones = [item for item in after["items"] if item["id"] != confirmed_id]
    assert all(item["detection_run_id"] == run["id"] for item in new_ones)

    runs = client.get(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}"
        f"/audits/{job['id']}/detection-runs"
    ).json()
    assert runs["total"] == 2  # auto-run + manual re-run
    assert runs["items"][0]["rules_version"] == "7.0"


def test_detect_on_non_completed_audit_is_409(client, monkeypatch):
    _, org, _ = authed_org(client)
    # Phase B: the Free plan allows 1 audit/month; this test creates 2.
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "growth")
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)

    async def fake_dispatch(db, job, settings):
        return "rq"  # pretend the worker took it; the job stays queued

    monkeypatch.setattr("app.api.v1.audits.dispatch_audit_job", fake_dispatch)
    job = client.post(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/audits", json={}
    ).json()["job"]
    assert job["status"] == "queued"
    response = client.post(_detect_url(org["id"], website["id"], job["id"]))
    assert response.status_code == 409, response.text
    assert "completed" in response.json()["error"]["message"]

    # A failed audit (browser missing) cannot be analysed either.
    from app.services.audit_dispatch import dispatch_audit_job as real_dispatch

    monkeypatch.setattr("app.api.v1.audits.dispatch_audit_job", real_dispatch)
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector", lambda settings: MissingBrowserCollector()
    )
    failed = _wait_for_job(
        client,
        org["id"],
        website["id"],
        client.post(
            f"/api/v1/organizations/{org['id']}/websites/{website['id']}/audits", json={}
        ).json()["job"]["id"],
    )
    assert failed["status"] == "failed"
    assert client.post(_detect_url(org["id"], website["id"], failed["id"])).status_code == 409


def test_findings_cross_org_is_404_and_viewer_is_read_only(client, monkeypatch):
    _, org, owner_email = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    job = _run_audit(client, org["id"], website["id"], monkeypatch)
    finding_id = client.get(_audit_findings_url(org["id"], website["id"], job["id"])).json()[
        "items"
    ][0]["id"]

    # A user in no org sees nothing, not even existence.
    login_as(client, unique_email("other"))
    assert client.get(f"/api/v1/organizations/{org['id']}/findings").status_code == 404
    assert client.get(f"/api/v1/organizations/{org['id']}/findings/{finding_id}").status_code == 404
    assert client.post(_detect_url(org["id"], website["id"], job["id"])).status_code == 404

    # Viewer member: may read findings, may not run detection or review.
    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    login(client, owner_email)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": viewer_email, "role": "viewer"},
    )
    assert response.status_code == 201, response.text
    login(client, viewer_email)
    assert client.get(f"/api/v1/organizations/{org['id']}/findings").status_code == 200
    assert client.get(f"/api/v1/organizations/{org['id']}/findings/{finding_id}").status_code == 200
    assert client.post(_detect_url(org["id"], website["id"], job["id"])).status_code == 403
    assert (
        client.post(
            f"/api/v1/organizations/{org['id']}/findings/{finding_id}/review",
            json={"status": "confirmed"},
        ).status_code
        == 403
    )


def test_findings_require_auth(client):
    response = client.get("/api/v1/organizations/00000000-0000-0000-0000-000000000000/findings")
    assert response.status_code == 401


def test_localise_rule_texts_all_rules():
    """Batch #17: every rule has a Vietnamese title + explanation,
    English returns the stored text unchanged, unknown rules return
    None so callers fall back to stored English."""
    from app.services.detection_engine import (
        RULE_TEXTS_VI,
        RULES,
        localise_rule_texts,
    )

    # RULE_TEXTS_VI has one entry per live rule plus the deprecated
    # "SC-02" alias (kept so findings stored under 6.1 still
    # localise — batch #25).
    assert set(RULE_TEXTS_VI) == {rule.rule_id for rule in RULES} | {"SC-02"}
    assert localise_rule_texts("SC-02", "vi") is not None
    assert localise_rule_texts("SC-02", "vi") == localise_rule_texts("UR-01", "vi")
    for rule in RULES:
        vi = localise_rule_texts(rule.rule_id, "vi")
        assert vi is not None
        assert vi["title"] and vi["title"] != rule.title
        assert vi["explanation"] and vi["explanation"] != rule.explanation
        en = localise_rule_texts(rule.rule_id, "en")
        assert en == {"title": rule.title, "explanation": rule.explanation}
    assert localise_rule_texts("XX-99", "vi") is None
    assert localise_rule_texts("XX-99", "en") is None


def test_finding_response_includes_imt_maxims():
    """Batch #25: finding_response carries the IMT maxims of the
    rule that fired (from the engine, so the frontend can show
    them); an unknown rule reports None, never invented maxims."""
    import uuid

    from app.models.findings import Finding, FindingStatus, PatternCategory, Severity
    from app.services import detection_service

    def _finding(rule_id: str) -> Finding:
        return Finding(
            organization_id=uuid.uuid4(),
            detection_run_id=uuid.uuid4(),
            page_url="https://shop.example.com/product",
            category=PatternCategory.SCARCITY,
            severity=Severity.MEDIUM,
            rule_id=rule_id,
            rule_name="Rule",
            title="Title",
            explanation="Explanation.",
            matched_text="Only 2 left",
            selector="p",
            confidence=80,
            status=FindingStatus.UNREVIEWED,
        )

    # Scarcity violates quantity + relevance (Witte et al. 2025);
    # the SC-02 alias still resolves to UR-01's maxims.
    assert detection_service.finding_response(_finding("SC-01"))["maxims"] == [
        "quantity",
        "relevance",
    ]
    assert detection_service.finding_response(_finding("SC-02"))["maxims"] == [
        "quantity",
        "relevance",
    ]
    assert detection_service.finding_response(_finding("SN-01"))["maxims"] == [
        "quality",
        "quantity",
        "relevance",
        "clarity",
    ]
    assert detection_service.finding_response(_finding("XX-99"))["maxims"] is None


def test_finding_response_falls_back_to_stored_english_for_unknown_rule():
    """Batch #17: a finding whose rule no longer exists keeps its
    stored English text even with lang=vi — never invents text."""
    from app.models.findings import Finding, FindingStatus, PatternCategory, Severity
    from app.services import detection_service

    finding = Finding(
        organization_id=uuid.uuid4(),
        detection_run_id=uuid.uuid4(),
        page_url="https://shop.example.com/product",
        category=PatternCategory.SCARCITY,
        severity=Severity.MEDIUM,
        rule_id="XX-99",
        rule_name="Gone rule",
        title="Stored English title",
        explanation="Stored English explanation.",
        matched_text="Only 2 left",
        selector="p",
        confidence=80,
        status=FindingStatus.UNREVIEWED,
    )
    body = detection_service.finding_response(finding, lang="vi")
    assert body["title"] == "Stored English title"
    assert body["explanation"] == "Stored English explanation."


def test_findings_lang_vi_and_invalid(client, monkeypatch):
    """Batch #17: ?lang=vi localises title + explanation on read,
    never the matched text; invalid lang is rejected with 422."""
    from app.services.detection_engine import RULE_TEXTS_VI

    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    job = _run_audit(client, org["id"], website["id"], monkeypatch)
    base = _audit_findings_url(org["id"], website["id"], job["id"])
    org_url = f"/api/v1/organizations/{org['id']}/findings"

    # Invalid language is rejected, same as the recommendations API.
    assert client.get(f"{org_url}?lang=xx").status_code == 422
    assert client.get(f"{org_url}?lang=fr").status_code == 422

    # English (default) returns the stored text unchanged.
    en_items = client.get(org_url).json()["items"]
    sc01_en = next(item for item in en_items if item["rule_id"] == "SC-01")
    assert sc01_en["title"] == "Scarcity message: only a few items left"
    assert sc01_en["matched_text"] == "Only 2 left in stock — order soon!"

    # Vietnamese renders the rule texts; the evidence stays verbatim.
    vi_items = client.get(f"{org_url}?lang=vi").json()["items"]
    assert len(vi_items) == 10
    by_rule = {item["rule_id"]: item for item in vi_items}
    assert by_rule["SC-01"]["title"] == RULE_TEXTS_VI["SC-01"]["title"]
    assert by_rule["SC-01"]["title"] == "Thông báo khan hiếm: chỉ còn vài sản phẩm"
    assert by_rule["UR-01"]["title"] == "Đồng hồ đếm ngược gây gấp gáp"
    assert by_rule["HC-02"]["title"] == "Phí vận chuyển, thuế hoặc phí chỉ tính ở bước thanh toán"
    for rule_id, item in by_rule.items():
        assert item["explanation"] == RULE_TEXTS_VI[rule_id]["explanation"]
        assert item["explanation"]  # non-empty, differs from stored English
    sc01_vi = by_rule["SC-01"]
    assert sc01_vi["matched_text"] == "Only 2 left in stock — order soon!"
    assert sc01_vi["category"] == "scarcity"  # enums stay machine values
    assert sc01_vi["status"] == "unreviewed"

    # The per-audit list and the single-finding read localise too.
    audit_vi = client.get(f"{base}?lang=vi").json()["items"]
    assert (
        next(i for i in audit_vi if i["rule_id"] == "HC-02")["title"]
        == (RULE_TEXTS_VI["HC-02"]["title"])
    )
    one = client.get(f"/api/v1/organizations/{org['id']}/findings/{sc01_vi['id']}?lang=vi").json()
    assert one["title"] == RULE_TEXTS_VI["SC-01"]["title"]
    assert one["explanation"] == RULE_TEXTS_VI["SC-01"]["explanation"]

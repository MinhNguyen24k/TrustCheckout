"""MCP handler tests — Phase 12.

Every test calls the real handlers against the real seed fixture
(10 findings over 4 pages, 30 events / 10 sessions, TRS computed,
2 findings confirmed, 7 recommendations, 1 report) and asserts the
exact values those inputs produce. Auth is tested too: a bad token,
no token, a non-member and a Viewer hitting the write tool must all
fail with the right error code.
"""

from __future__ import annotations

import pytest
from tests.conftest import login, register_verified, unique_email

from server import prompts as prompt_handlers
from server import resources as resource_handlers
from server import tools as tool_handlers
from server.context import McpContext, McpEnvironment, McpError, build_context


async def context_for_token(seed, token: str | None) -> McpContext:
    """Build a context for an arbitrary token against the seed DB."""
    env = McpEnvironment(
        settings=seed["env"].settings,
        session_factory=seed["factory"],
        startup_token=token,
    )
    return await build_context(env)


def _org(seed):
    return seed["org"]["id"]


def _site(seed):
    return seed["website"]["id"]


# ---------------------------------------------------------------------------
# Read tools — exact values from the seed fixture
# ---------------------------------------------------------------------------


async def test_list_organizations_returns_owner_org(seed):
    body = await tool_handlers.list_organizations(seed["ctx"])
    assert body["total"] == 1
    assert body["organizations"][0]["id"] == seed["org"]["id"]
    assert body["organizations"][0]["role"] == "owner"


async def test_get_organization_overview_exact_counts(seed):
    body = await tool_handlers.get_organization_overview(seed["ctx"], organization_id=_org(seed))
    assert body["websites"]["total"] == 1
    assert body["websites"]["by_status"]["verified"] == 1
    assert body["modules"]["dark_patterns"]["status"] == "available"
    assert body["modules"]["dark_patterns"]["phase"] == 6
    assert body["modules"]["dark_patterns"]["count"] == 10
    assert body["modules"]["risk_assessments"]["count"] == 1
    assert body["modules"]["recommendations"]["count"] == 7
    assert body["modules"]["reports"]["count"] == 1
    assert body["modules"]["customer_journey"]["count"] == 10  # sessions


async def test_list_and_get_website_details(seed):
    ctx = seed["ctx"]
    listing = await tool_handlers.list_websites(ctx, organization_id=_org(seed))
    assert listing["total"] == 1
    assert listing["websites"][0]["domain"] == "shop.example.com"
    assert listing["websites"][0]["status"] == "verified"

    details = await tool_handlers.get_website_details(
        ctx, organization_id=_org(seed), website_id=_site(seed)
    )
    assert details["website"]["domain"] == "shop.example.com"
    assert details["verification"]["method"] == "meta_tag"
    assert details["counts"] == {"audit_jobs": 1, "findings": 10, "risk_assessments": 1}
    assert details["latest_risk"]["id"] == seed["risk"]["id"]
    assert details["latest_risk"]["score"] == seed["risk"]["score"]
    assert details["latest_risk"]["band"] == "high"


async def test_audit_tools(seed):
    ctx = seed["ctx"]
    jobs = await tool_handlers.list_audit_jobs(
        ctx, organization_id=_org(seed), website_id=_site(seed)
    )
    assert jobs["total"] == 1
    assert jobs["audit_jobs"][0]["id"] == seed["job"]["id"]
    assert jobs["audit_jobs"][0]["status"] == "completed"

    status = await tool_handlers.get_audit_status(
        ctx, organization_id=_org(seed), audit_id=seed["job"]["id"]
    )
    assert status["status"] == "completed"
    assert status["pages_collected"] == 4


async def test_list_findings_and_filters(seed):
    ctx = seed["ctx"]
    all_findings = await tool_handlers.list_dark_pattern_findings(ctx, organization_id=_org(seed))
    assert all_findings["total"] == 10

    by_category = await tool_handlers.list_dark_pattern_findings(
        ctx, organization_id=_org(seed), category="scarcity"
    )
    assert by_category["total"] == 2  # SC-01, SC-03 (SC-02 is now UR-01)
    by_urgency = await tool_handlers.list_dark_pattern_findings(
        ctx, organization_id=_org(seed), category="urgency"
    )
    assert by_urgency["total"] == 1
    by_forced = await tool_handlers.list_dark_pattern_findings(
        ctx, organization_id=_org(seed), category="forced_action"
    )
    assert by_forced["total"] == 3  # PR-01/02/03, now forced_action
    by_severity = await tool_handlers.list_dark_pattern_findings(
        ctx, organization_id=_org(seed), severity="high"
    )
    assert by_severity["total"] == 2
    by_status = await tool_handlers.list_dark_pattern_findings(
        ctx, organization_id=_org(seed), status="confirmed"
    )
    assert by_status["total"] == 2
    by_website = await tool_handlers.list_dark_pattern_findings(
        ctx, organization_id=_org(seed), website_id=_site(seed)
    )
    assert by_website["total"] == 10
    for item in all_findings["findings"]:
        assert item["evidence_filename"].endswith(".html")
        assert item["matched_text"]
        assert item["rule_id"]


async def test_get_finding_evidence_reads_real_file(seed):
    ctx = seed["ctx"]
    listing = await tool_handlers.list_dark_pattern_findings(ctx, organization_id=_org(seed))
    finding = listing["findings"][0]
    bundle = await tool_handlers.get_finding_evidence(
        ctx, organization_id=_org(seed), finding_id=finding["id"]
    )
    assert bundle["finding"]["id"] == finding["id"]
    assert bundle["finding"]["rule_id"] == finding["rule_id"]
    evidence = bundle["evidence"]
    assert evidence is not None
    assert evidence["file_found"] is True
    assert evidence["stored_filename"].endswith(".html")
    assert isinstance(evidence["excerpt"], str) and len(evidence["excerpt"]) > 0
    assert len(evidence["excerpt"]) <= 2000
    # The excerpt is the stored snapshot itself, not a summary.
    assert "<html" in evidence["excerpt"].lower() or "<" in evidence["excerpt"]


async def test_journey_and_process_mining_exact_values(seed):
    ctx = seed["ctx"]
    journey = await tool_handlers.get_customer_journey_summary(
        ctx, organization_id=_org(seed), website_id=_site(seed)
    )
    assert [s["sessions_reached"] for s in journey["funnel"]] == [10, 7, 5, 3, 2]
    assert journey["funnel"][-1]["overall_conversion"] == 0.2
    assert journey["totals"]["total_sessions"] == 10
    assert journey["totals"]["total_events"] == 30
    assert journey["abandonment"]["top_abandonment_step"] == "Added to Cart"

    mining = await tool_handlers.get_process_mining_summary(
        ctx, organization_id=_org(seed), website_id=_site(seed)
    )
    assert mining["totals"]["total_traces"] == 10
    assert mining["conformance"]["overall_fitness"] == pytest.approx(0.7133, abs=0.001)
    assert mining["bottlenecks"]["slowest_transition"]["from_activity"] == "Product Viewed"


async def test_get_risk_assessment_latest(seed):
    ctx = seed["ctx"]
    body = await tool_handlers.get_risk_assessment(
        ctx, organization_id=_org(seed), website_id=_site(seed)
    )
    assert body["latest"]["id"] == seed["risk"]["id"]
    assert body["latest"]["score"] == seed["risk"]["score"]
    assert body["latest"]["band"] == "high"
    assert body["latest"]["components"]["severity"] == 61.0
    # TRS-1.1: V = 0.7·100·(3/4) + 0.3·100·(4/7) = 69.6429
    # (TRS-1.0 gave 82.5 with distinct/4).
    assert body["latest"]["components"]["visibility"] == 69.6429
    assert body["total_assessments"] == 1


async def test_list_recommendations_sorted_by_bps(seed):
    ctx = seed["ctx"]
    body = await tool_handlers.list_recommendations(
        ctx, organization_id=_org(seed), website_id=_site(seed)
    )
    assert body["total"] == 7
    scores = [r["bps_score"] for r in body["recommendations"]]
    assert scores == sorted(scores, reverse=True)
    # PR-01 is the top recommendation: I = 100 (high severity),
    # F = 10 (1 of 10 counted findings share the rule), C = 60
    # (forced_action feasibility — batch #25 re-mapped PR-01 from
    # preselection to forced_action, 90 -> 60), R = the latest TRS
    # score — present here, unlike the Phase 10 fixture where no
    # assessment existed and the weight renormalised.
    # BPS = 0.40·I + 0.30·R + 0.20·F + 0.10·C.
    expected_top = 0.40 * 100 + 0.30 * seed["risk"]["score"] + 0.20 * 10 + 0.10 * 60
    assert body["recommendations"][0]["bps_score"] == pytest.approx(expected_top, abs=0.001)
    # source_key is "finding:<finding uuid>" — resolve the PR-01
    # finding and check the top recommendation points at it.
    findings = await tool_handlers.list_dark_pattern_findings(
        ctx, organization_id=_org(seed), status="confirmed"
    )
    pr01 = next(f for f in findings["findings"] if f["rule_id"] == "PR-01")
    assert body["recommendations"][0]["source_key"] == f"finding:{pr01['id']}"
    assert all(r["status"] == "draft" for r in body["recommendations"])


async def test_list_reports(seed):
    ctx = seed["ctx"]
    body = await tool_handlers.list_reports(ctx, organization_id=_org(seed))
    assert body["total"] == 1
    assert body["reports"][0]["id"] == seed["report"]["id"]
    assert body["reports"][0]["report_type"] == "management_summary"
    # List responses omit the snapshot content.
    assert "content" not in body["reports"][0]


# ---------------------------------------------------------------------------
# Write tool — approval gate + permission
# ---------------------------------------------------------------------------


async def test_create_audit_job_requires_explicit_confirmation(seed, monkeypatch):
    ctx = seed["ctx"]
    with pytest.raises(McpError) as excinfo:
        await tool_handlers.create_audit_job(
            ctx, organization_id=_org(seed), website_id=_site(seed), confirm=False
        )
    assert excinfo.value.code == "approval_required"
    # Nothing was created.
    jobs = await tool_handlers.list_audit_jobs(
        ctx, organization_id=_org(seed), website_id=_site(seed)
    )
    assert jobs["total"] == 1


async def test_create_audit_job_success_with_mocked_dispatch(seed, monkeypatch):
    import server.tools as tools_module

    async def fake_dispatch(db, job, *, settings):
        job.execution_mode = "rq"
        await db.commit()
        return "rq"

    monkeypatch.setattr(tools_module.audit_dispatch, "dispatch_audit_job", fake_dispatch)
    body = await tool_handlers.create_audit_job(
        seed["ctx"],
        organization_id=_org(seed),
        website_id=_site(seed),
        confirm=True,
        max_pages=5,
    )
    assert body["job"]["status"] == "queued"
    assert body["execution_mode"] == "rq"
    assert body["job"]["config"]["max_pages"] == 5
    jobs = await tool_handlers.list_audit_jobs(
        seed["ctx"], organization_id=_org(seed), website_id=_site(seed)
    )
    assert jobs["total"] == 2


async def test_create_audit_job_allows_unverified_website(seed, monkeypatch):
    """2026-12-05 (Alan's decision): ownership verification is not a
    prerequisite — an unverified website can be audited, own site or
    competitor's."""
    import server.tools as tools_module

    async def fake_dispatch(db, job, *, settings):
        job.execution_mode = "rq"
        await db.commit()
        return "rq"

    monkeypatch.setattr(tools_module.audit_dispatch, "dispatch_audit_job", fake_dispatch)
    ctx = seed["ctx"]
    client = seed["client"]
    created = client.post(
        f"/api/v1/organizations/{_org(seed)}/websites",
        json={"name": "Unverified", "url": "https://other.example.com"},
    )
    assert created.status_code == 201, created.text
    unverified_id = created.json()["website"]["id"]
    body = await tool_handlers.create_audit_job(
        ctx, organization_id=_org(seed), website_id=unverified_id, confirm=True
    )
    assert body["job"]["status"] == "queued"
    assert body["execution_mode"] == "rq"


# ---------------------------------------------------------------------------
# Auth / authorization
# ---------------------------------------------------------------------------


async def test_bad_token_and_no_token_are_unauthenticated(seed):
    with pytest.raises(McpError) as excinfo:
        await context_for_token(seed, "not-a-real-token")
    assert excinfo.value.code == "unauthenticated"
    with pytest.raises(McpError) as excinfo:
        await context_for_token(seed, None)
    assert excinfo.value.code == "unauthenticated"


async def test_non_member_gets_not_found(seed):
    client = seed["client"]
    other_email = unique_email("outsider")
    register_verified(client, other_email)
    login(client, other_email)
    other_token = client.cookies.get("tc_access")
    assert other_token
    other_ctx = await context_for_token(seed, other_token)
    with pytest.raises(McpError) as excinfo:
        await tool_handlers.get_organization_overview(other_ctx, organization_id=_org(seed))
    assert excinfo.value.code == "not_found"


async def test_viewer_cannot_create_audit_job(seed):
    client = seed["client"]
    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    # Owner adds the viewer to the org.
    login(client, seed["owner_email"])
    added = client.post(
        f"/api/v1/organizations/{_org(seed)}/members",
        json={"email": viewer_email, "role": "viewer"},
    )
    assert added.status_code == 201, added.text
    login(client, viewer_email)
    viewer_token = client.cookies.get("tc_access")
    viewer_ctx = await context_for_token(seed, viewer_token)
    # Reading works for a Viewer …
    listing = await tool_handlers.list_websites(viewer_ctx, organization_id=_org(seed))
    assert listing["total"] == 1
    # … but the write tool does not.
    with pytest.raises(McpError) as excinfo:
        await tool_handlers.create_audit_job(
            viewer_ctx, organization_id=_org(seed), website_id=_site(seed), confirm=True
        )
    assert excinfo.value.code == "forbidden"


async def test_validation_errors(seed):
    ctx = seed["ctx"]
    with pytest.raises(McpError) as excinfo:
        await tool_handlers.get_organization_overview(ctx, organization_id="not-a-uuid")
    assert excinfo.value.code == "validation"
    with pytest.raises(McpError) as excinfo:
        await tool_handlers.list_dark_pattern_findings(
            ctx, organization_id=_org(seed), category="not-a-category"
        )
    assert excinfo.value.code == "validation"
    with pytest.raises(McpError) as excinfo:
        await tool_handlers.list_websites(ctx, organization_id=_org(seed), page_size=0)
    assert excinfo.value.code == "validation"
    with pytest.raises(McpError) as excinfo:
        await tool_handlers.get_customer_journey_summary(
            ctx,
            organization_id=_org(seed),
            website_id=_site(seed),
            start="2026-02-01T00:00:00",
            end="2026-01-01T00:00:00",
        )
    assert excinfo.value.code == "validation"


async def test_risk_assessment_missing_is_not_found(seed):
    ctx = seed["ctx"]
    client = seed["client"]
    created = client.post(
        f"/api/v1/organizations/{_org(seed)}/websites",
        json={"name": "NoRisk", "url": "https://norisk.example.com"},
    )
    assert created.status_code == 201, created.text
    with pytest.raises(McpError) as excinfo:
        await tool_handlers.get_risk_assessment(
            ctx, organization_id=_org(seed), website_id=created.json()["website"]["id"]
        )
    assert excinfo.value.code == "not_found"


# ---------------------------------------------------------------------------
# Resources
# ---------------------------------------------------------------------------


async def test_resources_return_real_data(seed):
    ctx = seed["ctx"]
    overview = await resource_handlers.read_overview(ctx, organization_id=_org(seed))
    assert f'"id": "{_org(seed)}"' in overview or _org(seed) in overview
    assert '"dark_patterns"' in overview

    website = await resource_handlers.read_website(
        ctx, organization_id=_org(seed), website_id=_site(seed)
    )
    assert "shop.example.com" in website

    risk = await resource_handlers.read_latest_risk(
        ctx, organization_id=_org(seed), website_id=_site(seed)
    )
    assert str(seed["risk"]["score"]) in risk
    assert '"band": "high"' in risk

    audit_report = await resource_handlers.read_audit_report(
        ctx, organization_id=_org(seed), audit_id=seed["job"]["id"]
    )
    assert seed["job"]["id"] in audit_report
    assert '"pages_collected": 4' in audit_report

    report = await resource_handlers.read_report(
        ctx, organization_id=_org(seed), report_id=seed["report"]["id"]
    )
    assert seed["report"]["id"] in report
    assert "management_summary" in report


async def test_resource_non_member_is_not_found(seed):
    client = seed["client"]
    other_email = unique_email("outsider2")
    register_verified(client, other_email)
    login(client, other_email)
    other_ctx = await context_for_token(seed, client.cookies.get("tc_access"))
    with pytest.raises(McpError) as excinfo:
        await resource_handlers.read_overview(other_ctx, organization_id=_org(seed))
    assert excinfo.value.code == "not_found"


# ---------------------------------------------------------------------------
# Prompts — real data embedded, guardrails present
# ---------------------------------------------------------------------------


async def test_prompt_explain_website_audit(seed):
    text = await prompt_handlers.explain_website_audit(
        seed["ctx"], organization_id=_org(seed), website_id=_site(seed)
    )
    assert "shop.example.com" in text
    assert "SC-01" in text
    assert "do not invent" in text
    assert "not proof of manipulation" in text


async def test_prompt_summarize_checkout_abandonment(seed):
    text = await prompt_handlers.summarize_checkout_abandonment(
        seed["ctx"], organization_id=_org(seed), website_id=_site(seed)
    )
    assert "Added to Cart" in text
    assert "0.2" in text  # overall conversion
    assert "Product Viewed" in text  # slowest transition


async def test_prompt_explain_finding(seed):
    ctx = seed["ctx"]
    listing = await tool_handlers.list_dark_pattern_findings(ctx, organization_id=_org(seed))
    finding = listing["findings"][0]
    text = await prompt_handlers.explain_dark_pattern_finding(
        ctx, organization_id=_org(seed), finding_id=finding["id"]
    )
    assert finding["rule_id"] in text
    assert finding["matched_text"] in text
    assert "heuristic, not a probability" in text


async def test_prompt_prioritize_recommendations(seed):
    ctx = seed["ctx"]
    text = await prompt_handlers.prioritize_recommendations(
        ctx, organization_id=_org(seed), website_id=_site(seed)
    )
    recs = await tool_handlers.list_recommendations(
        ctx, organization_id=_org(seed), website_id=_site(seed)
    )
    assert str(recs["recommendations"][0]["bps_score"]) in text
    assert "PR-01" in text
    assert "human to approve" in text

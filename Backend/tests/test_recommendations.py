"""Recommendation Engine API tests (Phase 10, Workflow 9).

The end-to-end fixture is the Phase 9 one: a Phase 6 audit whose
auto-detection produced 10 findings (2 high, 6 medium, 2 low — one
per rule, so every rule's frequency share is 1/10) over 4 scanned
pages, and the Phase 8 10-case / 30-event CSV import. Two findings
are confirmed by a human (PR-01, high / preselection; SC-01, medium
/ scarcity) before generation, so the generation has exactly:

* 2 finding recommendations,
* 4 journey recommendations (funnel steps reached [10, 7, 5, 3, 2],
  so every step after Product Viewed has drop-off),
* 1 bottleneck recommendation (slowest transition Product Viewed →
  Order Completed, median 1200 s, count 1 of 20 transitions).

Exact BPS values pinned here (no risk assessment yet, so R is
missing and the weights renormalise over I, F, C):

* PR-01: I = 100, F = 10, C = 90 → (40 + 2 + 9) / 0.70 = 72.8571 → high
* SC-01: I = 60, F = 10, C = 80 → (24 + 2 + 8) / 0.70 = 48.5714 → medium
* Added to Cart: I = 30, F = 30, C = 60 → (12 + 6 + 6) / 0.70 = 34.2857 → medium
* Bottleneck: I = 5, F = 10, C = 50 → (2 + 2 + 5) / 0.70 = 12.8571 → low
"""

from __future__ import annotations

import pytest

from tests.conftest import (
    authed_org,
    create_website,
    login,
    register_verified,
    seed_member,
    unique_email,
)
from tests.test_risk import _setup


def _base_url(org_id, website_id):
    return f"/api/v1/organizations/{org_id}/websites/{website_id}/recommendations"


def _generate(client, org_id, website_id, **json):
    return client.post(_base_url(org_id, website_id) + "/generate", json=json)


def _confirm_findings(client, org_id, rule_ids):
    """Confirm the findings for the given rule ids; returns them."""
    listing = client.get(f"/api/v1/organizations/{org_id}/findings")
    assert listing.status_code == 200, listing.text
    confirmed = []
    for item in listing.json()["items"]:
        if item["rule_id"] in rule_ids:
            response = client.post(
                f"/api/v1/organizations/{org_id}/findings/{item['id']}/review",
                json={"status": "confirmed", "note": "Confirmed in the Phase 10 fixture."},
            )
            assert response.status_code == 200, response.text
            confirmed.append(response.json())
    assert len(confirmed) == len(rule_ids), listing.json()
    return confirmed


def _by_source_key(items):
    return {item["source_key"]: item for item in items}


def _bps_from_components(components):
    weights = components["weights_used"]
    return sum(
        components[name] * weight
        for name, weight in weights.items()
        if components[name] is not None
    ) / sum(weights.values())


def test_generate_end_to_end_exact_bps(client, monkeypatch):
    org, website, job, dataset, _ = _setup(client, monkeypatch)
    _confirm_findings(client, org["id"], {"PR-01", "SC-01"})

    response = _generate(client, org["id"], website["id"])
    assert response.status_code == 201, response.text
    body = response.json()
    assert len(body["created"]) == 7, body
    assert body["skipped"] == []

    inputs = body["inputs"]
    assert inputs["confirmed_findings"] == 2
    assert inputs["counted_findings"] == 10
    assert inputs["risk_assessment_id"] is None
    assert inputs["trs_score"] is None
    assert inputs["total_sessions"] == 10
    assert inputs["total_events"] == 30
    assert inputs["top_abandonment_step"] == "Added to Cart"
    assert inputs["overall_conversion"] == 0.2
    assert inputs["slowest_transition"]["from_activity"] == "Product Viewed"
    assert inputs["slowest_transition"]["to_activity"] == "Order Completed"
    assert inputs["slowest_transition"]["median_seconds"] == 1200.0
    assert inputs["total_traces"] == 10

    created = _by_source_key(body["created"])
    # Finding source keys carry the finding UUID, so check the mix
    # by source type instead: 2 findings, 4 journey steps, 1 bottleneck.
    by_type: dict[str, int] = {}
    for item in body["created"]:
        by_type[item["source_type"]] = by_type.get(item["source_type"], 0) + 1
    assert by_type == {"finding": 2, "journey": 4, "bottleneck": 1}
    assert len(created) == 7

    pr01 = next(item for item in body["created"] if item["evidence"]["rule_id"] == "PR-01")
    assert pr01["formula_version"] == "BPS-1.0"
    assert pr01["status"] == "draft"
    # Batch #25: PR-01 is a forced_action finding now (the
    # preselection rules were re-filed), so its feasibility is the
    # forced_action value 60, not the old preselection 90:
    # BPS = (0.40·100 + 0.20·10 + 0.10·60) / 0.70 = 48 / 0.70.
    assert pr01["components"] == {
        "impact": 100.0,
        "risk": None,
        "frequency": 10.0,
        "feasibility": 60.0,
        "weights_used": {"impact": 0.40, "frequency": 0.20, "feasibility": 0.10},
    }
    assert pr01["bps_score"] == pytest.approx(68.5714, abs=0.001)
    assert pr01["priority"] == "high"
    assert pr01["evidence"]["finding_ids"]
    assert pr01["evidence"]["risk_assessment_id"] is None
    assert pr01["evidence"]["category"] == "forced_action"
    assert pr01["evidence"]["severity"] == "high"
    # Batch #25: fix-first rank rides on the evidence (1 = direct
    # financial harm). It does not enter BPS: the score above is
    # still the formula over the components.
    assert pr01["evidence"]["fix_priority_rank"] == 1

    sc01 = next(item for item in body["created"] if item["evidence"]["rule_id"] == "SC-01")
    assert sc01["bps_score"] == pytest.approx(48.5714, abs=0.001)
    assert sc01["priority"] == "medium"
    assert sc01["components"]["feasibility"] == 80.0
    assert sc01["evidence"]["fix_priority_rank"] == 3

    cart = next(item for item in body["created"] if item["source_key"] == "journey:Added to Cart")
    assert cart["components"] == {
        "impact": 30.0,
        "risk": None,
        "frequency": 30.0,
        "feasibility": 60.0,
        "weights_used": {"impact": 0.40, "frequency": 0.20, "feasibility": 0.10},
    }
    assert cart["bps_score"] == pytest.approx(34.2857, abs=0.001)
    assert cart["priority"] == "medium"
    assert cart["evidence"]["dropoff_sessions"] == 3
    assert cart["evidence"]["dropoff_rate"] == pytest.approx(0.3)
    assert cart["evidence"]["funnel_step"] == "Added to Cart"

    bottleneck = next(item for item in body["created"] if item["source_type"] == "bottleneck")
    assert bottleneck["bps_score"] == pytest.approx(12.8571, abs=0.001)
    assert bottleneck["priority"] == "low"
    assert bottleneck["evidence"]["median_seconds"] == 1200.0
    assert bottleneck["evidence"]["count"] == 1
    assert bottleneck["evidence"]["total_transitions"] == 20
    assert bottleneck["evidence"]["traces_with_transition"] == 1

    # Every stored score must equal the formula applied to its own
    # components (weights renormalised over present ones).
    for item in body["created"]:
        assert item["bps_score"] == pytest.approx(
            _bps_from_components(item["components"]), abs=0.001
        )

    # List: highest BPS first, and filters work.
    listing = client.get(_base_url(org["id"], website["id"]))
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 7
    assert listing.json()["items"][0]["evidence"].get("rule_id") == "PR-01"
    assert (
        client.get(_base_url(org["id"], website["id"]), params={"status": "draft"}).json()["total"]
        == 7
    )
    assert (
        client.get(_base_url(org["id"], website["id"]), params={"priority": "high"}).json()["total"]
        == 1
    )
    assert (
        client.get(_base_url(org["id"], website["id"]), params={"source_type": "journey"}).json()[
            "total"
        ]
        == 4
    )

    # A second generation with the same inputs creates nothing —
    # every source already has an open recommendation.
    second = _generate(client, org["id"], website["id"])
    assert second.status_code == 201, second.text
    assert second.json()["created"] == []
    assert len(second.json()["skipped"]) == 7


def test_generate_uses_latest_risk_score(client, monkeypatch):
    org, website, job, dataset, _ = _setup(client, monkeypatch)
    risk = client.post(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/risk/compute", json={}
    )
    assert risk.status_code == 201, risk.text
    trs_score = risk.json()["score"]
    assert trs_score is not None

    _confirm_findings(client, org["id"], {"PR-01"})
    response = _generate(client, org["id"], website["id"])
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["inputs"]["risk_assessment_id"] == risk.json()["id"]
    assert body["inputs"]["trs_score"] == trs_score

    pr01 = next(item for item in body["created"] if item["evidence"]["rule_id"] == "PR-01")
    assert pr01["components"]["risk"] == trs_score
    assert pr01["evidence"]["risk_assessment_id"] == risk.json()["id"]
    assert pr01["bps_score"] == pytest.approx(_bps_from_components(pr01["components"]), abs=0.001)
    cart = next(item for item in body["created"] if item["source_key"] == "journey:Added to Cart")
    assert cart["components"]["risk"] == trs_score


def test_lifecycle_happy_path_and_invalid_transitions(client, monkeypatch, tmp_path):
    org, website, job, dataset, owner_email = _setup(client, monkeypatch)
    _confirm_findings(client, org["id"], {"PR-01", "SC-01"})
    created = _generate(client, org["id"], website["id"]).json()["created"]
    assert len(created) == 7
    rec = next(item for item in created if item["evidence"]["rule_id"] == "PR-01")
    other = next(item for item in created if item["evidence"]["rule_id"] == "SC-01")
    url = _base_url(org["id"], website["id"]) + f"/{rec['id']}"
    other_url = _base_url(org["id"], website["id"]) + f"/{other['id']}"

    # Content can be edited while Draft, and assigning works.
    members = client.get(f"/api/v1/organizations/{org['id']}/members")
    owner_id = members.json()["items"][0]["user_id"]
    edited = client.patch(
        url,
        json={
            "title": "Fix the pre-selected express delivery",
            "assignee_id": owner_id,
            "due_date": "2026-12-31",
        },
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["title"] == "Fix the pre-selected express delivery"
    assert edited.json()["assignee_id"] == owner_id
    assert edited.json()["due_date"] == "2026-12-31"

    # Assigning a non-member is 404, and an empty update is 422.
    assert (
        client.patch(url, json={"assignee_id": "00000000-0000-0000-0000-000000000000"}).status_code
        == 404
    )
    assert client.patch(url, json={}).status_code == 422

    # Draft cannot jump straight to Completed or In Progress.
    assert client.patch(url + "/status", json={"status": "completed"}).status_code == 409
    assert client.patch(url + "/status", json={"status": "in_progress"}).status_code == 409

    moved = client.patch(url + "/status", json={"status": "pending_review"})
    assert moved.status_code == 200, moved.text
    assert moved.json()["status"] == "pending_review"

    # Content is frozen once under review; it must go back to Draft.
    assert client.patch(url, json={"title": "Changed under review"}).status_code == 409
    assert client.patch(url + "/status", json={"status": "in_progress"}).status_code == 409

    # An Analyst may not approve or reject — that is a management decision.
    # Batch #14: the membership is seeded directly; the API no longer
    # assigns the deprecated analyst role (422).
    analyst_email = unique_email("analyst")
    register_verified(client, analyst_email)
    seed_member(tmp_path, org["id"], analyst_email, "analyst")
    login(client, analyst_email)
    assert client.patch(url + "/status", json={"status": "approved"}).status_code == 403
    assert client.patch(url + "/status", json={"status": "rejected"}).status_code == 403
    # …but the Analyst may send it back to Draft for rework.
    assert client.patch(url + "/status", json={"status": "draft"}).status_code == 200
    login(client, owner_email)

    assert client.patch(url + "/status", json={"status": "pending_review"}).status_code == 200
    approved = client.patch(
        url + "/status", json={"status": "approved", "note": "Approved for the next sprint."}
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    assert client.patch(url + "/status", json={"status": "completed"}).status_code == 409
    started = client.patch(url + "/status", json={"status": "in_progress"})
    assert started.status_code == 200, started.text
    done = client.patch(url + "/status", json={"status": "completed"})
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "completed"
    assert done.json()["completed_at"] is not None

    # Completed is terminal.
    assert client.patch(url + "/status", json={"status": "cancelled"}).status_code == 409

    # History: creation + draft→pending_review + pending_review→draft
    # + draft→pending_review + pending_review→approved + approved→
    # in_progress + in_progress→completed = 7 entries, in order.
    history = client.get(url + "/history")
    assert history.status_code == 200, history.text
    entries = history.json()["items"]
    assert history.json()["total"] == 7
    assert [e["to_status"] for e in entries] == [
        "draft",
        "pending_review",
        "draft",
        "pending_review",
        "approved",
        "in_progress",
        "completed",
    ]
    assert entries[0]["from_status"] is None
    assert entries[4]["note"] == "Approved for the next sprint."
    assert entries[4]["changed_by_id"] is not None

    # The other recommendation is untouched.
    assert client.get(other_url).json()["status"] == "draft"


def test_generate_without_body_succeeds(client, monkeypatch):
    """Regression (live 2026-12-05): the frontend calls generate with
    NO body at all, but the endpoint declared a required body even
    though every field has a default — FastAPI rejected those calls
    with 422 "Request validation failed". A body-less call must behave
    exactly like one with {}."""
    org, website, job, dataset, _ = _setup(client, monkeypatch)
    _confirm_findings(client, org["id"], {"PR-01", "SC-01"})

    url = _base_url(org["id"], website["id"]) + "/generate"
    response = client.post(url)
    assert response.status_code == 201, response.text
    body = response.json()
    assert len(body["created"]) == 7, body
    assert body["skipped"] == []
    assert body["inputs"]["overall_conversion"] == 0.2
    assert body["inputs"]["scope"]["dataset_id"] is None


def test_generate_empty_object_and_explicit_dataset(client, monkeypatch):
    """{} behaves like no body, and an explicit dataset_id is honoured
    (passed through to the generation scope)."""
    org, website, job, dataset, _ = _setup(client, monkeypatch)
    _confirm_findings(client, org["id"], {"PR-01", "SC-01"})

    response = _generate(client, org["id"], website["id"])
    assert response.status_code == 201, response.text
    assert len(response.json()["created"]) == 7, response.text

    # Second call with an explicit dataset_id: everything is already
    # open, so all 7 are skipped — but the scope must show the id.
    second = _generate(client, org["id"], website["id"], dataset_id=dataset["id"])
    assert second.status_code == 201, second.text
    assert second.json()["created"] == []
    assert len(second.json()["skipped"]) == 7
    assert second.json()["inputs"]["scope"]["dataset_id"] == dataset["id"]


def test_empty_website_generates_nothing(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    response = _generate(client, org["id"], website["id"])
    assert response.status_code == 201, response.text
    assert response.json()["created"] == []
    assert response.json()["skipped"] == []
    inputs = response.json()["inputs"]
    assert inputs["confirmed_findings"] == 0
    assert inputs["total_sessions"] == 0
    assert inputs["slowest_transition"] is None
    assert inputs["overall_fitness"] is None
    assert client.get(_base_url(org["id"], website["id"])).json()["total"] == 0


def test_terminal_recommendation_does_not_block_regeneration(client, monkeypatch):
    org, website, job, dataset, _ = _setup(client, monkeypatch)
    _confirm_findings(client, org["id"], {"PR-01"})
    first = _generate(client, org["id"], website["id"]).json()
    assert len(first["created"]) == 6  # 1 finding + 4 journey + 1 bottleneck
    rec = next(item for item in first["created"] if item["evidence"].get("rule_id") == "PR-01")
    url = _base_url(org["id"], website["id"]) + f"/{rec['id']}"
    assert client.patch(url + "/status", json={"status": "cancelled"}).status_code == 200

    second = _generate(client, org["id"], website["id"]).json()
    assert len(second["created"]) == 1
    assert second["created"][0]["source_key"] == rec["source_key"]
    assert second["created"][0]["id"] != rec["id"]
    assert len(second["skipped"]) == 5


def test_viewer_read_only_and_cross_org_is_404(client, monkeypatch):
    org, website, job, dataset, owner_email = _setup(client, monkeypatch)
    _confirm_findings(client, org["id"], {"PR-01"})
    created = _generate(client, org["id"], website["id"]).json()["created"]
    rec_id = created[0]["id"]
    url = _base_url(org["id"], website["id"]) + f"/{rec_id}"

    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    assert (
        client.post(
            f"/api/v1/organizations/{org['id']}/members",
            json={"email": viewer_email, "role": "viewer"},
        ).status_code
        == 201
    )
    login(client, viewer_email)

    assert client.get(_base_url(org["id"], website["id"])).status_code == 200
    assert client.get(url).status_code == 200
    assert client.get(url + "/history").status_code == 200
    assert _generate(client, org["id"], website["id"]).status_code == 403
    assert client.patch(url + "/status", json={"status": "pending_review"}).status_code == 403
    assert client.patch(url, json={"due_date": "2026-12-31"}).status_code == 403

    # A user from another org sees 404, never the recommendation.
    login(client, owner_email)
    _, other_org, _ = authed_org(client, unique_email("other"))
    assert client.get(_base_url(other_org["id"], website["id"])).status_code == 404
    assert _generate(client, other_org["id"], website["id"]).status_code == 404
    assert client.get(_base_url(other_org["id"], website["id"]) + f"/{rec_id}").status_code == 404


# ---------------------------------------------------------------------------
# Vietnamese rendering (Batch #11): ?lang=vi|en on list / get / generate.
# English is the canonical stored text; Vietnamese is rendered on read
# from the stored evidence, so no regeneration is needed.
# ---------------------------------------------------------------------------


def test_list_and_get_lang_vi_renders_vietnamese(client, monkeypatch):
    org, website, job, dataset, _ = _setup(client, monkeypatch)
    _confirm_findings(client, org["id"], {"PR-01", "SC-01"})
    created = _generate(client, org["id"], website["id"]).json()["created"]
    assert len(created) == 7

    base = _base_url(org["id"], website["id"])

    # Default (no lang) stays English.
    default = client.get(base)
    assert default.status_code == 200, default.text
    default_items = _by_source_key(default.json()["items"])
    journey_pi = default_items["journey:Payment Initiated"]
    assert journey_pi["title"].startswith("Reduce drop-off at Payment Initiated")

    # ?lang=vi renders Vietnamese titles from the stored evidence.
    vi = client.get(base, params={"lang": "vi"})
    assert vi.status_code == 200, vi.text
    vi_items = _by_source_key(vi.json()["items"])
    assert vi_items["journey:Payment Initiated"]["title"] == (
        "Giảm tỷ lệ không tiếp tục tại Khởi tạo thanh toán "
        "(Bắt đầu thanh toán → Khởi tạo thanh toán)"
    )
    assert vi_items["journey:Payment Initiated"]["problem_description"] == (
        "2 trong 5 phiên (40% trong số các phiên đã tới Bắt đầu thanh toán) "
        "đã không tới Khởi tạo thanh toán."
    )
    assert vi_items["journey:Added to Cart"]["title"] == (
        "Giảm tỷ lệ không tiếp tục tại Thêm vào giỏ hàng (Xem sản phẩm → Thêm vào giỏ hàng)"
    )
    bottleneck = next(item for item in vi.json()["items"] if item["source_type"] == "bottleneck")
    assert bottleneck["title"] == (
        "Điều tra chuyển đổi chậm nhất: Xem sản phẩm → Hoàn tất đơn hàng"
    )
    assert "1200 giây" in bottleneck["problem_description"]
    # Batch 26.31: the fixed engine finding title is translated too;
    # the problem is Vietnamese and has no explanation clause.
    # Batch #25: PR-01 is a forced_action finding now, so the
    # Vietnamese label and action are the forced_action ones.
    pr01 = next(item for item in vi.json()["items"] if item["evidence"].get("rule_id") == "PR-01")
    assert pr01["title"] == "Tiện ích trả phí được chọn sẵn"
    assert pr01["problem_description"].startswith("Phát hiện ép buộc hành động đã xác nhận (PR-01)")
    assert pr01["suggested_action"] == (
        "Bỏ bước ép buộc trên https://shop.example.com/checkout "
        "('Add shipping insurance for $4.99') để khách hoàn tất mua hàng mà không cần "
        "tạo tài khoản hay chấp nhận điều kiện không liên quan, và kiểm tra lại trang."
    )
    assert "—" not in pr01["problem_description"]

    # The same row, localised or not, keeps its score and evidence.
    assert vi_items["journey:Payment Initiated"]["bps_score"] == (journey_pi["bps_score"])
    assert vi_items["journey:Payment Initiated"]["evidence"] == (journey_pi["evidence"])

    # ?lang=en returns the stored English again.
    en = client.get(base, params={"lang": "en"})
    assert en.status_code == 200, en.text
    assert (
        _by_source_key(en.json()["items"])["journey:Payment Initiated"]["title"]
        == (journey_pi["title"])
    )

    # One recommendation via GET honours lang too.
    one_vi = client.get(f"{base}/{journey_pi['id']}", params={"lang": "vi"})
    assert one_vi.status_code == 200, one_vi.text
    assert one_vi.json()["title"] == (
        "Giảm tỷ lệ không tiếp tục tại Khởi tạo thanh toán "
        "(Bắt đầu thanh toán → Khởi tạo thanh toán)"
    )
    one_en = client.get(f"{base}/{journey_pi['id']}")
    assert one_en.json()["title"] == journey_pi["title"]


def test_generate_lang_vi_localises_created_items(client, monkeypatch):
    org, website, job, dataset, _ = _setup(client, monkeypatch)
    _confirm_findings(client, org["id"], {"PR-01"})
    response = client.post(_base_url(org["id"], website["id"]) + "/generate?lang=vi")
    assert response.status_code == 201, response.text
    created = _by_source_key(response.json()["created"])
    assert created["journey:Payment Initiated"]["title"] == (
        "Giảm tỷ lệ không tiếp tục tại Khởi tạo thanh toán "
        "(Bắt đầu thanh toán → Khởi tạo thanh toán)"
    )


def test_invalid_lang_is_422(client, monkeypatch):
    org, website, job, dataset, _ = _setup(client, monkeypatch)
    base = _base_url(org["id"], website["id"])
    assert client.get(base, params={"lang": "fr"}).status_code == 422
    assert client.post(base + "/generate?lang=de").status_code == 422


def test_assignment_emails_new_assignee_only(client, monkeypatch, tmp_path):
    """Batch 26.41: handing a recommendation to a NEW assignee emails
    that person (title, website, due date, link); re-saving the same
    assignee and unassigning send nothing, and an SMTP outage never
    breaks the assignment itself."""
    from tests.conftest import enable_email
    from tests.test_email import FakeSMTP, _all_messages, _patch_smtp

    org, website, job, dataset, owner_email = _setup(client, monkeypatch)
    _confirm_findings(client, org["id"], {"PR-01"})
    created = _generate(client, org["id"], website["id"]).json()["created"]
    rec = created[0]
    url = _base_url(org["id"], website["id"]) + f"/{rec['id']}"

    member_email = unique_email("assignee")
    register_verified(client, member_email)
    seed_member(tmp_path, org["id"], member_email, "admin")
    login(client, owner_email)
    members = client.get(f"/api/v1/organizations/{org['id']}/members").json()["items"]
    member_id = next(m["user_id"] for m in members if m["email"] == member_email)
    owner_id = next(m["user_id"] for m in members if m["email"] == owner_email)

    # Email on only now: enabling it earlier would hide the dev
    # verification URL the registration helpers rely on.
    enable_email(monkeypatch)
    _patch_smtp(monkeypatch)
    FakeSMTP.instances.clear()
    assigned = client.patch(url, json={"assignee_id": member_id, "due_date": "2026-12-31"})
    assert assigned.status_code == 200, assigned.text
    messages = _all_messages()
    assert len(messages) == 1
    assert messages[0]["To"] == member_email
    text = messages[0].get_content()
    assert "2026-12-31" in text
    assert "/app/recommendations" in text

    # The assignee also sees it in the web app (batch 26.41).
    login(client, member_email)
    notes = client.get("/api/v1/notifications")
    assert notes.status_code == 200, notes.text
    assert notes.json()["unread_count"] == 1
    note = notes.json()["items"][0]
    assert note["type"] == "recommendation_assigned"
    assert note["link"] == "/app/recommendations"
    assert "2026-12-31" in (note["body"] or "")
    assert client.post(f"/api/v1/notifications/{note['id']}/read").status_code == 200
    assert client.get("/api/v1/notifications").json()["unread_count"] == 0
    login(client, owner_email)
    assert client.get("/api/v1/notifications").json()["unread_count"] == 0

    # Re-saving the same assignee and unassigning send nothing.
    assert client.patch(url, json={"assignee_id": member_id}).status_code == 200
    assert client.patch(url, json={"assignee_id": None}).status_code == 200
    assert len(_all_messages()) == 1

    # A mail outage must not break handing the work to someone else.
    FakeSMTP.fail_send = True
    reassigned = client.patch(url, json={"assignee_id": owner_id})
    assert reassigned.status_code == 200, reassigned.text
    assert reassigned.json()["assignee_id"] == owner_id

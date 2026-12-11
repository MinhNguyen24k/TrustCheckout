"""Batch 26.76: deleting recommendations.

Alan's live page showed Cancelled rows beside their replacement
Drafts, and generation answering "0 created / 6 skipped" because the
6 open Drafts already covered every source. The rules pinned here:

* one Draft / Cancelled / Rejected recommendation can be deleted;
  Pending review / Approved / In progress / Completed answer 409;
* the bulk cleanup removes Cancelled + Rejected of the selected
  website only — never Drafts, never Completed, never another
  website's rows;
* Owner / Admin only (``recommendation.delete``); Viewer and the
  legacy Analyst answer 403; another organization's or another
  website's id answers 404;
* history and assignment notifications go with the row, the
  organization activity log keeps a readable record, and deleting a
  Draft frees its source so generation creates it fresh.
"""

from __future__ import annotations

import uuid

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models.notifications import UserNotification
from app.models.recommendations import (
    Recommendation,
    RecommendationHistory,
    RecommendationSource,
    RecommendationStatus,
)
from app.models.website import Website, WebsiteStatus
from tests.conftest import (
    authed_org,
    create_website,
    login,
    register_verified,
    seed_member,
    unique_email,
)
from tests.test_risk import _setup


def _base(org_id, website_id):
    return f"/api/v1/organizations/{org_id}/websites/{website_id}/recommendations"


def _session(tmp_path):
    return Session(create_engine(f"sqlite:///{tmp_path / 'test.db'}"))


def _seed_website(tmp_path, org_id, domain="second.example.com"):
    """A second website in the same org, straight into the DB (the API
    caps an organization at one active website)."""
    website = Website(
        organization_id=uuid.UUID(org_id),
        name="Second",
        url=f"https://{domain}",
        domain=domain,
        status=WebsiteStatus.VERIFIED,
    )
    with _session(tmp_path) as session:
        session.add(website)
        session.commit()
        return str(website.id)


def _seed_rec(tmp_path, org_id, website_id, status, title=None, history=True):
    rec = Recommendation(
        organization_id=uuid.UUID(org_id),
        website_id=uuid.UUID(website_id),
        source_type=RecommendationSource.JOURNEY,
        source_key=f"journey:{uuid.uuid4()}",
        title=title or f"Recommendation {status}",
        problem_description="Problem",
        suggested_action="Action",
        expected_outcome="Outcome",
        status=RecommendationStatus(status),
        priority="medium",
        bps_score=30.0,
        formula_version="BPS-1.0",
        components={
            "impact": 30.0,
            "risk": None,
            "frequency": 10.0,
            "feasibility": 60.0,
            "weights_used": {"impact": 0.40, "frequency": 0.20, "feasibility": 0.10},
        },
        evidence={},
    )
    with _session(tmp_path) as session:
        session.add(rec)
        session.flush()
        if history:
            session.add(
                RecommendationHistory(recommendation_id=rec.id, from_status=None, to_status=status)
            )
        session.commit()
        return str(rec.id)


def _org_and_site(client):
    _, org, owner_email = authed_org(client)
    website = create_website(client, org["id"])["website"]
    return org, website, owner_email


def _statuses(client, org_id, website_id):
    response = client.get(_base(org_id, website_id), params={"page_size": 100})
    assert response.status_code == 200, response.text
    return sorted(item["status"] for item in response.json()["items"])


def _log_actions(client, org_id):
    response = client.get(f"/api/v1/organizations/{org_id}/activity-log", params={"page_size": 100})
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_delete_draft_cancelled_rejected_and_protect_the_rest(client, tmp_path):
    org, website, _ = _org_and_site(client)
    ids = {
        status: _seed_rec(tmp_path, org["id"], website["id"], status)
        for status in (
            "draft",
            "cancelled",
            "rejected",
            "pending_review",
            "approved",
            "in_progress",
            "completed",
        )
    }
    # An assignment notification pointing at the Draft.
    with _session(tmp_path) as session:
        from app.models.identity import User

        user = session.execute(select(User)).scalars().first()
        session.add(
            UserNotification(
                user_id=user.id,
                organization_id=uuid.UUID(org["id"]),
                type="recommendation_assigned",
                title="Assigned",
                entity_type="recommendation",
                entity_id=uuid.UUID(ids["draft"]),
            )
        )
        session.commit()

    base = _base(org["id"], website["id"])
    for status in ("pending_review", "approved", "in_progress", "completed"):
        response = client.delete(f"{base}/{ids[status]}")
        assert response.status_code == 409, (status, response.text)
        assert status in response.text
    for status in ("draft", "cancelled", "rejected"):
        response = client.delete(f"{base}/{ids[status]}")
        assert response.status_code == 200, (status, response.text)
        assert response.json() == {"deleted": 1, "status": status}
        assert client.get(f"{base}/{ids[status]}").status_code == 404

    assert _statuses(client, org["id"], website["id"]) == [
        "approved",
        "completed",
        "in_progress",
        "pending_review",
    ]
    # History and the bell entry went with the deleted rows.
    with _session(tmp_path) as session:
        gone = [uuid.UUID(ids[s]) for s in ("draft", "cancelled", "rejected")]
        assert (
            session.execute(
                select(RecommendationHistory).where(
                    RecommendationHistory.recommendation_id.in_(gone)
                )
            )
            .scalars()
            .all()
            == []
        )
        assert session.execute(select(UserNotification)).scalars().all() == []

    deleted = [
        e for e in _log_actions(client, org["id"]) if e["action"] == "recommendation.deleted"
    ]
    assert sorted(e["detail"]["status"] for e in deleted) == ["cancelled", "draft", "rejected"]
    assert all(e["detail"]["title"] for e in deleted)
    assert all(e["summary"]["vi"].startswith("Đã xóa khuyến nghị") for e in deleted)


def test_bulk_cleanup_only_old_rows_of_the_selected_website(client, tmp_path):
    org, website, _ = _org_and_site(client)
    other_site = _seed_website(tmp_path, org["id"])
    for status in ("draft", "draft", "cancelled", "cancelled", "rejected", "completed", "approved"):
        _seed_rec(tmp_path, org["id"], website["id"], status)
    _seed_rec(tmp_path, org["id"], other_site, "cancelled")

    response = client.delete(_base(org["id"], website["id"]) + "/old")
    assert response.status_code == 200, response.text
    assert response.json() == {"deleted": 3, "cancelled": 2, "rejected": 1}
    # Drafts and finished/approved work stay; the other website is
    # untouched.
    assert _statuses(client, org["id"], website["id"]) == [
        "approved",
        "completed",
        "draft",
        "draft",
    ]
    assert _statuses(client, org["id"], other_site) == ["cancelled"]

    # Running it again is a clean no-op, not an error.
    again = client.delete(_base(org["id"], website["id"]) + "/old")
    assert again.json() == {"deleted": 0, "cancelled": 0, "rejected": 0}

    cleanup = [
        e for e in _log_actions(client, org["id"]) if e["action"] == "recommendation.cleanup"
    ]
    assert len(cleanup) == 1
    assert cleanup[0]["detail"] == {"deleted": 3, "cancelled": 2, "rejected": 1}
    assert "3 khuyến nghị cũ" in cleanup[0]["summary"]["vi"]


def test_delete_is_owner_admin_only_and_scoped(client, tmp_path):
    org, website, owner_email = _org_and_site(client)
    other_site = _seed_website(tmp_path, org["id"])
    rec_id = _seed_rec(tmp_path, org["id"], website["id"], "cancelled")
    base = _base(org["id"], website["id"])

    # The same id under another website of the same org: 404.
    assert client.delete(_base(org["id"], other_site) + f"/{rec_id}").status_code == 404

    for role in ("viewer", "analyst"):
        email = unique_email(role)
        register_verified(client, email)
        seed_member(tmp_path, org["id"], email, role)
        login(client, email)
        assert client.delete(f"{base}/{rec_id}").status_code == 403, role
        assert client.delete(base + "/old").status_code == 403, role

    # An organization Admin may delete.
    admin_email = unique_email("admin")
    register_verified(client, admin_email)
    seed_member(tmp_path, org["id"], admin_email, "admin")
    login(client, admin_email)
    assert client.delete(f"{base}/{rec_id}").status_code == 200

    # Another organization never sees the row at all.
    login(client, owner_email)
    second = _seed_rec(tmp_path, org["id"], website["id"], "draft")
    _, other_org, _ = authed_org(client, unique_email("other"))
    assert client.delete(_base(other_org["id"], website["id"]) + f"/{second}").status_code == 404
    assert client.delete(_base(other_org["id"], website["id"]) + "/old").status_code == 404


def test_deleting_a_draft_lets_generation_create_it_fresh(client, monkeypatch):
    org, website, _job, _dataset, _owner = _setup(client, monkeypatch)
    base = _base(org["id"], website["id"])
    created = client.post(base + "/generate", json={}).json()["created"]
    assert created
    # Alan's live symptom: everything open, so nothing new.
    again = client.post(base + "/generate", json={}).json()
    assert again["created"] == []
    assert len(again["skipped"]) == len(created)

    victim = created[0]
    assert client.delete(f"{base}/{victim['id']}").status_code == 200
    fresh = client.post(base + "/generate", json={}).json()
    assert len(fresh["created"]) == 1
    assert fresh["created"][0]["source_key"] == victim["source_key"]
    assert fresh["created"][0]["id"] != victim["id"]
    assert fresh["created"][0]["status"] == "draft"

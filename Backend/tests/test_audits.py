"""Phase 5 — Website Audit API + worker tests.

Covers: start rejected for an unverified website (409) and for a
foreign website (404), Viewer cannot start (403), the happy path
with a FAKE collector (no browser, no network) -> completed with
pages + evidence + linked findings, partially_succeeded when one
page fails (http_error + broken_link), cancel from queued/running,
cancel of a completed audit -> 409, tenant isolation on reads,
evidence-file auth, caps / same-origin validation, and the worker
called directly (start-page failure -> failed).

Storage in tests: STORAGE_PATH is pointed at a per-test tmp dir via
the cached settings object — no file is ever written into the repo.
The worker's session factory is rebound to the in-memory
TestingSessionLocal so the worker sees the same database as the API.
The fake collector is installed as the module-level
``audit_worker.COLLECTOR`` override (plus a fake robots fetcher),
so the API's synchronous fallback runs the fake instead of
Playwright. Playwright is NOT installed in this environment and no
test here requires it.
"""

import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.models.audit import AuditJob
from app.models.website import Website
from app.repositories.audit import AuditJobRepository
from app.security.permissions import Role
from app.workers import audit_worker
from app.workers.audit_worker import CollectedPage, process_audit_job
from tests.db import TestingSessionLocal
from tests.helpers import (
    add_member_direct,
    make_org,
    make_verified_user,
    make_website,
)


@pytest.fixture(autouse=True)
def _test_storage_and_worker_session(tmp_path, monkeypatch):
    """Point storage at a tmp dir and the worker at the test DB."""
    storage_dir = tmp_path / "storage"
    monkeypatch.setattr(get_settings(), "storage_path", str(storage_dir))
    monkeypatch.setattr(audit_worker, "SESSION_FACTORY", TestingSessionLocal)
    monkeypatch.setattr(audit_worker, "COLLECTOR", None)
    monkeypatch.setattr(audit_worker, "ROBOTS_FETCHER", lambda origin: (set(), True))
    yield
    monkeypatch.undo()


@pytest.fixture()
def owner_setup(client):
    """A verified owner with an org + VERIFIED website."""
    client, user = make_verified_user("owner5@example.com")
    org = make_org(client, "Acme Phase 5")
    website = make_website(client, org["id"], "https://shop5.example.com")
    mark_verified(website["id"])
    return {"client": client, "user": user, "org": org, "website": website}


@pytest.fixture()
def viewer_client(owner_setup):
    """A second user added to the same org as Viewer."""
    client, user = make_verified_user("viewer5@example.com")
    add_member_direct(owner_setup["org"]["id"], user["id"], Role.VIEWER)
    return client


def mark_verified(website_id: str) -> None:
    """Test setup only: flip a website to verified directly in the
    DB (the verification flow itself is covered by Phase 2 tests)."""
    db = TestingSessionLocal()
    try:
        site = db.get(Website, uuid.UUID(website_id))
        site.status = "verified"
        db.commit()
    finally:
        db.close()


def make_fake_collector(*, broken: bool = False, slow: float = 0.0, fail_start: bool = False):
    """Fake collector: synthetic pages for https://shop5.example.com.

    start (/) -> title + meta, links to /products and /about.
    /products -> empty title, no meta description.
    /about -> title + meta; links to /gone when ``broken``.
    /gone -> HTTP 404 (only reached when ``broken``).
    An https://other.example.com link on the start page must never
    be crawled (off-domain). ``fail_start`` makes the start page
    raise, for the worker-direct failure test.
    """
    base = "https://shop5.example.com"

    def fake_collect(url: str, *, timeout_seconds: int = 30, domain=None):
        if slow:
            time.sleep(slow)
        if fail_start and url == base:
            raise RuntimeError("boom: browser could not start")
        pages = {
            base: CollectedPage(
                url=url, final_url=url, title="Shop", status_code=200,
                load_ms=120, has_meta_description=True,
                forms_count=1, buttons_count=3,
                links=[f"{base}/products", f"{base}/about",
                       "https://other.example.com/evil"],
                html=b"<html><head><title>Shop</title></head></html>",
                screenshot=b"fake-png-bytes",
            ),
            f"{base}/products": CollectedPage(
                url=url, final_url=url, title="", status_code=200,
                load_ms=80, has_meta_description=False,
                links=[],
                html=b"<html><head></head></html>",
                screenshot=b"fake-png-bytes",
            ),
            f"{base}/about": CollectedPage(
                url=url, final_url=url, title="About", status_code=200,
                load_ms=90, has_meta_description=True,
                links=[f"{base}/gone"] if broken else [],
                html=b"<html><head><title>About</title></head></html>",
                screenshot=b"fake-png-bytes",
            ),
            f"{base}/gone": CollectedPage(
                url=url, final_url=url, title="Gone", status_code=404,
                load_ms=50, has_meta_description=False,
                links=[],
                html=b"<html><head></head></html>",
                screenshot=b"fake-png-bytes",
            ),
        }
        if url not in pages:
            raise RuntimeError(f"fake collector has no page for {url}")
        return pages[url]

    return fake_collect


def wait_for_audit(client: TestClient, job_id: str, timeout: float = 10.0) -> dict:
    """Poll GET /audits/{id} until a terminal status (or timeout)."""
    deadline = time.monotonic() + timeout
    last: dict = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/audits/{job_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] in (
            "completed", "partially_succeeded", "failed", "cancelled",
        ):
            return last
        time.sleep(0.1)
    raise AssertionError(f"audit {job_id} did not finish in {timeout}s; last={last}")


def start_audit(client: TestClient, website_id: str, payload: dict | None = None):
    return client.post(
        f"/api/v1/websites/{website_id}/audits",
        json=payload if payload is not None else {},
    )


def make_job_direct(owner_setup, config: dict | None = None) -> str:
    """Test setup only: insert a queued AuditJob row directly, so
    the worker can be called without the API's sync fallback also
    running it."""
    db = TestingSessionLocal()
    try:
        job = AuditJobRepository(db).create(
            website_id=uuid.UUID(owner_setup["website"]["id"]),
            organization_id=uuid.UUID(owner_setup["org"]["id"]),
            config=config or {"start_url": "https://shop5.example.com",
                              "max_pages": 20, "max_depth": 2,
                              "allowed_page_types": [],
                              "per_page_timeout_seconds": 30},
            created_by=uuid.UUID(owner_setup["user"]["id"]),
        )
        db.commit()
        return str(job.id)
    finally:
        db.close()


# --- Start validation ------------------------------------------------------


def test_start_rejected_for_unverified_website(owner_setup):
    client = owner_setup["client"]
    org_id = owner_setup["org"]["id"]
    pending = make_website(client, org_id, "https://pending5.example.com")
    response = start_audit(client, pending["id"])
    assert response.status_code == 409, response.text
    assert "verified" in response.json()["error"]["message"]


def test_start_rejected_for_other_org_website(owner_setup):
    outsider, _ = make_verified_user("outsider5@example.com")
    response = start_audit(outsider, owner_setup["website"]["id"])
    assert response.status_code == 404, response.text


def test_viewer_cannot_start_audit(owner_setup, viewer_client):
    response = start_audit(viewer_client, owner_setup["website"]["id"])
    assert response.status_code == 403, response.text


def test_start_rejects_off_domain_start_url(owner_setup):
    response = start_audit(
        owner_setup["client"], owner_setup["website"]["id"],
        {"start_url": "https://other.example.com/page"},
    )
    assert response.status_code == 400, response.text


def test_start_rejects_caps(owner_setup):
    client = owner_setup["client"]
    website_id = owner_setup["website"]["id"]
    assert start_audit(client, website_id, {"max_pages": 101}).status_code == 400
    assert start_audit(client, website_id, {"max_pages": 0}).status_code == 400
    assert start_audit(client, website_id, {"max_depth": 4}).status_code == 400
    assert start_audit(
        client, website_id, {"per_page_timeout_seconds": 0}
    ).status_code == 400


def test_start_returns_202_queued(owner_setup, monkeypatch):
    monkeypatch.setattr(audit_worker, "COLLECTOR", make_fake_collector())
    response = start_audit(owner_setup["client"], owner_setup["website"]["id"])
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "queued"
    assert body["job_id"]


# --- Happy path (fake collector, via the API sync fallback) -----------------


def test_happy_path_completed_with_pages_evidence_findings(owner_setup, monkeypatch):
    monkeypatch.setattr(audit_worker, "COLLECTOR", make_fake_collector())
    client = owner_setup["client"]
    website_id = owner_setup["website"]["id"]
    started = start_audit(client, website_id)
    assert started.status_code == 202, started.text
    job_id = started.json()["job_id"]
    job = wait_for_audit(client, job_id)
    assert job["status"] == "completed", job
    assert job["progress"] == 100
    assert job["pages_collected"] == 3
    assert job["pages_failed"] == 0
    assert job["pages_total"] == 3
    assert job["robots_respected"] is True
    assert job["config"]["start_url"] == "https://shop5.example.com"
    assert job["config"]["max_pages"] == 20
    assert job["finished_at"] is not None

    pages = client.get(f"/api/v1/audits/{job_id}/pages").json()
    assert pages["total"] == 3
    urls = {p["url"] for p in pages["items"]}
    assert urls == {
        "https://shop5.example.com",
        "https://shop5.example.com/products",
        "https://shop5.example.com/about",
    }
    # Off-domain link was never crawled.
    assert not any("other.example.com" in u for u in urls)
    products = next(p for p in pages["items"] if p["url"].endswith("/products"))
    assert products["status"] == "collected"
    assert products["title"] in ("", None)
    assert products["has_meta_description"] is False

    findings = client.get(f"/api/v1/audits/{job_id}/findings").json()
    assert findings["total"] == 2, findings
    codes = {(f["check_code"], f["page_id"]) for f in findings["items"]}
    assert ("missing_title", products["id"]) in codes
    assert ("missing_meta_description", products["id"]) in codes
    # Every finding links to evidence (the page screenshot).
    assert all(f["evidence_id"] for f in findings["items"])
    # No scores / severity anywhere in the findings.
    assert not any("score" in f["message"].lower() for f in findings["items"])

    evidence = client.get(f"/api/v1/audits/{job_id}/evidence").json()
    assert evidence["total"] == 6, evidence  # screenshot + snapshot x 3 pages
    kinds = {e["kind"] for e in evidence["items"]}
    assert kinds == {"screenshot", "html_snapshot"}
    assert all(e["stored_path"].startswith(f"audits/{job_id}/") for e in evidence["items"])


def test_partially_succeeded_when_a_page_fails(owner_setup, monkeypatch):
    monkeypatch.setattr(audit_worker, "COLLECTOR", make_fake_collector(broken=True))
    client = owner_setup["client"]
    started = start_audit(client, owner_setup["website"]["id"])
    assert started.status_code == 202, started.text
    job = wait_for_audit(client, started.json()["job_id"])
    assert job["status"] == "partially_succeeded", job
    assert job["pages_collected"] == 3
    assert job["pages_failed"] == 1
    job_id = job["id"]
    pages = client.get(f"/api/v1/audits/{job_id}/pages").json()
    gone = next(p for p in pages["items"] if p["url"].endswith("/gone"))
    assert gone["status"] == "failed"
    assert gone["status_code"] == 404
    findings = client.get(f"/api/v1/audits/{job_id}/findings").json()
    codes = {f["check_code"] for f in findings["items"]}
    assert "http_error" in codes
    assert "broken_link" in codes
    broken = next(f for f in findings["items"] if f["check_code"] == "broken_link")
    about = next(p for p in pages["items"] if p["url"].endswith("/about"))
    assert broken["page_id"] == about["id"]
    assert "gone" in broken["message"]


def test_list_audits_for_website(owner_setup, monkeypatch):
    monkeypatch.setattr(audit_worker, "COLLECTOR", make_fake_collector())
    client = owner_setup["client"]
    website_id = owner_setup["website"]["id"]
    first = start_audit(client, website_id)
    assert first.status_code == 202, first.text
    wait_for_audit(client, first.json()["job_id"])
    second = start_audit(client, website_id)
    assert second.status_code == 202, second.text
    body = client.get(f"/api/v1/websites/{website_id}/audits").json()
    assert body["total"] == 2
    assert {item["id"] for item in body["items"]} == {
        first.json()["job_id"], second.json()["job_id"],
    }


# --- Cancel -----------------------------------------------------------------


def _set_job_status(job_id: str, status: str) -> None:
    """Test setup only: flip a job's status directly in the DB."""
    db = TestingSessionLocal()
    try:
        job = db.get(AuditJob, uuid.UUID(job_id))
        job.status = status
        db.commit()
    finally:
        db.close()


def test_cancel_from_queued(owner_setup):
    job_id = make_job_direct(owner_setup)
    response = owner_setup["client"].post(f"/api/v1/audits/{job_id}/cancel")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"
    assert response.json()["finished_at"] is not None


def test_cancel_from_running(owner_setup):
    job_id = make_job_direct(owner_setup)
    _set_job_status(job_id, "running")
    response = owner_setup["client"].post(f"/api/v1/audits/{job_id}/cancel")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"


def test_cancel_of_completed_audit_is_409(owner_setup, monkeypatch):
    monkeypatch.setattr(audit_worker, "COLLECTOR", make_fake_collector())
    client = owner_setup["client"]
    started = start_audit(client, owner_setup["website"]["id"])
    job = wait_for_audit(client, started.json()["job_id"])
    assert job["status"] == "completed"
    response = client.post(f"/api/v1/audits/{job['id']}/cancel")
    assert response.status_code == 409, response.text


def test_viewer_cannot_cancel(owner_setup, viewer_client):
    job_id = make_job_direct(owner_setup)
    response = viewer_client.post(f"/api/v1/audits/{job_id}/cancel")
    assert response.status_code == 403, response.text


# --- Tenant isolation / reads ----------------------------------------------


def test_tenant_isolation_on_reads(owner_setup, viewer_client):
    client = owner_setup["client"]
    outsider, _ = make_verified_user("outsider5b@example.com")
    started = start_audit(client, owner_setup["website"]["id"])
    assert started.status_code == 202, started.text
    job_id = started.json()["job_id"]
    # Non-member: 404 everywhere (job indistinguishable from missing).
    assert outsider.get(f"/api/v1/audits/{job_id}").status_code == 404
    assert outsider.get(f"/api/v1/audits/{job_id}/pages").status_code == 404
    assert outsider.get(f"/api/v1/audits/{job_id}/findings").status_code == 404
    assert outsider.get(f"/api/v1/audits/{job_id}/evidence").status_code == 404
    assert outsider.get(
        f"/api/v1/websites/{owner_setup['website']['id']}/audits"
    ).status_code == 404
    # Viewer in the same org may read.
    assert viewer_client.get(f"/api/v1/audits/{job_id}").status_code == 200
    assert viewer_client.get(f"/api/v1/audits/{job_id}/pages").status_code == 200


def test_unauthenticated_gets_401(owner_setup):
    anonymous = TestClient(app)
    response = anonymous.get(f"/api/v1/websites/{owner_setup['website']['id']}/audits")
    assert response.status_code == 401, response.text


# --- Evidence file -----------------------------------------------------------


def test_evidence_file_endpoint(owner_setup, monkeypatch):
    monkeypatch.setattr(audit_worker, "COLLECTOR", make_fake_collector())
    client = owner_setup["client"]
    started = start_audit(client, owner_setup["website"]["id"])
    job = wait_for_audit(client, started.json()["job_id"])
    assert job["status"] == "completed"
    job_id = job["id"]
    evidence = client.get(f"/api/v1/audits/{job_id}/evidence").json()
    screenshot = next(e for e in evidence["items"] if e["kind"] == "screenshot")
    response = client.get(
        f"/api/v1/audits/{job_id}/evidence/{screenshot['id']}/file"
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("image/png")
    assert response.content == b"fake-png-bytes"
    snapshot = next(e for e in evidence["items"] if e["kind"] == "html_snapshot")
    html_response = client.get(
        f"/api/v1/audits/{job_id}/evidence/{snapshot['id']}/file"
    )
    assert html_response.status_code == 200
    assert html_response.headers["content-type"].startswith("text/html")
    # Unknown evidence id -> 404; outsider -> 404.
    assert client.get(
        f"/api/v1/audits/{job_id}/evidence/{uuid.uuid4()}/file"
    ).status_code == 404
    outsider, _ = make_verified_user("outsider5c@example.com")
    assert outsider.get(
        f"/api/v1/audits/{job_id}/evidence/{screenshot['id']}/file"
    ).status_code == 404


# --- Worker called directly --------------------------------------------------


def test_worker_direct_start_page_failure(owner_setup):
    job_id = make_job_direct(owner_setup)
    db = TestingSessionLocal()
    try:
        result = process_audit_job(
            job_id, db=db,
            collector=make_fake_collector(fail_start=True),
            robots_fetcher=lambda origin: (set(), True),
        )
    finally:
        db.close()
    assert result["status"] == "failed", result
    client = owner_setup["client"]
    job = client.get(f"/api/v1/audits/{job_id}").json()
    assert job["status"] == "failed"
    assert job["error_message"]
    assert "boom" in job["error_message"]
    assert job["pages_failed"] == 1


def test_worker_direct_unknown_job_returns_not_found(client):
    # NOTE: the ``client`` fixture is needed: it creates the tables.
    db = TestingSessionLocal()
    try:
        result = process_audit_job(str(uuid.uuid4()), db=db)
    finally:
        db.close()
    assert result["status"] == "not_found"


def test_worker_does_not_overwrite_cancellation(owner_setup):
    """A job cancelled while queued stays cancelled when the worker
    (eventually) picks it up: terminal jobs are immutable."""
    job_id = make_job_direct(owner_setup)
    _set_job_status(job_id, "cancelled")
    db = TestingSessionLocal()
    try:
        result = process_audit_job(
            job_id, db=db,
            collector=make_fake_collector(),
            robots_fetcher=lambda origin: (set(), True),
        )
    finally:
        db.close()
    assert result["status"] == "cancelled", result
    job = owner_setup["client"].get(f"/api/v1/audits/{job_id}").json()
    assert job["status"] == "cancelled"
    assert job["pages_total"] == 0

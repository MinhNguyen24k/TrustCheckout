"""Audit API tests (Phase 5, Workflow 3).

The Playwright browser is replaced by a fake collector (monkeypatched
``build_collector``), so no real network or browser is needed: the
tests exercise the real API, service, dispatch and runner against a
fake site map. The real browser path is covered by
``test_audit_runner.py``'s Playwright-missing test and by the live
curl verification in the delivery report.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from pathlib import Path

import app.services.website_verification as verifier
from app.services.audit_collector import PageResult, PlaywrightNotAvailableError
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

SITE = {
    "https://shop.example.com/": (
        "Shop",
        200,
        "<html><head><title>Shop</title></head><body>home</body></html>",
        [
            "https://shop.example.com/cart",
            "https://shop.example.com/checkout",
            "https://shop.example.com/about",
            "https://external.example.org/",
        ],
    ),
    "https://shop.example.com/cart": (
        "Cart",
        200,
        "<html><head><title>Cart</title></head><body>cart</body></html>",
        [],
    ),
    "https://shop.example.com/checkout": (
        "Checkout",
        200,
        "<html><head><title>Checkout</title></head><body>checkout</body></html>",
        [],
    ),
    "https://shop.example.com/about": (
        "About",
        200,
        "<html><head><title>About</title></head><body>about</body></html>",
        [],
    ),
}


class FakeCollector:
    """Returns the pages in SITE; links are followed by the runner."""

    def __init__(self, fail_urls: set[str] | None = None, fail_status: dict | None = None):
        self.fail_urls = fail_urls or set()
        self.fail_status = fail_status or {}
        self.fetched: list[str] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return None

    async def fetch(self, url: str, capture_screenshot: bool = False) -> PageResult:
        self.fetched.append(url)
        if url in self.fail_urls:
            raise RuntimeError("connection reset by peer")
        if url not in SITE:
            # Any other same-domain URL: a plain page with no links.
            return PageResult(
                url=url,
                title="Page",
                status_code=200,
                load_time_ms=12,
                html="<html><head><title>Page</title></head><body>page</body></html>",
                links=[],
            )
        title, status, html, links = SITE[url]
        status = self.fail_status.get(url, status)
        return PageResult(
            url=url,
            title=title,
            status_code=status,
            load_time_ms=12,
            html=html,
            links=links,
        )


class MissingBrowserCollector:
    async def __aenter__(self):
        raise PlaywrightNotAvailableError(
            "Playwright Chromium browser is not installed. Run: playwright install chromium"
        )

    async def __aexit__(self, *exc_info):
        return None


class BrokenStartCollector:
    """Simulates the Playwright driver process failing to start:
    ``__aenter__`` raises a plain (non-Playwright) error, as the
    real ``async_playwright().start()`` used to do before it was
    wrapped. The runner's safety net must turn this into a FAILED
    job, never a stuck RUNNING job or a 500."""

    async def __aenter__(self):
        raise RuntimeError("playwright driver process exited unexpectedly")

    async def __aexit__(self, *exc_info):
        return None


class NotImplementedStartCollector:
    """Simulates Alan's exact live failure (2026-12-05): on Windows
    with a SelectorEventLoop, ``async_playwright().start()`` raises
    a bare ``NotImplementedError`` from
    ``BaseEventLoop._make_subprocess_transport`` — ``str()`` of it
    is empty, so the failure reason must still name the exception
    and the create endpoint must return 202, never 500."""

    async def __aenter__(self):
        raise NotImplementedError

    async def __aexit__(self, *exc_info):
        return None


class SlowCollector(FakeCollector):
    """A collector that takes ~2 s to start: proves the create
    request returns 202 while the crawl is still running instead
    of blocking until it finishes (2026-12-05: the frontend's
    15 s axios timeout fired on a real 20-page crawl)."""

    async def __aenter__(self):
        await asyncio.sleep(2.0)
        return self


TERMINAL_JOB_STATUSES = {"completed", "partially_completed", "failed", "cancelled"}


def _wait_for_job(client, org_id, website_id, job_id, timeout=15.0):
    """Poll the job until it reaches a terminal status and return
    it. The inline crawl now runs in the background (2026-12-05):
    POST /audits returns 202 while the job is still running, so
    any assertion on the final status must wait for it here.

    For a completed/partially_completed job, also wait for the
    automatic detection run to finish: the job row is committed
    as completed BEFORE detection runs, so findings are only
    visible once a detection run reaches a terminal status."""
    deadline = time.monotonic() + timeout
    job = None
    while time.monotonic() < deadline:
        response = client.get(f"{_audits_url(org_id, website_id)}/{job_id}")
        assert response.status_code == 200, response.text
        job = response.json()
        if job["status"] in TERMINAL_JOB_STATUSES:
            if job["status"] in {"completed", "partially_completed"}:
                if _detection_finished(client, org_id, website_id, job_id):
                    return job
            else:
                return job
        time.sleep(0.05)
    raise AssertionError(
        f"audit {job_id} did not finish within {timeout}s "
        f"(last status: {job['status'] if job else 'unknown'})"
    )


def _detection_finished(client, org_id, website_id, job_id):
    """True when a detection run for the job reached a terminal
    status. Its findings are committed together with the run's
    completion, so they are visible from here on."""
    runs = client.get(
        f"/api/v1/organizations/{org_id}/websites/{website_id}/audits/{job_id}/detection-runs"
    )
    if runs.status_code != 200:
        return False
    return any(item["status"] in {"completed", "failed"} for item in runs.json()["items"])


def _verified_website(client, org_id, url="https://shop.example.com", monkeypatch=None):
    body = create_website(client, org_id, url)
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


def _audits_url(org_id, website_id):
    return f"/api/v1/organizations/{org_id}/websites/{website_id}/audits"


def test_create_audit_pending_verification_website_runs(client, monkeypatch):
    """2026-12-05 (Alan's decision): ownership verification is not a
    prerequisite — a website still in pending_verification can be
    audited (own site or competitor's)."""
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector", lambda settings: FakeCollector()
    )
    response = client.post(_audits_url(org["id"], website["id"]), json={"max_pages": 5})
    assert response.status_code == 202, response.text
    job = _wait_for_job(client, org["id"], website["id"], response.json()["job"]["id"])
    assert job["status"] == "completed"
    assert job["pages_collected"] == 4


def test_create_audit_verification_failed_website_runs(client, monkeypatch):
    """2026-12-05: a website whose verification failed can be audited
    too — verification is an optional ownership proof only."""
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]

    async def fake_fetch_no_tag(fetch_url: str) -> str:
        return "<html><head><title>Shop</title></head><body>no tag here</body></html>"

    monkeypatch.setattr(verifier, "fetch_url_text", fake_fetch_no_tag)
    response = client.post(f"/api/v1/organizations/{org['id']}/websites/{website['id']}/verify")
    assert response.status_code == 200, response.text
    assert response.json()["verified"] is False
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector", lambda settings: FakeCollector()
    )
    response = client.post(_audits_url(org["id"], website["id"]), json={"max_pages": 5})
    assert response.status_code == 202, response.text
    job = _wait_for_job(client, org["id"], website["id"], response.json()["job"]["id"])
    assert job["status"] == "completed"
    assert job["pages_collected"] == 4


def test_create_audit_archived_website_is_409(client):
    """Only an archived website is refused: archived sites are never
    scanned."""
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    archived = client.post(f"/api/v1/organizations/{org['id']}/websites/{website['id']}/archive")
    assert archived.status_code == 200, archived.text
    response = client.post(_audits_url(org["id"], website["id"]), json={"max_pages": 5})
    assert response.status_code == 409, response.text
    assert "archived" in response.json()["error"]["message"]


def test_create_audit_verified_runs_inline_and_report(client, monkeypatch):
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector", lambda settings: FakeCollector()
    )
    response = client.post(_audits_url(org["id"], website["id"]), json={})
    assert response.status_code == 202, response.text
    body = response.json()
    # No Redis in tests, so the job runs in the background in the
    # API process (2026-12-05: POST no longer blocks on the crawl).
    assert body["execution_mode"] == "inline"
    job = _wait_for_job(client, org["id"], website["id"], body["job"]["id"])
    assert job["status"] == "completed"
    assert job["pages_collected"] == 4  # home + cart + checkout + about
    assert job["pages_failed"] == 0
    assert job["progress"] == 100
    assert job["started_at"] and job["finished_at"]

    report = client.get(f"{_audits_url(org['id'], website['id'])}/{job['id']}/report")
    assert report.status_code == 200, report.text
    report_body = report.json()
    assert report_body["summary"]["pages_collected"] == 4
    assert report_body["summary"]["pages_failed"] == 0
    assert report_body["summary"]["pages_attempted"] == 4
    assert report_body["summary"]["evidence_files"] == 4
    # Phase 6: detection ran automatically on completion; these
    # plain fixture pages contain no pattern, so the counts are
    # real zeroes, not null.
    assert report_body["summary"]["findings"] == {
        "total": 0,
        # by_category lists every PatternCategory value (batch #25:
        # 7 Mathur types + the 2 deprecated ones), all zero here.
        "by_category": {
            "scarcity": 0,
            "urgency": 0,
            "sneaking": 0,
            "forced_action": 0,
            "misdirection": 0,
            "social_proof": 0,
            "obstruction": 0,
            "hidden_costs": 0,
            "preselection": 0,
        },
        "by_status": {"unreviewed": 0, "confirmed": 0, "dismissed": 0, "false_positive": 0},
        "by_severity": {"low": 0, "medium": 0, "high": 0},
    }
    assert report_body["summary"]["detection_runs"] == 1
    urls = [p["url"] for p in report_body["pages"]]
    assert urls[0] == "https://shop.example.com/"
    assert "https://external.example.org/" not in urls  # off-domain link never followed
    assert all(p["status"] == "collected" for p in report_body["pages"])
    assert all(p["load_time_ms"] == 12 for p in report_body["pages"])
    # Evidence files really exist on disk under the test STORAGE_PATH.
    import os

    storage = Path(os.environ["STORAGE_PATH"])
    for evidence in report_body["evidences"]:
        assert (storage / evidence["stored_filename"]).exists()
        assert evidence["kind"] == "html_snapshot"

    overview = client.get(f"/api/v1/organizations/{org['id']}/overview").json()
    assert overview["modules"]["audits"] == {
        "status": "available",
        "phase": 5,
        "label": "Website Audit (Playwright crawl) is available.",
        "count": 1,
    }


def test_create_audit_returns_202_while_inline_crawl_still_running(client, monkeypatch):
    """2026-12-05: the inline crawl used to block POST /audits
    until it finished, so a real crawl hit the frontend's 15 s
    timeout. The request must now return 202 in milliseconds
    while the job is still running, and the background task must
    finish the job afterwards."""
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector", lambda settings: SlowCollector()
    )
    started = time.monotonic()
    response = client.post(_audits_url(org["id"], website["id"]), json={})
    elapsed = time.monotonic() - started
    assert response.status_code == 202, response.text
    # The collector sleeps 2 s before the first page; the request
    # must not have waited for it.
    assert elapsed < 1.5, f"POST took {elapsed:.2f}s — the inline crawl blocked the request"
    body = response.json()
    assert body["execution_mode"] == "inline"
    job = body["job"]
    assert job["status"] in {"queued", "running"}
    # The background task finishes the job afterwards.
    finished = _wait_for_job(client, org["id"], website["id"], job["id"])
    assert finished["status"] == "completed"
    assert finished["pages_collected"] == 4


def test_create_audit_partial_failure(client, monkeypatch):
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector",
        lambda settings: FakeCollector(fail_urls={"https://shop.example.com/checkout"}),
    )
    response = client.post(_audits_url(org["id"], website["id"]), json={})
    assert response.status_code == 202, response.text
    job = _wait_for_job(client, org["id"], website["id"], response.json()["job"]["id"])
    assert job["status"] == "partially_completed"
    assert job["pages_collected"] == 3
    assert job["pages_failed"] == 1
    assert "1 page(s) failed" in job["failure_reason"]

    report = client.get(f"{_audits_url(org['id'], website['id'])}/{job['id']}/report").json()
    failed = [p for p in report["pages"] if p["status"] == "failed"]
    assert len(failed) == 1
    assert failed[0]["url"] == "https://shop.example.com/checkout"
    assert "connection reset" in failed[0]["error"]


def test_create_audit_http_error_page_is_failed_not_fatal(client, monkeypatch):
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector",
        lambda settings: FakeCollector(fail_status={"https://shop.example.com/about": 500}),
    )
    job = _wait_for_job(
        client,
        org["id"],
        website["id"],
        client.post(_audits_url(org["id"], website["id"]), json={}).json()["job"]["id"],
    )
    assert job["status"] == "partially_completed"
    assert job["pages_failed"] == 1


def test_create_audit_missing_browser_fails_loudly(client, monkeypatch):
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector",
        lambda settings: MissingBrowserCollector(),
    )
    response = client.post(_audits_url(org["id"], website["id"]), json={})
    assert response.status_code == 202, response.text
    job = _wait_for_job(client, org["id"], website["id"], response.json()["job"]["id"])
    assert job["status"] == "failed"
    assert "playwright install chromium" in job["failure_reason"]
    assert job["pages_collected"] == 0


def test_create_audit_driver_start_failure_returns_202_failed_job(client, monkeypatch):
    """2026-12-05: a collector whose start() raises used to leave
    the job stuck RUNNING and 500 the create request (inline
    dispatch ran the job synchronously in the request). The
    runner's safety net must fail the job with a reason and the
    endpoint must still return 202 — now with the job finishing
    in the background."""
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector",
        lambda settings: BrokenStartCollector(),
    )
    response = client.post(_audits_url(org["id"], website["id"]), json={})
    assert response.status_code == 202, response.text
    job = _wait_for_job(client, org["id"], website["id"], response.json()["job"]["id"])
    assert job["status"] == "failed"
    assert "driver process exited" in job["failure_reason"]
    assert job["finished_at"] is not None
    # The failure is really persisted, not just in the response.
    listing = client.get(_audits_url(org["id"], website["id"])).json()
    assert listing["items"][0]["status"] == "failed"
    assert "driver process exited" in listing["items"][0]["failure_reason"]


def test_create_audit_selector_loop_failure_returns_202_failed_job(client, monkeypatch):
    """2026-12-05 (Alan's backend traceback): a bare
    NotImplementedError from the Playwright driver start — the
    Windows SelectorEventLoop failure — must fail the job with a
    reason naming the exception, and the endpoint must still
    return 202, never 500."""
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector",
        lambda settings: NotImplementedStartCollector(),
    )
    response = client.post(_audits_url(org["id"], website["id"]), json={})
    assert response.status_code == 202, response.text
    job = _wait_for_job(client, org["id"], website["id"], response.json()["job"]["id"])
    assert job["status"] == "failed"
    assert "NotImplementedError" in job["failure_reason"]
    # The install hint is wrong for a loop failure — the reason
    # must name the Proactor loop fix instead (2026-12-05: Alan's
    # job e02cb3b8 showed the misleading hint).
    assert "playwright install chromium" not in job["failure_reason"]
    assert "Proactor" in job["failure_reason"]
    assert job["finished_at"] is not None
    # The failure is really persisted, not just in the response.
    listing = client.get(_audits_url(org["id"], website["id"])).json()
    assert listing["items"][0]["status"] == "failed"
    assert "NotImplementedError" in listing["items"][0]["failure_reason"]
    assert "playwright install chromium" not in listing["items"][0]["failure_reason"]


def test_create_audit_max_pages_and_start_url_rules(client, monkeypatch):
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector", lambda settings: FakeCollector()
    )
    created = client.post(_audits_url(org["id"], website["id"]), json={"max_pages": 1}).json()[
        "job"
    ]
    job = _wait_for_job(client, org["id"], website["id"], created["id"])
    assert job["status"] == "completed"
    assert job["pages_collected"] == 1  # homepage only

    response = client.post(
        _audits_url(org["id"], website["id"]),
        json={"start_url": "https://other.example.com/page"},
    )
    assert response.status_code == 422, response.text

    response = client.post(_audits_url(org["id"], website["id"]), json={"max_pages": 101})
    assert response.status_code == 422  # pydantic bound, not a silent clamp


def test_list_get_and_status_filter(client, monkeypatch):
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector", lambda settings: FakeCollector()
    )
    job = _wait_for_job(
        client,
        org["id"],
        website["id"],
        client.post(_audits_url(org["id"], website["id"]), json={}).json()["job"]["id"],
    )
    listing = client.get(_audits_url(org["id"], website["id"])).json()
    assert listing["total"] == 1
    assert listing["items"][0]["id"] == job["id"]
    assert client.get(f"{_audits_url(org['id'], website['id'])}?status=failed").json()["total"] == 0
    assert (
        client.get(f"{_audits_url(org['id'], website['id'])}?status=completed").json()["total"] == 1
    )
    fetched = client.get(f"{_audits_url(org['id'], website['id'])}/{job['id']}").json()
    assert fetched["id"] == job["id"]
    assert client.get(f"{_audits_url(org['id'], website['id'])}/{uuid.uuid4()}").status_code == 404


def test_cancel_queued_audit_and_cancel_completed_is_409(client, monkeypatch):
    _, org, _ = authed_org(client)
    # Phase B: the Free plan allows 1 audit/month; this test creates 2.
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "growth")
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)

    async def fake_dispatch(db, job, settings):
        return "rq"  # pretend the worker took it; the job stays queued

    monkeypatch.setattr("app.api.v1.audits.dispatch_audit_job", fake_dispatch)
    job = client.post(_audits_url(org["id"], website["id"]), json={}).json()["job"]
    assert job["status"] == "queued"
    cancelled = client.post(f"{_audits_url(org['id'], website['id'])}/{job['id']}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert (
        client.post(f"{_audits_url(org['id'], website['id'])}/{job['id']}/cancel").status_code
        == 409
    )

    # A completed job cannot be cancelled either.
    from app.services.audit_dispatch import dispatch_audit_job as real_dispatch

    monkeypatch.setattr("app.api.v1.audits.dispatch_audit_job", real_dispatch)
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector", lambda settings: FakeCollector()
    )
    done = _wait_for_job(
        client,
        org["id"],
        website["id"],
        client.post(_audits_url(org["id"], website["id"]), json={}).json()["job"]["id"],
    )
    assert done["status"] == "completed"
    assert (
        client.post(f"{_audits_url(org['id'], website['id'])}/{done['id']}/cancel").status_code
        == 409
    )


def test_audit_cross_org_is_404_and_viewer_is_read_only(client, monkeypatch):
    _, org, owner_email = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector", lambda settings: FakeCollector()
    )
    job = _wait_for_job(
        client,
        org["id"],
        website["id"],
        client.post(_audits_url(org["id"], website["id"]), json={}).json()["job"]["id"],
    )

    login_as(client, unique_email("other"))
    assert client.get(_audits_url(org["id"], website["id"])).status_code == 404
    assert client.get(f"{_audits_url(org['id'], website['id'])}/{job['id']}").status_code == 404

    # Viewer member of the org: may read, may not create or cancel.
    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    login(client, owner_email)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": viewer_email, "role": "viewer"},
    )
    assert response.status_code == 201, response.text
    login(client, viewer_email)
    assert client.get(_audits_url(org["id"], website["id"])).status_code == 200
    assert (
        client.get(f"{_audits_url(org['id'], website['id'])}/{job['id']}/report").status_code == 200
    )
    assert client.post(_audits_url(org["id"], website["id"]), json={}).status_code == 403
    assert (
        client.post(f"{_audits_url(org['id'], website['id'])}/{job['id']}/cancel").status_code
        == 403
    )


def test_create_audit_requires_auth(client):
    response = client.post(
        "/api/v1/organizations/00000000-0000-0000-0000-000000000000"
        "/websites/00000000-0000-0000-0000-000000000000/audits",
        json={},
    )
    assert response.status_code == 401


def test_audit_job_for_other_website_is_404(client, monkeypatch):
    _, org, _ = authed_org(client)
    # Phase B: the Free plan allows 1 website; this test needs 2.
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "growth")
    website_a = _verified_website(
        client, org["id"], url="https://a.example.com", monkeypatch=monkeypatch
    )
    website_b = create_website(client, org["id"], "https://b.example.com")["website"]
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector", lambda settings: FakeCollector()
    )
    job = client.post(_audits_url(org["id"], website_a["id"]), json={}).json()["job"]
    # The job belongs to website A; asking for it under website B is 404.
    assert client.get(f"{_audits_url(org['id'], website_b['id'])}/{job['id']}").status_code == 404


# ---------------------------------------------------------------------------
# Evidence file endpoint (batch #8, 2026-12-06).
#
# Screenshots were always captured and stored, but the app never
# showed them: the report only rendered two summary counts and no
# endpoint could fetch a file. These tests pin the new
# GET .../audits/{id}/evidence/{evidence_id} endpoint.
# ---------------------------------------------------------------------------

FAKE_PNG = b"\x89PNG\r\n\x1a\nfake-screenshot-bytes"


class ScreenshotCollector(FakeCollector):
    """Like FakeCollector, but really returns screenshot bytes when
    the job asked for them — the evidence endpoint tests need a
    stored PNG, and the plain FakeCollector returns none."""

    async def fetch(self, url: str, capture_screenshot: bool = False) -> PageResult:
        result = await super().fetch(url, capture_screenshot=capture_screenshot)
        if not capture_screenshot:
            return result
        return PageResult(
            url=result.url,
            title=result.title,
            status_code=result.status_code,
            load_time_ms=result.load_time_ms,
            html=result.html,
            screenshot=FAKE_PNG,
            links=result.links,
        )


def _run_audit_with_screenshots(client, monkeypatch):
    """One completed 4-page audit with screenshots on; returns
    (org, website, job, report_body)."""
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector",
        lambda settings: ScreenshotCollector(),
    )
    response = client.post(
        _audits_url(org["id"], website["id"]),
        json={"max_pages": 5, "capture_screenshots": True},
    )
    assert response.status_code == 202, response.text
    job = _wait_for_job(client, org["id"], website["id"], response.json()["job"]["id"])
    assert job["status"] == "completed"
    report = client.get(f"{_audits_url(org['id'], website['id'])}/{job['id']}/report")
    assert report.status_code == 200, report.text
    return org, website, job, report.json()


def _evidence_url(org_id, website_id, job_id, evidence_id):
    return f"{_audits_url(org_id, website_id)}/{job_id}/evidence/{evidence_id}"


def test_evidence_endpoint_serves_png_and_html(client, monkeypatch):
    """A screenshot returns 200 image/png with the stored bytes;
    an HTML snapshot returns 200 text/html."""
    org, website, job, report_body = _run_audit_with_screenshots(client, monkeypatch)
    assert report_body["summary"]["evidence_files"] == 8  # 4 pages x (html + png)
    png = next(e for e in report_body["evidences"] if e["kind"] == "screenshot")
    html = next(e for e in report_body["evidences"] if e["kind"] == "html_snapshot")

    shot = client.get(_evidence_url(org["id"], website["id"], job["id"], png["id"]))
    assert shot.status_code == 200, shot.text
    assert shot.headers["content-type"].startswith("image/png")
    assert shot.content == FAKE_PNG

    snap = client.get(_evidence_url(org["id"], website["id"], job["id"], html["id"]))
    assert snap.status_code == 200, snap.text
    assert snap.headers["content-type"].startswith("text/html")
    assert b"<html>" in snap.content


def test_evidence_endpoint_requires_auth(client, monkeypatch):
    org, website, job, report_body = _run_audit_with_screenshots(client, monkeypatch)
    evidence_id = report_body["evidences"][0]["id"]
    client.cookies.clear()
    response = client.get(_evidence_url(org["id"], website["id"], job["id"], evidence_id))
    assert response.status_code == 401


def test_evidence_endpoint_cross_org_is_404(client, monkeypatch):
    org, website, job, report_body = _run_audit_with_screenshots(client, monkeypatch)
    evidence_id = report_body["evidences"][0]["id"]
    login_as(client, unique_email("other"))
    response = client.get(_evidence_url(org["id"], website["id"], job["id"], evidence_id))
    assert response.status_code == 404


def test_evidence_endpoint_wrong_job_is_404(client, monkeypatch):
    """The evidence belongs to another job: 404, even in the same org."""
    org, website, job, report_body = _run_audit_with_screenshots(client, monkeypatch)
    evidence_id = report_body["evidences"][0]["id"]
    response = client.get(_evidence_url(org["id"], website["id"], str(uuid.uuid4()), evidence_id))
    assert response.status_code == 404


def test_evidence_endpoint_missing_file_is_404(client, monkeypatch):
    """The row exists but the file was deleted from disk: 404,
    not a 500."""
    import os
    from pathlib import Path

    org, website, job, report_body = _run_audit_with_screenshots(client, monkeypatch)
    evidence = report_body["evidences"][0]
    path = Path(os.environ["STORAGE_PATH"]) / evidence["stored_filename"]
    assert path.exists()
    path.unlink()
    response = client.get(_evidence_url(org["id"], website["id"], job["id"], evidence["id"]))
    assert response.status_code == 404


def test_evidence_endpoint_path_traversal_is_404(client, monkeypatch, tmp_path):
    """A stored_filename escaping the storage root (tampered row)
    must be refused with 404, never served."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.models.audit import AuditEvidence

    org, website, job, report_body = _run_audit_with_screenshots(client, monkeypatch)
    evidence = report_body["evidences"][0]
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    with Session(engine) as session:
        row = session.get(AuditEvidence, uuid.UUID(evidence["id"]))
        assert row is not None
        row.stored_filename = "../escape.png"
        session.commit()
    engine.dispose()
    response = client.get(_evidence_url(org["id"], website["id"], job["id"], evidence["id"]))
    assert response.status_code == 404

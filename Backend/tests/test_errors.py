"""Error envelope + CORS on the unhandled-exception path.

Starlette 1.10 routes a handler registered for ``Exception`` to the
outermost ServerErrorMiddleware, whose 500 bypasses CORSMiddleware:
the browser saw a CORS error and the frontend showed a misleading
"Network Error" instead of the JSON body (seen 2026-12-05, when a
missing-table 500 on register surfaced exactly this way).
``UnhandledErrorMiddleware`` answers from inside CORS, so the 500 must
carry both the JSON envelope and ``Access-Control-Allow-Origin``.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app


def _app_with_boom():
    app = create_app()

    async def _boom():
        raise RuntimeError("boom")

    app.router.add_api_route("/_test/boom", _boom)
    return app


def test_unhandled_error_returns_json_envelope_with_cors_header():
    app = _app_with_boom()
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.get("/_test/boom", headers={"Origin": "http://localhost:5173"})
    assert resp.status_code == 500
    assert resp.json() == {"error": {"code": "internal_error", "message": "Internal server error"}}
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_unhandled_error_without_origin_still_json():
    app = _app_with_boom()
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.get("/_test/boom")
    assert resp.status_code == 500
    assert resp.json()["error"]["code"] == "internal_error"

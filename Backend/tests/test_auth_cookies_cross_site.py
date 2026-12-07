"""Auth-cookie SameSite tests — batch #26.2.

Regression: on the deployed demo the frontend (Vercel) and the API
(Render) are different sites. The auth cookies were set with
``SameSite=Lax``, which browsers never send with a cross-site
fetch — so login returned 200 (the cookies were set) but ``/me``
and ``/refresh`` arrived without a cookie and answered 401, and
the app bounced the user back to the login page. Locally the bug
was invisible because frontend :5173 and backend :8000 share
``localhost`` (same-site).

Fix: prod cookies use ``SameSite=None; Secure``; dev keeps
``Lax`` (``SameSite=None`` without ``Secure`` is rejected by
browsers, and dev runs over plain HTTP). Logout must delete the
cookies with the same attributes, or a ``Secure`` cookie cannot
be overwritten by the deletion.
"""

from __future__ import annotations

from fastapi import Response

from app.api.v1.auth import _clear_auth_cookies, _set_auth_cookies
from app.core.config import Settings
from tests.conftest import register_verified, unique_email


def _prod_settings() -> Settings:
    # Prod validation requires a real secret, no CORS wildcard and
    # the dev verification hook off (see config._validate_production).
    # The hook flag is set explicitly: the working copy's real .env
    # has it on, and pydantic-settings reads .env on construction.
    return Settings(
        env="prod",
        secret_key="test-prod-secret-key",
        cors_origins=["http://localhost:5173"],
        dev_expose_verification_token=False,
    )


def _set_cookie_header(response: Response) -> str:
    # Starlette's MutableHeaders spells it getlist (httpx spells it
    # get_list — the integration tests below use the httpx spelling).
    return " ".join(response.headers.getlist("set-cookie")).lower()


def test_set_auth_cookies_prod_uses_samesite_none_secure():
    response = Response()
    _set_auth_cookies(response, _prod_settings(), "access-token", "refresh-token")
    joined = _set_cookie_header(response)
    assert "tc_access" in joined and "tc_refresh" in joined
    assert "httponly" in joined
    assert "samesite=none" in joined
    assert "secure" in joined
    assert "samesite=lax" not in joined


def test_set_auth_cookies_dev_stays_lax_without_secure():
    response = Response()
    _set_auth_cookies(response, Settings(), "access-token", "refresh-token")
    joined = _set_cookie_header(response)
    assert "samesite=lax" in joined
    assert "samesite=none" not in joined
    # A Secure cookie would never be sent back over plain-HTTP dev.
    assert "secure" not in joined


def test_clear_auth_cookies_prod_matches_set_attributes():
    response = Response()
    _clear_auth_cookies(response, _prod_settings())
    joined = _set_cookie_header(response)
    assert "tc_access" in joined and "tc_refresh" in joined
    assert "samesite=none" in joined
    assert "secure" in joined
    assert "max-age=0" in joined


def test_clear_auth_cookies_dev_stays_lax():
    response = Response()
    _clear_auth_cookies(response, Settings())
    joined = _set_cookie_header(response)
    assert "samesite=lax" in joined
    assert "samesite=none" not in joined
    assert "max-age=0" in joined


def test_login_dev_cookies_stay_lax_and_me_works(client):
    # Dev behaviour is unchanged: Lax cookies, and the cookie jar
    # authenticates /me (same-site localhost).
    email = unique_email()
    register_verified(client, email)
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "CorrectHorse123"}
    )
    assert response.status_code == 200
    joined = " ".join(response.headers.get_list("set-cookie")).lower()
    assert "samesite=lax" in joined
    assert client.get("/api/v1/auth/me").status_code == 200


def test_logout_clears_cookies(client):
    email = unique_email()
    register_verified(client, email)
    client.post("/api/v1/auth/login", json={"email": email, "password": "CorrectHorse123"})
    assert client.get("/api/v1/auth/me").status_code == 200
    logout = client.post("/api/v1/auth/logout")
    assert logout.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401

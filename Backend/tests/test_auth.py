"""Auth tests (Phase 2).

Covers: register / duplicate email / short password, login success
and failure, /me, email verification (valid / invalid / reused),
refresh rotation + reuse rejection, logout revocation, resend
(no email-existence leak), and the documented unverified-login rule:
login is ALLOWED while unverified, /me shows is_email_verified=false,
but creating an organization is forbidden (403) until verified.
"""

from tests.helpers import (
    DEFAULT_PASSWORD,
    login,
    make_unverified_user,
    make_verified_user,
    register,
    verify_from_register_response,
)


def test_register_returns_201_and_dev_verification_url(client):
    response = register(client, "alice@example.com")
    assert response.status_code == 201, response.text
    body = response.json()
    user = body["user"]
    assert user["email"] == "alice@example.com"
    assert user["is_email_verified"] is False
    assert "password" not in body and "password_hash" not in str(body)
    assert body["verification_url"].startswith("http://localhost:5173/verify-email?token=")


def test_register_duplicate_email_returns_409(client):
    assert register(client, "dup@example.com").status_code == 201
    response = register(client, "dup@example.com")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


def test_register_short_password_returns_422(client):
    response = register(client, "short@example.com", password="1234567")
    assert response.status_code == 422


def test_login_wrong_password_and_unknown_email_return_401(client):
    register(client, "bob@example.com")
    assert login(client, "bob@example.com", "WrongPassword1").status_code == 401
    assert login(client, "nobody@example.com", "Whatever123").status_code == 401
    assert login(client, "bob@example.com", "WrongPassword1").json()["error"]["code"] == "unauthorized"


def test_login_success_sets_cookies_and_me_works(client):
    user_client, user = make_verified_user("carol@example.com")
    response = user_client.get("/api/v1/auth/me")
    assert response.status_code == 200
    assert response.json()["email"] == "carol@example.com"
    assert response.json()["is_email_verified"] is True
    # A fresh login response carries both HttpOnly cookies.
    login_response = login(user_client, "carol@example.com")
    assert login_response.status_code == 200
    assert "tc_access" in login_response.cookies
    assert "tc_refresh" in login_response.cookies
    assert login_response.json()["access_token"]


def test_me_without_auth_returns_401(client):
    assert client.get("/api/v1/auth/me").status_code == 401


def test_verify_email_valid_invalid_and_reused(client):
    response = register(client, "dave@example.com")
    assert response.status_code == 201
    bad = client.get("/api/v1/auth/verify-email", params={"token": "not-a-real-token"})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "validation_error"
    ok = verify_from_register_response(client, response)
    assert ok.status_code == 200
    assert ok.json() == {"ok": True, "email": "dave@example.com"}
    # Reusing the same token must fail.
    token = response.json()["verification_url"].split("token=")[1]
    reused = client.get("/api/v1/auth/verify-email", params={"token": token})
    assert reused.status_code == 400


def test_refresh_rotates_and_old_refresh_token_is_rejected(client):
    user_client, _user = make_verified_user("erin@example.com")
    login_response = login(user_client, "erin@example.com")
    old_refresh = login_response.cookies["tc_refresh"]
    refreshed = user_client.post("/api/v1/auth/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"]
    assert refreshed.json()["access_token"] != login_response.json()["access_token"]
    # The old refresh token must no longer work (rotation). The
    # logged-in client's jar now holds the NEW token, so replay the
    # OLD token from a bare client with no jar.
    from fastapi.testclient import TestClient

    from app.main import app

    bare = TestClient(app)
    stale = bare.post("/api/v1/auth/refresh", cookies={"tc_refresh": old_refresh})
    assert stale.status_code == 401


def test_logout_revokes_session_and_clears_cookies(client):
    user_client, _user = make_verified_user("frank@example.com")
    login_response = login(user_client, "frank@example.com")
    refresh_token = login_response.cookies["tc_refresh"]
    response = user_client.post("/api/v1/auth/logout")
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    from fastapi.testclient import TestClient

    from app.main import app

    bare = TestClient(app)
    assert bare.post("/api/v1/auth/refresh", cookies={"tc_refresh": refresh_token}).status_code == 401


def test_resend_verification_never_reveals_whether_email_exists(client):
    # Unknown email: still ok:true.
    assert client.post(
        "/api/v1/auth/resend-verification", json={"email": "ghost@example.com"}
    ).json() == {"ok": True, "verification_url": None}
    # Verified user: ok:true, no new link.
    make_verified_user("grace@example.com")
    response = client.post(
        "/api/v1/auth/resend-verification", json={"email": "grace@example.com"}
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True, "verification_url": None}
    # Unverified user: ok:true WITH a fresh dev-only link.
    unverified_client, _ = make_unverified_user("henry@example.com")
    response = unverified_client.post(
        "/api/v1/auth/resend-verification", json={"email": "henry@example.com"}
    )
    assert response.status_code == 200
    assert response.json()["verification_url"]


def test_unverified_user_can_login_but_cannot_create_organization(client):
    user_client, user = make_unverified_user("ivan@example.com")
    assert user["is_email_verified"] is False
    me = user_client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["is_email_verified"] is False
    org = user_client.post("/api/v1/organizations", json={"name": "Nope Corp"})
    assert org.status_code == 403
    assert org.json()["error"]["code"] == "forbidden"

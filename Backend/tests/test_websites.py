"""Website tests (Phase 2).

Covers: URL validation + normalisation, the GLOBAL domain-duplicate
rule (409 in the same org and in a different org), list/filter,
update (URL is immutable in Phase 2), archive/restore, and the
verification start/check flow. The verification fetch is faked with
``monkeypatch`` on ``website_service.fetch_url_content`` — no real
network access happens in these tests.
"""

from app.services import website_service
from tests.helpers import make_org, make_verified_user, make_website


def test_url_validation_rejects_bad_urls(client):
    owner_client, _ = make_verified_user("web-owner@example.com")
    org = make_org(owner_client, "Web Corp")
    bad_urls = [
        "ftp://example.com",                      # wrong scheme
        "http://localhost:8000",                  # localhost
        "http://127.0.0.1:8000",                  # loopback IP
        "http://192.168.1.10/shop",               # private IP
        "https://user:secret@example.com",        # credentials in URL
        "example.com",                            # no scheme
        "http://10.0.0.5/",                       # private IP
    ]
    for url in bad_urls:
        response = owner_client.post(
            f"/api/v1/organizations/{org['id']}/websites",
            json={"name": "Bad", "url": url},
        )
        assert response.status_code == 422, url


def test_create_normalises_url_and_domain(client):
    owner_client, _ = make_verified_user("norm@example.com")
    org = make_org(owner_client, "Norm Corp")
    website = make_website(owner_client, org["id"], url="https://Example.COM/")
    assert website["status"] == "pending_verification"
    assert website["domain"] == "example.com"
    assert website["url"] == "https://example.com"
    # Default port is stripped too.
    website2 = make_website(
        owner_client, org["id"], url="https://shop.example.com:443/", name="Shop 2"
    )
    assert website2["url"] == "https://shop.example.com"


def test_duplicate_domain_is_409_globally(client):
    a_client, _ = make_verified_user("dup-a@example.com")
    b_client, _ = make_verified_user("dup-b@example.com")
    org_a = make_org(a_client, "Dup A")
    org_b = make_org(b_client, "Dup B")
    make_website(a_client, org_a["id"], url="https://dup.example.com")
    # Same org, same domain (different path/case): 409.
    same_org = a_client.post(
        f"/api/v1/organizations/{org_a['id']}/websites",
        json={"name": "Again", "url": "https://DUP.example.com/other"},
    )
    assert same_org.status_code == 409
    assert same_org.json()["error"]["code"] == "conflict"
    # Different org, same domain: ALSO 409 (global rule).
    other_org = b_client.post(
        f"/api/v1/organizations/{org_b['id']}/websites",
        json={"name": "Copy", "url": "https://dup.example.com"},
    )
    assert other_org.status_code == 409


def test_list_filter_and_get(client):
    owner_client, _ = make_verified_user("list@example.com")
    org = make_org(owner_client, "List Corp")
    site_a = make_website(owner_client, org["id"], url="https://a.example.com", name="A")
    make_website(owner_client, org["id"], url="https://b.example.com", name="B")
    listed = owner_client.get(f"/api/v1/organizations/{org['id']}/websites").json()
    assert listed["total"] == 2
    assert listed["limit"] == 20 and listed["skip"] == 0
    pending = owner_client.get(
        f"/api/v1/organizations/{org['id']}/websites", params={"status": "pending_verification"}
    ).json()
    assert pending["total"] == 2
    verified = owner_client.get(
        f"/api/v1/organizations/{org['id']}/websites", params={"status": "verified"}
    ).json()
    assert verified["total"] == 0
    detail = owner_client.get(f"/api/v1/websites/{site_a['id']}")
    assert detail.status_code == 200
    assert detail.json()["name"] == "A"


def test_update_does_not_change_url(client):
    owner_client, _ = make_verified_user("upd@example.com")
    org = make_org(owner_client, "Upd Corp")
    website = make_website(owner_client, org["id"], url="https://upd.example.com")
    updated = owner_client.patch(
        f"/api/v1/websites/{website['id']}",
        json={"name": "New Name", "url": "https://attacker.example.com"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "New Name"
    assert updated.json()["url"] == "https://upd.example.com"


def test_archive_and_restore(client):
    owner_client, _ = make_verified_user("arch@example.com")
    org = make_org(owner_client, "Arch Corp")
    website = make_website(owner_client, org["id"], url="https://arch.example.com")
    archived = owner_client.post(f"/api/v1/websites/{website['id']}/archive")
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    assert owner_client.post(f"/api/v1/websites/{website['id']}/archive").status_code == 409
    restored = owner_client.post(f"/api/v1/websites/{website['id']}/restore")
    assert restored.status_code == 200
    assert restored.json()["status"] == "pending_verification"
    assert restored.json()["verified_at"] is None
    # Restoring a non-archived website is a conflict.
    assert owner_client.post(f"/api/v1/websites/{website['id']}/restore").status_code == 409


def test_verification_start_returns_token_and_instructions(client):
    owner_client, _ = make_verified_user("ver@example.com")
    org = make_org(owner_client, "Ver Corp")
    website = make_website(owner_client, org["id"], url="https://ver.example.com")
    started = owner_client.post(
        f"/api/v1/websites/{website['id']}/verification/start",
        json={"method": "meta_tag"},
    )
    assert started.status_code == 201, started.text
    body = started.json()
    token = body["token"]
    assert token
    assert token in body["instructions"]["meta_tag"]
    assert body["instructions"]["meta_tag"].startswith('<meta name="trustcheckout-verification"')
    assert body["instructions"]["well_known_url"] == (
        "https://ver.example.com/.well-known/trustcheckout-verification.txt"
    )
    # GET verification shows the record — WITHOUT the token.
    current = owner_client.get(f"/api/v1/websites/{website['id']}/verification")
    assert current.status_code == 200
    assert "token" not in current.json()
    assert current.json()["status"] == "pending_verification"
    assert current.json()["attempts"] == 0


def test_verification_check_without_start_is_404(client):
    owner_client, _ = make_verified_user("ver2@example.com")
    org = make_org(owner_client, "Ver2 Corp")
    website = make_website(owner_client, org["id"], url="https://ver2.example.com")
    assert owner_client.post(
        f"/api/v1/websites/{website['id']}/verification/check"
    ).status_code == 404
    assert owner_client.get(
        f"/api/v1/websites/{website['id']}/verification"
    ).status_code == 404


def test_verification_check_success_with_meta_tag(client, monkeypatch):
    owner_client, _ = make_verified_user("ver3@example.com")
    org = make_org(owner_client, "Ver3 Corp")
    website = make_website(owner_client, org["id"], url="https://ver3.example.com")
    started = owner_client.post(
        f"/api/v1/websites/{website['id']}/verification/start",
        json={"method": "meta_tag"},
    ).json()
    token = started["token"]

    def fake_fetch(url: str) -> str:
        assert url == "https://ver3.example.com"
        return (
            "<html><head>"
            f'<meta name="trustcheckout-verification" content="{token}">'
            "</head></html>"
        )

    monkeypatch.setattr(website_service, "fetch_url_content", fake_fetch)
    checked = owner_client.post(f"/api/v1/websites/{website['id']}/verification/check")
    assert checked.status_code == 200, checked.text
    assert checked.json()["status"] == "verified"
    assert checked.json()["attempts"] == 1
    assert checked.json()["verified_at"]
    detail = owner_client.get(f"/api/v1/websites/{website['id']}").json()
    assert detail["status"] == "verified"
    assert detail["verified_at"]


def test_verification_check_failure_counts_attempts_and_fails_after_5(client, monkeypatch):
    owner_client, _ = make_verified_user("ver4@example.com")
    org = make_org(owner_client, "Ver4 Corp")
    website = make_website(owner_client, org["id"], url="https://ver4.example.com")
    owner_client.post(
        f"/api/v1/websites/{website['id']}/verification/start",
        json={"method": "meta_tag"},
    )
    monkeypatch.setattr(
        website_service, "fetch_url_content",
        lambda url: "<html><head></head><body>no token here</body></html>",
    )
    for attempt in range(1, 6):
        checked = owner_client.post(f"/api/v1/websites/{website['id']}/verification/check")
        assert checked.status_code == 200
        assert checked.json()["status"] in ("pending_verification", "verification_failed")
        assert checked.json()["attempts"] == attempt
        assert checked.json()["last_error"]
    detail = owner_client.get(f"/api/v1/websites/{website['id']}").json()
    assert detail["status"] == "verification_failed"


def test_verification_start_on_archived_website_is_409(client):
    owner_client, _ = make_verified_user("ver5@example.com")
    org = make_org(owner_client, "Ver5 Corp")
    website = make_website(owner_client, org["id"], url="https://ver5.example.com")
    owner_client.post(f"/api/v1/websites/{website['id']}/archive")
    assert owner_client.post(
        f"/api/v1/websites/{website['id']}/verification/start",
        json={"method": "meta_tag"},
    ).status_code == 409

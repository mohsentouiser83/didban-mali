"""Access workflows through the HTTP API: sessions, isolation, and authorization."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

PASSPHRASE = "correct horse battery staple"
WRONG_PASSPHRASE = "not the right passphrase"
HEADERS = {"X-Didban-Request": "1"}


def _client() -> TestClient:
    from didban.http.app import create_app

    return TestClient(create_app(), headers=HEADERS)


def _login(email: str) -> TestClient:
    client = _client()
    response = client.post("/api/auth/login", json={"email": email, "passphrase": PASSPHRASE})
    assert response.status_code == 200, response.text
    return client


@pytest.fixture
def admin() -> TestClient:
    client = _client()
    assert client.get("/api/setup/status").json() == {"initialized": False}
    response = client.post(
        "/api/setup",
        json={
            "organization_name": "Didban Test",
            "email": "admin@example.com",
            "display_name": "Admin",
            "passphrase": PASSPHRASE,
        },
    )
    assert response.status_code == 201, response.text
    assert "httponly" in response.headers["set-cookie"].lower()
    return client


def _user(admin: TestClient, name: str) -> None:
    response = admin.post(
        "/api/users",
        json={"email": f"{name}@example.com", "display_name": name, "passphrase": PASSPHRASE},
    )
    assert response.status_code == 201, response.text


def _company(admin: TestClient, name: str) -> str:
    response = admin.post("/api/companies", json={"name": name, "profile": "commercial"})
    assert response.status_code == 201, response.text
    return response.json()["company_id"]


def _member(admin: TestClient, company: str, name: str, role: str) -> dict:
    response = admin.post(
        f"/api/companies/{company}/members", json={"email": f"{name}@example.com", "role": role}
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_setup_runs_once_and_me_lists_companies(admin: TestClient) -> None:
    assert admin.get("/api/setup/status").json() == {"initialized": True}
    second = _client().post(
        "/api/setup",
        json={
            "organization_name": "Again",
            "email": "x@example.com",
            "display_name": "X",
            "passphrase": PASSPHRASE,
        },
    )
    assert second.status_code == 409
    company = _company(admin, "Alpha")
    me = admin.get("/api/auth/me").json()
    assert me["user"]["is_installation_admin"] is True
    assert [c["company_id"] for c in me["companies"]] == [company]


def test_duplicate_email_conflicts_name_the_email_field(admin: TestClient) -> None:
    _user(admin, "owner")
    duplicate = admin.post(
        "/api/users",
        json={"email": "owner@example.com", "display_name": "Again", "passphrase": PASSPHRASE},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["field"] == "email"
    alpha = _company(admin, "Alpha")
    _member(admin, alpha, "owner", "owner")
    again = admin.post(
        f"/api/companies/{alpha}/members", json={"email": "owner@example.com", "role": "viewer"}
    )
    assert again.status_code == 409
    assert again.json()["error"]["field"] == "email"


def test_requests_without_session_are_rejected() -> None:
    response = _client().get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


def test_cross_site_writes_are_rejected(admin: TestClient) -> None:
    from didban.http.app import create_app

    bare = TestClient(create_app())
    response = bare.post("/api/auth/login", json={"email": "a@example.com", "passphrase": "x"})
    assert response.json()["error"]["code"] == "cross_site_request"
    evil = admin.post(
        "/api/companies",
        json={"name": "Evil", "profile": "commercial"},
        headers={"Origin": "https://evil.example"},
    )
    assert evil.status_code == 403


def test_development_can_allow_all_origins(admin: TestClient, monkeypatch) -> None:
    from didban.http.app import create_app
    from didban.settings import get_settings

    monkeypatch.setenv("DIDBAN_ALLOW_ALL_ORIGINS", "true")
    get_settings.cache_clear()
    try:
        client = TestClient(create_app())
        origin = "http://localhost:3001"
        response = client.post(
            "/api/auth/login",
            json={"email": "admin@example.com", "passphrase": PASSPHRASE},
            headers={"Origin": origin},
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin
        assert response.headers["access-control-allow-credentials"] == "true"
    finally:
        get_settings.cache_clear()


def test_member_cannot_reach_other_company(admin: TestClient) -> None:
    _user(admin, "owner")
    alpha = _company(admin, "Alpha")
    beta = _company(admin, "Beta")
    _member(admin, alpha, "owner", "owner")
    owner = _login("owner@example.com")
    assert owner.get(f"/api/companies/{alpha}/members").status_code == 200
    for path in ("members", "branches", "access", "access-audit"):
        response = owner.get(f"/api/companies/{beta}/{path}")
        assert response.status_code == 404, path
    assert [c["company_id"] for c in owner.get("/api/auth/me").json()["companies"]] == [alpha]


def test_viewer_actions_are_rejected_by_api(admin: TestClient) -> None:
    _user(admin, "viewer")
    _user(admin, "other")
    alpha = _company(admin, "Alpha")
    _member(admin, alpha, "viewer", "viewer")
    viewer = _login("viewer@example.com")
    access = viewer.get(f"/api/companies/{alpha}/access").json()
    assert access["role"] == "viewer"
    assert {"module": "payroll", "action": "view"} not in access["permissions"]
    response = viewer.post(
        f"/api/companies/{alpha}/members", json={"email": "other@example.com", "role": "viewer"}
    )
    assert response.status_code == 403
    assert viewer.post("/api/users", json={}).status_code in (403, 422)
    assert viewer.get("/api/users").status_code == 403


def test_override_round_trip_and_audit(admin: TestClient) -> None:
    _user(admin, "finance")
    alpha = _company(admin, "Alpha")
    member = _member(admin, alpha, "finance", "finance_manager")
    membership = member["member"]["membership_id"]
    path = f"/api/companies/{alpha}/members/{membership}/permissions/journals/export"
    response = admin.put(path, json={"version": 1, "effect": "deny"})
    assert response.status_code == 200, response.text
    entry = next(
        p
        for p in response.json()["permissions"]
        if (p["module"], p["action"]) == ("journals", "export")
    )
    assert entry == {
        "module": "journals",
        "action": "export",
        "role_default": True,
        "override": "deny",
        "effective": False,
    }
    stale = admin.put(path, json={"version": 1, "effect": "inherit"})
    assert stale.status_code == 409
    unknown = admin.put(
        f"/api/companies/{alpha}/members/{membership}/permissions/journals/fly",
        json={"version": 2, "effect": "allow"},
    )
    assert unknown.status_code == 422
    events = [e["event"] for e in admin.get(f"/api/companies/{alpha}/access-audit").json()]
    assert events[0] == "member.permission_changed"


def test_lockout_and_logout(admin: TestClient) -> None:
    _user(admin, "owner")
    client = _client()
    statuses = [
        client.post(
            "/api/auth/login", json={"email": "owner@example.com", "passphrase": WRONG_PASSPHRASE}
        ).status_code
        for _ in range(5)
    ]
    assert statuses == [401, 401, 401, 401, 429]

    admin_session = admin.get("/api/auth/me")
    assert admin_session.status_code == 200
    assert admin.post("/api/auth/logout").status_code == 204
    assert admin.get("/api/auth/me").status_code == 401


def test_production_company_creation_is_commercial_only(admin: TestClient, monkeypatch) -> None:
    from didban.settings import get_settings

    existing = admin.post(
        "/api/companies", json={"name": "Existing factory", "profile": "manufacturing"}
    )
    assert existing.status_code == 201
    monkeypatch.setenv("DIDBAN_ENVIRONMENT", "production")
    monkeypatch.setenv("DIDBAN_PRODUCTION", "true")
    monkeypatch.setenv("DIDBAN_WEB_ORIGIN", "https://didban.example")
    get_settings.cache_clear()
    try:
        response = admin.post(
            "/api/companies", json={"name": "Factory", "profile": "manufacturing"}
        )
        assert response.status_code == 422
        assert response.json()["error"]["field"] == "profile"
        response = admin.post(
            "/api/companies", json={"name": "Trade", "profile": "commercial"}
        )
        assert response.status_code == 201
        companies = admin.get("/api/companies").json()
        assert existing.json()["company_id"] in {company["company_id"] for company in companies}
    finally:
        get_settings.cache_clear()

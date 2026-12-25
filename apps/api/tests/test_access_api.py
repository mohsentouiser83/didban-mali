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
        f"/api/companies/{company}/members",
        json={"email": f"{name}@example.com", "profile_ids": [role]},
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
        f"/api/companies/{alpha}/members",
        json={"email": "owner@example.com", "profile_ids": ["viewer"]},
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
    assert access["profile_ids"] == ["viewer"]
    assert {"module": "payroll", "action": "view"} not in access["permissions"]
    response = viewer.post(
        f"/api/companies/{alpha}/members",
        json={"email": "other@example.com", "profile_ids": ["viewer"]},
    )
    assert response.status_code == 403
    assert viewer.post("/api/users", json={}).status_code in (403, 422)
    assert viewer.get("/api/users").status_code == 403


def test_access_assignment_round_trip_and_audit(admin: TestClient) -> None:
    _user(admin, "finance")
    alpha = _company(admin, "Alpha")
    member = _member(admin, alpha, "finance", "finance_manager")
    membership = member["member"]["membership_id"]
    path = f"/api/companies/{alpha}/members/{membership}/access-profiles"
    profile = admin.post(
        f"/api/companies/{alpha}/access-profiles",
        json={
            "name": "Read-only journals",
            "permissions": [["journals", "view"]],
        },
    ).json()
    response = admin.put(path, json={"version": 1, "profile_ids": [profile["id"]]})
    assert response.status_code == 200, response.text
    entry = next(
        p
        for p in response.json()["permissions"]
        if (p["module"], p["action"]) == ("journals", "export")
    )
    assert not entry["effective"] and not entry["profile_grant"]
    assert admin.put(path, json={"version": 1, "profile_ids": []}).status_code == 409
    events = [e["event"] for e in admin.get(f"/api/companies/{alpha}/access-audit").json()]
    assert events[0] == "member.profiles_changed"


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
        response = admin.post("/api/companies", json={"name": "Trade", "profile": "commercial"})
        assert response.status_code == 201
        companies = admin.get("/api/companies").json()
        assert existing.json()["company_id"] in {company["company_id"] for company in companies}
    finally:
        get_settings.cache_clear()


def test_permission_catalog_groups_translated_entities_and_rejects_retired_actions(
    admin: TestClient,
) -> None:
    response = admin.get("/api/permissions/catalog")
    assert response.status_code == 200
    modules = {item["module"]: item for item in response.json()["modules"]}
    assert all(any("آ" <= char <= "ی" for char in item["label"]) for item in modules.values())
    assert all(item["parent"] is None or item["parent"] in modules for item in modules.values())
    assert modules["sales"]["parent"] is None
    assert modules["sales_invoices"]["parent"] == "sales"
    assert "approve" in modules["sales_commissions"]["actions"]
    assert {"approve", "post"} <= set(modules["journals"]["actions"])
    retired = [
        ("items", "import"),
        ("sales_invoices", "approve_discount"),
        ("sales_commissions", "approve_commission"),
    ]
    company = _company(admin, "Permission catalog")
    for module, action in retired:
        assert action not in modules[module]["actions"]
        response = admin.post(
            f"/api/companies/{company}/access-profiles",
            json={"name": action, "permissions": [[module, action]]},
        )
        assert response.status_code == 422


def test_access_profiles_union_and_revocation(admin: TestClient) -> None:
    _user(admin, "clerk")
    company = _company(admin, "Alpha")
    base = f"/api/companies/{company}"
    other = _company(admin, "Beta")
    profiles = admin.get(f"{base}/access-profiles").json()
    assert {profile["id"] for profile in profiles} == {
        "owner",
        "viewer",
        "advisor",
        "finance_manager",
    }
    created = []
    for name, permissions in (
        ("Read", [["journals", "view"]]),
        ("Create", [["journals", "create"]]),
    ):
        result = admin.post(
            f"{base}/access-profiles", json={"name": name, "permissions": permissions}
        )
        assert result.status_code == 201, result.text
        created.append(result.json())

    member = admin.post(
        f"{base}/members",
        json={
            "email": "clerk@example.com",
            "profile_ids": [profile["id"] for profile in created],
        },
    )
    assert member.status_code == 201, member.text
    detail = member.json()
    clerk = _login("clerk@example.com")
    assert clerk.get(f"{base}/access").json()["permissions"] == [
        {"module": "journals", "action": "create"},
        {"module": "journals", "action": "view"},
    ]
    assert clerk.get(f"{base}/access-profiles").status_code == 403
    path = f"{base}/members/{detail['member']['membership_id']}/access-profiles"
    invalid = admin.put(
        path, json={"version": detail["member"]["version"], "profile_ids": ["missing"]}
    )
    assert invalid.status_code == 422
    denied = admin.put(
        f"/api/companies/{other}/access-profiles/{created[0]['id']}",
        json={
            "version": 1,
            "name": "Unrelated",
            "permissions": [],
        },
    )
    assert denied.status_code == 404

    updated = admin.put(
        f"{base}/access-profiles/{created[1]['id']}",
        json={
            "version": 1,
            "name": "Create",
            "permissions": [],
        },
    )
    assert updated.status_code == 200, updated.text
    assert clerk.get(f"{base}/access").json()["permissions"] == [
        {"module": "journals", "action": "view"},
    ]
    stale = admin.put(path, json={"version": detail["member"]["version"], "profile_ids": []})
    assert stale.status_code == 409
    current = admin.get(path.removesuffix("/access-profiles")).json()
    assert (
        admin.put(
            path, json={"version": current["member"]["version"], "profile_ids": []}
        ).status_code
        == 200
    )
    assert clerk.get(f"{base}/access").json()["permissions"] == []


def test_access_profiles_preserve_independent_authorities(admin: TestClient) -> None:
    for name in ("owner", "advisor", "viewer"):
        _user(admin, name)
    company = _company(admin, "Alpha")
    base = f"/api/companies/{company}"
    _member(admin, company, "owner", "owner")
    advisor = _member(admin, company, "advisor", "advisor")
    viewer = _member(admin, company, "viewer", "viewer")
    report = admin.post(
        f"{base}/access-profiles",
        json={
            "name": "Report approval",
            "permissions": [["reports", "approve"]],
        },
    ).json()
    payroll = admin.post(
        f"{base}/access-profiles",
        json={
            "name": "Confidential payroll",
            "permissions": [["payroll", "view"]],
        },
    ).json()
    advisor_path = f"{base}/members/{advisor['member']['membership_id']}/access-profiles"
    viewer_path = f"{base}/members/{viewer['member']['membership_id']}/access-profiles"
    body = {"version": 1, "profile_ids": [report["id"]]}
    owner = _login("owner@example.com")
    assert owner.put(advisor_path, json=body).status_code == 403
    assert admin.put(advisor_path, json=body).status_code == 200
    advisor_client = _login("advisor@example.com")
    assert advisor_client.get(f"{base}/access").json()["permissions"] == [
        {"module": "reports", "action": "approve"},
    ]
    assert (
        admin.put(
            viewer_path,
            json={
                "version": 1,
                "profile_ids": [payroll["id"]],
            },
        ).status_code
        == 200
    )
    assert _login("viewer@example.com").get(f"{base}/access").json()["permissions"] == [
        {"module": "payroll", "action": "view"},
    ]


def test_default_profile_is_editable_with_current_member_revocation(admin: TestClient) -> None:
    _user(admin, "viewer")
    company = _company(admin, "Alpha")
    base = f"/api/companies/{company}"
    original = _member(admin, company, "viewer", "viewer")
    viewer = _login("viewer@example.com")
    assert len(viewer.get(f"{base}/access").json()["permissions"]) > 1

    saved = admin.put(
        f"{base}/access-profiles/viewer",
        json={
            "name": "Read journals",
            "version": 1,
            "permissions": [["journals", "view"]],
        },
    )
    assert saved.status_code == 200, saved.text
    assert viewer.get(f"{base}/access").json()["permissions"] == [
        {"module": "journals", "action": "view"},
    ]
    member_id = original["member"]["membership_id"]
    result = admin.get(f"{base}/members/{member_id}").json()
    assert result["member"]["version"] == original["member"]["version"] + 1
    assert (
        admin.put(
            f"{base}/access-profiles/viewer",
            json={
                "name": "Stale",
                "version": 1,
                "permissions": [],
            },
        ).status_code
        == 409
    )


def test_profile_cannot_change_its_administrators_own_access(admin: TestClient) -> None:
    _user(admin, "advisor")
    company = _company(admin, "Alpha")
    base = f"/api/companies/{company}"
    role = admin.post(
        f"{base}/access-profiles",
        json={
            "name": "Access administrator",
            "permissions": [["members", "view"], ["members", "edit"], ["journals", "view"]],
        },
    ).json()
    response = admin.post(
        f"{base}/members",
        json={
            "email": "advisor@example.com",
            "profile_ids": [role["id"]],
        },
    )
    assert response.status_code == 201, response.text
    advisor = _login("advisor@example.com")
    changed = advisor.put(
        f"{base}/access-profiles/{role['id']}",
        json={
            "name": "Access administrator",
            "version": 1,
            "permissions": [["members", "view"], ["members", "edit"]],
        },
    )
    assert changed.status_code == 403
    assert {"module": "journals", "action": "view"} in advisor.get(f"{base}/access").json()[
        "permissions"
    ]


def test_create_user_with_company_access_is_atomic_and_admin_only(admin: TestClient) -> None:
    company = _company(admin, "Alpha")
    path = f"/api/companies/{company}/members"
    _user(admin, "owner")
    _member(admin, company, "owner", "owner")
    owner = _login("owner@example.com")
    body = {
        "email": "new@example.com",
        "new_user": {"display_name": "New user", "passphrase": PASSPHRASE},
        "profile_ids": ["viewer"],
    }
    assert owner.post(path, json=body).status_code == 403
    invalid = admin.post(path, json={**body, "profile_ids": ["missing"]})
    assert invalid.status_code == 422, invalid.text
    assert all(user["email"] != body["email"] for user in admin.get("/api/users").json())
    response = admin.post(path, json=body)
    assert response.status_code == 201, response.text
    assert response.json()["profile_ids"] == ["viewer"]
    assert _login(body["email"]).get(f"/api/companies/{company}/access").status_code == 200


def test_system_logs_capture_attributed_activity_without_payloads(admin: TestClient) -> None:
    _user(admin, "viewer")
    company = _company(admin, "Activity test")
    _member(admin, company, "viewer", "viewer")
    viewer = _login("viewer@example.com")
    assert viewer.get(f"/api/companies/{company}/access").status_code == 200
    assert viewer.get("/api/system-logs").status_code == 403
    assert viewer.get("/api/system-logs/export").status_code == 403
    assert viewer.post("/api/auth/logout").status_code == 204

    filters = {"actor_email": "viewer@example.com", "limit": 1}
    page = admin.get("/api/system-logs", params=filters)
    assert page.status_code == 200, page.text
    first = page.json()
    assert first["rows"][0]["operation"] == "/api/auth/logout"
    assert first["rows"][0]["status_code"] == 204
    following = admin.get("/api/system-logs", params={**filters, **first["next"]})
    assert following.json()["rows"][0]["status_code"] == 403

    rows = admin.get(
        "/api/system-logs",
        params={"actor_email": "viewer@example.com", "company_name": "Activity test"},
    ).json()["rows"]
    assert [(row["operation"], row["status_code"]) for row in rows] == [
        ("/api/companies/{company_id}/access", 200),
    ]
    assert PASSPHRASE not in page.text
    assert company not in str(rows)
    download = admin.get(
        "/api/system-logs/export", params={"actor_email": "viewer@example.com", "method": "POST"}
    )
    assert download.status_code == 200
    from io import BytesIO

    from openpyxl import load_workbook

    sheet = load_workbook(BytesIO(download.content), read_only=True).active
    assert sheet is not None
    data = list(sheet.values)
    assert {row[4] for row in data if row[1] == "viewer@example.com"} == {
        "/api/auth/login", "/api/auth/logout"
    }

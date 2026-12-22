"""Chart of accounts through the HTTP API: build, list, remap, errors, access."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

PASSPHRASE = "correct horse battery staple"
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
def company() -> str:
    admin = _client()
    response = admin.post(
        "/api/setup",
        json={
            "organization_name": "Didban Test",
            "email": "admin@example.com",
            "display_name": "Admin",
            "passphrase": PASSPHRASE,
        },
    )
    assert response.status_code == 201, response.text
    for name in ("manager", "owner", "viewer", "outsider"):
        created = admin.post(
            "/api/users",
            json={"email": f"{name}@example.com", "display_name": name, "passphrase": PASSPHRASE},
        )
        assert created.status_code == 201, created.text
    created_company = admin.post("/api/companies", json={"name": "Alpha", "profile": "commercial"})
    company_id = created_company.json()["company_id"]
    for name, role in (("manager", "finance_manager"), ("owner", "owner"), ("viewer", "viewer")):
        added = admin.post(
            f"/api/companies/{company_id}/members",
            json={"email": f"{name}@example.com", "profile_ids": [role]},
        )
        assert added.status_code == 201, added.text
    return company_id


def test_chart_is_built_listed_and_remapped(company: str) -> None:
    manager = _login("manager@example.com")
    base = f"/api/companies/{company}/chart-of-accounts"
    assert manager.get(base).json() == {"chart": None}

    created = manager.post(base, json={"template_code": "commercial"})
    assert created.status_code == 201, created.text
    assert (created.json()["template_code"], created.json()["template_version"]) == (
        "commercial",
        2,
    )
    assert manager.get(base).json()["chart"]["template_code"] == "commercial"
    again = manager.post(base, json={"template_code": "commercial"})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "conflict"

    accounts = {a["code"]: a for a in manager.get(f"{base}/accounts").json()}
    assert len(accounts) == 134
    assert accounts["10303"]["detail1"] == {"type": "counterparty", "required": True}
    assert accounts["10303"]["detail2"] == {"type": "bank_account", "required": True}
    assert accounts["101"]["normal_balance"] is None

    roles = {r["role"]: r for r in manager.get(f"{base}/roles").json()}
    assert len(roles) == 74
    assert roles["cash"]["account_id"] == accounts["10101"]["id"]

    role_path = f"{base}/roles/cash"
    moved = manager.put(role_path, json={"account_id": accounts["10102"]["id"], "version": 1})
    assert moved.status_code == 200, moved.text
    assert (moved.json()["account_id"], moved.json()["version"]) == (accounts["10102"]["id"], 2)
    stale = manager.put(role_path, json={"account_id": accounts["10103"]["id"], "version": 1})
    assert stale.status_code == 409
    general = manager.put(role_path, json={"account_id": accounts["101"]["id"], "version": 2})
    assert general.status_code == 422
    assert general.json()["error"]["field"] == "account_id"


def test_invalid_requests_are_rejected(company: str) -> None:
    manager = _login("manager@example.com")
    base = f"/api/companies/{company}/chart-of-accounts"
    assert manager.post(base, json={"template_code": "manufacturing"}).status_code == 422
    manager.post(base, json={"template_code": "commercial"})
    account_id = manager.get(f"{base}/accounts").json()[0]["id"]
    body = {"account_id": account_id, "version": 1}
    assert manager.put(f"{base}/roles/Not-A-Role", json=body).status_code == 422
    assert manager.put(f"{base}/roles/unknown_role", json=body).status_code == 404


def test_only_financial_roles_build_or_remap(company: str) -> None:
    base = f"/api/companies/{company}/chart-of-accounts"
    for email in ("owner@example.com", "viewer@example.com", "admin@example.com"):
        response = _login(email).post(base, json={"template_code": "commercial"})
        assert response.status_code == 403, email
    manager = _login("manager@example.com")
    manager.post(base, json={"template_code": "commercial"})
    account_id = manager.get(f"{base}/accounts").json()[-1]["id"]
    viewer = _login("viewer@example.com")
    assert viewer.get(f"{base}/accounts").status_code == 200
    assert viewer.get(f"{base}/roles").status_code == 200
    body = {"account_id": account_id, "version": 1}
    assert viewer.put(f"{base}/roles/cash", json=body).status_code == 403
    outsider = _login("outsider@example.com")
    assert outsider.get(f"{base}/accounts").status_code == 404


def test_custom_chart_and_versioned_operating_roles(company: str) -> None:
    manager = _login("manager@example.com")
    base = f"/api/companies/{company}/chart-of-accounts"
    path = f"{base}/accounts"
    group = {"level": "group", "code": "1", "title": "Current assets"}
    first = manager.post(path, json=group)
    assert first.status_code == 201, first.text
    assert manager.get(base).json()["chart"]["template_code"] == "manual"
    group_path = f"{path}/{first.json()['id']}"
    general = {
        "level": "general",
        "code": "101",
        "title": "Cash",
        "parent_id": first.json()["id"],
    }
    bad = manager.post(path, json={**general, "code": "201"})
    assert (bad.status_code, bad.json()["error"]["field"]) == (422, "code")
    general_response = manager.post(path, json=general)
    assert general_response.status_code == 201, general_response.text
    subsidiary = {
        "level": "subsidiary",
        "code": "10101",
        "title": "Till",
        "parent_id": general_response.json()["id"],
        "normal_balance": "debit",
        "detail1": {"type": "cash_box", "required": True},
    }
    created = manager.post(path, json=subsidiary)
    assert created.status_code == 201, created.text
    account_path = f"{path}/{created.json()['id']}"
    duplicate = manager.post(path, json=subsidiary)
    assert (duplicate.status_code, duplicate.json()["error"]["field"]) == (409, "code")
    assert "cash" in manager.get(f"{base}/role-catalog").json()
    role_path = f"{base}/roles/cash"
    new_role = manager.put(role_path, json={"account_id": created.json()["id"], "version": 0})
    assert new_role.status_code == 200, new_role.text
    assert new_role.json()["version"] == 1
    assert (
        manager.put(f"{group_path}/activation", json={"version": 1, "is_active": False}).status_code
        == 409
    )
    assert (
        manager.put(
            f"{account_path}/activation", json={"version": 1, "is_active": False}
        ).status_code
        == 409
    )

    changed = manager.put(account_path, json={**subsidiary, "title": "Cash till", "version": 1})
    assert changed.status_code == 200, changed.text
    assert (changed.json()["title"], changed.json()["version"]) == ("Cash till", 2)
    assert manager.put(account_path, json={**subsidiary, "version": 1}).status_code == 409

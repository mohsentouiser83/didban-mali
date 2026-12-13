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
            json={"email": f"{name}@example.com", "role": role},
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
        1,
    )
    assert manager.get(base).json()["chart"]["template_code"] == "commercial"
    again = manager.post(base, json={"template_code": "commercial"})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "conflict"

    accounts = {a["code"]: a for a in manager.get(f"{base}/accounts").json()}
    assert len(accounts) == 133
    assert accounts["10303"]["detail1"] == {"type": "counterparty", "required": True}
    assert accounts["10303"]["detail2"] == {"type": "bank_account", "required": True}
    assert accounts["101"]["normal_balance"] is None

    roles = {r["role"]: r for r in manager.get(f"{base}/roles").json()}
    assert len(roles) == 73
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

"""Verify company and branch isolation through the master data API."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from tests import test_access_api
from tests.test_access_api import _company, _login, _member, _user

admin = test_access_api.admin


def _branch(admin: TestClient, company: str, code: str) -> str:
    response = admin.post(
        f"/api/companies/{company}/branches", json={"code": code, "name": f"Branch {code}"}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_currency_configuration_and_account_use(admin: TestClient) -> None:
    _user(admin, "manager")
    company = _company(admin, "Alpha")
    _member(admin, company, "manager", "finance_manager")
    manager = _login("manager@example.com")
    base = f"/api/companies/{company}/master-data"
    currencies = f"{base}/currencies"
    account = {"code": "B1", "name": "Bank", "currency_code": "USD"}
    assert [row["code"] for row in manager.get(currencies).json()] == ["IRR"]
    missing = manager.post(f"{base}/bank_account", json=account)
    assert (missing.status_code, missing.json()["error"]["field"]) == (422, "currency_code")

    body = {"name": "US dollar", "default_rate_source": "test reference", "version": 0}
    assert admin.put(f"{currencies}/IRR", json=body).status_code == 422
    added = admin.put(f"{currencies}/USD", json=body)
    assert added.status_code == 200, added.text
    assert added.json() == {**body, "code": "USD", "version": 1}
    assert admin.put(f"{currencies}/USD", json=body).status_code == 409
    changed = admin.put(
        f"{currencies}/USD", json={**body, "default_rate_source": "new reference", "version": 1}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["version"] == 2
    assert manager.get(f"{base}/bank_account").json() == []
    created = manager.post(f"{base}/bank_account", json=account)
    assert created.status_code == 201, created.text
    assert created.json()["currency_code"] == "USD"
    edited = manager.put(
        f"{base}/bank_account/{created.json()['id']}",
        json={**account, "currency_code": "IRR", "version": 1},
    )
    assert (edited.status_code, edited.json()["error"]["field"]) == (422, "currency_code")
    assert admin.get(f"{base}/bank_account").status_code == 403


def test_scoped_master_records_keep_references_and_versions(admin: TestClient) -> None:
    _user(admin, "manager")
    _user(admin, "branch")
    _user(admin, "viewer")
    alpha = _company(admin, "Alpha")
    beta = _company(admin, "Beta")
    branch_north = _branch(admin, alpha, "N")
    branch_south = _branch(admin, alpha, "S")
    branch_foreign = _branch(admin, beta, "X")
    _member(admin, alpha, "manager", "finance_manager")
    _member(admin, beta, "manager", "finance_manager")
    _member(admin, alpha, "viewer", "viewer")
    added = admin.post(
        f"/api/companies/{alpha}/members",
        json={
            "email": "branch@example.com",
            "role": "finance_manager",
            "branch_scope": "selected",
            "branch_ids": [branch_north],
        },
    )
    assert added.status_code == 201, added.text
    manager = _login("manager@example.com")
    branch_member = _login("branch@example.com")
    viewer = _login("viewer@example.com")
    base = f"/api/companies/{alpha}/master-data"
    other = f"/api/companies/{beta}/master-data"
    warehouses = f"{base}/warehouse"
    foreign = manager.post(
        warehouses, json={"code": "X", "name": "Foreign", "branch_id": branch_foreign}
    )
    assert (foreign.status_code, foreign.json()["error"]["field"]) == (422, "branch_id")

    for code, branch in (("N", branch_north), ("S", branch_south), ("Shared", None)):
        added = manager.post(warehouses, json={"code": code, "name": code, "branch_id": branch})
        assert added.status_code == 201, added.text
    branch_view = branch_member.get(warehouses).json()
    assert [row["code"] for row in branch_view] == ["N", "Shared"]
    filtered = manager.get(warehouses, params={"branch_id": branch_south})
    assert [row["code"] for row in filtered.json()] == ["S", "Shared"]
    assert branch_member.get(warehouses, params={"branch_id": branch_south}).status_code == 422
    assert branch_member.post(warehouses, json={"code": "XXX", "name": "Shared"}).status_code == 403
    assert manager.get(f"{other}/warehouse").json() == []

    north_path = f"{warehouses}/{branch_view[0]['id']}"
    edit = {"code": "N", "name": "Northern warehouse", "branch_id": branch_north, "version": 1}
    assert viewer.put(north_path, json=edit).status_code == 403
    assert manager.put(f"{other}/warehouse/{branch_view[0]['id']}", json=edit).status_code == 404
    updated = branch_member.put(north_path, json=edit)
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == 2
    assert branch_member.put(north_path, json=edit).status_code == 409
    archived = branch_member.put(
        f"{north_path}/activation", json={"version": 2, "is_active": False}
    )
    assert archived.status_code == 200, archived.text
    assert (archived.json()["id"], archived.json()["is_active"]) == (branch_view[0]["id"], False)
    assert manager.get(warehouses).json()[0]["version"] == 3

    response = manager.post(f"{base}/employee", json={"code": "P", "name": "Confidential"})
    assert response.status_code == 201, response.text
    assert viewer.get(f"{base}/employee").status_code == 403
    assert admin.get(f"{base}/employee").status_code == 403

    from didban.persistence.database import transaction
    from didban.persistence.master_data_models import MasterDataRecord

    with transaction(uuid.UUID(beta)) as session:
        assert session.get(MasterDataRecord, uuid.UUID(branch_view[0]["id"])) is None


def test_master_record_type_and_duplicate_errors_name_the_field(admin: TestClient) -> None:
    _user(admin, "manager")
    company = _company(admin, "Alpha")
    _member(admin, company, "manager", "finance_manager")
    manager = _login("manager@example.com")
    base = f"/api/companies/{company}/master-data"
    item = {"code": "A1", "name": "Item"}
    missing = manager.post(f"{base}/item", json=item)
    assert (missing.status_code, missing.json()["error"]["field"]) == (422, "unit")
    typed = manager.post(f"{base}/counterparty", json={**item, "unit": "kg"})
    assert (typed.status_code, typed.json()["error"]["field"]) == (422, "unit")
    assert manager.post(f"{base}/item", json={**item, "unit": "kg"}).status_code == 201
    duplicate = manager.post(f"{base}/item", json={**item, "unit": "kg"})
    assert (duplicate.status_code, duplicate.json()["error"]["field"]) == (409, "code")

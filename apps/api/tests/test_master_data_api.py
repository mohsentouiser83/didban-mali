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


def test_company_unit_tree_and_item_fields(admin: TestClient) -> None:
    _user(admin, "manager")
    _user(admin, "viewer")
    company = _company(admin, "Alpha")
    other = _company(admin, "Beta")
    _member(admin, company, "manager", "finance_manager")
    _member(admin, other, "manager", "finance_manager")
    _member(admin, company, "viewer", "viewer")
    manager = _login("manager@example.com")
    viewer = _login("viewer@example.com")
    base = f"/api/companies/{company}/master-data"
    units = f"{base}/units"
    root = manager.post(units, json={"name": "عدد"}).json()
    child = {"name": "بسته", "parent_id": root["id"], "base_quantity": "2.5"}
    for invalid in (None, "0", "-2", "0.0000001"):
        response = manager.post(units, json={**child, "base_quantity": invalid})
        assert (response.status_code, response.json()["error"]["field"]) == (422, "base_quantity")
    assert manager.post(units, json={"name": "متر", "base_quantity": "1"}).status_code == 422
    created = manager.post(units, json=child)
    assert created.status_code == 201
    assert created.json()["base_quantity"] == "2.5"
    assert manager.put(
        f"{units}/{created.json()['id']}/factor", json={"base_quantity": "3"},
    ).status_code == 409
    assert manager.post(units, json=child).status_code == 409
    assert manager.post(units, json={**child, "parent_id": created.json()["id"]}).status_code == 422
    assert manager.post(f"/api/companies/{other}/master-data/units", json=child).status_code == 422
    assert viewer.post(units, json={"name": "متر"}).status_code == 403
    assert len(viewer.get(units).json()) == 2
    assert viewer.get(f"/api/companies/{company}/exports/units").status_code == 403
    assert manager.get(f"/api/companies/{company}/exports/units?search=بسته").status_code == 200
    _check_item_unit_selection(manager, viewer, base, child)


def _check_item_unit_selection(
    manager: TestClient, viewer: TestClient, base: str, child: dict[str, str],
) -> None:
    item = {
        "code": "A1", "name": "Item", "unit": "عدد", "secondary_unit": "بسته",
        "tax_item_id": "0012345678901", "vat_percent": "9.125",
    }
    for field, invalid in (
        ("unit", "بسته"), ("secondary_unit", "متر"), ("tax_item_id", "123"),
        ("vat_percent", "100.01"), ("vat_percent", "0.00001"),
    ):
        response = manager.post(f"{base}/item", json={**item, field: invalid})
        assert (response.status_code, response.json()["error"]["field"]) == (422, field)
    invalid = manager.post(f"{base}/item", json={**item, "tracks_serials": True})
    assert (invalid.status_code, invalid.json()["error"]["field"]) == (422, "secondary_unit")
    assert manager.get(f"{base}/item").json() == []
    created = manager.post(f"{base}/item", json=item)
    assert created.status_code == 201, created.text
    path = f"{base}/item/{created.json()['id']}"
    assert manager.get(f"{path}/units").json() == [{"unit": "بسته", "base_quantity": "2.5"}]
    assert manager.post(
        f"{path}/units", json={"unit": "بسته", "base_quantity": "3"},
    ).status_code == 422
    legacy = {"code": "A1", "name": "Updated", "unit": "عدد", "version": 1}
    assert manager.put(path, json=legacy).status_code == 200
    saved = viewer.get(f"{base}/item").json()[0]
    assert {key: saved[key] for key in item if key != "name"} == {
        key: value for key, value in item.items() if key != "name"
    }
    assert manager.put(path, json={**legacy, "vat_percent": "0"}).status_code == 409
    changed = manager.put(path, json={**legacy, "version": 2, "vat_percent": "0",
                                      "secondary_unit": None})
    assert changed.status_code == 200
    assert changed.json()["vat_percent"] == "0"
    assert changed.json()["secondary_unit"] is None
    assert manager.get(f"{path}/units").json() == [{"unit": "بسته", "base_quantity": "2.5"}]
    added = manager.post(f"{base}/units", json={**child, "name": "کارتن", "base_quantity": "12"})
    assert added.status_code == 201
    edited = manager.put(path, json={**legacy, "version": 3, "secondary_unit": "کارتن"})
    assert edited.status_code == 200
    assert manager.get(f"{path}/units").json() == [
        {"unit": "بسته", "base_quantity": "2.5"}, {"unit": "کارتن", "base_quantity": "12"},
    ]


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


def test_scoped_master_records_keep_references_and_versions(admin: TestClient) -> None:
    _user(admin, "manager")
    _user(admin, "branch-manager")
    _user(admin, "viewer")
    company = _company(admin, "Alpha")
    beta = _company(admin, "Beta")
    _member(admin, company, "manager", "finance_manager")
    _member(admin, company, "branch-manager", "finance_manager")
    _member(admin, company, "viewer", "viewer")
    manager = _login("manager@example.com")
    branch_manager = _login("branch-manager@example.com")
    viewer = _login("viewer@example.com")
    north = _branch(admin, company, "North")
    _branch(admin, company, "South")
    base = f"/api/companies/{company}/master-data"
    warehouses = f"{base}/warehouse"
    created = manager.post(
        warehouses, json={"code": "W1", "name": "North warehouse", "branch_id": north}
    )
    assert created.status_code == 201, created.text
    branch_view = branch_manager.get(warehouses).json()
    assert [row["id"] for row in branch_view] == [created.json()["id"]]
    other = branch_manager.get(f"/api/companies/{beta}/master-data/warehouse")
    assert other.status_code == 404
    edit = {"code": "W1", "name": "Edited", "branch_id": north, "version": 1}
    assert manager.put(f"{warehouses}/{created.json()['id']}", json=edit).status_code == 200
    assert manager.put(f"{warehouses}/{created.json()['id']}", json=edit).status_code == 409
    archived = manager.put(
        f"{warehouses}/{created.json()['id']}/activation", json={"version": 2, "is_active": False}
    )
    assert archived.status_code == 200, archived.text
    assert viewer.get(f"{base}/employee").status_code == 403
    assert admin.get(f"{base}/employee").status_code == 403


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


def test_reference_search_pagination_and_scope(admin: TestClient) -> None:
    _user(admin, "picker")
    company = _company(admin, "Picker")
    _member(admin, company, "picker", "finance_manager")
    manager = _login("picker@example.com")
    root = f"/api/companies/{company}/master-data"
    for code, service in (("A1", False), ("A2", False), ("A3", True)):
        response = manager.post(f"{root}/item", json={
            "code": code, "name": "کالا " + code, "unit": "kg", "is_service": service,
        })
        assert response.status_code == 201
    url = f"{root}/options/item"
    assert manager.get(url, params={"limit": 1, "offset": 1}).json()[0]["code"] == "A2"
    assert manager.get(url, params={"search": "كالا A۲"}).json()[0]["code"] == "A2"
    assert manager.get(url, params={"search": "%"}).json() == []
    service = manager.get(f"{root}/options/service").json()
    assert [row["code"] for row in service] == ["A3"]
    assert manager.get(url, params={"record_id": service[0]["id"]}).json() == []
    assert manager.get(url, params={"limit": 101}).status_code == 422
    assert admin.get(url).status_code == 403


def test_new_item_records_its_first_inventory_profile(admin: TestClient) -> None:
    from sqlalchemy import select

    from didban.persistence.database import transaction
    from didban.persistence.inventory_ledger_models import InventoryItemProfile
    from didban.persistence.master_data_models import MasterDataRecord

    _user(admin, "profile-manager")
    company = _company(admin, "Profiles")
    _member(admin, company, "profile-manager", "finance_manager")
    manager = _login("profile-manager@example.com")
    base = f"/api/companies/{company}/master-data"
    created = manager.post(f"{base}/item", json={"code": "P1", "name": "Item", "unit": "kg"})
    assert created.status_code == 201, created.text
    item_id = uuid.UUID(created.json()["id"])
    with transaction(uuid.UUID(company)) as session:
        record = session.get(MasterDataRecord, item_id)
        profiles = session.scalars(
            select(InventoryItemProfile).where(InventoryItemProfile.item_id == item_id)
        ).all()
        assert record is not None
        assert [
            (p.version, p.base_unit, p.quantity_scale, p.valuation_method, p.tracks_lots)
            for p in profiles
        ] == [
            (1, "kg", 6, "fifo", False)
        ]
        assert profiles[0].valuation_start_date == record.created_at.date()


def test_item_inventory_weight_is_versioned_and_stale_versions_are_rejected(
    admin: TestClient,
) -> None:
    _user(admin, "inventory-manager")
    company = _company(admin, "Inventory weights")
    _member(admin, company, "inventory-manager", "finance_manager")
    manager = _login("inventory-manager@example.com")
    item = manager.post(
        f"/api/companies/{company}/master-data/item",
        json={"code": "W1", "name": "Weighted item", "unit": "kg"},
    ).json()
    path = f"/api/companies/{company}/master-data/item/{item['id']}/inventory-profile/weight"
    first = manager.put(path, json={"version": 1, "weight_per_base_unit": "2.5"})
    assert first.status_code == 200, first.text
    assert (first.json()["version"], first.json()["weight_per_base_unit"]) == (2, "2.5")
    stale = manager.put(path, json={"version": 1, "weight_per_base_unit": "3"})
    assert stale.status_code == 409, stale.text


def test_inventory_unit_and_barcode_registry_preserves_exact_mappings(admin: TestClient) -> None:
    _user(admin, "manager")
    company = _company(admin, "Conversions")
    _member(admin, company, "manager", "finance_manager")
    manager = _login("manager@example.com")
    base = f"/api/companies/{company}/master-data/item"
    item = manager.post(base, json={"code": "U1", "name": "Item", "unit": "each"}).json()
    root = f"{base}/{item['id']}"
    conversion = {"unit": "pack", "base_quantity": "2.5"}
    registered = manager.post(f"{root}/units", json=conversion)
    assert registered.status_code == 200, registered.text
    assert registered.json() == conversion
    assert manager.get(f"{root}/units").json() == [conversion]
    conflicting = manager.post(f"{root}/units", json={**conversion, "base_quantity": "3"})
    assert conflicting.status_code == 409
    barcode = {"barcode": "001234567890", "unit": "pack"}
    assert manager.post(f"{root}/barcodes", json=barcode).json() == barcode
    assert manager.get(f"{root}/barcodes").json() == [barcode]
    assert manager.post(f"{root}/barcodes", json={**barcode, "unit": None}).status_code == 409

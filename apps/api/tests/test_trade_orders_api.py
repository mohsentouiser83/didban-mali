"""Verify exact, company-scoped order drafts through the application API."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from tests import test_access_api
from tests.test_access_api import _company, _login, _member, _user

admin = test_access_api.admin


def _register(client: TestClient, base: str, kind: str, code: str, **fields: str) -> str:
    response = client.post(
        f"{base}/master-data/{kind}", json={"code": code, "name": code, **fields}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _branch(client: TestClient, company: str, code: str) -> str:
    response = client.post(f"/api/companies/{company}/branches", json={"code": code, "name": code})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_draft_replay_and_subtotals_are_exact_at_both_read_entry_points(admin: TestClient) -> None:
    _user(admin, "trade-manager")
    company = _company(admin, "Trading")
    _member(admin, company, "trade-manager", "finance_manager")
    manager = _login("trade-manager@example.com")
    base = f"/api/companies/{company}"
    purchase = f"{base}/trade/purchase/orders"
    counterparty = _register(manager, base, "counterparty", "Supplier")
    item = _register(manager, base, "item", "Bulk", unit="kg")
    large = "999999999999999999.999999"
    body = {
        "order_date": "2026-12-13",
        "counterparty_id": counterparty,
        "lines": [
            {"item_id": item, "quantity": large, "unit_price_irr": large},
            {"item_id": item, "quantity": "0.000001", "unit_price_irr": "0.000001"},
        ],
    }
    key = {"Idempotency-Key": "purchase-request-1"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, replay = pool.map(lambda _: manager.post(purchase, json=body, headers=key), range(2))
    assert first.status_code == replay.status_code == 201, first.text
    order = first.json()
    assert replay.json() == order
    assert order["counterparty_name"] == "Supplier"
    assert order["status"] == "draft"
    assert order["version"] == 1
    assert order["subtotal_irr"] == "999999999999999999999998000000000000.000000000002"
    assert [line["position"] for line in order["lines"]] == [1, 2]
    assert order["lines"][0]["subtotal_irr"] == "999999999999999999999998000000000000.000000000001"
    assert order["lines"][1]["subtotal_irr"] == "0.000000000001"
    assert all(line["unit"] == "kg" and line["item_name"] == "Bulk" for line in order["lines"])
    assert manager.get(purchase).json() == [
        {name: value for name, value in order.items() if name != "lines"}
    ]
    assert manager.get(purchase, params={"offset": 1, "limit": 1}).json() == []
    assert manager.get(f"{purchase}/{order['id']}").json() == order
    assert manager.get(f"{base}/trade/sale/orders/{order['id']}").status_code == 404

    changed = manager.post(purchase, json={**body, "order_date": "2026-12-14"}, headers=key)
    assert (changed.status_code, changed.json()["error"]["field"]) == (409, "idempotency_key")
    edited = manager.put(
        f"{base}/master-data/item/{item}",
        json={"code": "Bulk", "name": "Renamed", "unit": "g", "version": 1},
    )
    assert edited.status_code == 200, edited.text
    assert manager.get(f"{purchase}/{order['id']}").json() == order

    audit = [
        row
        for row in manager.get(f"{base}/access-audit").json()
        if row["event"] == "trade_order.draft_created"
    ]
    assert [row["detail"] for row in audit] == [
        {"order_id": order["id"], "version": 1, "kind": "purchase", "branch_id": None}
    ]
    assert all(
        row["event"] != "trade_order.draft_created"
        for row in admin.get(f"{base}/access-audit").json()
    )
    assert manager.get(f"{base}/journals").json() == []


def _assert_invalid_lines(
    client: TestClient, url: str, body: dict, key: dict[str, str], foreign_item: str
) -> None:
    line = body["lines"][0]
    invalid = client.post(
        url, json={**body, "lines": [line, {**line, "item_id": foreign_item}]}, headers=key
    )
    assert (invalid.status_code, invalid.json()["error"]["field"]) == (422, "lines.1.item_id")
    for invalid_qty in (0, "0", "1.1234567"):
        invalid = client.post(
            url, json={**body, "lines": [{**line, "quantity": invalid_qty}]}, headers=key
        )
        assert (invalid.status_code, invalid.json()["error"]["field"]) == (422, "lines.0.quantity")
    assert client.get(url).json() == []


def test_purchase_and_sale_drafts_enforce_current_scope_and_validate_references(
    admin: TestClient,
) -> None:
    for name in ("manager", "selected", "viewer"):
        _user(admin, name)
    company = _company(admin, "Alpha")
    other = _company(admin, "Beta")
    north = _branch(admin, company, "North")
    south = _branch(admin, company, "South")
    _member(admin, company, "manager", "finance_manager")
    _member(admin, other, "manager", "finance_manager")
    _member(admin, company, "viewer", "viewer")
    scoped = admin.post(
        f"/api/companies/{company}/members",
        json={
            "email": "selected@example.com",
            "role": "finance_manager",
            "branch_scope": "selected",
            "branch_ids": [north],
        },
    )
    assert scoped.status_code == 201, scoped.text
    manager = _login("manager@example.com")
    selected = _login("selected@example.com")
    viewer = _login("viewer@example.com")
    base = f"/api/companies/{company}"
    purchase = f"{base}/trade/purchase/orders"
    sale = f"{base}/trade/sale/orders"
    other_base = f"/api/companies/{other}"
    counterparty = _register(manager, base, "counterparty", "Party")
    item = _register(manager, base, "item", "Service", unit="hour")
    foreign_item = _register(manager, other_base, "item", "Foreign", unit="hour")
    line = {"item_id": item, "quantity": "1.25", "unit_price_irr": "80"}
    body = {
        "order_date": "2026-12-13",
        "branch_id": north,
        "counterparty_id": counterparty,
        "lines": [line],
    }
    key = {"Idempotency-Key": "sales-and-purchase"}
    assert viewer.post(sale, json=body, headers=key).status_code == 403
    assert selected.post(sale, json={**body, "branch_id": None}, headers=key).status_code == 403
    denied_branch = selected.post(sale, json={**body, "branch_id": south}, headers=key)
    assert (denied_branch.status_code, denied_branch.json()["error"]["field"]) == (403, "branch_id")
    assert selected.get(f"{other_base}/trade/sale/orders").status_code == 404
    _assert_invalid_lines(selected, sale, body, key, foreign_item)
    sales_order = selected.post(sale, json=body, headers=key)
    assert sales_order.status_code == 201, sales_order.text
    assert sales_order.json()["subtotal_irr"] == "100"
    order_id = sales_order.json()["id"]
    assert manager.get(f"{other_base}/trade/sale/orders/{order_id}").status_code == 404
    purchase_order = selected.post(purchase, json=body, headers=key)
    assert purchase_order.status_code == 201, purchase_order.text
    assert purchase_order.json()["id"] != order_id

    south_response = manager.post(
        sale, json={**body, "branch_id": south}, headers={"Idempotency-Key": "south"}
    )
    assert south_response.status_code == 201, south_response.text
    assert selected.get(f"{sale}/{south_response.json()['id']}").status_code == 404
    assert [order["id"] for order in selected.get(sale).json()] == [order_id]
    assert {row["order_id"] for row in _trade_audit(selected, base)} == {
        order_id, purchase_order.json()["id"],
    }

    membership_id = scoped.json()["member"]["membership_id"]
    revoked = admin.put(
        f"{base}/members/{membership_id}/permissions/sales/create",
        json={"version": 1, "effect": "deny"},
    )
    assert revoked.status_code == 200, revoked.text
    assert selected.post(sale, json=body, headers=key).status_code == 403
    assert selected.get(f"{sale}/{order_id}").status_code == 200
    assert selected.post(purchase, json=body, headers=key).status_code == 201
    _assert_revoked_view_excludes_audit(
        admin, selected, base, membership_id, order_id, revoked.json()["member"]["version"]
    )
    _assert_order_tables_are_isolated(other, order_id, sales_order.json()["lines"][0]["id"])


def _trade_audit(client: TestClient, base: str) -> list[dict[str, object]]:
    return [
        row["detail"]
        for row in client.get(f"{base}/access-audit").json()
        if row["event"] == "trade_order.draft_created"
    ]


def _assert_revoked_view_excludes_audit(
    admin: TestClient,
    selected: TestClient,
    base: str,
    membership_id: str,
    order_id: str,
    version: int,
) -> None:
    denied_view = admin.put(
        f"{base}/members/{membership_id}/permissions/sales/view",
        json={"version": version, "effect": "deny"},
    )
    assert denied_view.status_code == 200, denied_view.text
    assert selected.get(f"{base}/trade/sale/orders/{order_id}").status_code == 403
    assert [row["kind"] for row in _trade_audit(selected, base)] == ["purchase"]


def _assert_order_tables_are_isolated(company: str, order_id: str, line_id: str) -> None:
    from didban.persistence.database import transaction
    from didban.persistence.trade_models import TradeOrder, TradeOrderLine

    with transaction(uuid.UUID(company)) as session:
        assert session.get(TradeOrder, uuid.UUID(order_id)) is None
        assert session.get(TradeOrderLine, uuid.UUID(line_id)) is None

"""Commercial document draft and matching invariants through the HTTP workflow."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from tests import test_access_api
from tests.access_helpers import change_access
from tests.test_access_api import _company, _login, _member, _user
from tests.test_trade_orders_api import _branch, _register

admin = test_access_api.admin
_DATE = "2026-12-13"


def _created(response: Response) -> dict:
    assert response.status_code == 201, response.text
    return response.json()


def _reject(response: Response, field: str, *, status: int = 422) -> None:
    assert response.status_code == status, response.text
    assert response.json()["error"]["field"] == field


def _order(
    client: TestClient,
    base: str,
    kind: str,
    branch: str,
    code: str,
    **dimensions: str,
) -> tuple[str, tuple[str, str]]:
    party = _register(client, base, "counterparty", f"party-{code}")
    item = _register(client, base, "item", f"item-{code}", unit="kg")
    orders = f"{base}/trade/{kind}/orders"
    order = _created(
        client.post(
            orders,
            json={
                "branch_id": branch,
                "counterparty_id": party,
                "order_date": _DATE,
                **dimensions,
                "lines": [
                    {"item_id": item, "quantity": "5", "unit_price_irr": "200"},
                    {"item_id": item, "quantity": "2", "unit_price_irr": "180"},
                ],
            },
            headers={"Idempotency-Key": f"order-{code}"},
        )
    )
    first, second = order["lines"]
    return f"{orders}/{order['id']}/documents", (first["id"], second["id"])


def _document(warehouse: str, *lines: dict) -> dict:
    return {"document_date": _DATE, "warehouse_id": warehouse, "lines": list(lines)}


def _line(
    order_line_id: str,
    quantity: str,
    *matches: tuple[str, str],
    price: str | None = None,
) -> dict:
    result = {
        "order_line_id": order_line_id,
        "quantity": quantity,
        "matches": [
            {"document_line_id": target_id, "quantity": allocated}
            for target_id, allocated in matches
        ],
    }
    if price is not None:
        result["unit_price_irr"] = price
    return result


def _submit(client: TestClient, path: str, body: dict, key: str) -> Response:
    return client.post(path, json=body, headers={"Idempotency-Key": key})


@dataclass(frozen=True)
class TradeDrafts:
    manager: TestClient
    company: str
    base: str
    north: str
    warehouse: str
    annex: str
    documents: str
    order_lines: tuple[str, str]


@pytest.fixture
def drafts(admin: TestClient) -> TradeDrafts:
    _user(admin, "document-manager")
    company = _company(admin, "Trade documents")
    _member(admin, company, "document-manager", "finance_manager")
    manager = _login("document-manager@example.com")
    base = f"/api/companies/{company}"
    north = _branch(admin, company, "North")
    warehouse = _register(manager, base, "warehouse", "North", branch_id=north)
    annex = _register(manager, base, "warehouse", "North Annex", branch_id=north)
    documents, order_lines = _order(manager, base, "purchase", north, "North")
    return TradeDrafts(manager, company, base, north, warehouse, annex, documents, order_lines)


def test_matches_invoice_before_and_after_partial_receipts_without_posting(
    drafts: TradeDrafts,
) -> None:
    manager = drafts.manager
    movement, invoice = f"{drafts.documents}/movement", f"{drafts.documents}/invoice"
    source, other = drafts.order_lines
    receipt = _created(
        _submit(manager, movement, _document(drafts.warehouse, _line(source, "2")), "first-receipt")
    )
    receipt_line = receipt["lines"][0]["id"]
    bill = _created(
        _submit(
            manager,
            invoice,
            _document(drafts.warehouse, _line(source, "3.5", (receipt_line, "1.25"), price="200")),
            "partial-bill",
        )
    )
    bill_line = bill["lines"][0]["id"]

    for warehouse, order_line, target in (
        (drafts.annex, source, bill_line),
        (drafts.warehouse, other, bill_line),
        (drafts.warehouse, source, receipt_line),
    ):
        invalid = _document(warehouse, _line(order_line, "1", (target, "1")))
        _reject(
            _submit(manager, movement, invalid, "rejected"),
            "lines.0.matches.0.document_line_id",
        )

    # The two draft receipts sum to more than the order quantity. Drafts do not
    # reserve the order; only their explicit invoice and receipt links share capacity.
    second_receipt = _created(
        _submit(
            manager,
            movement,
            _document(drafts.warehouse, _line(source, "4.25", (bill_line, "2.25"))),
            "rejected",
        )
    )
    bill_read = manager.get(f"{invoice}/{bill['id']}")
    assert bill_read.status_code == 200, bill_read.text
    assert {
        (match["document_id"], match["document_line_id"], match["quantity"])
        for match in bill_read.json()["lines"][0]["matches"]
    } == {
        (receipt["id"], receipt_line, "1.25"),
        (second_receipt["id"], second_receipt["lines"][0]["id"], "2.25"),
    }
    receipt_read = manager.get(f"{movement}/{receipt['id']}")
    assert receipt_read.status_code == 200, receipt_read.text
    assert receipt_read.json()["lines"][0]["matches"] == [
        {"document_id": bill["id"], "document_line_id": bill_line, "quantity": "1.25"}
    ]
    assert {row["id"] for row in manager.get(movement).json()} == {
        receipt["id"],
        second_receipt["id"],
    }
    assert manager.get(f"{drafts.base}/journals").json() == []


def test_concurrent_matching_serializes_target_capacity_and_replays_winner(
    drafts: TradeDrafts,
) -> None:
    manager = drafts.manager
    movement, invoice = f"{drafts.documents}/movement", f"{drafts.documents}/invoice"
    source = drafts.order_lines[0]
    receipt = _created(
        _submit(manager, movement, _document(drafts.warehouse, _line(source, "1.25")), "receipt")
    )
    target = receipt["lines"][0]["id"]
    body = _document(drafts.warehouse, _line(source, "0.75", (target, "0.75"), price="200"))
    keys = ("invoice-a", "invoice-b")
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda key: _submit(manager, invoice, body, key), keys))
    assert sorted(response.status_code for response in responses) == [201, 422]
    winner = next(index for index, response in enumerate(responses) if response.status_code == 201)
    accepted = responses[winner].json()
    _reject(responses[1 - winner], "lines.0.matches.0.quantity")
    assert _created(_submit(manager, invoice, body, keys[winner])) == accepted
    _reject(
        _submit(manager, invoice, {**body, "document_date": "2026-12-14"}, keys[winner]),
        "idempotency_key",
        status=409,
    )

    balance = _document(drafts.warehouse, _line(source, "0.5", (target, "0.5"), price="200"))
    final = _created(_submit(manager, invoice, balance, keys[1 - winner]))
    assert {row["id"] for row in manager.get(invoice).json()} == {accepted["id"], final["id"]}


def test_document_quantity_is_limited_per_order_line_in_each_draft(drafts: TradeDrafts) -> None:
    movement = f"{drafts.documents}/movement"
    source = drafts.order_lines[0]
    body = _document(drafts.warehouse, _line(source, "3"), _line(source, "2.000001"))
    _reject(_submit(drafts.manager, movement, body, "over-order"), "lines.1.quantity")
    assert drafts.manager.get(movement).json() == []


def test_sale_documents_obey_current_branch_company_and_inventory_permissions(
    admin: TestClient, drafts: TradeDrafts
) -> None:
    _user(admin, "north-clerk")
    membership = _created(
        admin.post(
            f"{drafts.base}/members",
            json={
                "email": "north-clerk@example.com",
                "profile_ids": ["finance_manager"],
                "branch_scope": "selected",
                "branch_ids": [drafts.north],
            },
        )
    )
    clerk = _login("north-clerk@example.com")
    south = _branch(admin, drafts.company, "South")
    south_warehouse = _register(drafts.manager, drafts.base, "warehouse", "South", branch_id=south)
    southern_docs, (southern_line, _) = _order(drafts.manager, drafts.base, "sale", south, "South")
    delivery = _created(
        _submit(
            drafts.manager,
            f"{southern_docs}/movement",
            _document(south_warehouse, _line(southern_line, "1")),
            "south-delivery",
        )
    )
    assert clerk.get(f"{southern_docs}/movement").status_code == 404
    assert clerk.get(f"{southern_docs}/movement/{delivery['id']}").status_code == 404

    northern_docs, (source, _) = _order(drafts.manager, drafts.base, "sale", drafts.north, "Sale")
    _reject(
        _submit(
            clerk,
            f"{northern_docs}/movement",
            _document(south_warehouse, _line(source, "1")),
            "north-delivery",
        ),
        "warehouse_id",
    )
    _assert_foreign_company_isolated(admin, drafts, northern_docs, source)

    dispatch = _created(
        _submit(
            clerk,
            f"{northern_docs}/movement",
            _document(drafts.warehouse, _line(source, "1")),
            "north-delivery",
        )
    )
    invoice = f"{northern_docs}/invoice"
    body = _document(
        drafts.warehouse, _line(source, "1", (dispatch["lines"][0]["id"], "0.5"), price="200")
    )
    bill = _created(_submit(clerk, invoice, body, "north-invoice"))
    member = membership["member"]
    revoke = change_access(
        admin,
        f"{drafts.base}/members/{member['membership_id']}/permissions/inventory/view",
        json={"version": member["version"], "effect": "deny"},
    )
    assert revoke.status_code == 200, revoke.text
    assert clerk.get(f"{northern_docs}/movement/{dispatch['id']}").status_code == 403
    assert _submit(clerk, invoice, body, "north-invoice").status_code == 403
    visible_invoice = clerk.get(f"{invoice}/{bill['id']}")
    assert visible_invoice.status_code == 200, visible_invoice.text
    assert visible_invoice.json()["lines"][0]["matches"] == []


def _assert_foreign_company_isolated(
    admin: TestClient, drafts: TradeDrafts, docs: str, source: str
) -> None:
    other = _company(admin, "Foreign company")
    _member(admin, other, "document-manager", "finance_manager")
    other_base = f"/api/companies/{other}"
    branch = _branch(admin, other, "Foreign")
    warehouse = _register(drafts.manager, other_base, "warehouse", "Foreign", branch_id=branch)
    other_docs, (order_line_id, _) = _order(drafts.manager, other_base, "sale", branch, "Foreign")
    delivery = _created(
        _submit(
            drafts.manager,
            f"{other_docs}/movement",
            _document(warehouse, _line(order_line_id, "1")),
            "foreign-delivery",
        )
    )
    assert (
        drafts.manager.get(f"{docs.replace(drafts.base, other_base)}/movement").status_code == 404
    )
    foreign_match = _document(
        drafts.warehouse, _line(source, "1", (delivery["lines"][0]["id"], "1"), price="200")
    )
    _reject(
        _submit(drafts.manager, f"{docs}/invoice", foreign_match, "foreign-match"),
        "lines.0.matches.0.document_line_id",
    )

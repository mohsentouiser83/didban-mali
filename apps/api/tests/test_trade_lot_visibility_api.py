"""Receive and dispatch a recorded lot and report its remaining stock and expiry."""

from __future__ import annotations

from decimal import Decimal

from tests import test_sales_dispatch_posting_api as dispatch
from tests.journal_helpers import post_zero_opening
from tests.test_purchase_receipt_posting_api import _approval, _ok, _preparation
from tests.test_trade_documents_api import TradeDrafts, _created, _submit
from tests.test_trade_orders_api import _register

admin = dispatch.admin
drafts = dispatch.drafts
books = dispatch.books
sales_books = dispatch.sales_books


def _order(books: TradeDrafts, item: str, *, kind: str) -> dict:
    party = _register(books.manager, books.base, "counterparty", f"lot-{kind}")
    return _created(
        _submit(
            books.manager,
            f"{books.base}/trade/{kind}/orders",
            {
                "order_date": "2026-12-13",
                "branch_id": books.north,
                "counterparty_id": party,
                "lines": [{"item_id": item, "quantity": "3", "unit_price_irr": "200"}],
            },
            f"lot-{kind}-order",
        )
    )


def _move(
    books: TradeDrafts,
    order: dict,
    lot: str,
    *,
    kind: str,
    day: str,
    quantity: str,
) -> tuple[str, dict]:
    route = f"{books.base}/trade/{kind}/orders/{order['id']}/documents/movement"
    body = {
        "warehouse_id": books.warehouse,
        "document_date": day,
        "lines": [{"order_line_id": order["lines"][0]["id"], "quantity": quantity, "lot_id": lot}],
    }
    movement = _created(_submit(books.manager, route, body, f"lot-{kind}-move"))
    assert movement["lines"][0]["lot_id"] == lot
    return f"{route}/{movement['id']}/posting", movement


def _transfer_preview(books: TradeDrafts, item: str, lot: str) -> None:
    manager = books.manager
    root = f"{books.base}/stage2/replenishment"
    for warehouse, minimum, maximum in (
        (books.warehouse, "1", "3"),
        (books.annex, "2", "4"),
    ):
        _ok(
            manager.put(
                f"{root}/policies",
                json={
                    "item_id": item,
                    "warehouse_id": warehouse,
                    "minimum_quantity": minimum,
                    "maximum_quantity": maximum,
                    "lead_time_days": 1,
                },
            )
        )
    [candidate] = _ok(
        manager.get(
            f"{root}/transfer-preview",
            params={
                "item_id": item,
                "order_date": "2026-12-23",
            },
        )
    )
    assert _ok(
        manager.get(f"{root}/transfer-preview", params={"order_date": "2026-12-23"})
    ) == [candidate]
    assert candidate["source_warehouse_id"] == books.warehouse
    assert candidate["destination_warehouse_id"] == books.annex
    assert candidate["lot_id"] == lot
    assert Decimal(candidate["quantity"]) == Decimal("0.75")
    assert (
        _ok(
            manager.get(
                f"{root}/transfer-preview",
                params={
                    "item_id": item,
                    "order_date": "2026-12-28",
                },
            )
        )
        == []
    )
    _check_replenishment_scenarios(books, item)


def _check_replenishment_scenarios(books: TradeDrafts, item: str) -> None:
    manager = books.manager
    path = f"{books.base}/financial-review/replenishment-scenarios"
    inputs = {
        "item_id": item,
        "warehouse_id": books.annex,
        "branch_id": books.north,
        "order_date": "2026-12-23",
        "transfer_arrival_date": "2026-12-24",
        "purchase_unit_irr": "400",
        "transfer_charge_irr": "40",
    }
    scenarios = _ok(manager.post(path, json=inputs))
    purchase, move, pause = scenarios["options"]
    assert purchase["modeled_new_spend_irr"] == "1600"
    assert move["new_purchase_quantity"] == "3.25"
    assert move["modeled_new_spend_irr"] == "1340"
    assert move["change_in_new_spend_irr"] == "-260"
    assert pause["below_policy_minimum_quantity_at_target_date"] == "2"
    assert manager.get(scenarios["planning_path"]).status_code == 200
    assert manager.get(scenarios["transfer_path"]).status_code == 200
    assert _ok(manager.post(path, json=inputs)) == scenarios
    missing_cost = _ok(manager.post(path, json={**inputs, "transfer_charge_irr": None}))
    assert missing_cost["options"][1]["modeled_new_spend_irr"] is None
    assert missing_cost["source_version"] != scenarios["source_version"]


def test_lot_expiry_and_quantity_follow_real_purchase_and_sales_documents(
    sales_books: TradeDrafts,
) -> None:
    post_zero_opening(sales_books)
    books = sales_books
    manager = books.manager
    item = _created(
        manager.post(
            f"{books.base}/master-data/item",
            json={
                "code": "LOT-ITEM",
                "name": "Lot controlled item",
                "unit": "kg",
                "tracks_lots": True,
            },
        )
    )
    inventory = f"{books.base}/inventory"
    lot = _created(
        manager.post(
            f"{inventory}/lots",
            json={
                "item_id": item["id"],
                "lot_code": "L2026",
                "expires_on": "2026-12-26",
            },
        )
    )
    purchase, sale = (_order(books, item["id"], kind=kind) for kind in ("purchase", "sale"))
    receipt_path, receipt = _move(
        books,
        purchase,
        lot["id"],
        kind="purchase",
        day="2026-12-14",
        quantity="3",
    )
    receipt_draft = _ok(manager.put(receipt_path, json=_preparation(receipt, "420")))
    _ok(manager.post(f"{receipt_path}/post", json=_approval(receipt_draft)))

    issue_path, _ = _move(
        books,
        sale,
        lot["id"],
        kind="sale",
        day="2026-12-16",
        quantity="1.25",
    )
    issue_draft = _ok(manager.put(issue_path, json=dispatch._evidence()))
    issue = _ok(manager.post(f"{issue_path}/post", json=_approval(issue_draft)))
    assert issue["cost_irr"] == "175"

    filters = {"item_id": item["id"], "idle_days": 10, "expiry_days": 5}
    [current] = _ok(
        manager.get(f"{inventory}/stock-watch", params={**filters, "as_of": "2026-12-23"})
    )
    assert current["lot_id"] == lot["id"]
    assert current["expiry_status"] == "expiring"
    assert Decimal(current["quantity"]) == Decimal("1.75")
    assert Decimal(current["sold_in_window"]) == Decimal("1.25")
    [later] = _ok(
        manager.get(f"{inventory}/stock-watch", params={**filters, "as_of": "2026-12-28"})
    )
    assert later["expiry_status"] == "expired"
    assert later["idle"]
    path = f"{inventory}/stock-watch"
    for alert in ("expired", "idle"):
        params = {**filters, "as_of": "2026-12-28", "alert": alert, "limit": 1}
        assert _ok(manager.get(path, params=params)) == [later]
    assert _ok(manager.get(path, params={
        **filters, "as_of": "2026-12-28", "alert": "expiring",
    })) == []
    _transfer_preview(books, item["id"], lot["id"])

"""Exercise replenishment requisitions through purchase draft creation and stale review."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient

from tests import test_sales_dispatch_posting_api as dispatch_api
from tests.journal_helpers import post_zero_opening
from tests.test_inventory_reports_api import _north_member
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit
from tests.test_trade_orders_api import _branch

admin = dispatch_api.admin
drafts = dispatch_api.drafts
books = dispatch_api.books
sales_books = dispatch_api.sales_books

_ORDER_DATE = "2026-12-20"


def _configure(books: TradeDrafts) -> tuple[str, dict, dict]:
    manager = books.manager
    order = _ok(manager.get(books.documents.removesuffix("/documents")))
    root = f"{books.base}/stage2/replenishment"
    policy = _ok(manager.put(f"{root}/policies", json={
        "warehouse_id": books.warehouse, "item_id": order["lines"][0]["item_id"],
        "minimum_quantity": "3", "maximum_quantity": "6", "lead_time_days": 2,
    }))
    return root, policy, order


def _proposal(manager: TestClient, root: str, policy: dict) -> dict:
    [plan] = _ok(manager.get(f"{root}/preview", params={"order_date": _ORDER_DATE}))["rows"]
    assert plan["policy"]["id"] == policy["id"]
    return {
        "policy_id": policy["id"], "order_date": _ORDER_DATE,
        "basis": "current_stock", "review_digest": plan["review_digest"],
    }


def _receipt(books: TradeDrafts, key: str, quantity: str, amount: str) -> dict:
    path, _, review = dispatch_api._receipt(
        books, key, "2026-12-16", (books.order_lines[0], quantity, amount)
    )
    return _ok(books.manager.post(f"{path}/post", json=_approval(review)))


def _assert_converted_workflow(rows: list[dict], draft: dict, pending: dict, count: int) -> None:
    assert len(rows) == count
    converted_row = next(row for row in rows if row["order_id"] == draft["id"])
    assert converted_row["status"] == "draft"
    assert converted_row["requisition_id"] == pending["id"]
    assert converted_row["subtotal_irr"] == "723"


def test_replenishment_review_creates_one_normal_purchase_draft(
    sales_books: TradeDrafts, admin: TestClient,
) -> None:
    books = sales_books
    manager = books.manager
    root, policy, original = _configure(books)
    collection = f"{root}/requests"
    proposal = _proposal(manager, root, policy)
    trial = _trial(books)
    orders = f"{books.base}/trade/purchase/orders"
    before = _ok(manager.get(orders))
    workflow = f"{books.base}/trade/purchase/workflow"
    with ThreadPoolExecutor(max_workers=2) as pool:
        posts = [
            pool.submit(_submit, manager, collection, proposal, "propose-order") for _ in range(2)
        ]
        pending, repeated = [_created(post.result()) for post in posts]
    assert pending == repeated
    assert pending["status"] == "pending"
    [request_row] = _ok(manager.get(workflow, params={"status": "requested"}))
    assert (request_row["id"], request_row["order_id"], request_row["subtotal_irr"]) == (
        pending["id"], None, None,
    )
    assert Decimal(pending["quantity"]) == 6
    assert pending["evidence"]["planned_receipt_date"] == "2026-12-22"
    assert pending["policy_version"] == 1
    _reject(_submit(manager, collection, proposal, "other-proposal"), "policy_id", status=409)
    assert _ok(manager.get(orders)) == before

    path = f"{collection}/{pending['id']}"
    review = {
        "action": "convert", "version": 1, "counterparty_id": original["counterparty_id"],
        "unit_price_irr": "120.50",
    }
    viewer = _north_member(admin, books, "requisition-viewer", "viewer")
    assert _ok(viewer.get(path)) == pending
    assert viewer.post(f"{path}/review", json=review).status_code == 403
    _reject(manager.post(f"{path}/review", json={**review, "version": 2}), "version", status=409)
    with ThreadPoolExecutor(max_workers=2) as pool:
        posts = [pool.submit(manager.post, f"{path}/review", json=review) for _ in range(2)]
        converted, retried = [_ok(post.result()) for post in posts]
    assert converted == retried == _ok(manager.get(path))
    assert converted["status"] == "converted"
    assert converted["version"] == 2
    _reject(manager.post(f"{path}/review", json={**review, "unit_price_irr": "125"}),
            "version", status=409)
    _reject(_submit(manager, collection, proposal, "covered-proposal"), "policy_id", status=409)
    draft = _ok(manager.get(f"{orders}/{converted['purchase_order_id']}"))
    assert draft["status"] == "draft"
    assert draft["branch_id"] == books.north
    assert draft["counterparty_id"] == original["counterparty_id"]
    [line] = draft["lines"]
    assert line["item_id"] == policy["item_id"]
    assert line["quantity"] == "6"
    assert (line["unit_price_irr"], draft["subtotal_irr"]) == ("120.5", "723")
    assert len(_ok(manager.get(orders))) == len(before) + 1
    assert _ok(manager.get(workflow, params={"status": "requested"})) == []
    workflow_rows = _ok(manager.get(workflow))
    _assert_converted_workflow(workflow_rows, draft, pending, len(before) + 1)
    assert len(_ok(manager.get(workflow, params={"limit": 1, "offset": 1}))) == 1
    assert _trial(books) == trial


def test_stale_replenishment_evidence_does_not_create_an_order(
    sales_books: TradeDrafts, admin: TestClient,
) -> None:
    post_zero_opening(sales_books)
    books = sales_books
    manager = books.manager
    root, policy, original = _configure(books)
    collection = f"{root}/requests"
    proposal = _proposal(manager, root, policy)
    _receipt(books, "requisition-first-receipt", "1", "100")
    _reject(
        _submit(manager, collection, proposal, "requisition-stale"), "review_digest", status=409
    )
    current = _proposal(manager, root, policy)
    pending = _created(_submit(manager, collection, current, "requisition-current"))
    assert Decimal(pending["quantity"]) == 5
    assert pending["evidence"]["sellable_quantity"] == "1"
    path = f"{collection}/{pending['id']}"

    south = _branch(admin, books.company, "Requisitions south")
    outsider = _north_member(
        admin, replace(books, north=south), "requisition-other-branch", "viewer"
    )
    assert outsider.get(path).status_code == 404
    assert _ok(outsider.get(collection)) == []
    assert _ok(outsider.get(f"{books.base}/trade/purchase/workflow")) == []

    _receipt(books, "requisition-second-receipt", "2", "200")
    _reject(manager.post(f"{path}/review", json={
        "action": "convert", "version": 1, "counterparty_id": original["counterparty_id"],
        "unit_price_irr": "120",
    }), "review_digest", status=409)
    assert _ok(manager.get(path)) == pending
    orders = f"{books.base}/trade/purchase/orders"
    assert [order["id"] for order in _ok(manager.get(orders))] == [original["id"]]

    review = {"action": "dismiss", "version": 1, "reason": "Stock arrived while awaiting review"}
    dismissed = _ok(manager.post(f"{path}/review", json=review))
    assert dismissed == _ok(manager.post(f"{path}/review", json=review))
    assert dismissed["status"] == "dismissed"
    assert dismissed["evidence"] == pending["evidence"]
    assert dismissed["purchase_order_id"] is None
    assert _ok(manager.get(collection, params={"status": "pending"})) == []
    [row] = _ok(manager.get(
        f"{books.base}/trade/purchase/workflow", params={"status": "dismissed"},
    ))
    assert row["requisition_id"] == pending["id"]


def test_requisition_can_explicitly_account_for_stock_in_transit(sales_books: TradeDrafts) -> None:
    post_zero_opening(sales_books)
    books = sales_books
    manager = books.manager
    root, policy, _ = _configure(replace(books, warehouse=books.annex))
    receipt = _receipt(books, "requisition-transit-receipt", "2", "200")
    _created(manager.post(f"{books.base}/inventory/transfers", json={
        "item_id": policy["item_id"], "branch_id": books.north,
        "source_warehouse_id": books.warehouse, "destination_warehouse_id": books.annex,
        "document_id": str(uuid4()), "line_id": str(uuid4()), "document_date": "2026-12-17",
        "journal_id": receipt["journal_id"], "quantity": "0.75",
    }))
    proposal = {**_proposal(manager, root, policy), "basis": "after_transfers"}
    pending = _created(_submit(manager, f"{root}/requests", proposal, "requisition-after-transfer"))
    assert Decimal(pending["quantity"]) == Decimal("5.25")
    assert pending["evidence"]["proposed_quantity"] == "6"
    assert pending["evidence"]["in_transit_quantity"] == "0.75"
    assert pending["evidence"]["transfer_arrivals_dated"] is False

"""Replenishment policies and previews through the restricted application role."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from didban.persistence.database import transaction
from didban.persistence.stage2_models import ReplenishmentSuggestion
from tests import test_sales_dispatch_posting_api as dispatch_api
from tests.journal_helpers import post_zero_opening
from tests.test_inventory_reports_api import _north_member
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_trade_documents_api import TradeDrafts, _created, _reject
from tests.test_trade_orders_api import _branch, _register

admin = dispatch_api.admin
drafts = dispatch_api.drafts
books = dispatch_api.books
sales_books = dispatch_api.sales_books


def _item(books: TradeDrafts) -> str:
    order = _ok(books.manager.get(books.documents.removesuffix("/documents")))
    return order["lines"][0]["item_id"]


def _policy(warehouse_id: str, item_id: str) -> dict:
    return {
        "warehouse_id": warehouse_id, "item_id": item_id,
        "minimum_quantity": "3", "maximum_quantity": "6", "lead_time_days": 3,
    }


def test_replenishment_distinguishes_sellable_quarantined_and_in_transit_stock(
    sales_books: TradeDrafts,
) -> None:
    post_zero_opening(sales_books)
    books = sales_books
    manager = books.manager
    item = _item(books)
    inventory = f"{books.base}/inventory"
    root = f"{books.base}/stage2/replenishment"
    policy_body = _policy(books.warehouse, item)
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [
            pool.submit(manager.put, f"{root}/policies", json=policy_body) for _ in range(2)
        ]
        first, retry = [_ok(future.result()) for future in requests]
    assert first == retry
    _ok(manager.put(f"{root}/policies", json={
        **_policy(books.annex, item), "minimum_quantity": "0.5", "maximum_quantity": "3",
    }))

    receipt, _, review = dispatch_api._receipt(
        books, "replenish-stock", "2026-12-13", (books.order_lines[0], "4.5", "450")
    )
    posted = _ok(manager.post(f"{receipt}/post", json=_approval(review)))
    documents, order_line, _ = dispatch_api._sale_order(books, "replenish-reserve", "2")
    order = _ok(manager.get(documents.removesuffix("/documents/movement")))
    position = {"item_id": item, "warehouse_id": books.warehouse, "branch_id": books.north}
    _created(manager.post(f"{inventory}/reservations", json={
        **position, "order_id": order["id"], "order_line_id": order_line, "quantity": "1.25",
    }))
    _created(manager.post(f"{inventory}/quarantine", json={
        **position, "document_id": str(uuid4()), "line_id": str(uuid4()),
        "document_date": "2026-12-17", "quantity": "0.5",
    }))
    transfer = {
        "item_id": item, "branch_id": books.north, "journal_id": posted["journal_id"],
        "document_id": str(uuid4()), "line_id": str(uuid4()), "document_date": "2026-12-18",
        "destination_warehouse_id": books.annex, "quantity": "0.75",
    }
    _created(manager.post(f"{inventory}/transfers", json={
        **transfer, "source_warehouse_id": books.warehouse,
    }))
    trial = _trial(books)

    params = {"order_date": "2026-12-20"}
    preview = _ok(manager.get(f"{root}/preview", params=params))
    assert preview["purchase_commitments_included"] is True
    assert preview["transfer_arrivals_dated"] is False
    by_warehouse = {row["policy"]["warehouse_id"]: row for row in preview["rows"]}
    main = by_warehouse[books.warehouse]
    assert main["planned_receipt_date"] == "2026-12-23"
    assert {field: Decimal(main[field]) for field in (
        "on_hand_quantity", "quarantined_quantity", "reserved_quantity", "sellable_quantity",
        "proposed_quantity",
    )} == {
        "on_hand_quantity": Decimal("3.75"), "quarantined_quantity": Decimal("0.5"),
        "reserved_quantity": Decimal("1.25"), "sellable_quantity": Decimal("2"),
        "proposed_quantity": Decimal("4"),
    }
    annex = by_warehouse[books.annex]
    assert Decimal(annex["proposed_quantity"]) == 3
    assert Decimal(annex["in_transit_quantity"]) == Decimal("0.75")
    assert annex["proposed_quantity_after_transfers"] is None

    _ok(manager.post(f"{inventory}/transfers/receive", json={
        **transfer, "line_id": str(uuid4()), "document_date": "2026-12-19",
        "transit_warehouse_id": books.annex,
    }))
    annex_rows = _ok(manager.get(
        f"{root}/preview", params={**params, "warehouse_id": books.annex}
    ))["rows"]
    [annex] = annex_rows
    assert Decimal(annex["sellable_quantity"]) == Decimal("0.75")
    assert Decimal(annex["in_transit_quantity"]) == 0
    assert annex["proposed_quantity"] is None
    assert _trial(books) == trial


def test_replenishment_policies_are_versioned_and_branch_scoped(
    sales_books: TradeDrafts, admin: TestClient,
) -> None:
    books = sales_books
    manager = books.manager
    root = f"{books.base}/stage2/replenishment"
    item = _item(books)
    north_policy = _policy(books.warehouse, item)
    _reject(manager.put(f"{root}/policies", json={
        **north_policy, "minimum_quantity": "7",
    }), "maximum_quantity")
    _ok(manager.put(f"{root}/policies", json=north_policy))
    south = _branch(admin, books.company, "South replenishment")
    shared = _register(manager, books.base, "warehouse", "Shared replenishment")
    for branch in (books.north, south, None):
        _ok(manager.put(f"{root}/policies", json={
            **_policy(shared, item), "branch_id": branch,
        }))
    assert len(_ok(manager.get(f"{root}/policies"))) == 4
    assert len(_ok(manager.get(f"{root}/policies", params={"item_id": item}))) == 4
    assert _ok(manager.get(f"{root}/policies", params={"item_id": str(uuid4())})) == []

    viewer = _north_member(admin, books, "replenishment-viewer", "viewer")
    company = UUID(books.company)
    with transaction(company) as session:
        session.add(ReplenishmentSuggestion(
            id=uuid4(), company_id=company, item_id=UUID(item), warehouse_id=UUID(books.warehouse),
            on_hand_quantity=Decimal(0), reserved_quantity=Decimal(0),
            in_transit_quantity=Decimal(0),
            minimum_quantity=Decimal(3), suggested_quantity=Decimal(6),
            reason="Legacy suggestion", status="draft",
        ))
    [legacy] = _ok(manager.get(root))
    assert legacy["reason"] == "Legacy suggestion"
    assert _ok(viewer.get(root)) == []

    visible = _ok(viewer.get(f"{root}/policies"))
    assert {row["warehouse_id"] for row in visible} == {books.warehouse, shared}
    assert {row["branch_id"] for row in visible} == {books.north}
    assert viewer.put(f"{root}/policies", json={**north_policy, "version": 1}).status_code == 403
    changed = _ok(manager.put(f"{root}/policies", json={
        **north_policy, "enabled": False, "version": 1,
    }))
    assert changed["version"] == 2
    _reject(manager.put(f"{root}/policies", json={
        **north_policy, "version": 1,
    }), "version", status=409)
    [remaining] = _ok(viewer.get(f"{root}/preview", params={"order_date": "2026-12-20"}))["rows"]
    assert remaining["policy"]["warehouse_id"] == shared
    assert Decimal(remaining["proposed_quantity"]) == 6

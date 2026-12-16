"""Verify FIFO lineage and the accounting trail across warehouse and state changes."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from uuid import UUID, uuid4

from tests import test_sales_dispatch_posting_api as dispatch_api
from tests.test_inventory_reports_api import _map_cost_roles, _post_landed_cost
from tests.test_purchase_receipt_posting_api import _approval, _ok, _preparation, _trial
from tests.test_stocktakes_api import _shortage_accounts
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit

admin = dispatch_api.admin
drafts = dispatch_api.drafts
books = dispatch_api.books
sales_books = dispatch_api.sales_books


def _serial_order(books: TradeDrafts, item: str, suffix: str) -> tuple[str, str]:
    source = _ok(books.manager.get(books.documents.removesuffix("/documents")))
    order = _created(_submit(books.manager, f"{books.base}/trade/purchase/orders", {
        "branch_id": books.north, "counterparty_id": source["counterparty_id"],
        "order_date": "2026-12-13",
        "lines": [{"item_id": item, "quantity": "3", "unit_price_irr": "200"}],
    }, f"serial-order-{suffix}"))
    return order["id"], order["lines"][0]["id"]


def _serial_receipt(
    books: TradeDrafts, item: str, lot: str, warehouse: str, suffix: str,
) -> tuple[str, dict]:
    order, line = _serial_order(books, item, suffix)
    path = f"{books.base}/trade/purchase/orders/{order}/documents/movement"
    body = {
        "document_date": "2026-12-13", "warehouse_id": warehouse,
        "lines": [{"order_line_id": line, "lot_id": lot, "quantity": "1"}],
    }
    if suffix == "first":
        _reject(_submit(books.manager, path, {
            **body, "lines": [{**body["lines"][0], "quantity": "2"}],
        }, "multiple"), "lines.0.quantity")
        _reject(_submit(books.manager, path, {
            **body, "lines": [{**body["lines"][0], "lot_id": None}],
        }, "missing-serial"), "lines.0.lot_id")
    receipt = _created(_submit(books.manager, path, body, f"serial-receipt-{suffix}"))
    path = f"{path}/{receipt['id']}/posting"
    draft = _ok(books.manager.put(path, json=_preparation(receipt, "200")))
    return path, draft


def test_serial_cannot_be_received_twice_and_survives_stock_state_changes(
    books: TradeDrafts,
) -> None:
    manager = books.manager
    item = _created(manager.post(f"{books.base}/master-data/item", json={
        "code": "SERIALIZED", "name": "Serialized appliance",
        "unit": "each", "tracks_serials": True,
    }))["id"]
    profile = f"{books.base}/master-data/item/{item}/inventory-profile"
    assert _ok(manager.get(profile))["quantity_scale"] == 0
    assert _ok(manager.put(f"{profile}/weight", json={
        "version": 1, "weight_per_base_unit": "2",
    }))["tracks_serials"]
    lot = _created(manager.post(f"{books.base}/inventory/lots", json={
        "item_id": item, "lot_code": "SERIAL-0001",
    }))["id"]
    prepared = [
        _serial_receipt(books, item, lot, warehouse, suffix)
        for warehouse, suffix in ((books.warehouse, "first"), (books.annex, "second"))
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [
            pool.submit(manager.post, f"{path}/post", json=_approval(draft))
            for path, draft in prepared
        ]
        results = [job.result() for job in jobs]
    assert sorted(result.status_code for result in results) == [200, 409]
    winner = next(i for i, result in enumerate(results) if result.status_code == 200)
    journal_id = results[winner].json()["journal_id"]
    warehouse = [books.warehouse, books.annex][winner]
    trial = _trial(books)
    assert trial["10501"] == ("200", "0")

    root = f"{books.base}/inventory"
    move = {
        "item_id": item, "lot_id": lot, "branch_id": books.north, "warehouse_id": warehouse,
        "document_id": str(uuid4()), "line_id": str(uuid4()), "document_date": "2026-12-15",
        "quantity": "1",
    }
    added = _created(manager.post(f"{root}/quarantine", json=move))
    assert Decimal(added["inbound"]["value_irr"]) == 200
    released = _ok(manager.post(f"{root}/release", json={
        **move, "line_id": str(uuid4()), "document_date": "2026-12-16",
    }))
    assert Decimal(released["inbound"]["quantity"]) == 1
    transfer = {key: value for key, value in move.items() if key != "warehouse_id"}
    transfer.update(
        line_id=str(uuid4()), document_date="2026-12-17", journal_id=journal_id,
        source_warehouse_id=warehouse,
        destination_warehouse_id=[books.annex, books.warehouse][winner],
    )
    dispatched = _created(manager.post(f"{root}/transfers", json=transfer))
    assert Decimal(dispatched["inbound"]["quantity"]) == 1
    assert _trial(books) == trial


def _posted_receipt(
    books: TradeDrafts, key: str, day: str, quantity: str, value: str
) -> tuple[dict, dict]:
    path, receipt, draft = dispatch_api._receipt(
        books, key, day, (books.order_lines[0], quantity, value)
    )
    return receipt, _ok(books.manager.post(f"{path}/post", json=_approval(draft)))


def _move_with_cost(books: TradeDrafts, item_id: str, journal_id: str) -> None:
    manager = books.manager
    url = f"{books.base}/inventory/transfers"
    body = {
        "document_id": str(uuid4()), "line_id": str(uuid4()), "document_date": "2026-12-17",
        "item_id": item_id, "branch_id": books.north, "journal_id": journal_id,
        "source_warehouse_id": books.warehouse, "destination_warehouse_id": books.annex,
        "quantity": "2.5",
    }
    trial = _trial(books)
    with ThreadPoolExecutor(max_workers=2) as pool:
        posts = [pool.submit(manager.post, url, json=body) for _ in range(2)]
        sent, repeated = [_created(post.result()) for post in posts]
    assert sent == repeated
    assert Decimal(sent["inbound"]["value_irr"]) == 320
    assert manager.post(url, json={**body, "document_date": "2026-12-18"}).status_code == 409

    receive = {key: value for key, value in body.items() if key != "source_warehouse_id"}
    receive.update(
        line_id=str(uuid4()), document_date="2026-12-18", transit_warehouse_id=books.annex
    )
    _reject(
        manager.post(f"{url}/receive", json={**receive, "document_id": str(uuid4())}),
        "quantity",
    )
    result = _ok(manager.post(f"{url}/receive", json=receive))
    assert Decimal(result["inbound"]["value_irr"]) == 320
    assert _ok(manager.post(f"{url}/receive", json=receive)) == result
    assert _trial(books) == trial


def _sell_oldest_at_destination(books: TradeDrafts) -> None:
    manager = books.manager
    documents, line, _ = dispatch_api._sale_order(books, "moved-fifo", "1.5")
    early, _ = dispatch_api._dispatch(
        books, documents, line, "1.5", "before-arrival", day="2026-12-17", warehouse=books.annex
    )
    _reject(manager.put(early, json=dispatch_api._evidence()), "lines.0.quantity")
    path, _ = dispatch_api._dispatch(
        books, documents, line, "1.5", "after-arrival", day="2026-12-19", warehouse=books.annex
    )
    draft = _ok(manager.put(path, json=dispatch_api._evidence()))
    posted = _ok(manager.post(f"{path}/post", json=_approval(draft)))
    assert posted["cost_irr"] == "165"
    credits = {row["account_code"]: row["amount_irr"] for row in posted["entries"]
               if row["side"] == "credit"}
    assert (credits["10501"], credits["10598"]) == ("150", "15")


def _quarantine_and_release(books: TradeDrafts, item_id: str) -> None:
    manager = books.manager
    trial = _trial(books)
    body = {"item_id": item_id, "warehouse_id": books.annex, "branch_id": books.north}
    for action, day, quantity, value in (
        ("quarantine", "2026-12-20", "1", 130),
        ("release", "2026-12-21", "0.25", 28),
    ):
        response = manager.post(f"{books.base}/inventory/{action}", json={
            **body, "line_id": str(uuid4()), "document_id": str(uuid4()),
            "document_date": day, "quantity": quantity,
        })
        pair = _created(response) if action == "quarantine" else _ok(response)
        assert Decimal(pair["inbound"]["value_irr"]) == value
        assert Decimal(pair["outbound"]["value_irr"]) == value
    assert _trial(books) == trial


def test_transfer_quarantine_release_and_issue_preserve_fifo_and_landed_cost(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    receipt, posted = _posted_receipt(books, "old-stock", "2026-12-13", "2", "200")
    _posted_receipt(replace(books, warehouse=books.annex), "annex-stock", "2026-12-14", "1", "150")
    _posted_receipt(books, "new-stock", "2026-12-15", "1", "200")
    _post_landed_cost(books, receipt["lines"][0]["id"], amount="20")
    order = _ok(manager.get(books.documents.removesuffix("/documents")))
    item_id = order["lines"][0]["item_id"]

    _move_with_cost(books, item_id, posted["journal_id"])
    _sell_oldest_at_destination(books)
    _quarantine_and_release(books, item_id)

    expense, _ = _shortage_accounts(books)
    root = f"{books.base}/stage2/stocktakes"
    count = _ok(manager.post(root, json={
        "warehouse_id": books.annex,
        "count_date": "2026-12-22",
        "reference": "Quarantine count",
        "lines": [{"item_id": item_id, "stock_state": "quarantined",
                   "counted_quantity": "0.5", "reason": "Missing quarter unit"}],
    }))
    path = f"{root}/{count['id']}/posting"
    draft = _ok(manager.put(path, json={
        "count_version": 1, "journal_version": None, "expense_account_id": expense,
    }))
    assert Decimal(draft["value_irr"]) == 27
    _ok(manager.post(f"{path}/post", json={"count_version": 1, **_approval(draft)}))
    trial = _trial(books)
    assert {code: trial[code] for code in ("10501", "10598", "70101", "80499")} == {
        "10501": ("375", "0"), "10598": ("3", "0"), "70101": ("165", "0"), "80499": ("27", "0"),
    }
    cardex = _ok(manager.get(f"{books.base}/inventory/cardex", params={"item_id": item_id}))
    assert Decimal(cardex[-1]["value_balance_irr"]) == 378


def test_sale_groups_transferred_fragments_from_the_same_purchase_receipt(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    receipt, posted = _posted_receipt(books, "split-stock", "2026-12-13", "2", "200")
    receipt_line_id = receipt["lines"][0]["id"]
    _post_landed_cost(books, receipt_line_id, amount="20")
    order = _ok(manager.get(books.documents.removesuffix("/documents")))
    url = f"{books.base}/inventory/transfers"
    body = {
        "document_id": str(uuid4()), "document_date": "2026-12-17",
        "item_id": order["lines"][0]["item_id"], "branch_id": books.north,
        "journal_id": posted["journal_id"], "destination_warehouse_id": books.annex,
    }
    for _ in range(2):
        _created(manager.post(url, json={
            **body, "line_id": str(uuid4()), "quantity": "1",
            "source_warehouse_id": books.warehouse,
        }))
    _ok(manager.post(f"{url}/receive", json={
        **body, "line_id": str(uuid4()), "quantity": "2",
        "document_date": "2026-12-18", "transit_warehouse_id": books.annex,
    }))
    documents, line, _ = dispatch_api._sale_order(books, "split-sale", "2")
    path, movement = dispatch_api._dispatch(
        books, documents, line, "2", "split-delivery", day="2026-12-19", warehouse=books.annex
    )
    draft = _ok(manager.put(path, json=dispatch_api._evidence()))
    sale = _ok(manager.post(f"{path}/post", json=_approval(draft)))
    assert sale["cost_irr"] == "220"
    assert dispatch_api._allocations(books) == {
        (UUID(movement["lines"][0]["id"]), UUID(receipt_line_id)): (Decimal(2), Decimal(220)),
    }


def test_late_freight_cannot_be_expensed_as_if_a_transferred_layer_were_sold(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    receipt, posted = _posted_receipt(books, "freight-after-move", "2026-12-13", "2", "200")
    _map_cost_roles(books)
    base = f"{books.base}/inventory/purchase-costs"
    cost = _created(_submit(manager, base, {
        "cost_date": "2026-12-18", "branch_id": books.north,
        "amount_irr": "20", "reference": "Freight invoice",
    }, "freight-after-move"))
    path = f"{base}/{cost['id']}/posting"
    review = {
        "version": None, "evidence": "Approved freight invoice",
        "lines": [{"receipt_line_id": receipt["lines"][0]["id"]}],
    }
    draft = _ok(manager.put(path, json=review))
    order = _ok(manager.get(books.documents.removesuffix("/documents")))
    trial = _trial(books)
    _created(manager.post(f"{books.base}/inventory/transfers", json={
        "document_id": str(uuid4()), "line_id": str(uuid4()), "document_date": "2026-12-17",
        "item_id": order["lines"][0]["item_id"], "branch_id": books.north,
        "journal_id": posted["journal_id"], "source_warehouse_id": books.warehouse,
        "destination_warehouse_id": books.annex, "quantity": "1",
    }))
    _reject(manager.post(f"{path}/post", json=_approval(draft)), "lines", status=409)
    _reject(manager.put(path, json={**review, "version": draft["version"]}), "lines", status=409)
    assert _ok(manager.get(f"{base}/{cost['id']}"))["status"] == "draft"
    assert _trial(books) == trial

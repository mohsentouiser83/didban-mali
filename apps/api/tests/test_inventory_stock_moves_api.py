"""Verify FIFO lineage and the accounting trail across warehouse and state changes."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from tests import test_sales_dispatch_posting_api as dispatch_api
from tests.test_inventory_reports_api import _map_cost_roles, _post_landed_cost
from tests.test_purchase_receipt_posting_api import _approval, _ok, _preparation, _trial
from tests.test_stocktakes_api import _shortage_accounts
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit

pytestmark = pytest.mark.usefixtures("opened_ledger")

admin = dispatch_api.admin
drafts = dispatch_api.drafts
books = dispatch_api.books
sales_books = dispatch_api.sales_books


def _serial_order(books: TradeDrafts, item: str, suffix: str) -> tuple[str, str]:
    source = _ok(books.manager.get(books.documents.removesuffix("/documents")))
    order = _created(
        _submit(
            books.manager,
            f"{books.base}/trade/purchase/orders",
            {
                "branch_id": books.north,
                "counterparty_id": source["counterparty_id"],
                "order_date": "2026-12-13",
                "lines": [{"item_id": item, "quantity": "3", "unit_price_irr": "200"}],
            },
            f"serial-order-{suffix}",
        )
    )
    return order["id"], order["lines"][0]["id"]


def _serial_receipt(
    books: TradeDrafts,
    item: str,
    lot: str,
    warehouse: str,
    suffix: str,
) -> tuple[str, dict]:
    order, line = _serial_order(books, item, suffix)
    path = f"{books.base}/trade/purchase/orders/{order}/documents/movement"
    body = {
        "document_date": "2026-12-13",
        "warehouse_id": warehouse,
        "lines": [{"order_line_id": line, "lot_id": lot, "quantity": "1"}],
    }
    if suffix == "first":
        _reject(
            _submit(
                books.manager,
                path,
                {
                    **body,
                    "lines": [{**body["lines"][0], "quantity": "2"}],
                },
                "multiple",
            ),
            "lines.0.quantity",
        )
        _reject(
            _submit(
                books.manager,
                path,
                {
                    **body,
                    "lines": [{**body["lines"][0], "lot_id": None}],
                },
                "missing-serial",
            ),
            "lines.0.lot_id",
        )
    receipt = _created(_submit(books.manager, path, body, f"serial-receipt-{suffix}"))
    path = f"{path}/{receipt['id']}/posting"
    draft = _ok(books.manager.put(path, json=_preparation(receipt, "200")))
    return path, draft


def test_serial_cannot_be_received_twice_and_survives_stock_state_changes(
    books: TradeDrafts,
) -> None:
    manager = books.manager
    item = _created(
        manager.post(
            f"{books.base}/master-data/item",
            json={
                "code": "SERIALIZED",
                "name": "Serialized appliance",
                "unit": "each",
                "tracks_serials": True,
            },
        )
    )["id"]
    profile = f"{books.base}/master-data/item/{item}/inventory-profile"
    assert _ok(manager.get(profile))["quantity_scale"] == 0
    assert _ok(
        manager.put(
            f"{profile}/weight",
            json={
                "version": 1,
                "weight_per_base_unit": "2",
            },
        )
    )["tracks_serials"]
    lot = _created(
        manager.post(
            f"{books.base}/inventory/lots",
            json={
                "item_id": item,
                "lot_code": "SERIAL-0001",
            },
        )
    )["id"]
    listed = _ok(manager.get(f"{books.base}/inventory/lots", params={"item_id": item}))
    assert [row["id"] for row in listed] == [lot]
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
    warehouse = [books.warehouse, books.annex][winner]
    trial = _trial(books)
    assert trial["10501"] == ("200", "0")

    root = f"{books.base}/inventory"
    move = {
        "item_id": item,
        "lot_id": lot,
        "branch_id": books.north,
        "warehouse_id": warehouse,
        "document_id": str(uuid4()),
        "line_id": str(uuid4()),
        "document_date": "2026-12-15",
        "quantity": "1",
    }
    added = _created(manager.post(f"{root}/quarantine", json=move))
    assert Decimal(added["inbound"]["value_irr"]) == 200
    released = _ok(
        manager.post(
            f"{root}/release",
            json={
                **move,
                "line_id": str(uuid4()),
                "document_date": "2026-12-16",
            },
        )
    )
    assert Decimal(released["inbound"]["quantity"]) == 1
    transfer = {key: value for key, value in move.items() if key != "warehouse_id"}
    transfer.update(
        line_id=str(uuid4()),
        document_date="2026-12-17",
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
        "document_id": str(uuid4()),
        "line_id": str(uuid4()),
        "document_date": "2026-12-17",
        "item_id": item_id,
        "branch_id": books.north,
        "journal_id": journal_id,
        "source_warehouse_id": books.warehouse,
        "destination_warehouse_id": books.annex,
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
    credits = {
        row["account_code"]: row["amount_irr"]
        for row in posted["entries"]
        if row["side"] == "credit"
    }
    assert (credits["10501"], credits["10598"]) == ("150", "15")


def _quarantine_and_release(books: TradeDrafts, item_id: str) -> None:
    manager = books.manager
    trial = _trial(books)
    body = {"item_id": item_id, "warehouse_id": books.annex, "branch_id": books.north}
    for action, day, quantity, value in (
        ("quarantine", "2026-12-20", "1", 130),
        ("release", "2026-12-21", "0.25", 28),
    ):
        response = manager.post(
            f"{books.base}/inventory/{action}",
            json={
                **body,
                "line_id": str(uuid4()),
                "document_id": str(uuid4()),
                "document_date": day,
                "quantity": quantity,
            },
        )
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
    count = _ok(
        manager.post(
            root,
            json={
                "warehouse_id": books.annex,
                "count_date": "2026-12-22",
                "reference": "Quarantine count",
                "lines": [
                    {
                        "item_id": item_id,
                        "stock_state": "quarantined",
                        "counted_quantity": "0.5",
                        "reason": "Missing quarter unit",
                    }
                ],
            },
        )
    )
    path = f"{root}/{count['id']}/posting"
    draft = _ok(
        manager.put(
            path,
            json={
                "count_version": 1,
                "journal_version": None,
                "expense_account_id": expense,
            },
        )
    )
    assert Decimal(draft["value_irr"]) == 27
    _ok(manager.post(f"{path}/post", json={"count_version": 1, **_approval(draft)}))
    trial = _trial(books)
    assert {code: trial[code] for code in ("10501", "10598", "70101", "80499")} == {
        "10501": ("375", "0"),
        "10598": ("3", "0"),
        "70101": ("165", "0"),
        "80499": ("27", "0"),
    }
    cardex = _ok(manager.get(f"{books.base}/inventory/cardex", params={"item_id": item_id}))
    assert Decimal(cardex[-1]["value_balance_irr"]) == 378
    endpoint = f"{books.base}/inventory/stock-documents"
    receipts = _ok(manager.get(endpoint, params={"direction": "in", "item_id": item_id}))
    issues = _ok(manager.get(endpoint, params={"direction": "out", "item_id": item_id}))
    assert [row["document_type"] for row in receipts] == [
        "release", "transfer_receipt", "purchase_receipt", "purchase_receipt", "purchase_receipt",
    ]
    assert [row["document_type"] for row in issues] == [
        "stocktake_shortage", "quarantine", "sales_issue", "transfer_dispatch",
    ]
    filtered = _ok(manager.get(endpoint, params={
        "direction": "in", "document_type": "purchase_receipt", "limit": 1, "offset": 1,
    }))
    assert filtered == [receipts[3]]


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
        "document_id": str(uuid4()),
        "document_date": "2026-12-17",
        "item_id": order["lines"][0]["item_id"],
        "branch_id": books.north,
        "journal_id": posted["journal_id"],
        "destination_warehouse_id": books.annex,
    }
    for _ in range(2):
        _created(
            manager.post(
                url,
                json={
                    **body,
                    "line_id": str(uuid4()),
                    "quantity": "1",
                    "source_warehouse_id": books.warehouse,
                },
            )
        )
    _ok(
        manager.post(
            f"{url}/receive",
            json={
                **body,
                "line_id": str(uuid4()),
                "quantity": "2",
                "document_date": "2026-12-18",
                "transit_warehouse_id": books.annex,
            },
        )
    )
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
    cost = _created(
        _submit(
            manager,
            base,
            {
                "cost_date": "2026-12-18",
                "branch_id": books.north,
                "amount_irr": "20",
                "reference": "Freight invoice",
            },
            "freight-after-move",
        )
    )
    path = f"{base}/{cost['id']}/posting"
    review = {
        "version": None,
        "evidence": "Approved freight invoice",
        "lines": [{"receipt_line_id": receipt["lines"][0]["id"]}],
    }
    draft = _ok(manager.put(path, json=review))
    order = _ok(manager.get(books.documents.removesuffix("/documents")))
    trial = _trial(books)
    _created(
        manager.post(
            f"{books.base}/inventory/transfers",
            json={
                "document_id": str(uuid4()),
                "line_id": str(uuid4()),
                "document_date": "2026-12-17",
                "item_id": order["lines"][0]["item_id"],
                "branch_id": books.north,
                "journal_id": posted["journal_id"],
                "source_warehouse_id": books.warehouse,
                "destination_warehouse_id": books.annex,
                "quantity": "1",
            },
        )
    )
    _reject(manager.post(f"{path}/post", json=_approval(draft)), "lines", status=409)
    _reject(manager.put(path, json={**review, "version": draft["version"]}), "lines", status=409)
    assert _ok(manager.get(f"{base}/{cost['id']}"))["status"] == "draft"
    assert _trial(books) == trial


def test_cross_branch_transfer_posts_two_journals_at_exact_carrying_cost(  # noqa: PLR0915
    books: TradeDrafts, admin
) -> None:
    from tests.test_trade_orders_api import _branch, _register

    manager = books.manager
    purchase_receipt, _ = _posted_receipt(books, "branch-stock", "2026-12-13", "2", "400")
    item = _ok(manager.get(books.documents.removesuffix("/documents")))["lines"][0]["item_id"]
    south = _branch(admin, books.company, "South")
    destination = _register(manager, books.base, "warehouse", "South", branch_id=south)
    chart = f"{books.base}/chart-of-accounts"
    accounts = {row["code"]: row["id"] for row in _ok(manager.get(f"{chart}/accounts"))}
    clearing = _created(
        manager.post(
            f"{chart}/accounts",
            json={
                "code": "10599",
                "level": "subsidiary",
                "parent_id": accounts["105"],
                "normal_balance": "debit",
                "title": "Branch transfer clearing",
            },
        )
    )["id"]
    root = f"{books.base}/inventory/branch-transfers"
    body = {
        "transfer_id": str(uuid4()),
        "source_warehouse_id": books.warehouse,
        "destination_warehouse_id": destination,
        "item_id": item,
        "quantity": "1.5",
        "document_date": "2026-12-14",
        "clearing_account_id": clearing,
        "reference": "Internal shipment",
    }
    dispatch = _ok(manager.post(f"{root}/dispatch", json=body))
    assert Decimal(dispatch["value_irr"]) == 300
    assert dispatch["journal"]["branch_id"] == books.north
    assert (
        manager.post(
            f"{books.base}/journals/{dispatch['journal']['id']}/post",
            json=_approval(dispatch["journal"]),
        ).status_code
        == 409
    )
    before = _trial(books)
    _reject(
        manager.post(
            f"{root}/{dispatch['journal']['id']}/post",
            json={**_approval(dispatch["journal"]), "digest": "0" * 64},
        ),
        "version",
        status=409,
    )
    assert _trial(books) == before
    posted = _ok(
        manager.post(
            f"{root}/{dispatch['journal']['id']}/post", json=_approval(dispatch["journal"])
        )
    )
    assert (
        _ok(
            manager.post(
                f"{root}/{dispatch['journal']['id']}/post", json=_approval(dispatch["journal"])
            )
        )
        == posted
    )
    assert _trial(books)["10599"] == ("300", "0")
    # The unjournaled same-branch receive endpoint must never consume the
    # separately approved interbranch transfer's in-transit stock.
    unauthorized = manager.post(
        f"{books.base}/inventory/transfers/receive",
        json={
            "document_id": body["transfer_id"],
            "line_id": str(uuid4()),
            "document_date": "2026-12-15",
            "item_id": item,
            "transit_warehouse_id": destination,
            "destination_warehouse_id": destination,
            "branch_id": south,
            "quantity": "1.5",
        },
    )
    _reject(unauthorized, "quantity")
    assert _trial(books)["10599"] == ("300", "0")
    receipt = _ok(
        manager.post(
            f"{root}/{dispatch['journal']['id']}/receipt", json={"document_date": "2026-12-15"}
        )
    )
    assert receipt["journal"]["branch_id"] == south
    assert receipt["dispatch_journal_id"] == dispatch["journal"]["id"]
    assert Decimal(receipt["value_irr"]) == 300
    _ok(manager.post(f"{root}/{receipt['journal']['id']}/post", json=_approval(receipt["journal"])))
    stages = _ok(
        manager.get(root, params={"transfer_id": body["transfer_id"], "posted_only": True})
    )
    assert {row["stage"] for row in stages} == {"dispatch", "receipt"}
    documents = f"{books.base}/inventory/stock-documents"
    for direction, kind, expected_warehouse in (
        ("in", "branch_receipt", destination), ("out", "branch_dispatch", books.warehouse),
    ):
        [entry] = _ok(
            manager.get(documents, params={"direction": direction, "document_type": kind})
        )
        assert entry["source_document_id"] == body["transfer_id"]
        assert entry["warehouse_id"] == expected_warehouse
        assert Decimal(entry["value_irr"]) == 300
    assert _ok(manager.get(root, params={"transfer_id": str(uuid4()), "posted_only": True})) == []
    balances = _ok(manager.get(f"{books.base}/inventory/balances"))
    available = {
        row["branch_id"]: Decimal(row["value_irr"])
        for row in balances
        if row["stock_state"] == "available"
    }
    assert available == {books.north: 100, south: 300}
    assert (
        sum(Decimal(row["value_irr"]) for row in balances if row["stock_state"] == "in_transit")
        == 0
    )
    trial = _trial(books)
    assert trial["10501"] == ("400", "0") and trial.get("10599", ("0", "0")) == ("0", "0")
    for branch, amount in ((books.north, "100"), (south, "300")):
        report = _ok(
            manager.get(
                f"{books.base}/ledger/trial-balance",
                params={"fiscal_year": 1405, "branch_id": branch},
            )
        )
        inventory = next(row for row in report["rows"] if row["account_code"] == "10501")
        assert inventory["closing_debit_irr"] == amount

    from tests import test_purchase_invoice_posting_api as purchases
    from tests.test_tax_api import _approve_rule, _rule

    _ok(_approve_rule(books, _rule(books)))
    invoice_path, _ = purchases._invoice(
        books, "branch-vat", "2", (purchase_receipt, "2"), price="200", day="2026-12-16"
    )
    draft = _ok(
        manager.put(
            invoice_path,
            json={
                **purchases._invoice_evidence("BRANCH-LATE-VAT"),
                "no_vat_confirmed": False,
                "nonrecoverable_vat_confirmed": True,
                "expected_vat_irr": "40",
                "vat_basis": "Reviewed late purchase tax",
            },
        )
    )
    assert len(draft["linked_cost_journals"]) == 2
    for linked in draft["linked_cost_journals"]:
        assert (
            manager.post(
                f"{books.base}/journals/{linked['journal_id']}/post", json=_approval(linked)
            ).status_code
            == 409
        )
    _ok(manager.post(f"{invoice_path}/post", json=_approval(draft)))
    for branch, amount in ((books.north, "110"), (south, "330")):
        report = _ok(
            manager.get(
                f"{books.base}/ledger/trial-balance",
                params={"fiscal_year": 1405, "branch_id": branch},
            )
        )
        inventory = next(row for row in report["rows"] if row["account_code"] == "10501")
        assert inventory["closing_debit_irr"] == amount
    assert _trial(books).get("10599", ("0", "0")) == ("0", "0")


def test_cross_branch_partial_receipt_and_loss_close_clearing(books: TradeDrafts, admin) -> None:
    from tests.test_trade_orders_api import _branch, _register

    manager = books.manager
    _posted_receipt(books, "loss-stock", "2026-12-13", "2", "240")
    item = _ok(manager.get(books.documents.removesuffix("/documents")))["lines"][0]["item_id"]
    south = _branch(admin, books.company, "South loss")
    destination = _register(manager, books.base, "warehouse", "South loss", branch_id=south)
    chart = f"{books.base}/chart-of-accounts"
    accounts = {row["code"]: row["id"] for row in _ok(manager.get(f"{chart}/accounts"))}
    clearing = _created(
        manager.post(
            f"{chart}/accounts",
            json={
                "code": "10599",
                "level": "subsidiary",
                "parent_id": accounts["105"],
                "normal_balance": "debit",
                "title": "Branch transfer clearing",
            },
        )
    )["id"]
    expense = accounts["70102"]
    root = f"{books.base}/inventory/branch-transfers"
    dispatch = _ok(
        manager.post(
            f"{root}/dispatch",
            json={
                "transfer_id": str(uuid4()),
                "source_warehouse_id": books.warehouse,
                "destination_warehouse_id": destination,
                "item_id": item,
                "quantity": "2",
                "document_date": "2026-12-14",
                "clearing_account_id": clearing,
                "reference": "Internal shipment partially received",
            },
        )
    )
    dispatch_id = dispatch["journal"]["id"]
    _ok(manager.post(f"{root}/{dispatch_id}/post", json=_approval(dispatch["journal"])))
    receipt = _ok(
        manager.post(
            f"{root}/{dispatch_id}/receipt",
            json={
                "document_date": "2026-12-15",
                "quantity": "1.5",
            },
        )
    )
    assert Decimal(receipt["value_irr"]) == 180
    _ok(manager.post(f"{root}/{receipt['journal']['id']}/post", json=_approval(receipt["journal"])))
    assert _trial(books)["10599"] == ("60", "0")
    loss = _ok(
        manager.post(
            f"{root}/{dispatch_id}/loss",
            json={
                "document_date": "2026-12-16",
                "reason": "Confirmed damage in transit",
                "expense_account_id": expense,
            },
        )
    )
    assert loss["journal"]["branch_id"] == books.north
    assert Decimal(loss["quantity"]) == Decimal("0.5") and Decimal(loss["value_irr"]) == 60
    posted = _ok(
        manager.post(f"{root}/{loss['journal']['id']}/post", json=_approval(loss["journal"]))
    )
    assert (
        _ok(manager.post(f"{root}/{loss['journal']['id']}/post", json=_approval(loss["journal"])))
        == posted
    )
    trial = _trial(books)
    assert trial["10501"] == ("180", "0") and trial["70102"] == ("60", "0")
    assert trial.get("10599", ("0", "0")) == ("0", "0")
    balances = _ok(manager.get(f"{books.base}/inventory/balances"))
    assert sum(Decimal(row["value_irr"]) for row in balances) == 180
    assert sum(Decimal(row["quantity"]) for row in balances) == Decimal("1.5")


def test_promotional_issue_is_approved_fifo_expense(books: TradeDrafts) -> None:
    manager = books.manager
    _posted_receipt(books, "promotion-stock", "2026-12-13", "2", "240")
    item = _ok(manager.get(books.documents.removesuffix("/documents")))["lines"][0]["item_id"]
    accounts = {
        row["code"]: row["id"]
        for row in _ok(manager.get(f"{books.base}/chart-of-accounts/accounts"))
    }
    root = f"{books.base}/inventory/promotional-issues"
    request = {
        "issue_id": str(uuid4()),
        "warehouse_id": books.warehouse,
        "item_id": item,
        "document_date": "2026-12-14",
        "quantity": "1.5",
        "expense_account_id": accounts["80102"],
        "reference": "Documented independent gift",
    }
    _reject(
        manager.post(root, json={**request, "expense_account_id": accounts["80101"]}),
        "expense_account_id",
    )
    prepared = _ok(manager.post(root, json=request))
    journal = prepared["journal"]
    assert Decimal(prepared["value_irr"]) == 180
    assert journal["status"] == "draft"
    assert _ok(manager.post(root, json=request))["journal"]["id"] == journal["id"]
    documents = f"{books.base}/inventory/stock-documents"
    query = {"direction": "out", "document_type": "promotion"}
    assert _ok(manager.get(documents, params=query)) == []
    assert (
        manager.post(
            f"{books.base}/journals/{journal['id']}/post", json=_approval(journal)
        ).status_code
        == 409
    )
    posted = _ok(manager.post(f"{root}/{journal['id']}/post", json=_approval(journal)))
    assert posted["journal"]["status"] == "posted"
    assert _ok(manager.post(f"{root}/{journal['id']}/post", json=_approval(journal))) == posted
    [entry] = _ok(manager.get(documents, params=query))
    assert entry["source_document_id"] == request["issue_id"]
    assert Decimal(entry["value_irr"]) == 180
    assert any(row["journal"]["id"] == journal["id"] for row in _ok(manager.get(root)))
    assert manager.post(root, json=request).status_code == 409


def test_storage_locations_keep_independent_fifo_and_parent_totals(
    sales_books: TradeDrafts, admin
) -> None:
    from tests.test_trade_orders_api import _branch

    books = sales_books
    manager = books.manager
    root = f"{books.base}/inventory"
    warehouses = f"{books.base}/master-data/warehouse"
    _posted_receipt(books, "location-stock", "2026-12-13", "4", "400")
    item = _ok(manager.get(books.documents.removesuffix("/documents")))["lines"][0]["item_id"]
    location = _created(
        manager.post(
            warehouses,
            json={
                "code": "BIN-A",
                "name": "Bin A",
                "parent_warehouse_id": books.warehouse,
            },
        )
    )
    other = _created(
        manager.post(
            warehouses,
            json={
                "code": "BIN-B",
                "name": "Bin B",
                "parent_warehouse_id": books.warehouse,
            },
        )
    )
    assert location["branch_id"] == books.north
    assert location["parent_warehouse_id"] == books.warehouse
    _reject(
        manager.post(
            warehouses,
            json={
                "code": "NESTED",
                "name": "Nested",
                "parent_warehouse_id": location["id"],
            },
        ),
        "parent_warehouse_id",
    )
    south = _branch(admin, books.company, "Other branch")
    _reject(
        manager.post(
            warehouses,
            json={
                "code": "WRONG",
                "name": "Wrong branch",
                "parent_warehouse_id": books.warehouse,
                "branch_id": south,
            },
        ),
        "branch_id",
    )
    _reject(
        manager.put(
            f"{warehouses}/{location['id']}",
            json={
                "code": "BIN-A",
                "name": "Bin A",
                "branch_id": books.north,
                "parent_warehouse_id": books.annex,
                "version": 1,
            },
        ),
        "parent_warehouse_id",
    )
    _reject(
        manager.put(
            f"{warehouses}/{books.warehouse}/activation",
            json={
                "version": 1,
                "is_active": False,
            },
        ),
        "is_active",
        status=409,
    )

    def move(source, destination, amount, day):
        request = {
            "document_id": str(uuid4()),
            "line_id": str(uuid4()),
            "document_date": day,
            "item_id": item,
            "branch_id": books.north,
            "source_warehouse_id": source,
            "destination_warehouse_id": destination,
            "quantity": amount,
        }
        _created(manager.post(f"{root}/transfers", json=request))
        receive = {key: value for key, value in request.items() if key != "source_warehouse_id"}
        receive.update(line_id=str(uuid4()), transit_warehouse_id=destination)
        return _ok(manager.post(f"{root}/transfers/receive", json=receive))

    assert (
        Decimal(move(books.warehouse, location["id"], "2", "2026-12-14")["inbound"]["value_irr"])
        == 200
    )
    assert (
        Decimal(move(location["id"], other["id"], "1", "2026-12-15")["inbound"]["value_irr"]) == 100
    )
    for direction, kind in (("in", "location_receipt"), ("out", "location_dispatch")):
        entries = _ok(manager.get(f"{root}/stock-documents", params={
            "direction": direction, "document_type": kind,
        }))
        assert len(entries) == 2
        assert all(row["document_type"] == kind for row in entries)
        assert [Decimal(row["quantity"]) for row in entries] == [1, 2]
    documents, order_line, _ = dispatch_api._sale_order(books, "location-sale", "0.5")
    sale = _ok(manager.get(documents.removesuffix("/documents/movement")))
    reservation = _created(
        manager.post(
            f"{root}/reservations",
            json={
                "order_id": sale["id"],
                "order_line_id": order_line,
                "item_id": item,
                "warehouse_id": other["id"],
                "branch_id": books.north,
                "quantity": "0.5",
            },
        )
    )
    reserved_totals = _ok(
        manager.get(
            f"{root}/warehouse-totals",
            params={
                "warehouse_id": books.warehouse,
                "stock_state": "available",
            },
        )
    )
    assert Decimal(reserved_totals[0]["quantity"]) == 4
    assert Decimal(reserved_totals[0]["reserved_quantity"]) == Decimal("0.5")
    assert Decimal(reserved_totals[0]["sellable_quantity"]) == Decimal("3.5")
    path, _ = dispatch_api._dispatch(
        books,
        documents,
        order_line,
        "0.5",
        "location-issue",
        day="2026-12-16",
        warehouse=other["id"],
    )
    preview = _ok(manager.put(path, json=dispatch_api._evidence()))
    assert preview["cost_irr"] == "50"
    _ok(manager.post(f"{path}/post", json=_approval(preview)))
    rows = _ok(manager.get(f"{root}/balances", params={"stock_state": "available"}))
    assert {row["warehouse_id"]: Decimal(row["quantity"]) for row in rows} == {
        books.warehouse: 2,
        location["id"]: 1,
        other["id"]: Decimal("0.5"),
    }
    totals = _ok(
        manager.get(
            f"{root}/warehouse-totals",
            params={
                "warehouse_id": books.warehouse,
                "stock_state": "available",
            },
        )
    )
    assert len(totals) == 1
    assert Decimal(totals[0]["quantity"]) == Decimal("3.5")
    assert Decimal(totals[0]["sellable_quantity"]) == Decimal("3.5")
    assert Decimal(totals[0]["value_irr"]) == 350
    assert _ok(manager.get(f"{root}/reservations/{reservation['id']}"))["status"] == "consumed"
    assert _trial(books)["10501"] == ("350", "0")
    _reject(
        manager.put(
            f"{warehouses}/{location['id']}/activation",
            json={
                "version": 1,
                "is_active": False,
            },
        ),
        "is_active",
        status=409,
    )


def test_purchase_transit_invoice_and_sale_use_correct_historical_account(
    sales_books: TradeDrafts,
) -> None:
    from tests.test_purchase_invoice_posting_api import _invoice, _invoice_evidence

    books = sales_books
    manager = books.manager
    path, receipt, draft = dispatch_api._receipt(
        books,
        "transit-sale",
        "2026-12-13",
        (books.order_lines[0], "2", "400"),
    )
    review = _preparation(receipt, "400", version=draft["version"])
    review.update(in_transit=True, control_evidence="Supplier invoice and transfer of control")
    draft = _ok(manager.put(path, json=review))
    _ok(manager.post(f"{path}/post", json=_approval(draft)))
    invoice_path, _ = _invoice(books, "transit-invoice", "2", (receipt, "2"))
    invoice = _ok(manager.put(invoice_path, json=_invoice_evidence("TRANSIT-INVOICE")))
    _ok(manager.post(f"{invoice_path}/post", json=_approval(invoice)))
    assert _trial(books)["10502"] == ("400", "0")
    assert _trial(books)["30101"] == ("0", "400")
    arrival = _ok(
        manager.post(
            f"{path}/arrivals",
            json={
                "arrival_id": str(uuid4()),
                "receipt_line_id": receipt["lines"][0]["id"],
                "document_date": "2026-12-15",
                "quantity": "1.5",
                "evidence": "Signed delivery receipt",
            },
        )
    )
    journal = arrival["journal"]
    _ok(manager.post(f"{path}/arrivals/{journal['id']}/post", json=_approval(journal)))
    documents, sale_line, _ = dispatch_api._sale_order(books, "transit-sale", "1")
    dispatch, _ = dispatch_api._dispatch(
        books, documents, sale_line, "1", "sale-from-physical-transit", day="2026-12-17"
    )
    draft = _ok(manager.put(dispatch, json=dispatch_api._evidence()))
    assert any(
        line["account_code"] == "10501"
        and line["side"] == "credit"
        and Decimal(line["amount_irr"]) == 200
        for line in draft["entries"]
    )
    assert not any(line["account_code"] == "10502" for line in draft["entries"])
    _ok(manager.post(f"{dispatch}/post", json=_approval(draft)))
    assert _trial(books)["10501"] == ("100", "0")
    assert _trial(books)["10502"] == ("100", "0")


def test_linked_purchase_cost_follows_branch_stock_and_transit_loss(  # noqa: PLR0915
    sales_books: TradeDrafts, admin
) -> None:
    from tests.test_trade_orders_api import _branch, _register

    books = sales_books
    manager = books.manager
    receipt, _ = _posted_receipt(books, "linked-cost-stock", "2026-12-13", "2", "400")
    item = _ok(manager.get(books.documents.removesuffix("/documents")))["lines"][0]["item_id"]
    south = _branch(admin, books.company, "Linked cost south")
    destination = _register(
        manager, books.base, "warehouse", "Linked cost destination", branch_id=south
    )
    _map_cost_roles(books)
    chart_path = f"{books.base}/chart-of-accounts"
    accounts = {row["code"]: row["id"] for row in _ok(manager.get(f"{chart_path}/accounts"))}
    clearing = _created(
        manager.post(
            f"{chart_path}/accounts",
            json={
                "code": "10599",
                "level": "subsidiary",
                "parent_id": accounts["105"],
                "normal_balance": "debit",
                "title": "Branch transfer clearing",
            },
        )
    )["id"]
    expense = _created(
        manager.post(
            f"{chart_path}/accounts",
            json={
                "code": "80199",
                "level": "subsidiary",
                "parent_id": accounts["801"],
                "normal_balance": "debit",
                "title": "Transit loss expense",
            },
        )
    )["id"]
    transfers = f"{books.base}/inventory/branch-transfers"
    transfer_id = str(uuid4())
    dispatch = _ok(
        manager.post(
            f"{transfers}/dispatch",
            json={
                "transfer_id": transfer_id,
                "source_warehouse_id": books.warehouse,
                "destination_warehouse_id": destination,
                "item_id": item,
                "quantity": "1.5",
                "document_date": "2026-12-14",
                "clearing_account_id": clearing,
                "reference": "Internal dispatch",
            },
        )
    )
    _ok(
        manager.post(
            f"{transfers}/{dispatch['journal']['id']}/post", json=_approval(dispatch["journal"])
        )
    )
    arrival = _ok(
        manager.post(
            f"{transfers}/{dispatch['journal']['id']}/receipt",
            json={
                "document_date": "2026-12-15",
                "quantity": "1",
            },
        )
    )
    _ok(
        manager.post(
            f"{transfers}/{arrival['journal']['id']}/post", json=_approval(arrival["journal"])
        )
    )
    costs = f"{books.base}/inventory/linked-purchase-costs"
    value = {
        "correction_id": str(uuid4()),
        "receipt_line_id": receipt["lines"][0]["id"],
        "document_date": "2026-12-16",
        "amount_irr": 80,
        "clearing_account_id": clearing,
        "reference": "Late freight invoice",
    }
    review = _ok(manager.post(costs, json=value))
    assert {row["journal"]["branch_id"] for row in review} == {books.north, south}
    approvals = [
        {"journal_id": row["journal"]["id"], **_approval(row["journal"])} for row in review
    ]
    assert (
        manager.post(
            f"{books.base}/journals/{approvals[0]['journal_id']}/post",
            json=_approval(review[0]["journal"]),
        ).status_code
        == 409
    )
    assert (
        manager.post(
            f"{costs}/{value['correction_id']}/post", json={"approvals": approvals[:1]}
        ).status_code
        == 409
    )
    posted = _ok(
        manager.post(f"{costs}/{value['correction_id']}/post", json={"approvals": approvals})
    )
    assert len(posted) == 2 and all(row["journal"]["status"] == "posted" for row in posted)
    balances = _ok(manager.get(f"{books.base}/inventory/balances"))
    assert {
        (row["branch_id"], row["stock_state"]): Decimal(row["value_irr"]) for row in balances
    } == {
        (books.north, "available"): 120,
        (books.north, "in_transit"): 120,
        (south, "available"): 240,
    }
    loss = _ok(
        manager.post(
            f"{transfers}/{dispatch['journal']['id']}/loss",
            json={
                "document_date": "2026-12-17",
                "expense_account_id": expense,
                "reason": "Confirmed transit loss",
            },
        )
    )
    assert Decimal(loss["value_irr"]) == 120
    _ok(manager.post(f"{transfers}/{loss['journal']['id']}/post", json=_approval(loss["journal"])))
    value.update(
        correction_id=str(uuid4()),
        document_date="2026-12-18",
        amount_irr=40,
        reference="Second freight invoice",
    )
    review = _ok(manager.post(costs, json=value))
    approvals = [
        {"journal_id": row["journal"]["id"], **_approval(row["journal"])} for row in review
    ]
    _ok(manager.post(f"{costs}/{value['correction_id']}/post", json={"approvals": approvals}))
    trial = _trial(books)
    assert trial["10501"] == ("390", "0")
    assert trial["80199"] == ("130", "0")
    assert trial["30198"] == ("0", "120")
    assert trial.get("10599", ("0", "0")) == ("0", "0")
    # A later cost decrease follows both existing stock and the real sale/loss expenses.
    customer = _register(manager, books.base, "counterparty", "Linked cost customer")
    sale = _created(
        _submit(
            manager,
            f"{books.base}/trade/sale/orders",
            {
                "order_date": "2026-12-18",
                "branch_id": south,
                "counterparty_id": customer,
                "lines": [{"item_id": item, "quantity": "0.5", "unit_price_irr": "400"}],
            },
            "linked-cost-sale",
        )
    )
    sale_path = f"{books.base}/trade/sale/orders/{sale['id']}/documents/movement"
    dispatch_path, _ = dispatch_api._dispatch(
        books,
        sale_path,
        sale["lines"][0]["id"],
        "0.5",
        "linked-cost-sale-dispatch",
        day="2026-12-19",
        warehouse=destination,
    )
    sale_review = _ok(manager.put(dispatch_path, json=dispatch_api._evidence()))
    _ok(manager.post(f"{dispatch_path}/post", json=_approval(sale_review)))
    value.update(
        correction_id=str(uuid4()),
        document_date="2026-12-20",
        amount_irr=-20,
        reference="Freight credit",
    )
    review = _ok(manager.post(costs, json=value))
    approvals = [
        {"journal_id": row["journal"]["id"], **_approval(row["journal"])} for row in review
    ]
    result = _ok(
        manager.post(f"{costs}/{value['correction_id']}/post", json={"approvals": approvals})
    )
    replay = _ok(
        manager.post(f"{costs}/{value['correction_id']}/post", json={"approvals": approvals})
    )
    assert {row["journal"]["id"] for row in replay} == {row["journal"]["id"] for row in result}
    trial = _trial(books)
    assert trial["10501"] == ("250", "0")
    assert trial["70101"] == ("125", "0")
    assert trial["80199"] == ("125", "0")
    assert trial["30198"] == ("0", "100")
    assert trial.get("10599", ("0", "0")) == ("0", "0")
    listed = _ok(manager.get(costs))
    assert len(listed) == 6 and all(row["member_count"] == 2 for row in listed)


def test_late_purchase_vat_follows_multiple_historical_branch_clearing_accounts(
    books: TradeDrafts, admin
) -> None:
    from tests import test_purchase_invoice_posting_api as purchases
    from tests.test_tax_api import _approve_rule, _rule
    from tests.test_trade_orders_api import _branch, _register

    manager = books.manager
    receipt, _ = _posted_receipt(books, "route-stock", "2026-12-13", "2", "400")
    item = _ok(manager.get(books.documents.removesuffix("/documents")))["lines"][0]["item_id"]
    south = _branch(admin, books.company, "South route")
    east = _branch(admin, books.company, "East route")
    south_wh = _register(manager, books.base, "warehouse", "South route", branch_id=south)
    east_wh = _register(manager, books.base, "warehouse", "East route", branch_id=east)
    chart = f"{books.base}/chart-of-accounts"
    accounts = {row["code"]: row["id"] for row in _ok(manager.get(f"{chart}/accounts"))}
    root = f"{books.base}/inventory/branch-transfers"
    for code, source, destination, amount in (
        ("10598", books.warehouse, south_wh, "1.5"),
        ("10599", south_wh, east_wh, "0.5"),
    ):
        clearing = _created(
            manager.post(
                f"{chart}/accounts",
                json={
                    "code": code,
                    "level": "subsidiary",
                    "parent_id": accounts["105"],
                    "normal_balance": "debit",
                    "title": f"Clearing {code}",
                },
            )
        )["id"]
        draft = _ok(
            manager.post(
                f"{root}/dispatch",
                json={
                    "transfer_id": str(uuid4()),
                    "source_warehouse_id": source,
                    "destination_warehouse_id": destination,
                    "item_id": item,
                    "quantity": amount,
                    "document_date": "2026-12-14",
                    "clearing_account_id": clearing,
                    "reference": f"Shipment {code}",
                },
            )
        )["journal"]
        _ok(manager.post(f"{root}/{draft['id']}/post", json=_approval(draft)))
        arrived = _ok(
            manager.post(
                f"{root}/{draft['id']}/receipt",
                json={
                    "document_date": "2026-12-14",
                },
            )
        )["journal"]
        _ok(manager.post(f"{root}/{arrived['id']}/post", json=_approval(arrived)))
    _ok(_approve_rule(books, _rule(books)))
    path, _ = purchases._invoice(
        books, "multiple-clearing-vat", "2", (receipt, "2"), price="200", day="2026-12-16"
    )
    draft = _ok(
        manager.put(
            path,
            json={
                **purchases._invoice_evidence("MULTIPLE-CLEARING-VAT"),
                "no_vat_confirmed": False,
                "nonrecoverable_vat_confirmed": True,
                "expected_vat_irr": "40",
                "vat_basis": "Reviewed tax for historical transfer route",
            },
        )
    )
    assert len(draft["linked_cost_journals"]) == 3
    _ok(manager.post(f"{path}/post", json=_approval(draft)))
    for branch, amount in ((books.north, "110"), (south, "220"), (east, "110")):
        report = _ok(
            manager.get(
                f"{books.base}/ledger/trial-balance",
                params={
                    "fiscal_year": 1405,
                    "branch_id": branch,
                },
            )
        )
        inventory = next(row for row in report["rows"] if row["account_code"] == "10501")
        assert inventory["closing_debit_irr"] == amount
    for code in ("10598", "10599"):
        assert _trial(books).get(code, ("0", "0")) == ("0", "0")

"""Reconcile stock reports to posted receipts, dispatches and landed costs."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import Engine, text

from didban.persistence.migrator import MIGRATIONS_DIR
from tests import test_sales_dispatch_posting_api as dispatch_api
from tests.test_access_api import _login, _user
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_stocktakes_api import _shortage_accounts
from tests.test_trade_documents_api import TradeDrafts, _created, _order, _reject, _submit
from tests.test_trade_orders_api import _branch, _register

pytestmark = pytest.mark.usefixtures("opened_ledger")

admin = dispatch_api.admin
drafts = dispatch_api.drafts
books = dispatch_api.books
sales_books = dispatch_api.sales_books

_RECEIPT_DATE = "2026-12-13"
_DISPATCH_DATE = "2026-12-15"
_COST_DATE = "2026-12-16"
_COUNT_DATE = "2026-12-17"


def _map_cost_roles(books: TradeDrafts) -> None:
    manager = books.manager
    chart = f"{books.base}/chart-of-accounts"
    accounts = {row["code"]: row["id"] for row in _ok(manager.get(f"{chart}/accounts"))}
    for role, code, side in (
        ("inventory_landed_cost", "10598", "debit"),
        ("landed_cost_payable", "30198", "credit"),
    ):
        account = _created(
            manager.post(
                f"{chart}/accounts",
                json={
                    "code": code,
                    "parent_id": accounts[code[:3]],
                    "level": "subsidiary",
                    "normal_balance": side,
                    "title": role,
                },
            )
        )
        _ok(manager.put(f"{chart}/roles/{role}", json={"account_id": account["id"], "version": 0}))


def _post_landed_cost(books: TradeDrafts, receipt_line_id: str, *, amount: str = "80") -> dict:
    _map_cost_roles(books)
    manager = books.manager
    base = f"{books.base}/inventory/purchase-costs"
    request = {
        "cost_date": _COST_DATE,
        "branch_id": books.north,
        "amount_irr": amount,
        "reference": "Freight",
    }
    cost = _created(_submit(manager, base, request, "report-freight"))
    assert _ok(manager.get(base)) == [cost]
    assert _created(_submit(manager, base, request, "report-freight")) == cost
    _reject(
        _submit(manager, base, {**request, "amount_irr": str(int(amount) + 1)}, "report-freight"),
        "idempotency_key",
        status=409,
    )
    path = f"{base}/{cost['id']}/posting"
    draft = _ok(
        manager.put(
            path,
            json={
                "version": None,
                "evidence": "Approved freight invoice",
                "lines": [{"receipt_line_id": receipt_line_id}],
            },
        )
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        posts = [pool.submit(manager.post, f"{path}/post", json=_approval(draft)) for _ in range(2)]
        posted, repeated = [_ok(post.result()) for post in posts]
    assert repeated == posted
    return posted


def test_cardex_carries_forward_stock_and_reconciles_late_cost_to_gl(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    receipt_path, receipt, draft = dispatch_api._receipt(
        books, "report-stock", _RECEIPT_DATE, (books.order_lines[0], "4", "400")
    )
    _ok(manager.post(f"{receipt_path}/post", json=_approval(draft)))
    other_docs, other_lines = _order(manager, books.base, "purchase", books.north, "Other item")
    other_books = replace(books, documents=other_docs, order_lines=other_lines)
    other_receipt, _, other_draft = dispatch_api._receipt(
        other_books, "other-stock", _RECEIPT_DATE, (other_lines[0], "1.5", "60")
    )
    _ok(manager.post(f"{other_receipt}/post", json=_approval(other_draft)))
    docs, source, _ = dispatch_api._sale_order(books, "report-sale", "2")
    path, _ = dispatch_api._dispatch(books, docs, source, "1.5", "report-dispatch")
    draft = _ok(manager.put(path, json=dispatch_api._evidence()))
    _ok(manager.post(f"{path}/post", json=_approval(draft)))
    landed_cost = _post_landed_cost(books, receipt["lines"][0]["id"])

    inventory = f"{books.base}/inventory"
    rows = _ok(manager.get(f"{inventory}/cardex"))
    assert [
        (row["movement_kind"], Decimal(row["quantity_balance"]), Decimal(row["value_balance_irr"]))
        for row in rows
    ] == [
        ("purchase_receipt", Decimal(4), Decimal(400)),
        ("purchase_receipt", Decimal("1.5"), Decimal(60)),
        ("sales_issue", Decimal("2.5"), Decimal(250)),
        ("landed_cost", Decimal("2.5"), Decimal(300)),
    ]
    dispatch, adjustment = _ok(
        manager.get(
            f"{inventory}/cardex", params={"start_date": _DISPATCH_DATE, "end_date": _COST_DATE}
        )
    )
    assert [dispatch, adjustment] == rows[-2:]
    assert adjustment["journal_id"] == landed_cost["journal_id"]
    assert adjustment["source_document_id"] == landed_cost["id"]
    assert Decimal(adjustment["quantity"]) == 0
    assert Decimal(adjustment["value_irr"]) == 50
    impact = _ok(manager.get(f"{inventory}/purchase-costs/{landed_cost['id']}/impact"))
    assert (impact["remaining_irr"], impact["consumed_irr"]) == ("50", "30")
    variance = _ok(
        manager.get(
            f"{books.base}/financial-review/margin-variance",
            params={
                "start_date": _COST_DATE,
                "end_date": _COST_DATE,
                "comparison_start_date": _DISPATCH_DATE,
                "comparison_end_date": _DISPATCH_DATE,
            },
        )
    )
    assert variance["late_purchase_cost_change_irr"] == "-30"
    assert variance["delivery_margin_change_irr"] == "-450"
    assert variance["ledger_margin_change_irr"] == "-480"
    [detail] = _ok(manager.get(variance["evidence_path"]))["rows"]
    assert (
        detail["kind"] == "late_purchase_cost" and detail["journal_id"] == landed_cost["journal_id"]
    )
    assert _ok(manager.get(detail["operation_path"])) == impact
    _reject(
        manager.get(
            f"{inventory}/cardex", params={"start_date": _COST_DATE, "end_date": _DISPATCH_DATE}
        ),
        "start_date",
    )
    (current,) = _ok(manager.get(f"{inventory}/balances", params={"item_id": dispatch["item_id"]}))
    assert (Decimal(current["quantity"]), Decimal(current["value_irr"])) == (Decimal("2.5"), 300)
    trial = _trial(books)
    assert {code: trial[code] for code in ("10501", "10598", "30198", "70101")} == {
        "10501": ("310", "0"),
        "10598": ("50", "0"),
        "30198": ("0", "80"),
        "70101": ("180", "0"),
    }
    reconcile = f"{books.base}/reconciliation/inventory-ledger"
    before_cost = _ok(manager.get(reconcile, params={"through_date": _DISPATCH_DATE}))
    assert (before_cost["status"], before_cost["stock_irr"], before_cost["ledger_irr"]) == (
        "matched",
        "310",
        "310",
    )
    _, replacement = _shortage_accounts(books)
    chart = f"{books.base}/chart-of-accounts"
    _ok(
        manager.put(
            f"{chart}/roles/inventory_landed_cost",
            json={"account_id": replacement, "version": 1},
        )
    )
    report = _ok(manager.get(reconcile, params={"through_date": _COST_DATE}))
    assert (report["status"], report["stock_irr"], report["ledger_irr"]) == (
        "matched",
        "360",
        "360",
    )
    assert report["differences"] == []

    _assert_unlinked_inventory_journals_are_reported(books)


def _assert_unlinked_inventory_journals_are_reported(books: TradeDrafts) -> None:
    manager = books.manager
    chart = f"{books.base}/chart-of-accounts"
    reconcile = f"{books.base}/reconciliation/inventory-ledger"
    account_ids = {row["code"]: row["id"] for row in _ok(manager.get(f"{chart}/accounts"))}
    journals = []
    for key, stock_side, offset_side in (
        ("unexpected-inventory-debit", "debit", "credit"),
        ("unexpected-inventory-credit", "credit", "debit"),
    ):
        draft = _created(
            manager.post(
                f"{books.base}/journals",
                json={
                    "request_key": key,
                    "kind": "manual",
                    "document_date": _COUNT_DATE,
                    "branch_id": books.north,
                    "description": key,
                    "lines": [
                        {
                            "account_id": account_ids["10501"],
                            "side": stock_side,
                            "amount": "9",
                            "unit": "rial",
                        },
                        {
                            "account_id": account_ids["50402"],
                            "side": offset_side,
                            "amount": "9",
                            "unit": "rial",
                        },
                    ],
                },
            )
        )
        _ok(manager.post(f"{books.base}/journals/{draft['id']}/post", json=_approval(draft)))
        journals.append(draft["id"])
    after = _ok(manager.get(reconcile, params={"through_date": _COUNT_DATE}))
    assert after["status"] == "differences"
    assert after["difference_irr"] == "0"
    assert after["discrepancy_count"] == 2
    assert {row["journal_id"]: row["difference_irr"] for row in after["differences"]} == {
        journals[0]: "-9",
        journals[1]: "9",
    }
    page_params = {"through_date": _COUNT_DATE, "offset": 1, "limit": 1}
    page = _ok(manager.get(reconcile, params=page_params))
    assert page["differences"] == after["differences"][1:]
    assert page["discrepancy_count"] == after["discrepancy_count"]


def test_sale_and_shortage_release_capitalized_landed_cost_from_its_historical_account(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    receipt_path, receipt, draft = dispatch_api._receipt(
        books, "release-freight", _RECEIPT_DATE, (books.order_lines[0], "4", "400")
    )
    _ok(manager.post(f"{receipt_path}/post", json=_approval(draft)))
    docs, source, _ = dispatch_api._sale_order(books, "before-freight", "1.5")
    first, _ = dispatch_api._dispatch(books, docs, source, "1.5", "first-freight-sale")
    first_draft = _ok(manager.put(first, json=dispatch_api._evidence()))
    _ok(manager.post(f"{first}/post", json=_approval(first_draft)))

    docs, source, _ = dispatch_api._sale_order(books, "after-freight", "1")
    sale, _ = dispatch_api._dispatch(books, docs, source, "1", "freight-sale", day=_COUNT_DATE)
    old_draft = _ok(manager.put(sale, json=dispatch_api._evidence()))
    assert old_draft["cost_irr"] == "100"
    _post_landed_cost(books, receipt["lines"][0]["id"])
    expense, alternate_inventory = _shortage_accounts(books)
    chart = f"{books.base}/chart-of-accounts"
    _ok(
        manager.put(
            f"{chart}/roles/inventory_landed_cost",
            json={"account_id": alternate_inventory, "version": 1},
        )
    )
    backdated, _ = dispatch_api._dispatch(books, docs, source, "1", "before-capitalization")
    _reject(manager.put(backdated, json=dispatch_api._evidence()), "document_date", status=409)
    _reject(manager.post(f"{sale}/post", json=_approval(old_draft)), "version", status=409)
    draft = _ok(
        manager.put(sale, json={**dispatch_api._evidence(), "version": old_draft["version"]})
    )
    posted = _ok(manager.post(f"{sale}/post", json=_approval(draft)))
    assert posted["cost_irr"] == "120"
    assert ("10598", "credit", "20") in {
        (row["account_code"], row["side"], row["amount_irr"]) for row in posted["entries"]
    }

    item_id = _ok(manager.get(docs.removesuffix("/documents/movement")))["lines"][0]["item_id"]
    count = _ok(
        manager.post(
            f"{books.base}/stage2/stocktakes",
            json={
                "warehouse_id": books.warehouse,
                "count_date": _COUNT_DATE,
                "reference": "Count after freight",
                "lines": [
                    {"item_id": item_id, "counted_quantity": "1", "reason": "Missing half unit"}
                ],
            },
        )
    )
    shortage = f"{books.base}/stage2/stocktakes/{count['id']}/posting"
    review = _ok(
        manager.put(
            shortage,
            json={
                "count_version": 1,
                "journal_version": None,
                "expense_account_id": expense,
            },
        )
    )
    assert Decimal(review["value_irr"]) == 60
    _ok(manager.post(f"{shortage}/post", json={"count_version": 1, **_approval(review)}))
    assert _trial(books)["10598"] == ("20", "0")

    docs, source, _ = dispatch_api._sale_order(books, "last-of-freight", "1")
    final, _ = dispatch_api._dispatch(books, docs, source, "1", "freight-final", day="2026-12-18")
    final_draft = _ok(manager.put(final, json=dispatch_api._evidence()))
    assert _ok(manager.post(f"{final}/post", json=_approval(final_draft)))["cost_irr"] == "120"
    ledger = _trial(books)
    assert ledger.get("10501", ("0", "0")) == ("0", "0")
    assert ledger.get("10598", ("0", "0")) == ("0", "0")
    assert ledger["70101"] == ("420", "0")
    assert ledger["80499"] == ("60", "0")
    cardex = _ok(manager.get(f"{books.base}/inventory/cardex", params={"item_id": item_id}))
    assert (Decimal(cardex[-1]["quantity_balance"]), Decimal(cardex[-1]["value_balance_irr"])) == (
        0,
        0,
    )


def test_landed_and_receipt_cost_round_together_on_a_partial_issue(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    receipt_path, receipt, draft = dispatch_api._receipt(
        books, "round-freight", _RECEIPT_DATE, (books.order_lines[0], "2", "1")
    )
    _ok(manager.post(f"{receipt_path}/post", json=_approval(draft)))
    _post_landed_cost(books, receipt["lines"][0]["id"], amount="1")
    docs, source, _ = dispatch_api._sale_order(books, "round-freight", "2")
    for key in ("first-round", "second-round"):
        path, _ = dispatch_api._dispatch(books, docs, source, "1", key, day=_COUNT_DATE)
        draft = _ok(manager.put(path, json=dispatch_api._evidence()))
        assert _ok(manager.post(f"{path}/post", json=_approval(draft)))["cost_irr"] == "1"
    trial = _trial(books)
    assert trial.get("10501", ("0", "0")) == ("0", "0")
    assert trial.get("10598", ("0", "0")) == ("0", "0")
    assert trial["70101"] == ("2", "0")


def test_landed_cost_upgrade_preserves_existing_values_and_freezes_remaining_quantity(
    sales_books: TradeDrafts,
    owner_engine: Engine,
) -> None:
    books = sales_books
    manager = books.manager
    receipt_path, receipt, draft = dispatch_api._receipt(
        books, "old-freight", _RECEIPT_DATE, (books.order_lines[0], "4", "400")
    )
    _ok(manager.post(f"{receipt_path}/post", json=_approval(draft)))
    docs, source, _ = dispatch_api._sale_order(books, "old-freight", "1.5")
    path, _ = dispatch_api._dispatch(books, docs, source, "1.5", "old-freight-first")
    sale = _ok(manager.put(path, json=dispatch_api._evidence()))
    _ok(manager.post(f"{path}/post", json=_approval(sale)))
    cost = _post_landed_cost(books, receipt["lines"][0]["id"])

    migration = MIGRATIONS_DIR / "0035_fifo_landed_cost_consumptions.sql"
    statement = text(
        "SELECT remaining_share_irr, consumed_share_irr, capitalized_quantity, journal_id "
        "FROM inventory_layer_adjustments WHERE company_id = :company"
    )
    with owner_engine.connect() as conn, conn.begin() as upgrade:
        conn.exec_driver_sql("DROP TABLE inventory_landed_cost_consumptions")
        conn.exec_driver_sql("DROP FUNCTION didban_guard_landed_cost_consumption()")
        conn.exec_driver_sql(
            "ALTER TABLE inventory_layer_adjustments "
            "DROP CONSTRAINT inventory_adjustment_layer_identity,"
            " DROP COLUMN capitalized_quantity"
        )
        conn.exec_driver_sql(
            migration.read_text("utf-8"), execution_options={"no_parameters": True}
        )
        remaining, spent, quantity, journal = conn.execute(
            statement, {"company": books.company}
        ).one()
        assert (remaining, spent, quantity, str(journal)) == (
            Decimal(50),
            Decimal(30),
            Decimal("2.5"),
            cost["journal_id"],
        )
        upgrade.rollback()


def _north_member(admin: TestClient, books: TradeDrafts, name: str, role: str) -> TestClient:
    _user(admin, name)
    _created(
        admin.post(
            f"{books.base}/members",
            json={
                "email": f"{name}@example.com",
                "profile_ids": [role],
                "branch_scope": "selected",
                "branch_ids": [books.north],
            },
        )
    )
    return _login(f"{name}@example.com")


def test_inventory_reports_distinguish_reserved_transit_and_quarantine_with_branch_scope(  # noqa: PLR0915
    sales_books: TradeDrafts,
    admin: TestClient,
    tmp_path: Path,
) -> None:
    books = sales_books
    manager = books.manager
    inventory = f"{books.base}/inventory"
    receipt_path, _, draft = dispatch_api._receipt(
        books, "visible-stock", _RECEIPT_DATE, (books.order_lines[0], "4", "400")
    )
    posted = _ok(manager.post(f"{receipt_path}/post", json=_approval(draft)))
    docs, order_line, _ = dispatch_api._sale_order(books, "reserve-visible", "2")
    order = _ok(manager.get(docs.removesuffix("/documents/movement")))
    item_id = order["lines"][0]["item_id"]
    position = {
        "item_id": item_id,
        "warehouse_id": books.warehouse,
        "branch_id": books.north,
    }
    _created(
        manager.post(
            f"{inventory}/reservations",
            json={
                **position,
                "order_id": order["id"],
                "order_line_id": order_line,
                "quantity": "1.25",
            },
        )
    )
    _created(
        manager.post(
            f"{inventory}/quarantine",
            json={
                **position,
                "document_id": str(uuid4()),
                "line_id": str(uuid4()),
                "document_date": _COUNT_DATE,
                "quantity": "0.5",
            },
        )
    )
    _created(
        manager.post(
            f"{inventory}/transfers",
            json={
                "item_id": item_id,
                "branch_id": books.north,
                "source_warehouse_id": books.warehouse,
                "destination_warehouse_id": books.annex,
                "document_id": str(uuid4()),
                "line_id": str(uuid4()),
                "document_date": _COUNT_DATE,
                "quantity": "1",
                "journal_id": posted["journal_id"],
            },
        )
    )
    south = _branch(admin, books.company, "South")
    south_warehouse = _register(manager, books.base, "warehouse", "South", branch_id=south)
    south_docs, south_lines = _order(manager, books.base, "purchase", south, "South")
    south_books = replace(
        books,
        warehouse=south_warehouse,
        documents=south_docs,
        order_lines=south_lines,
        north=south,
    )
    south_path, _, south_draft = dispatch_api._receipt(
        south_books, "hidden-stock", _RECEIPT_DATE, (south_lines[0], "1", "110")
    )
    _ok(manager.post(f"{south_path}/post", json=_approval(south_draft)))

    viewer = _north_member(admin, books, "stock-viewer", "viewer")
    scoped = _ok(viewer.get(f"{inventory}/balances"))
    assert len(_ok(manager.get(f"{inventory}/balances"))) == 4
    assert {row["branch_id"] for row in scoped} == {books.north}
    assert {
        row["stock_state"]: tuple(
            Decimal(row[field])
            for field in ("quantity", "reserved_quantity", "sellable_quantity", "value_irr")
        )
        for row in scoped
    } == {
        "available": (Decimal("2.5"), Decimal("1.25"), Decimal("1.25"), Decimal(250)),
        "quarantined": (Decimal("0.5"), Decimal(0), Decimal(0), Decimal(50)),
        "in_transit": (Decimal(1), Decimal(0), Decimal(0), Decimal(100)),
    }
    assert _ok(viewer.get(f"{inventory}/balances", params={"branch_id": south})) == []
    assert _ok(viewer.get(f"{inventory}/cardex", params={"branch_id": south})) == []
    assert {row["branch_id"] for row in _ok(viewer.get(f"{inventory}/cardex"))} == {books.north}
    for direction in ("in", "out"):
        params = {"direction": direction}
        documents = _ok(viewer.get(f"{inventory}/stock-documents", params=params))
        assert documents and {row["branch_id"] for row in documents} == {books.north}
        assert _ok(viewer.get(
            f"{inventory}/stock-documents", params={**params, "branch_id": south},
        )) == []
    reconcile = f"{books.base}/reconciliation/inventory-ledger"
    params = {"through_date": _COUNT_DATE}
    north = _ok(viewer.get(reconcile, params=params))
    company = _ok(manager.get(reconcile, params=params))
    assert (north["stock_irr"], north["ledger_irr"]) == ("400", "400")
    assert (company["stock_irr"], company["ledger_irr"]) == ("510", "510")
    assert "branch_scope" in north["coverage_limits"]
    assert viewer.get(reconcile, params={**params, "branch_id": south}).status_code == 403
    _check_idle_stock(books, viewer, south, tmp_path)
    path = f"{books.base}/exports/purchase-costs"
    assert viewer.get(path).status_code == 403
    exported = _north_member(admin, books, "stock-exporter", "finance_manager").get(
        path, params={"start_date": _COUNT_DATE}
    )
    assert exported.status_code == 200, exported.text
    with BytesIO(exported.content) as stream:
        workbook = load_workbook(stream, read_only=True)
        try:
            data = list(workbook.worksheets[0].values)[1:]
        finally:
            workbook.close()
    assert len(data) == 4
    assert {row[6] for row in data} == {books.north}


def _check_idle_stock(books: TradeDrafts, viewer: TestClient, south: str, tmp_path: Path) -> None:
    path = f"{books.base}/financial-review/idle-stock"
    params = {"as_of": "2027-01-31"}
    report = _ok(books.manager.get(path, params=params))
    assert report["gross_idle_stock_value_irr"] == "410"
    assert report["total_positions"] == 3
    assert {row["position"]["stock_state"] for row in report["rows"]} == {
        "available",
        "quarantined",
    }
    scoped = _ok(viewer.get(path, params={**params, "limit": 1}))
    assert scoped["gross_idle_stock_value_irr"] == "300" and scoped["total_positions"] == 2
    [top] = scoped["rows"]
    assert top["value_irr"] == "250" and top["position"]["branch_id"] == books.north
    assert viewer.get(top["evidence_path"]).status_code == 200
    assert viewer.get(path, params={**params, "branch_id": south}).status_code == 404
    assert viewer.get(scoped["export_path"]).status_code == 403
    assert _ok(books.manager.get(path, params={"as_of": _COUNT_DATE}))["total_positions"] == 0
    download = books.manager.get(report["export_path"])
    assert download.status_code == 200
    workbook = load_workbook(BytesIO(download.content), read_only=True)
    try:
        _, *rows = list(workbook.worksheets[0].values)
        assert [row[-1] for row in rows] == ["250", "110", "50"]
    finally:
        workbook.close()
    pdf = books.manager.get(f"{report['export_path']}&format=pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    (tmp_path / "idle-stock.pdf").write_bytes(pdf.content)
    assert (
        books.manager.get(
            report["export_path"].replace(report["source_version"], "0" * 64)
        ).status_code
        == 409
    )


def test_inventory_export_includes_all_filtered_pages_and_requires_export_authority(
    admin: TestClient,
    sales_books: TradeDrafts,
    tmp_path,
) -> None:
    from io import BytesIO

    from openpyxl import load_workbook

    books = sales_books
    manager = books.manager
    order_docs, lines = _order(manager, books.base, "purchase", books.north, "Additional item")
    another = replace(books, documents=order_docs, order_lines=lines)
    for source, label in ((books, "first"), (another, "second")):
        path, _, draft = dispatch_api._receipt(
            source,
            f"inventory-export-{label}",
            _RECEIPT_DATE,
            (source.order_lines[0], "1.5", "400"),
        )
        _ok(manager.post(f"{path}/post", json=_approval(draft)))
    filters = {"warehouse_id": books.warehouse}
    pages = [
        _ok(
            manager.get(
                f"{books.base}/inventory/balances", params={**filters, "limit": 1, "offset": offset}
            )
        )
        for offset in range(2)
    ]
    assert [len(page) for page in pages] == [1, 1]
    path = f"{books.base}/exports/inventory/balances"
    response = manager.get(path, params=filters)
    assert response.status_code == 200
    output = list(load_workbook(BytesIO(response.content), read_only=True).worksheets[0].values)
    assert [row[0] for row in output[1:]] == [page[0]["item_id"] for page in pages]
    assert [row[6] for row in output[1:]] == ["1.5", "1.5"]
    viewer = _north_member(admin, books, "inventory-export-viewer", "viewer")
    assert viewer.get(f"{books.base}/inventory/balances", params=filters).status_code == 200
    assert viewer.get(path, params=filters).status_code == 403
    watch_params = {**filters, "as_of": _RECEIPT_DATE, "idle_days": 30, "expiry_days": 7}
    watch_path = f"{books.base}/inventory/stock-watch"
    watch_export = f"{books.base}/exports/inventory/stock-watch"
    watch_pages = [
        _ok(manager.get(watch_path, params={**watch_params, "limit": 1, "offset": offset}))
        for offset in range(2)
    ]
    response = manager.get(watch_export, params=watch_params)
    assert response.status_code == 200, response.text
    workbook = load_workbook(BytesIO(response.content), read_only=True)
    try:
        watch_rows = list(workbook.worksheets[0].values)[1:]
    finally:
        workbook.close()
    assert [row[0] for row in watch_rows] == [page[0]["item_id"] for page in watch_pages]
    assert [row[5] for row in watch_rows] == ["1.5", "1.5"]
    filtered = manager.get(watch_export, params={**watch_params, "alert": "expired"})
    assert filtered.status_code == 200
    workbook = load_workbook(BytesIO(filtered.content), read_only=True)
    try:
        assert list(workbook.worksheets[0].values)[1:] == []
    finally:
        workbook.close()
    assert viewer.get(watch_export, params=watch_params).status_code == 403
    pdf = manager.get(watch_export, params={**watch_params, "format": "pdf"})
    assert pdf.status_code == 200, pdf.text[:150]
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF-")
    (tmp_path / "stock-watch.pdf").write_bytes(pdf.content)


def test_landed_cost_cannot_use_receipt_from_another_branch(books: TradeDrafts, admin) -> None:
    manager = books.manager
    receipt_path, receipt, draft = dispatch_api._receipt(
        books, "branch-cost-receipt", _RECEIPT_DATE, (books.order_lines[0], "2", "400")
    )
    _ok(manager.post(f"{receipt_path}/post", json=_approval(draft)))
    other = _branch(admin, books.company, "Wrong cost branch")
    root = f"{books.base}/inventory/purchase-costs"
    cost = _created(
        _submit(
            manager,
            root,
            {
                "cost_date": _COST_DATE,
                "branch_id": other,
                "amount_irr": "80",
                "reference": "Wrong branch",
            },
            "wrong-branch-freight",
        )
    )
    _reject(
        manager.put(
            f"{root}/{cost['id']}/posting",
            json={
                "version": None,
                "evidence": "Synthetic freight",
                "lines": [{"receipt_line_id": receipt["lines"][0]["id"]}],
            },
        ),
        "lines",
    )


def test_purchase_cost_context_preserves_source_invoice_or_receipt(books: TradeDrafts) -> None:
    from tests.test_purchase_invoice_posting_api import _post_receipt

    receipt = _post_receipt(books, "context-receipt", "2", "400")
    _map_cost_roles(books)
    manager = books.manager
    root = f"{books.base}/inventory/purchase-costs"
    payload = {
        "cost_date": _COST_DATE,
        "branch_id": books.north,
        "amount_irr": "80",
        "reference": "Context freight",
        "source_document_id": receipt["id"],
    }
    cost = _created(_submit(manager, root, payload, "context-freight"))
    assert cost["source_document_id"] == receipt["id"]
    assert _ok(manager.get(root, params={"source_document_id": receipt["id"]})) == [cost]
    path = f"{root}/{cost['id']}/posting"
    draft = _ok(
        manager.put(
            path,
            json={
                "version": None,
                "evidence": "Synthetic carrier invoice",
                "lines": [{"receipt_line_id": receipt["lines"][0]["id"]}],
            },
        )
    )
    posted = _ok(manager.post(f"{path}/post", json=_approval(draft)))
    assert posted["source_document_id"] == receipt["id"] and posted["status"] == "posted"
    from tests.test_purchase_invoice_posting_api import _invoice

    _, invoice = _invoice(books, "context-invoice", "2", (receipt, "2"))
    assert _ok(manager.get(root, params={"source_document_id": invoice["id"]})) == [posted]

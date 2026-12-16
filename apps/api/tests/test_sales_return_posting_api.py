"""A posted sales return restores original stock and reconciles the originating invoice."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from tests import test_sales_invoice_posting_api as sales_api
from tests import test_settlements_api as settlement_api
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit

admin = sales_api.admin
drafts = sales_api.drafts
books = sales_api.books
sales_books = sales_api.sales_books


def _sold(books: TradeDrafts) -> tuple[str, dict, str]:
    sales_api._stock(books, "2", "401")
    documents, order_line, customer = sales_api._sale_order(books, "returned-sale", "2")
    _, delivery = sales_api._post_delivery(
        books, documents, order_line, "2", "return-original-dispatch", day="2026-12-15"
    )
    path, invoice = sales_api._invoice(
        books,
        documents,
        order_line,
        "return-original-invoice",
        "2",
        (delivery, "2"),
    )
    review = _ok(books.manager.put(path, json=sales_api._review("RETURN-ORIGINAL")))
    _ok(books.manager.post(f"{path}/post", json=_approval(review)))
    return (
        path,
        {
            "invoice_id": invoice["id"],
            "invoice_line_id": invoice["lines"][0]["id"],
            "dispatch_line_id": delivery["lines"][0]["id"],
            "reference": "Merchandise returned",
            "inspection_evidence": "Warehouse inspection confirmed original goods",
        },
        customer,
    )


def test_sales_return_restores_exact_fifo_and_leaves_excess_as_customer_credit(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    invoice_path, references, customer = _sold(books)
    cash = settlement_api._cash_box(books)
    receipt = _created(settlement_api._receipt(manager, books, "collected", customer, cash, "500"))
    collection = _ok(settlement_api._prepare(books, receipt, (references["invoice_id"], "500")))
    _ok(
        manager.post(
            f"{books.base}/settlements/receipt/{receipt['id']}/posting/post",
            json=_approval(collection),
        )
    )

    root = f"{books.base}/stage2/sales-returns"
    first_body = {
        **references,
        "document_date": "2026-12-21",
        "quantity": "0.5",
        "stock_state": "available",
    }
    first = _created(_submit(manager, root, first_body, "first-return"))
    assert _created(_submit(manager, root, first_body, "first-return")) == first
    first_path = f"{root}/{first['id']}/posting"
    prepared = _ok(manager.put(first_path, json={}))
    assert (prepared["receivable_reduction_irr"], prepared["restored_cost_irr"]) == ("200", "100")
    generic = f"{books.base}/journals/{prepared['journal_id']}"
    assert manager.post(f"{generic}/post", json=_approval(prepared)).status_code == 409
    with ThreadPoolExecutor(max_workers=2) as pool:
        posts = [
            pool.submit(manager.post, f"{first_path}/post", json=_approval(prepared))
            for _ in range(2)
        ]
        first_posted, duplicate = [_ok(request.result()) for request in posts]
    assert first_posted == duplicate

    assert _ok(manager.get(invoice_path))["outstanding_irr"] == "100"
    aging = f"{books.base}/settlements/receipt/open-items"
    [after] = _ok(manager.get(aging, params={"as_of": "2026-12-21"}))
    assert (after["settled_irr"], after["credited_irr"], after["open_irr"]) == (
        "500",
        "200",
        "100",
    )
    [before] = _ok(manager.get(aging, params={"as_of": "2026-12-20"}))
    assert before["open_irr"] == "300"
    more_cash = _created(settlement_api._receipt(manager, books, "extra", customer, cash, "101"))
    _reject(
        settlement_api._prepare(books, more_cash, (references["invoice_id"], "101")),
        "allocations.0.amount_irr",
    )

    accounts = _ok(manager.get(f"{books.base}/chart-of-accounts/accounts"))
    liability = next(row["id"] for row in accounts if row["code"] == "30207")
    second_body = {
        **references,
        "document_date": "2026-12-22",
        "quantity": "1.5",
        "stock_state": "quarantined",
    }
    second = _created(_submit(manager, root, second_body, "second-return"))
    second_path = f"{root}/{second['id']}/posting"
    _reject(manager.put(second_path, json={}), "customer_credit_account_id")
    review = _ok(manager.put(second_path, json={"customer_credit_account_id": liability}))
    posted = _ok(manager.post(f"{second_path}/post", json=_approval(review)))
    assert (
        posted["receivable_reduction_irr"],
        posted["customer_credit_irr"],
        posted["restored_cost_irr"],
    ) == ("100", "500", "301")
    assert _ok(manager.get(invoice_path))["outstanding_irr"] == "0"
    assert _ok(manager.get(aging, params={"as_of": "2026-12-22"})) == []
    trial = _trial(books)
    assert trial["60102"] == ("800", "0")
    assert trial["10501"] == ("401", "0")
    assert trial["30207"] == ("0", "500")
    assert trial.get("70101", ("0", "0")) == ("0", "0")
    balances = _ok(manager.get(f"{books.base}/inventory/balances"))
    assert {stock["stock_state"]: Decimal(stock["quantity"]) for stock in balances} == {
        "available": Decimal("0.5"),
        "quarantined": Decimal("1.5"),
    }
    _check_remaining_capacity_and_resale(books, root, first_body)


def _check_remaining_capacity_and_resale(books: TradeDrafts, root: str, first_body: dict) -> None:
    manager = books.manager
    extra = _created(_submit(manager, root, first_body, "exceeds-return"))
    _reject(manager.put(f"{root}/{extra['id']}/posting", json={}), "document_date", status=409)
    current = _created(
        _submit(
            manager, root, {**first_body, "document_date": "2026-12-23"}, "exceeds-current-return"
        )
    )
    _reject(manager.put(f"{root}/{current['id']}/posting", json={}), "quantity")
    docs, line, _ = sales_api._sale_order(books, "resold-return", "0.5")
    resale_path, _ = sales_api._post_delivery(books, docs, line, "0.5", "resold", day="2026-12-23")
    assert _ok(manager.get(resale_path))["cost_irr"] == "100"


def test_receipt_after_return_draft_requires_new_approval(sales_books: TradeDrafts) -> None:
    books = sales_books
    manager = books.manager
    invoice_path, references, customer = _sold(books)
    root = f"{books.base}/stage2/sales-returns"
    returned = _created(
        _submit(
            manager,
            root,
            {
                **references,
                "document_date": "2026-12-21",
                "quantity": "1",
                "stock_state": "available",
            },
            "stale-return",
        )
    )
    path = f"{root}/{returned['id']}/posting"
    draft = _ok(manager.put(path, json={}))
    assert draft["receivable_reduction_irr"] == "400"

    cash = settlement_api._cash_box(books)
    receipt = _created(
        settlement_api._receipt(manager, books, "before-review", customer, cash, "500")
    )
    collection = _ok(settlement_api._prepare(books, receipt, (references["invoice_id"], "500")))
    _ok(
        manager.post(
            f"{books.base}/settlements/receipt/{receipt['id']}/posting/post",
            json=_approval(collection),
        )
    )
    trial = _trial(books)
    _reject(manager.post(f"{path}/post", json=_approval(draft)), "version", status=409)
    assert _ok(manager.get(invoice_path))["outstanding_irr"] == "300"
    assert _ok(manager.get(f"{root}/{returned['id']}"))["status"] == "draft"
    assert _trial(books) == trial

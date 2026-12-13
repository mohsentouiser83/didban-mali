"""Verify post-delivery receivables and exact clearing against posted sales dispatches."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from tests import test_sales_dispatch_posting_api
from tests.test_access_api import _login, _member, _user
from tests.test_purchase_receipt_posting_api import (
    _CLEARING_ACCOUNT,
    _INVENTORY_ACCOUNT,
    _approval,
    _assert_no_generic_correction,
    _ok,
    _trial,
)
from tests.test_sales_dispatch_posting_api import (
    _COGS_ACCOUNT,
    _DISPATCH_DATE,
    _ORDER_DATE,
    _REVENUE_ACCOUNT,
    _UNBILLED_ACCOUNT,
    _allocations,
    _dispatch,
    _evidence,
    _receipt,
    _sale_order,
)
from tests.test_trade_documents_api import TradeDrafts, _created, _document, _line, _reject, _submit

admin = test_sales_dispatch_posting_api.admin
drafts = test_sales_dispatch_posting_api.drafts
books = test_sales_dispatch_posting_api.books
sales_books = test_sales_dispatch_posting_api.sales_books

_NEW_UNBILLED_ACCOUNT = "10406"
_RECEIVABLE_ACCOUNT = "10301"
_OBLIGATION_ACCOUNT = "30302"
_NEW_OBLIGATION_ACCOUNT = "30303"
_INVOICE_DATE = "2026-12-17"
_DUE_DATE = "2027-01-14"


def _stock(books: TradeDrafts, quantity: str, cost_irr: str) -> None:
    path, _, draft = _receipt(
        books, "initial-stock", _ORDER_DATE, (books.order_lines[0], quantity, cost_irr)
    )
    _ok(books.manager.post(f"{path}/post", json=_approval(draft)))


def _post_delivery(
    books: TradeDrafts, documents: str, order_line: str, quantity: str, key: str, *, day: str
) -> tuple[str, dict]:
    path, movement = _dispatch(books, documents, order_line, quantity, key, day=day)
    review = _ok(books.manager.put(path, json=_evidence()))
    _ok(books.manager.post(f"{path}/post", json=_approval(review)))
    return path, movement


def _invoice(
    books: TradeDrafts,
    documents: str,
    order_line: str,
    key: str,
    quantity: str,
    *matches: tuple[dict, str],
    price: str = "400",
    day: str = _INVOICE_DATE,
) -> tuple[str, dict]:
    invoices = f"{documents.removesuffix('/movement')}/invoice"
    line = _line(
        order_line,
        quantity,
        *((movement["lines"][0]["id"], allocated) for movement, allocated in matches),
        price=price,
    )
    invoice = _created(
        _submit(
            books.manager, invoices, {**_document(books.warehouse, line), "document_date": day}, key
        )
    )
    return f"{invoices}/{invoice['id']}/posting", invoice


def _review(reference: str, *, version: int | None = None) -> dict:
    return {
        "version": version,
        "invoice_reference": reference,
        "entitlement_confirmed": True,
        "entitlement_evidence": "Reviewed delivery documents and unconditional billing entitlement",
        "no_vat_confirmed": True,
        "vat_basis": "Reviewed sale and supporting no-VAT evidence for this test case",
        "due_date": _DUE_DATE,
    }


def _remap_unbilled(books: TradeDrafts) -> None:
    chart = f"{books.base}/chart-of-accounts"
    accounts = books.manager.get(f"{chart}/accounts")
    assert accounts.status_code == 200, accounts.text
    parent = next(account["id"] for account in accounts.json() if account["code"] == "104")
    account = _created(
        books.manager.post(
            f"{chart}/accounts",
            json={
                "code": _NEW_UNBILLED_ACCOUNT,
                "parent_id": parent,
                "level": "subsidiary",
                "normal_balance": "debit",
                "title": "Unbilled sales after mapping change",
                "detail1": {"type": "counterparty", "required": True},
            },
        )
    )
    _ok(
        books.manager.put(
            f"{chart}/roles/unbilled_sales", json={"account_id": account["id"], "version": 1}
        )
    )


def _check_exact_permission(
    admin: TestClient, books: TradeDrafts, path: str, revised: dict
) -> TestClient:
    _user(admin, "sales-invoice-approver")
    member = _member(admin, books.company, "sales-invoice-approver", "finance_manager")["member"]
    approver = _login("sales-invoice-approver@example.com")
    permission = f"{books.base}/members/{member['membership_id']}/permissions/sales/approve"
    denied = _ok(admin.put(permission, json={"version": member["version"], "effect": "deny"}))
    assert approver.post(f"{path}/post", json=_approval(revised)).status_code == 403
    restored = _ok(
        admin.put(permission, json={"version": denied["member"]["version"], "effect": "inherit"})
    )
    inventory = f"{books.base}/members/{member['membership_id']}/permissions/inventory/view"
    denied = _ok(
        admin.put(inventory, json={"version": restored["member"]["version"], "effect": "deny"})
    )
    assert approver.get(path).status_code == 403
    assert (
        approver.put(path, json=_review("SALE-200", version=revised["version"])).status_code == 403
    )
    assert approver.post(f"{path}/post", json=_approval(revised)).status_code == 403
    _ok(admin.put(inventory, json={"version": denied["member"]["version"], "effect": "inherit"}))
    return approver


def test_sale_invoice_clears_historical_dispatches_and_posts_receivable_once(
    admin: TestClient, sales_books: TradeDrafts
) -> None:
    books = sales_books
    manager = books.manager
    _stock(books, "4", "800")
    documents, order_line, customer = _sale_order(books, "invoice-history", "3")
    first_path, first = _post_delivery(
        books, documents, order_line, "1.25", "first", day=_DISPATCH_DATE
    )
    _remap_unbilled(books)
    second_path, second = _post_delivery(
        books, documents, order_line, "1.75", "second", day="2026-12-16"
    )
    stock_allocations = _allocations(books)
    path, invoice = _invoice(
        books, documents, order_line, "partial", "1.25", (first, "0.5"), (second, "0.75")
    )
    _reject(
        manager.put(path, json={**_review("SALE-200"), "entitlement_confirmed": False}),
        "entitlement_confirmed",
    )
    original = _ok(manager.put(path, json=_review("SALE-200")))
    generic = f"{books.base}/journals/{original['journal_id']}"
    assert manager.post(f"{generic}/post", json=_approval(original)).status_code == 409
    revised = _ok(
        manager.put(
            path,
            json={
                **_review("SALE-200", version=original["version"]),
                "entitlement_evidence": "Reviewed revised contract and signed delivery",
            },
        )
    )
    assert revised["version"] == original["version"] + 1
    _reject(manager.post(f"{path}/post", json=_approval(original)), "version", status=409)
    approver = _check_exact_permission(admin, books, path, revised)

    second_bill, _ = _invoice(
        books, documents, order_line, "balance", "1.75", (first, "0.75"), (second, "1")
    )
    duplicate = _ok(manager.put(second_bill, json=_review("SALE-200")))
    with ThreadPoolExecutor(max_workers=2) as pool:
        first_response, replay = pool.map(
            lambda _: approver.post(f"{path}/post", json=_approval(revised)), range(2)
        )
    posted = _ok(first_response)
    assert _ok(replay) == posted == _ok(manager.get(path))
    assert posted["invoice_id"] == invoice["id"]
    assert posted["status"] == "posted"
    assert posted["receivable_irr"] == posted["outstanding_irr"] == "500"
    assert posted["due_date"] == _DUE_DATE
    (line,) = posted["lines"]
    assert line["invoice_line_id"] == invoice["lines"][0]["id"]
    assert (line["quantity"], line["net_irr"]) == ("1.25", "500")
    assert {
        (match["dispatch_id"], match["dispatch_line_id"], match["quantity"], match["cleared_irr"])
        for match in line["matches"]
    } == {
        (first["id"], first["lines"][0]["id"], "0.5", "200"),
        (second["id"], second["lines"][0]["id"], "0.75", "300"),
    }
    _assert_historical_journal(books, generic, customer)
    _reject(
        manager.post(f"{second_bill}/post", json=_approval(duplicate)),
        "invoice_reference",
        status=409,
    )
    assert _ok(manager.get(f"{books.base}/journals/{duplicate['journal_id']}"))["status"] == "draft"
    assert _trial(books) == {
        _INVENTORY_ACCOUNT: ("200", "0"),
        _CLEARING_ACCOUNT: ("0", "800"),
        _UNBILLED_ACCOUNT: ("300", "0"),
        _NEW_UNBILLED_ACCOUNT: ("400", "0"),
        _RECEIVABLE_ACCOUNT: ("500", "0"),
        _REVENUE_ACCOUNT: ("0", "1200"),
        _COGS_ACCOUNT: ("600", "0"),
    }
    assert _ok(manager.get(first_path))["unbilled_irr"] == "300"
    assert _ok(manager.get(second_path))["unbilled_irr"] == "400"

    corrected = _ok(
        manager.put(second_bill, json=_review("SALE-201", version=duplicate["version"]))
    )
    assert (
        _ok(manager.post(f"{second_bill}/post", json=_approval(corrected)))["receivable_irr"]
        == "700"
    )
    assert (
        _ok(manager.get(first_path))["unbilled_irr"]
        == _ok(manager.get(second_path))["unbilled_irr"]
        == "0"
    )
    assert _ok(manager.post(f"{path}/post", json=_approval(revised))) == posted
    assert _allocations(books) == stock_allocations


def _assert_historical_journal(books: TradeDrafts, journal_path: str, customer: str) -> None:
    journal = _ok(books.manager.get(journal_path))
    assert journal["sales_invoice"] is True
    assert {row["detail1_id"] for row in journal["lines"]} == {customer}
    assert {(row["account_code"], row["side"], row["amount_irr"]) for row in journal["lines"]} == {
        (_RECEIVABLE_ACCOUNT, "debit", "500"),
        (_UNBILLED_ACCOUNT, "credit", "200"),
        (_NEW_UNBILLED_ACCOUNT, "credit", "300"),
    }
    _assert_no_generic_correction(books.manager, journal_path)


def test_sale_invoice_rejects_unposted_later_partial_or_inexact_dispatch_matches(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    _stock(books, "2", "400")
    documents, order_line, _ = _sale_order(books, "invoice-constraints", "2")
    _, posted = _post_delivery(
        books, documents, order_line, "1.25", "delivered", day=_DISPATCH_DATE
    )
    _, unposted = _dispatch(books, documents, order_line, "0.75", "held")
    cases = (
        (
            "held",
            "0.5",
            unposted,
            "0.5",
            "400",
            _INVOICE_DATE,
            "lines.0.matches.0.document_line_id",
        ),
        ("before", "0.25", posted, "0.25", "400", _ORDER_DATE, "document_date"),
        ("incomplete", "0.25", posted, "0.125", "400", _INVOICE_DATE, "lines.0.quantity"),
        ("new-price", "0.25", posted, "0.25", "401", _INVOICE_DATE, "lines.0.unit_price_irr"),
        (
            "fractional",
            "0.00125",
            posted,
            "0.00125",
            "400",
            _INVOICE_DATE,
            "lines.0.matches.0.quantity",
        ),
    )
    for key, quantity, movement, matched, price, day, field in cases:
        path, _ = _invoice(
            books, documents, order_line, key, quantity, (movement, matched), price=price, day=day
        )
        _reject(manager.put(path, json=_review(key)), field)

    invoices = f"{documents.removesuffix('/movement')}/invoice"
    extra_match = _line(order_line, "0.75", (posted["lines"][0]["id"], "0.75"), price="400")
    body = {**_document(books.warehouse, extra_match), "document_date": _INVOICE_DATE}
    _reject(_submit(manager, invoices, body, "over-allocated"), "lines.0.matches.0.quantity")
    assert _trial(books) == {
        _INVENTORY_ACCOUNT: ("150", "0"),
        _CLEARING_ACCOUNT: ("0", "400"),
        _UNBILLED_ACCOUNT: ("500", "0"),
        _REVENUE_ACCOUNT: ("0", "500"),
        _COGS_ACCOUNT: ("250", "0"),
    }


def _map_delivery_obligation(books: TradeDrafts, code: str, version: int) -> None:
    chart = f"{books.base}/chart-of-accounts"
    accounts = _ok(books.manager.get(f"{chart}/accounts"))
    parent = next(account["id"] for account in accounts if account["code"] == "303")
    account = _created(
        books.manager.post(
            f"{chart}/accounts",
            json={
                "code": code,
                "parent_id": parent,
                "level": "subsidiary",
                "normal_balance": "credit",
                "title": f"Billed delivery obligation {code}",
                "detail1": {"type": "counterparty", "required": True},
            },
        )
    )
    _ok(
        books.manager.put(
            f"{chart}/roles/billed_delivery_obligation",
            json={"account_id": account["id"], "version": version},
        )
    )


def _prebill(reference: str) -> dict:
    return {
        **_review(reference),
        "billing_timing": "before_delivery",
        "delivery_obligation_evidence": "Contract clause confirms advance billing and delivery",
    }


def _matched_dispatch(
    books: TradeDrafts,
    documents: str,
    order_line: str,
    invoice: dict,
    key: str,
    quantity: str,
    matched: str,
) -> tuple[str, dict]:
    line = _line(order_line, quantity, (invoice["lines"][0]["id"], matched))
    movement = _created(
        _submit(
            books.manager,
            documents,
            {**_document(books.warehouse, line), "document_date": _DISPATCH_DATE},
            key,
        )
    )
    return f"{documents}/{movement['id']}/posting", movement


def test_sale_invoice_before_delivery_reconciles_partial_and_mixed_fulfillment(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    _stock(books, "4", "800")
    documents, order_line, _ = _sale_order(books, "before-delivery", "3")
    before, bill = _invoice(books, documents, order_line, "prebill", "1.5", day=_ORDER_DATE)
    _reject(manager.put(before, json=_prebill("PRE-1")), "account_mapping")
    _map_delivery_obligation(books, _OBLIGATION_ACCOUNT, 0)
    competing_path, _ = _invoice(books, documents, order_line, "competing", "2", day=_ORDER_DATE)
    competing = _ok(manager.put(competing_path, json=_prebill("PRE-2")))
    preview = _ok(manager.put(before, json=_prebill("PRE-1")))
    assert preview["billing_timing"] == "before_delivery"
    assert preview["undelivered_irr"] is None
    assert {
        (entry["account_code"], entry["side"], entry["amount_irr"]) for entry in preview["entries"]
    } == {
        (_RECEIVABLE_ACCOUNT, "debit", "600"),
        (_OBLIGATION_ACCOUNT, "credit", "600"),
    }
    posted = _ok(manager.post(f"{before}/post", json=_approval(preview)))
    assert posted["outstanding_irr"] == posted["undelivered_irr"] == "600"
    _reject(manager.post(f"{competing_path}/post", json=_approval(competing)), "lines.0.quantity")
    assert _trial(books) == {
        _INVENTORY_ACCOUNT: ("800", "0"),
        _CLEARING_ACCOUNT: ("0", "800"),
        _RECEIVABLE_ACCOUNT: ("600", "0"),
        _OBLIGATION_ACCOUNT: ("0", "600"),
    }

    _map_delivery_obligation(books, _NEW_OBLIGATION_ACCOUNT, 1)
    unlinked, _ = _dispatch(books, documents, order_line, "2", "cannot-bypass-obligation")
    _reject(manager.put(unlinked, json=_evidence()), "lines.0.quantity")
    first_path, first = _matched_dispatch(
        books, documents, order_line, bill, "mixed-delivery", "1.5", "1.25"
    )
    review = _ok(manager.put(first_path, json=_evidence()))
    assert review["billed_irr"] == "500"
    assert {(row["account_code"], row["side"], row["amount_irr"]) for row in review["entries"]} == {
        (_OBLIGATION_ACCOUNT, "debit", "500"),
        (_UNBILLED_ACCOUNT, "debit", "100"),
        (_REVENUE_ACCOUNT, "credit", "600"),
        (_COGS_ACCOUNT, "debit", "300"),
        (_INVENTORY_ACCOUNT, "credit", "300"),
    }
    delivered = _ok(manager.post(f"{first_path}/post", json=_approval(review)))
    assert delivered["unbilled_irr"] == "100"
    (match,) = delivered["lines"][0]["invoice_matches"]
    assert (match["invoice_id"], match["quantity"], match["relieved_irr"]) == (
        bill["id"],
        "1.25",
        "500",
    )
    assert _ok(manager.get(before))["undelivered_irr"] == "100"

    after_path, _ = _invoice(books, documents, order_line, "after-mixed", "0.25", (first, "0.25"))
    remainder = _ok(manager.put(after_path, json=_review("AFTER-100")))
    assert (
        _ok(manager.post(f"{after_path}/post", json=_approval(remainder)))["receivable_irr"]
        == "100"
    )
    assert _ok(manager.get(first_path))["unbilled_irr"] == "0"

    final_path, _ = _matched_dispatch(
        books, documents, order_line, bill, "final-delivery", "0.25", "0.25"
    )
    final_review = _ok(manager.put(final_path, json=_evidence()))
    final = _ok(manager.post(f"{final_path}/post", json=_approval(final_review)))
    assert final["billed_irr"] == "100"
    assert final["unbilled_irr"] == "0"
    assert _ok(manager.post(f"{final_path}/post", json=_approval(final_review))) == final
    invoice_balance = _ok(manager.get(before))
    assert invoice_balance["undelivered_irr"] == "0"
    assert invoice_balance["outstanding_irr"] == "600"
    balances = _trial(books)
    assert balances.get(_OBLIGATION_ACCOUNT, ("0", "0")) == ("0", "0")
    assert balances.get(_UNBILLED_ACCOUNT, ("0", "0")) == ("0", "0")
    assert _NEW_OBLIGATION_ACCOUNT not in balances
    assert balances[_RECEIVABLE_ACCOUNT] == ("700", "0")
    assert balances[_REVENUE_ACCOUNT] == ("0", "700")
    assert balances[_COGS_ACCOUNT] == ("350", "0")
    assert balances[_INVENTORY_ACCOUNT] == ("450", "0")

"""Verify post-delivery receivables and exact clearing against posted sales dispatches."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tests import test_sales_dispatch_posting_api
from tests.access_helpers import change_access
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

pytestmark = pytest.mark.usefixtures("opened_ledger")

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
    denied = _ok(
        change_access(admin, permission, json={"version": member["version"], "effect": "deny"})
    )
    assert approver.post(f"{path}/post", json=_approval(revised)).status_code == 403
    restored = _ok(
        change_access(
            admin, permission, json={"version": denied["member"]["version"], "effect": "inherit"}
        )
    )
    inventory = f"{books.base}/members/{member['membership_id']}/permissions/inventory/view"
    denied = _ok(
        change_access(
            admin, inventory, json={"version": restored["member"]["version"], "effect": "deny"}
        )
    )
    assert approver.get(path).status_code == 403
    assert (
        approver.put(path, json=_review("SALE-200", version=revised["version"])).status_code == 403
    )
    assert approver.post(f"{path}/post", json=_approval(revised)).status_code == 403
    _ok(
        change_access(
            admin, inventory, json={"version": denied["member"]["version"], "effect": "inherit"}
        )
    )
    return approver


def _check_posting_exports(
    admin: TestClient, books: TradeDrafts, path: str, original: dict, posted: dict
) -> None:
    export = path.replace(f"{books.base}/trade/", f"{books.base}/exports/trade/")
    assert books.manager.get(f"{export}/matches", params=_approval(original)).status_code == 409
    version_params = _approval(posted)
    for section in ("lines", "matches", "entries"):
        response = books.manager.get(f"{export}/{section}", params=version_params)
        assert response.status_code == 200, response.text
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        try:
            data, basis = [list(sheet.values) for sheet in workbook.worksheets]
        finally:
            workbook.close()
        assert posted["digest"] in dict(basis).values()
        rows = data[1:]
        if section == "lines":
            assert [(row[1], row[4], row[5]) for row in rows] == [
                (line["invoice_line_id"], line["quantity"], line["net_irr"])
                for line in posted["lines"]
            ]
        elif section == "matches":
            assert [row[2:] for row in rows] == [
                (
                    match["dispatch_id"],
                    match["dispatch_line_id"],
                    match["quantity"],
                    match["cleared_irr"],
                )
                for line in posted["lines"]
                for match in line["matches"]
            ]
        else:
            assert [(row[1], row[4]) for row in rows] == [
                (entry["account_code"], entry["amount_irr"]) for entry in posted["entries"]
            ]
    _user(admin, "posting-export-reviewer")
    member = _member(admin, books.company, "posting-export-reviewer", "finance_manager")["member"]
    reviewer = _login("posting-export-reviewer@example.com")
    permission = f"{books.base}/members/{member['membership_id']}/permissions/journals/export"
    _ok(change_access(admin, permission, json={"version": member["version"], "effect": "deny"}))
    assert reviewer.get(path).status_code == 200
    assert reviewer.get(f"{export}/entries", params=version_params).status_code == 403
    requested_matches = books.manager.get(f"{export.removesuffix('/posting')}/matches")
    assert requested_matches.status_code == 200, requested_matches.text
    workbook = load_workbook(BytesIO(requested_matches.content), read_only=True)
    try:
        rows = list(workbook.worksheets[0].values)[1:]
    finally:
        workbook.close()
    assert {row[3:] for row in rows} == {
        (match["dispatch_id"], match["dispatch_line_id"], match["quantity"])
        for line in posted["lines"]
        for match in line["matches"]
    }


def test_sale_invoice_clears_historical_dispatches_and_posts_receivable_once(
    admin: TestClient, sales_books: TradeDrafts
) -> None:
    books = sales_books
    manager = books.manager
    _ok(manager.put(f"{books.base}/number-series/sales_invoice/1405",
                    json={"version": 0, "prefix": "INV", "digits": 4}))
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
    assert _ok(manager.get(generic))["source_number"] == "INV-1405-0001"
    numbering = _ok(manager.get(f"{books.base}/number-series?fiscal_year=1405"))
    invoice_series = next(row for row in numbering if row["document_type"] == "sales_invoice")
    assert invoice_series["locked"] and invoice_series["last_number"] == 1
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
    _check_posting_exports(admin, books, path, original, posted)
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


def test_assistant_invoice_clarification_and_exact_posting_use_the_trade_workflow(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    _stock(books, "3", "800")
    document_list, order_line, _customer = _sale_order(books, "assistant-invoice", "2")
    _path, movement = _post_delivery(
        books,
        document_list,
        order_line,
        "2",
        "assistant-dispatch",
        day=_DISPATCH_DATE,
    )
    order_id = document_list.split("/")[-3]
    thread = _created(manager.post(f"{books.base}/assistant/threads"))["id"]
    thread_path = f"{books.base}/assistant/threads/{thread}"
    requests = f"{thread_path}/requests"
    prompt = {"request_key": "draft-invoice", "text": "لطفاً پیش‌نویس فاکتور فروش را بساز"}
    pending = _ok(manager.post(f"{thread_path}/text", json=prompt))
    work = f"{requests}/{pending['id']}"
    details = {
        "order_id": order_id,
        "warehouse_id": books.warehouse,
        "document_date": _INVOICE_DATE,
        "lines": [
            {
                "order_line_id": order_line,
                "quantity": "2",
                "unit_price_irr": "400",
                "matches": [{"document_line_id": movement["lines"][0]["id"], "quantity": "2"}],
            }
        ],
    }
    for field in ("order_id", "warehouse_id", "document_date", "lines"):
        assert pending["required_field"] == field
        pending = _ok(
            manager.post(
                f"{work}/answer",
                json={"version": pending["version"], "answer": {field: details[field]}},
            )
        )
    done = pending
    assert done["status"] == "completed"
    assert done["message"] == prompt["text"]
    assert _ok(manager.get(thread_path))[0]["message"] == prompt["text"]
    result = done["result"]
    assert _ok(manager.get(result["path"]))["status"] == "draft"
    assert _ok(manager.post(f"{thread_path}/text", json=prompt)) == done
    ready = _ok(manager.put(f"{result['path']}/posting", json=_review("ASSISTED-01")))
    assert (
        manager.post(
            f"{work}/post-invoice",
            json={
                "version": ready["version"],
                "digest": "0" * 64,
            },
        ).status_code
        == 409
    )
    approval = _approval(ready)
    posted = _ok(manager.post(f"{work}/post-invoice", json=approval))
    assert _ok(manager.post(f"{work}/post-invoice", json=approval)) == posted
    assert _ok(manager.get(posted["path"]))["status"] == "posted"

    trade_table = f"{books.base}/exports/trade/sale/orders/{order_id}/documents/invoice"
    response = manager.get(trade_table, params={"warehouse_id": books.warehouse})
    assert response.status_code == 200 and response.content.startswith(b"PK")


def test_assistant_invoice_batch_continues_from_bot_to_app_without_duplicate_effects(  # noqa: PLR0915
    sales_books: TradeDrafts,
    monkeypatch,
) -> None:
    from didban.settings import get_settings
    from didban.worker.runner import run_once

    books = sales_books
    manager = books.manager
    monkeypatch.setenv("DIDBAN_BALE_GATEWAY_KEY", "b" * 40)
    get_settings.cache_clear()
    _stock(books, "4", "800")
    ready_docs, ready_line, _ = _sale_order(books, "batch-ready", "2")
    _, movement = _post_delivery(
        books,
        ready_docs,
        ready_line,
        "2",
        "batch-ready-dispatch",
        day=_DISPATCH_DATE,
    )
    unresolved_docs, unresolved_line, _ = _sale_order(books, "batch-ambiguous", "1")
    source = _created(
        manager.post(
            f"{books.base}/invoice-intake/sources/sale",
            headers={"Content-Type": "application/pdf"},
            content=b"%PDF-1.7\nSynthetic invoice evidence with an ambiguous date",
        )
    )
    assert run_once(50) >= 1
    source_path = f"{books.base}/invoice-intake/{source['id']}"
    assert _ok(manager.get(source_path))["status"] == "model_unavailable"

    bot = f"{books.base}/messengers/bale"
    headers = {"X-Didban-Messenger-Key": "b" * 40}
    chat = {"chat_id": "891", "chat_type": "private"}
    challenge = _created(manager.post(f"{bot}/pairings"))
    _ok(
        manager.post(
            f"{bot}/gateway/pair", headers=headers, json={**chat, "token": challenge["token"]}
        )
    )
    thread = _created(manager.post(f"{bot}/gateway/threads", headers=headers, json=chat))["id"]
    bot_batches = f"{bot}/gateway/threads/{thread}/batches"
    ready = {
        "operation": "draft_invoice",
        "kind": "sale",
        "order_id": ready_docs.split("/")[-3],
        "warehouse_id": books.warehouse,
        "document_date": _INVOICE_DATE,
        "lines": [
            {
                "order_line_id": ready_line,
                "quantity": "2",
                "unit_price_irr": "400",
                "matches": [{"document_line_id": movement["lines"][0]["id"], "quantity": "2"}],
            }
        ],
    }
    unresolved = {
        **ready,
        "order_id": unresolved_docs.split("/")[-3],
        "document_date": None,
        "lines": [{"order_line_id": unresolved_line, "quantity": "1", "unit_price_irr": "400"}],
    }
    data = {
        **chat,
        "request_key": "import-three-invoices",
        "items": [
            {"invoice": ready},
            {"invoice": ready},
            {"invoice": unresolved, "source_id": source["id"]},
        ],
    }
    batch = _created(manager.post(bot_batches, headers=headers, json=data))
    assert [row["status"] for row in batch["items"]] == [
        "ready",
        "duplicate",
        "awaiting_information",
    ]
    first, duplicate, incomplete = batch["items"]
    assert duplicate["duplicate_item_id"] == first["id"]
    assert incomplete["evidence"]["id"] == source["id"]
    assert batch["channel"] == "bale"
    assert first["subtotal_irr"] == "800"
    assert _created(manager.post(bot_batches, headers=headers, json=data)) == batch
    app_batch = batch["path"]
    assert _ok(manager.get(app_batch)) == batch

    command = {
        "version": batch["version"],
        "digest": batch["digest"],
        "action": "prepare",
        "item_ids": [first["id"]],
    }
    bot_action = f"{bot_batches}/{batch['id']}/actions"
    result = _ok(manager.post(bot_action, headers=headers, json={**chat, "command": command}))
    assert (
        _ok(manager.post(bot_action, headers=headers, json={**chat, "command": command})) == result
    )
    assert [row["status"] for row in result["items"]] == [
        "draft_created",
        "duplicate",
        "awaiting_information",
    ]
    first_draft = result["items"][0]["draft"]
    assert _ok(manager.get(first_draft["path"]))["status"] == "draft"
    clarify = _ok(
        manager.post(
            f"{app_batch}/actions",
            json={
                "version": result["version"],
                "digest": result["digest"],
                "action": "clarify",
                "item_id": incomplete["id"],
            },
        )
    )
    assert clarify["channel"] == "application"
    assert clarify["question"]["field"] == "document_date"
    assert (
        _ok(manager.post(f"{bot_batches}/{batch['id']}/read", headers=headers, json=chat))
        == clarify
    )
    assert (
        manager.post(
            f"{app_batch}/actions",
            json={
                **command,
                "version": clarify["version"],
                "digest": clarify["digest"],
            },
        ).status_code
        == 409
    )
    answer = {
        "version": clarify["version"],
        "digest": clarify["digest"],
        "action": "answer",
        "item_id": incomplete["id"],
        "answer": {"document_date": "bad-date"},
    }
    assert manager.post(f"{app_batch}/actions", json=answer).status_code == 422
    assert _ok(manager.get(app_batch)) == clarify
    answered = _ok(
        manager.post(
            f"{app_batch}/actions",
            json={
                **answer,
                "answer": {"document_date": _INVOICE_DATE},
            },
        )
    )
    assert answered["question"] is None
    assert answered["items"][2]["status"] == "ready"
    assert answered["items"][0]["draft"] == first_draft
    second = _ok(
        manager.post(
            f"{app_batch}/actions",
            json={
                "version": answered["version"],
                "digest": answered["digest"],
                "action": "prepare",
                "item_ids": [incomplete["id"]],
            },
        )
    )
    assert second["status"] == "completed"
    latest_evidence = _ok(manager.get(source_path))
    assert latest_evidence["snapshot"]["record_id"] == second["items"][2]["draft"]["id"]

    journal = _ok(manager.put(f"{first_draft['path']}/posting", json=_review("BATCH-01")))
    approve = {
        "version": second["version"],
        "digest": second["digest"],
        "action": "post",
        "item_id": first["id"],
        "journal_version": journal["version"],
        "journal_digest": journal["digest"],
    }
    posted = _ok(manager.post(f"{app_batch}/actions", json=approve))
    assert posted["items"][0]["status"] == "posted"
    assert _ok(manager.post(f"{app_batch}/actions", json=approve)) == posted
    assert _ok(manager.get(posted["items"][0]["posting"]["path"]))["status"] == "posted"
    question = _ok(
        manager.post(
            f"{books.base}/assistant/threads/{thread}/text",
            json={
                "request_key": "next-essential-question",
                "text": "صورت سود و زیان",
            },
        )
    )
    assert question["required_field"] == "period"
    assert (
        manager.post(
            f"{app_batch}/actions",
            json={
                "version": posted["version"],
                "digest": posted["digest"],
                "action": "refresh",
            },
        ).status_code
        == 409
    )


def test_invoice_workbook_preserves_exact_cells_and_requires_a_reviewed_mapping(
    sales_books: TradeDrafts,
) -> None:
    from io import BytesIO

    from openpyxl import Workbook

    from didban.assistant.invoice_workbook import MEDIA_TYPE
    from didban.worker.runner import run_once

    books = sales_books
    manager = books.manager
    docs, order_line, _ = _sale_order(books, "excel-invoice", "2")
    order_id = docs.split("/")[-3]
    book = Workbook()
    sheet = book.active
    sheet.title = "External invoice"
    sheet.append(("Order ref", "Location", "Date", "Line ref", "Quantity", "Net unit price"))
    sheet.append((order_id, books.warehouse, _INVOICE_DATE, order_line, "2", "400.10"))
    file = BytesIO()
    book.save(file)
    base = f"{books.base}/invoice-intake"
    assert manager.get(f"{base}/templates/sale/xlsx").content.startswith(b"PK")
    uploaded = _created(
        manager.post(
            f"{base}/sources/sale",
            content=file.getvalue(),
            headers={"Content-Type": MEDIA_TYPE},
        )
    )
    assert run_once(50) >= 1
    path = f"{base}/{uploaded['id']}"
    queued = _ok(manager.get(path))
    assert queued["snapshot"]["workbook"]["status"] == "mapping_required"
    reviewed = _ok(
        manager.post(
            f"{path}/workbook-mapping",
            json={
                "version": queued["version"],
                "digest": queued["digest"],
                "mapping": {
                    "sheet": sheet.title,
                    "header_row": 1,
                    "columns": {
                        "order_id": 1,
                        "warehouse_id": 2,
                        "document_date": 3,
                        "order_line_id": 4,
                        "quantity": 5,
                        "unit_price_irr": 6,
                    },
                },
            },
        )
    )
    result = reviewed["snapshot"]["workbook"]
    assert result["rows"][0]["row"] == 2
    assert result["rows"][0]["values"]["unit_price_irr"] == "400.10"
    assert result["proposed_invoice"]["lines"][0]["quantity"] == "2"
    assert _ok(manager.get(docs.removesuffix("/movement") + "/invoice")) == []
    receipt = _ok(
        manager.post(
            f"{path}/confirm",
            json={
                "version": reviewed["version"],
                "digest": reviewed["digest"],
                "invoice": result["proposed_invoice"],
            },
        )
    )
    assert receipt["status"] == "draft_created"
    assert _ok(manager.get(receipt["snapshot"]["record_path"]))["status"] == "draft"
    assert manager.get(f"{path}/source").content == file.getvalue()


def test_bundled_promotional_goods_allocate_sale_discount_and_fifo(
    sales_books: TradeDrafts,
) -> None:
    from tests.test_trade_orders_api import _register

    books = sales_books
    manager = books.manager
    first, second = books.order_lines
    path, _, draft = _receipt(
        books, "bundle-stock", _ORDER_DATE, (first, "2", "240"), (second, "2", "100")
    )
    _ok(manager.post(f"{path}/post", json=_approval(draft)))
    purchase = _ok(manager.get(books.documents.removesuffix("/documents")))
    customer = _register(manager, books.base, "counterparty", "bundle-customer")
    order = _created(
        _submit(
            manager,
            f"{books.base}/trade/sale/orders",
            {
                "order_date": _ORDER_DATE,
                "branch_id": books.north,
                "counterparty_id": customer,
                "lines": [
                    {
                        "item_id": purchase["lines"][0]["item_id"],
                        "quantity": "1",
                        "unit_price_irr": "400",
                    },
                    {
                        "item_id": purchase["lines"][1]["item_id"],
                        "quantity": "1",
                        "unit_price_irr": "100",
                    },
                ],
            },
            "bundle-sale",
        )
    )
    orders = f"{books.base}/trade/sale/orders/{order['id']}/documents"
    lines = order["lines"]
    _map_delivery_obligation(books, _OBLIGATION_ACCOUNT, 0)
    bill = _created(
        _submit(
            manager,
            f"{orders}/invoice",
            {
                **_document(
                    books.warehouse,
                    _line(lines[0]["id"], "1", price="400"),
                    _line(lines[1]["id"], "1", price="100"),
                ),
                "document_date": _ORDER_DATE,
            },
            "bundle-invoice",
        )
    )
    invoice_path = f"{orders}/invoice/{bill['id']}/posting"
    review = _ok(
        manager.put(
            invoice_path,
            json={
                **_prebill("BUNDLE-400"),
                "discount": {"invoice_irr": "100", "evidence": "Paid sale with promotional item"},
            },
        )
    )
    assert review["receivable_irr"] == "400"
    assert [row["invoice_discount_irr"] for row in review["lines"]] == ["80", "20"]
    assert [row["net_irr"] for row in review["lines"]] == ["320", "80"]
    _ok(manager.post(f"{invoice_path}/post", json=_approval(review)))
    movement = _created(
        _submit(
            manager,
            f"{orders}/movement",
            {
                **_document(
                    books.warehouse,
                    *[
                        _line(line["id"], "1", (billed["id"], "1"))
                        for line, billed in zip(lines, bill["lines"], strict=True)
                    ],
                ),
                "document_date": _DISPATCH_DATE,
            },
            "bundle-delivery",
        )
    )
    dispatch_path = f"{orders}/movement/{movement['id']}/posting"
    prepared = _ok(manager.put(dispatch_path, json=_evidence()))
    posted = _ok(manager.post(f"{dispatch_path}/post", json=_approval(prepared)))
    assert posted["revenue_irr"] == "500"
    assert posted["cost_irr"] == "240"
    assert _ok(manager.get(invoice_path))["undelivered_irr"] == "0"
    balances = _trial(books)
    assert balances.get(_OBLIGATION_ACCOUNT, ("0", "0")) == ("0", "0")
    assert balances[_RECEIVABLE_ACCOUNT] == ("400", "0")
    assert balances[_COGS_ACCOUNT] == ("240", "0")


def test_direct_sales_invoice_then_separately_approved_dispatch(sales_books: TradeDrafts) -> None:
    books = sales_books
    manager, base = books.manager, books.base
    _stock(books, "3", "600")
    source = _ok(manager.get(books.documents.removesuffix("/documents")))
    direct = f"{base}/trade/sale/direct-invoices"
    body = {
        "document_date": _INVOICE_DATE,
        "branch_id": books.north,
        "warehouse_id": books.warehouse,
        "counterparty_id": source["counterparty_id"],
        "lines": [
            {"item_id": source["lines"][0]["item_id"], "quantity": "1", "unit_price_irr": "400"}
        ],
    }
    created = _created(_submit(manager, direct, body, "direct-sale"))
    assert _created(_submit(manager, direct, body, "direct-sale")) == created
    invoice = created["invoice"]
    [line] = invoice["lines"]
    documents = f"{base}/trade/sale/orders/{created['order_id']}/documents"
    movement = _created(
        _submit(
            manager,
            f"{documents}/movement",
            {
                **_document(books.warehouse, _line(line["order_line_id"], "1", (line["id"], "1"))),
                "document_date": _DISPATCH_DATE,
            },
            "direct-sale-dispatch",
        )
    )
    dispatch_path = f"{documents}/movement/{movement['id']}/posting"
    draft = _ok(manager.put(dispatch_path, json=_evidence()))
    assert draft["status"] == "draft" and invoice["status"] == "draft"
    _ok(manager.post(f"{dispatch_path}/post", json=_approval(draft)))
    path = f"{documents}/invoice/{invoice['id']}/posting"
    reviewed = _ok(manager.put(path, json=_review("DIRECT-SALE")))
    posted = _ok(manager.post(f"{path}/post", json=_approval(reviewed)))
    assert posted["status"] == "posted" and posted["outstanding_irr"] == "400"

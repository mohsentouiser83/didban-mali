"""The check register, invoice settlement and bank stages agree with the ledger."""

from __future__ import annotations

from io import BytesIO

import pytest
from openpyxl import load_workbook

from tests.journal_helpers import post_zero_opening
from tests.test_purchase_receipt_posting_api import _approval, _ok
from tests.test_settlements_api import (
    _SETTLEMENT_DATE,
    _posted_bill,
    _posted_invoice,
    _prepare,
    _receipt,
    admin,
    books,
    drafts,
    sales_books,
)
from tests.test_trade_documents_api import TradeDrafts, _created

__all__ = ["admin", "books", "drafts", "sales_books"]
_PRESENT_DATE = "2026-12-21"
_CLEAR_DATE = "2026-12-22"


def _bank(books: TradeDrafts, code: str = "BANK", account_type: str | None = "current") -> str:
    return _created(
        books.manager.post(
            f"{books.base}/master-data/bank_account",
            json={
                "code": code,
                "name": f"Bank {code}",
                "currency_code": "IRR",
                "bank_details": {"account_type": account_type},
            },
        )
    )["id"]


def _register(books: TradeDrafts, party: str, **values):
    body = {
        "direction": "receipt",
        "branch_id": books.north,
        "counterparty_id": party,
        "reference": "IDENTIFIED-CHECK",
        "evidence": "Instrument copy",
        "instrument_date": _SETTLEMENT_DATE,
        "due_date": _CLEAR_DATE,
        "amount_irr": "800",
        **values,
    }
    return books.manager.post(
        f"{books.base}/treasury/checks",
        json=body,
        headers={"Idempotency-Key": body["reference"]},
    )


def _settle(books: TradeDrafts, check: dict, invoice: str, key: str) -> dict:
    direction = check["direction"]
    amount = check["amount_irr"]
    row = _created(
        _receipt(
            books.manager,
            books,
            key,
            check["counterparty_id"],
            check["id"],
            amount,
            instrument_kind="check",
            direction=direction,
        )
    )
    prepared = _ok(_prepare(books, row, (invoice, amount), direction=direction))
    return _ok(
        books.manager.post(
            f"{books.base}/settlements/{direction}/{row['id']}/posting/post",
            json=_approval(prepared),
        )
    )


def _bank_stage(books: TradeDrafts, check: dict, bank_id: str, kind: str, day: str) -> dict:
    url = f"{books.base}/treasury/documents"
    row = _created(
        books.manager.post(
            url,
            json={
                "kind": kind,
                "branch_id": books.north,
                "scope_id": check["id"],
                "instrument_id": bank_id,
                "document_date": day,
                "amount_irr": check["amount_irr"],
                "evidence": "Bank evidence",
                "reference": kind,
            },
            headers={"Idempotency-Key": kind},
        )
    )
    draft = _ok(books.manager.put(f"{url}/{row['id']}/prepare", json={}))
    return _ok(
        books.manager.post(
            f"{url}/{row['id']}/post",
            json={"version": draft["journal_version"], "digest": draft["journal_digest"]},
        )
    )


def _entries(values: dict) -> set[tuple[str, str, str]]:
    return {(r["account_code"], r["side"], r["amount_irr"]) for r in values["entries"]}


def test_received_check_separates_invoice_settlement_presentment_and_bank_clearance(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    post_zero_opening(books)
    invoice, customer = _posted_invoice(books, "incoming-check")
    bank = _bank(books)
    check = _created(_register(books, customer))
    path = f"{books.base}/treasury/checks/{check['id']}"
    assert _created(_register(books, customer))["id"] == check["id"]
    assert check["status"] == "registered"
    settled = _settle(books, check, invoice, "check-receipt")
    assert _entries(settled) == {("10302", "debit", "800"), ("10301", "credit", "800")}
    assert _ok(books.manager.get(path))["status"] == "outstanding"
    presentment = _bank_stage(books, check, bank, "check_presentment", _PRESENT_DATE)
    assert _entries(presentment) == {("10303", "debit", "800"), ("10302", "credit", "800")}
    assert _ok(books.manager.get(path))["status"] == "presented"
    clearance = _bank_stage(books, check, bank, "check_clearance", _CLEAR_DATE)
    assert _entries(clearance) == {("10103", "debit", "800"), ("10303", "credit", "800")}
    result = _ok(books.manager.get(path))
    assert (result["status"], result["clearance_id"]) == ("cleared", clearance["id"])
    reversal = books.manager.post(
        f"{books.base}/settlements/receipt/{settled['id']}/reversals",
        json={"document_date": _CLEAR_DATE, "reason": "Return attempt"},
        headers={"Idempotency-Key": "cannot-return-cleared"},
    )
    assert reversal.status_code == 409, reversal.text


def test_check_return_reopens_only_from_return_date_and_preserves_replacement_link(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    post_zero_opening(books)
    invoice, customer = _posted_invoice(books, "returned-check")
    check = _created(_register(books, customer))
    settled = _settle(books, check, invoice, "before-return")
    settlement_path = f"{books.base}/settlements/receipt"
    reversals = f"{settlement_path}/{settled['id']}/reversals"
    draft = _created(
        books.manager.post(
            reversals,
            json={"document_date": _CLEAR_DATE, "reason": "Returned by issuer"},
            headers={"Idempotency-Key": "check-return"},
        )
    )
    url = f"{reversals}/{draft['id']}/post"
    approval = _approval(draft)
    original = _ok(books.manager.post(url, json=approval))
    assert _ok(books.manager.post(url, json=approval)) == original
    detail = _ok(books.manager.get(f"{books.base}/treasury/checks/{check['id']}"))
    assert detail["status"] == "returned"
    for day, expected in ((_SETTLEMENT_DATE, []), (_CLEAR_DATE, ["800"])):
        items = _ok(
            books.manager.get(
                f"{settlement_path}/open-items",
                params={
                    "as_of": day,
                    "counterparty_id": customer,
                },
            )
        )
        assert [item["open_irr"] for item in items] == expected
    replacement = _created(
        _register(
            books,
            customer,
            reference="REPLACEMENT-CHECK",
            replaces_check_id=check["id"],
        )
    )
    assert replacement["replaces_check_id"] == check["id"]
    due = _ok(
        books.manager.get(
            f"{books.base}/treasury/checks",
            params={
                "due_from": _CLEAR_DATE,
                "due_through": _CLEAR_DATE,
                "direction": "receipt",
            },
        )
    )
    assert {row["id"] for row in due} == {check["id"], replacement["id"]}


@pytest.mark.parametrize("account_type", [None, "savings", "deposit", "other"])
def test_checkbook_requires_a_current_account(
    sales_books: TradeDrafts, account_type: str | None,
) -> None:
    books = sales_books
    bank = _bank(books, account_type=account_type)
    url = f"{books.base}/treasury/checkbooks"
    response = books.manager.post(url, json={
        "bank_account_id": bank, "branch_id": books.north,
        "reference": "BOOK-01", "first_leaf": 101, "last_leaf": 110,
    })
    assert response.status_code == 422
    assert books.manager.get(url).json() == []


def test_outgoing_check_reserves_checkbook_leaf_and_debits_notes_on_clearance(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    post_zero_opening(books)
    bill, supplier = _posted_bill(books)
    bank = _bank(books)
    url = f"{books.base}/treasury/checkbooks"
    content = {
        "bank_account_id": bank,
        "branch_id": books.north,
        "reference": "BOOK-01",
        "first_leaf": 101,
        "last_leaf": 110,
    }
    book = _created(books.manager.post(url, json=content))
    assert books.manager.post(url, json={**content, "reference": "OVERLAP"}).status_code == 409
    fields = {
        "direction": "payment",
        "amount_irr": "250",
        "checkbook_id": book["id"],
        "leaf_number": 101,
    }
    check = _created(_register(books, supplier, **fields))
    assert _register(books, supplier, **fields, reference="DUPLICATE-LEAF").status_code == 409
    settled = _settle(books, check, bill, "check-payment")
    assert _entries(settled) == {("30101", "debit", "250"), ("30102", "credit", "250")}
    posted = _bank_stage(books, check, bank, "check_clearance", _CLEAR_DATE)
    assert _entries(posted) == {("30102", "debit", "250"), ("10103", "credit", "250")}
    spare = _created(
        _register(books, supplier, **{**fields, "leaf_number": 102}, reference="SPARE")
    )
    cancelled = _ok(
        books.manager.post(
            f"{books.base}/treasury/checks/{spare['id']}/cancel",
            json={"reason": "Unused leaf"},
        )
    )
    assert cancelled["status"] == "cancelled"
    register = f"{books.base}/exports/treasury/checks"
    export = books.manager.get(
        register, params={"direction": "payment", "due_through": check["due_date"]}
    )
    assert export.status_code == 200, export.text
    workbook = load_workbook(BytesIO(export.content), read_only=True)
    try:
        rows = list(workbook.worksheets[0].values)[1:]
    finally:
        workbook.close()
    assert {(row[0], row[6], row[10]) for row in rows} == {
        (check["id"], "250", "101"), (spare["id"], "250", "102")
    }
    export = books.manager.get(f"{books.base}/exports/treasury/checkbooks")
    assert export.status_code == 200, export.text
    workbook = load_workbook(BytesIO(export.content), read_only=True)
    try:
        [row] = list(workbook.worksheets[0].values)[1:]
    finally:
        workbook.close()
    assert row[:5] == ("BOOK-01", "101", "110", book["id"], bank)

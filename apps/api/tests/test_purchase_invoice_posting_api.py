"""Verify purchase invoice posting and clearing against exact posted receipt costs."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from tests import test_purchase_receipt_posting_api
from tests.test_purchase_receipt_posting_api import (
    _CLEARING_ACCOUNT,
    _INVENTORY_ACCOUNT,
    _approval,
    _assert_no_generic_correction,
    _layers,
    _ok,
    _preparation,
    _receipt,
    _trial,
)
from tests.test_trade_documents_api import TradeDrafts, _created, _document, _line, _reject, _submit

if TYPE_CHECKING:
    from didban.persistence.purchase_invoice_models import (
        PurchaseInvoiceAllocation,
        PurchaseInvoicePayable,
    )

admin = test_purchase_receipt_posting_api.admin
drafts = test_purchase_receipt_posting_api.drafts
books = test_purchase_receipt_posting_api.books

_NEW_CLEARING_ACCOUNT = "30104"
_PAYABLE_ACCOUNT = "30101"
_DUE_DATE = "2027-01-14"


def _post_receipt(books: TradeDrafts, key: str, quantity: str, cost_irr: str) -> dict:
    path, receipt = _receipt(books, key, (books.order_lines[0], quantity))
    draft = _ok(books.manager.put(path, json=_preparation(receipt, cost_irr)))
    _ok(books.manager.post(f"{path}/post", json=_approval(draft)))
    return receipt


def _invoice(
    books: TradeDrafts,
    key: str,
    quantity: str,
    *matches: tuple[dict, str],
    price: str = "200",
    day: str = "2026-12-14",
) -> tuple[str, dict]:
    invoices = f"{books.documents}/invoice"
    line = _line(
        books.order_lines[0],
        quantity,
        *((receipt["lines"][0]["id"], allocated) for receipt, allocated in matches),
        price=price,
    )
    document = {**_document(books.warehouse, line), "document_date": day}
    invoice = _created(_submit(books.manager, invoices, document, key))
    return f"{invoices}/{invoice['id']}/posting", invoice


def _invoice_evidence(reference: str, *, due_date: str | None = None) -> dict:
    return {
        "version": None,
        "invoice_reference": reference,
        "no_vat_confirmed": True,
        "vat_basis": "Reviewed supplier invoice and supporting no-VAT evidence for this test case",
        "due_date": due_date,
    }


def _remap_clearing_account(books: TradeDrafts) -> None:
    chart = f"{books.base}/chart-of-accounts"
    response = books.manager.get(f"{chart}/accounts")
    assert response.status_code == 200, response.text
    parent = next(account["id"] for account in response.json() if account["code"] == "301")
    account = _created(
        books.manager.post(
            f"{chart}/accounts",
            json={
                "code": _NEW_CLEARING_ACCOUNT,
                "parent_id": parent,
                "level": "subsidiary",
                "normal_balance": "credit",
                "title": "Goods received not invoiced from December",
            },
        )
    )
    _ok(
        books.manager.put(
            f"{chart}/roles/goods_received_not_invoiced",
            json={"account_id": account["id"], "version": 1},
        )
    )


def _stored_effects(
    books: TradeDrafts,
) -> tuple[list[PurchaseInvoicePayable], list[PurchaseInvoiceAllocation]]:
    from didban.persistence.database import transaction
    from didban.persistence.purchase_invoice_models import (
        PurchaseInvoiceAllocation,
        PurchaseInvoicePayable,
    )

    with transaction(UUID(books.company)) as session:
        return (
            list(session.scalars(select(PurchaseInvoicePayable))),
            list(session.scalars(select(PurchaseInvoiceAllocation))),
        )


def test_invoice_reconciles_partial_matches_to_historical_clearing_accounts_once(
    books: TradeDrafts,
) -> None:
    manager = books.manager
    first = _post_receipt(books, "before-remap", "1.25", "250")
    _remap_clearing_account(books)
    second = _post_receipt(books, "after-remap", "2", "400")
    path, invoice = _invoice(books, "bill", "1.25", (first, "0.5"), (second, "0.75"))
    evidence = _invoice_evidence("SUP-204", due_date=_DUE_DATE)
    unconfirmed = manager.put(path, json={**evidence, "no_vat_confirmed": False})
    _reject(unconfirmed, "no_vat_confirmed")
    prepared = _ok(manager.put(path, json=evidence))
    duplicate_path, _ = _invoice(books, "double-entry", "0.5", (first, "0.5"))
    duplicate = _ok(manager.put(duplicate_path, json=_invoice_evidence("  sup-۲۰۴  ")))
    generic = f"{books.base}/journals/{prepared['journal_id']}"
    assert manager.post(f"{generic}/post", json=_approval(prepared)).status_code == 409
    assert _stored_effects(books) == ([], [])
    posted = _ok(manager.post(f"{path}/post", json=_approval(prepared)))
    assert posted["status"] == "posted"
    assert posted["invoice_id"] == invoice["id"]
    assert posted["payable_irr"] == posted["outstanding_irr"] == "250"
    assert posted["due_date"] == _DUE_DATE
    assert _ok(manager.post(f"{path}/post", json=_approval(prepared))) == posted
    assert _ok(manager.get(path)) == posted
    _assert_no_generic_correction(manager, generic)
    (line,) = posted["lines"]
    assert line["invoice_line_id"] == invoice["lines"][0]["id"]
    assert (line["quantity"], line["net_irr"]) == ("1.25", "250")
    assert {
        (match["receipt_id"], match["receipt_line_id"], match["quantity"], match["cleared_irr"])
        for match in line["matches"]
    } == {
        (first["id"], first["lines"][0]["id"], "0.5", "100"),
        (second["id"], second["lines"][0]["id"], "0.75", "150"),
    }
    rejected = manager.post(f"{duplicate_path}/post", json=_approval(duplicate))
    _reject(rejected, "invoice_reference", status=409)
    assert _ok(manager.get(f"{books.base}/journals/{duplicate['journal_id']}"))["status"] == "draft"
    assert _trial(books) == {
        _INVENTORY_ACCOUNT: ("650", "0"),
        _CLEARING_ACCOUNT: ("0", "150"),
        _NEW_CLEARING_ACCOUNT: ("0", "250"),
        _PAYABLE_ACCOUNT: ("0", "250"),
    }
    payables, allocations = _stored_effects(books)
    (payable,) = payables
    assert payable.invoice_id == UUID(invoice["id"])
    assert payable.journal_id == UUID(posted["journal_id"])
    assert payable.invoice_reference == "SUP-204"
    assert payable.due_date == date.fromisoformat(_DUE_DATE)
    assert payable.amount_irr == Decimal("250")
    assert {row.receipt_line_id: (row.quantity, row.cleared_irr) for row in allocations} == {
        UUID(first["lines"][0]["id"]): (Decimal("0.5"), Decimal("100")),
        UUID(second["lines"][0]["id"]): (Decimal("0.75"), Decimal("150")),
    }
    assert len(_layers(books)) == 2


def test_invoice_rejects_unposted_incomplete_and_inconsistent_receipt_allocations(
    books: TradeDrafts,
) -> None:
    _, unposted = _receipt(books, "unposted-movement", (books.order_lines[0], "1"))
    agreed = _post_receipt(books, "agreed-cost", "1.5", "300")
    variance = _post_receipt(books, "different-cost", "1.5", "303")
    fractional = _post_receipt(books, "fractional-cost-share", "0.006", "1")
    opposite = _post_receipt(books, "opposite-variance", "1.5", "297")

    cases = (
        ("unposted", "0.5", unposted, "0.5", "200", "lines.0.matches.0.document_line_id"),
        ("incomplete", "0.5", agreed, "0.25", "200", "lines.0.quantity"),
        ("order-price", "0.25", agreed, "0.25", "201", "lines.0.unit_price_irr"),
        ("receipt-cost", "0.5", variance, "0.5", "200", "lines.0.unit_price_irr"),
        ("fractional", "0.001", fractional, "0.001", "200", "lines.0.matches.0.quantity"),
    )
    for key, quantity, receipt, matched, price, field in cases:
        path, _ = _invoice(books, key, quantity, (receipt, matched), price=price)
        _reject(books.manager.put(path, json=_invoice_evidence(key)), field)

    # The 101 and 99 rial shares sum to 200 but each differs from the ordered rate.
    path, _ = _invoice(books, "netted-variances", "1", (variance, "0.5"), (opposite, "0.5"))
    _reject(books.manager.put(path, json=_invoice_evidence("netted")), "lines.0.unit_price_irr")

    assert _stored_effects(books) == ([], [])
    assert _trial(books) == {_INVENTORY_ACCOUNT: ("901", "0"), _CLEARING_ACCOUNT: ("0", "901")}
    journals = books.manager.get(f"{books.base}/journals")
    assert journals.status_code == 200, journals.text
    assert len(journals.json()) == 4


def test_database_rolls_back_invoice_journal_without_its_payable_and_allocations(
    books: TradeDrafts,
) -> None:
    from didban.access import service
    from didban.http.security import SESSION_COOKIE
    from didban.ledger import journals
    from didban.persistence.database import transaction

    receipt = _post_receipt(books, "atomic-invoice-receipt", "1.25", "250")
    path, invoice = _invoice(books, "atomic-invoice", "1", (receipt, "1"))
    prepared = _ok(books.manager.put(path, json=_invoice_evidence("ATOMIC-201")))
    company_id = UUID(books.company)
    with (
        pytest.raises(IntegrityError, match="requires its payable and receipt allocations"),
        transaction(company_id) as session,
    ):
        actor = service.resolve_session(session, books.manager.cookies.get(SESSION_COOKIE))
        assert actor is not None
        access = service.load_access(session, actor, company_id)
        journals.post(
            session,
            access,
            journal_id=UUID(prepared["journal_id"]),
            version=prepared["version"],
            approved_digest=prepared["digest"],
            purchase_invoice_id=UUID(invoice["id"]),
        )
    assert _trial(books) == {_INVENTORY_ACCOUNT: ("250", "0"), _CLEARING_ACCOUNT: ("0", "250")}
    assert _stored_effects(books) == ([], [])
    assert _ok(books.manager.get(path))["status"] == "draft"

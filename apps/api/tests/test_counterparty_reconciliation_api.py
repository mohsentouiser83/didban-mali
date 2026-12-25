"""Reconcile trade control activity against posted invoice and settlement evidence."""

import pytest

from tests import test_settlements_api as settlements
from tests.journal_helpers import post_zero_opening
from tests.test_purchase_receipt_posting_api import _approval, _ok
from tests.test_trade_documents_api import TradeDrafts, _created, _submit

admin = settlements.admin
drafts = settlements.drafts
books = settlements.books
sales_books = settlements.sales_books

_REVERSAL_DATE = "2026-12-21"


@pytest.mark.parametrize(
    ("direction", "initial", "control_code", "normal_side", "opposite_side"),
    [
        ("receipt", 800, "10301", "debit", "credit"),
        ("payment", 250, "30101", "credit", "debit"),
    ],
)
def test_trade_balances_reconcile_and_show_ledger_only_postings(
    sales_books: TradeDrafts,
    direction: str,
    initial: int,
    control_code: str,
    normal_side: str,
    opposite_side: str,
) -> None:
    post_zero_opening(sales_books)
    books = sales_books
    manager = books.manager
    if direction == "receipt":
        invoice, party = settlements._posted_invoice(books, "reconciliation-sale")
    else:
        invoice, party = settlements._posted_bill(books)
    cash = settlements._cash_box(books)
    amount = "120"
    created = _created(
        settlements._receipt(
            manager, books, "trade-reconciliation", party, cash, amount, direction=direction
        )
    )
    draft = _ok(settlements._prepare(books, created, (invoice, "100"), direction=direction))
    base = f"{books.base}/settlements/{direction}/{created['id']}"
    _ok(manager.post(f"{base}/posting/post", json=_approval(draft)))
    reconciliation = f"{books.base}/reconciliation/counterparty-ledger/{direction}"

    def report(day: str) -> dict:
        return _ok(
            manager.get(reconciliation, params={"through_date": day, "counterparty_id": party})
        )

    before = report("2026-12-19")
    assert before["subledger_irr"] == before["ledger_irr"] == str(initial)
    settled = report(settlements._SETTLEMENT_DATE)
    assert settled["subledger_irr"] == settled["ledger_irr"] == str(initial - 100)
    assert settled["status"] == "matched"
    assert settled["differences"] == []

    root = f"{base}/reversals"
    reversal = _created(
        _submit(
            manager,
            root,
            {"document_date": _REVERSAL_DATE, "reason": "Correct cash voucher"},
            "trade-reconciliation-reversal",
        )
    )
    _ok(manager.post(f"{root}/{reversal['id']}/post", json=_approval(reversal)))
    assert report(settlements._SETTLEMENT_DATE) == settled
    restored = report(_REVERSAL_DATE)
    assert restored["subledger_irr"] == restored["ledger_irr"] == str(initial)

    accounts = {
        row["code"]: row["id"]
        for row in _ok(manager.get(f"{books.base}/chart-of-accounts/accounts"))
    }
    manual = _created(
        manager.post(
            f"{books.base}/journals",
            json={
                "request_key": "unlinked-counterparty-entry",
                "kind": "manual",
                "document_date": _REVERSAL_DATE,
                "branch_id": books.north,
                "description": "Unlinked trade control posting",
                "lines": [
                    {
                        "account_id": accounts[control_code],
                        "side": normal_side,
                        "amount": "7",
                        "unit": "rial",
                        "detail1_id": party,
                    },
                    {
                        "account_id": accounts["50402"],
                        "side": opposite_side,
                        "amount": "7",
                        "unit": "rial",
                    },
                ],
            },
        )
    )
    _ok(manager.post(f"{books.base}/journals/{manual['id']}/post", json=_approval(manual)))

    difference = report(_REVERSAL_DATE)
    assert difference["status"] == "differences"
    assert (
        difference["subledger_irr"],
        difference["ledger_irr"],
        difference["difference_irr"],
    ) == (
        str(initial),
        str(initial + 7),
        "-7",
    )
    (row,) = difference["differences"]
    assert row["journal_id"] == manual["id"]
    assert row["source_document_ids"] == []
    assert row["counterparty_id"] == party

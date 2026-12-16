"""Verify approved cash evidence, incomplete forecasts, and same-basis comparisons."""

from __future__ import annotations

from tests import test_settlements_api as settlements
from tests.test_purchase_receipt_posting_api import _approval, _ok
from tests.test_sales_dispatch_posting_api import _sale_order
from tests.test_sales_invoice_posting_api import _invoice, _post_delivery, _review, _stock
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit

admin = settlements.admin
drafts = settlements.drafts
books = settlements.books
sales_books = settlements.sales_books

_CUTOFF = "2026-12-15"
_DUE = "2026-12-17"


def _cash_journal(
    books: TradeDrafts, account_id: str, amount: str, key: str, *, day: str = _CUTOFF
) -> None:
    accounts = {
        row["code"]: row["id"]
        for row in _ok(books.manager.get(f"{books.base}/chart-of-accounts/accounts"))
    }
    draft = _created(
        books.manager.post(
            f"{books.base}/journals",
            json={
                "request_key": key,
                "kind": "manual",
                "document_date": day,
                "branch_id": books.north,
                "description": key,
                "lines": [
                    {
                        "account_id": accounts["10101"],
                        "side": "debit",
                        "amount": amount,
                        "unit": "rial",
                        "detail1_id": account_id,
                    },
                    {
                        "account_id": accounts["50402"],
                        "side": "credit",
                        "amount": amount,
                        "unit": "rial",
                    },
                ],
            },
        )
    )
    _ok(books.manager.post(f"{books.base}/journals/{draft['id']}/post", json=_approval(draft)))


def _verification(version: int, amount: str, restricted: str) -> dict:
    return {
        "balance_date": _CUTOFF,
        "version": version,
        "balance_irr": amount,
        "restricted_irr": restricted,
        "evidence": "Approved signed till count",
    }


def test_verification_requires_exact_ledger_and_is_rechecked_after_a_backdated_entry(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    box_id = settlements._cash_box(books)
    _cash_journal(books, box_id, "450", "fund liquidity test cash")
    root = f"{books.base}/liquidity"
    verifier = f"{root}/balances/{box_id}/verify"
    params = {"as_of": _CUTOFF}
    position = _ok(manager.get(f"{root}/balances", params=params))
    assert position["usable_irr"] is None
    assert position["accounts"][0]["status"] == "missing_verification"
    _reject(manager.post(verifier, json=_verification(0, "449", "50")), "balance_irr")
    saved = _created(manager.post(verifier, json=_verification(0, "450", "50")))
    assert saved["version"] == 1
    _reject(manager.post(verifier, json=_verification(0, "450", "50")), "version", status=409)
    position = _ok(manager.get(f"{root}/balances", params=params))
    assert (position["cash_irr"], position["restricted_irr"], position["usable_irr"]) == (
        "450",
        "50",
        "400",
    )
    assert position["accounts"][0]["verification"] == saved
    _cash_journal(books, box_id, "20", "late-financial-entry")
    changed = _ok(manager.get(f"{root}/balances", params=params))
    assert changed["usable_irr"] is None
    assert changed["accounts"][0]["status"] == "ledger_changed"
    corrected = _created(manager.post(verifier, json=_verification(1, "470", "50")))
    assert corrected["version"] == 2
    assert _ok(manager.get(f"{root}/balances", params=params))["usable_irr"] == "420"


def test_cash_rolls_a_confirmed_count_forward_using_posted_movements(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    box_id = settlements._cash_box(books)
    prior = "2026-12-14"
    _cash_journal(books, box_id, "400", "prior cash balance", day=prior)
    root = f"{books.base}/liquidity/balances"
    _created(
        manager.post(
            f"{root}/{box_id}/verify",
            json={**_verification(0, "400", "40"), "balance_date": prior},
        )
    )
    _cash_journal(books, box_id, "50", "daily cash movement")
    current = _ok(manager.get(root, params={"as_of": _CUTOFF}))
    assert current["usable_irr"] == "410"
    (account,) = current["accounts"]
    assert account["current_balance_irr"] == "450"
    assert account["verification"]["balance_date"] == prior
    assert account["status"] == "derived_from_verification"


def test_forecast_does_not_invent_dates_and_compares_floor_and_negative_cash_separately(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    invoice, _ = settlements._posted_bill(books)
    box_id = settlements._cash_box(books)
    _cash_journal(books, box_id, "450", "fund forecast")
    root = f"{books.base}/liquidity"
    verifier = f"{root}/balances/{box_id}/verify"
    _created(manager.post(verifier, json=_verification(0, "450", "50")))
    assert _ok(manager.get(f"{root}/operating-floor")) == {"version": 0, "floor_irr": None}
    assert _ok(manager.put(f"{root}/operating-floor", json={"version": 0, "floor_irr": "300"})) == {
        "version": 1,
        "floor_irr": "300",
    }
    _reject(
        manager.put(f"{root}/operating-floor", json={"version": 0, "floor_irr": "280"}),
        "version",
        status=409,
    )
    base = _ok(manager.get(f"{root}/forecast", params={"as_of": _CUTOFF}))
    assert base["opening"]["usable_irr"] == "400"
    assert len(base["baseline"]["days"]) == 30
    assert base["baseline"]["days"][0]["day"] == "2026-12-16"
    assert base["baseline"]["closing_irr"] is None
    assert base["baseline"]["unknown_drivers"][0]["missing"] == "missing_due_date"

    body = {
        "as_of": _CUTOFF,
        "scenarios": [
            {
                "name": "Supplier confirms payment date",
                "changes": [
                    {"kind": "supplier_invoice", "source_id": invoice, "expected_date": _DUE}
                ],
            }
        ],
    }
    comparison = _ok(manager.post(f"{root}/forecast/compare", json=body))
    assert comparison["baseline"] == base["baseline"]
    scenario = comparison["scenarios"][0]["projection"]
    assert scenario["first_floor_shortfall"] == {"day": _DUE, "amount_irr": "150"}
    assert scenario["first_negative_cash"] is None
    assert scenario["lowest_balance"] == {"day": _DUE, "amount_irr": "150"}
    assert scenario["days"][1]["drivers"][0]["source_id"] == invoice
    assert scenario["days"][1]["known_outflow_irr"] == "250"

    _created(manager.post(verifier, json=_verification(1, "450", "300")))
    restricted = _ok(manager.post(f"{root}/forecast/compare", json=body))["scenarios"][0][
        "projection"
    ]
    assert restricted["first_floor_shortfall"] == {"day": "2026-12-16", "amount_irr": "150"}
    assert restricted["first_negative_cash"] == {"day": _DUE, "amount_irr": "100"}
    assert restricted["lowest_balance"] == {"day": _DUE, "amount_irr": "-100"}


def _sale_invoice(books, documents, line, key, due) -> str:
    day = "2026-12-14"
    _, movement = _post_delivery(books, documents, line, "1", key, day=day)
    path, invoice = _invoice(books, documents, line, key, "1", (movement, "1"), day=day)
    reviewed = _ok(books.manager.put(path, json={**_review(key), "due_date": due}))
    _ok(books.manager.post(f"{path}/post", json=_approval(reviewed)))
    return invoice["id"]


def _posted_receipt(books, party, instrument, invoice, key, day, value, *, kind="cash_box"):
    path = f"{books.base}/settlements/receipt"
    created = _created(
        _submit(
            books.manager,
            path,
            {
                "settlement_date": day,
                "branch_id": books.north,
                "counterparty_id": party,
                "instrument_kind": kind,
                "instrument_id": instrument,
                "amount_irr": value,
                "reference": key,
            },
            key,
        )
    )
    prepared = _ok(settlements._prepare(books, created, (invoice, value)))
    _ok(books.manager.post(f"{path}/{created['id']}/posting/post", json=_approval(prepared)))


def test_collection_forecast_uses_weighted_independent_receipts_and_counts_check_once(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    _stock(books, "2", "200")
    documents, order_line, customer = _sale_order(books, "forecast-receipts", "2")
    old = _sale_invoice(books, documents, order_line, "prior-invoice", "2026-12-14")
    future = _sale_invoice(books, documents, order_line, "open-invoice", "2026-12-20")
    cash = settlements._cash_box(books)
    _posted_receipt(books, customer, cash, old, "prior-1", "2026-12-14", "300")
    _posted_receipt(books, customer, cash, old, "prior-2", _CUTOFF, "50")
    root = f"{books.base}/liquidity/forecast"
    scoped = {"as_of": _CUTOFF}
    two = _ok(manager.get(root, params=scoped))["baseline"]
    unresolved = next(row for row in two["unknown_drivers"] if row["source_id"] == future)
    assert unresolved["missing"] == "insufficient_receipt_history"

    _posted_receipt(books, customer, cash, old, "prior-3", _CUTOFF, "50")
    check = _created(
        _submit(
            manager,
            f"{books.base}/treasury/checks",
            {
                "direction": "receipt",
                "branch_id": books.north,
                "counterparty_id": customer,
                "reference": "forecast cheque",
                "evidence": "Approved instrument",
                "instrument_date": _CUTOFF,
                "due_date": "2026-12-18",
                "amount_irr": "200",
            },
            "forecast-check",
        )
    )
    _posted_receipt(books, customer, check["id"], future, "check", _CUTOFF, "200", kind="check")
    _posted_receipt(books, customer, cash, future, "future-cash", "2026-12-16", "50")

    result = _ok(manager.get(root, params=scoped))["baseline"]
    assert result["unknown_drivers"] == []
    assert result["closing_irr"] is None
    assert sum(int(day["known_inflow_irr"]) for day in result["days"]) == 400
    check_day = next(day for day in result["days"] if day["day"] == "2026-12-18")
    assert check_day["drivers"][0]["kind"] == "incoming_check"
    invoice_day = next(day for day in result["days"] if day["day"] == "2026-12-20")
    invoice = invoice_day["drivers"][0]
    assert (
        invoice["source_id"],
        invoice["amount_irr"],
        invoice["receipt_count"],
        invoice["lag_days"],
    ) == (
        future,
        "200",
        3,
        0,
    )

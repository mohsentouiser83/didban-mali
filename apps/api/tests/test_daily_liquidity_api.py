"""Verify approved cash evidence, incomplete forecasts, and same-basis comparisons."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from didban.treasury import forecast_history
from tests import test_settlements_api as settlements
from tests.access_helpers import change_access
from tests.test_purchase_receipt_posting_api import _approval, _ok
from tests.test_sales_dispatch_posting_api import _sale_order
from tests.test_sales_invoice_posting_api import _invoice, _post_delivery, _review, _stock
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit

pytestmark = pytest.mark.usefixtures("opened_ledger")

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


def test_saved_forecast_compares_cash_against_the_frozen_instrument_scope(
    sales_books: TradeDrafts,
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setattr(forecast_history, "_today", lambda: date(2026, 12, 17))
    books = sales_books
    client = books.manager
    box = settlements._cash_box(books)
    root = f"{books.base}/liquidity"
    _cash_journal(books, box, "450", "cash before saved forecast")
    _created(client.post(f"{root}/balances/{box}/verify", json=_verification(0, "450", "50")))
    snapshot = _created(
        _submit(
            client,
            f"{root}/forecast/snapshots",
            {
                "as_of": _CUTOFF,
            },
            "freeze-forecast",
        )
    )
    assert snapshot["opening_irr"] == "400"
    _cash_journal(books, box, "25", "unexpected cash after forecast", day="2026-12-16")
    assert (
        _created(
            _submit(
                client,
                f"{root}/forecast/snapshots",
                {
                    "as_of": _CUTOFF,
                },
                "freeze-forecast",
            )
        )
        == snapshot
    )
    result = _ok(
        client.get(
            f"{root}/forecast/snapshots/{snapshot['id']}/actuals",
            params={"through": "2026-12-16"},
        )
    )
    assert result["forecast"] == snapshot
    [day] = result["days"]
    assert (day["projected_closing_irr"], day["actual_closing_irr"]) == ("400", "425")
    assert (day["actual_change_irr"], day["closing_variance_irr"]) == ("25", "25")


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
    explanation = _ok(
        manager.get(
            f"{books.base}/financial-review/explanations/cash",
            params={"as_of": _CUTOFF},
        )
    )
    facts = {row["key"]: row for row in explanation["facts"]}
    assert explanation["status"] == "limited"
    assert facts["usable_cash"]["amount_irr"] == "400"
    assert facts["projected_close"]["amount_irr"] is None
    assert facts["supplier_invoice"]["source_id"] == invoice
    assert facts["supplier_invoice"]["reason"] == "missing_due_date"
    buying = _ok(
        manager.get(
            f"{books.base}/financial-review/explanations/purchasing",
            params={"as_of": _CUTOFF},
        )
    )
    assert {row["key"]: row["amount_irr"] for row in buying["facts"]}["undated_total"] == "250"
    due_date_finding = _ok(
        manager.get(
            f"{books.base}/financial-review/readiness",
            params={"as_of": _CUTOFF},
        )
    )
    [item] = [row for row in due_date_finding["findings"] if row["source_id"] == invoice]
    assert [row["invoice_id"] for row in _ok(manager.get(item["source_path"]))] == [invoice]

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


def test_explanation_links_floor_and_negative_cash_to_posted_obligation(
    admin: TestClient,
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    invoice, _ = settlements._posted_bill(books, due_date=_DUE)
    box_id = settlements._cash_box(books)
    _cash_journal(books, box_id, "450", "fund cash explanation")
    root = f"{books.base}/liquidity"
    _created(
        manager.post(
            f"{root}/balances/{box_id}/verify",
            json=_verification(0, "450", "300"),
        )
    )
    _ok(manager.put(f"{root}/operating-floor", json={"version": 0, "floor_irr": "140"}))
    path = f"{books.base}/financial-review/explanations/cash"
    params = {"as_of": _CUTOFF}
    journals = _ok(manager.get(f"{books.base}/journals"))
    answer = _ok(manager.get(path, params=params))
    assert answer == _ok(
        manager.get(path, params={**params, "source_version": answer["source_version"]})
    )
    facts = {row["key"]: row for row in answer["facts"]}
    assert (facts["floor_shortfall"]["day"], facts["floor_shortfall"]["amount_irr"]) == (
        _DUE,
        "240",
    )
    assert (facts["negative_cash"]["day"], facts["negative_cash"]["amount_irr"]) == (_DUE, "100")
    assert facts["lowest_balance"]["amount_irr"] == "-100"
    assert facts["supplier_invoice"]["source_id"] == invoice
    assert facts["supplier_invoice"]["amount_irr"] == "250"
    assert _ok(manager.get(facts["supplier_invoice"]["source_path"]))["baseline"][
        "lowest_balance"
    ] == {
        "day": _DUE,
        "amount_irr": "-100",
    }
    assert journals == _ok(manager.get(f"{books.base}/journals"))
    [member] = [
        row
        for row in _ok(admin.get(f"{books.base}/members"))
        if "مدیر مالی" in row["profile_names"]
    ]
    work = f"{books.base}/finance-work"
    case = _created(
        manager.post(
            work,
            json={
                "request_key": "follow-cash-shortfall",
                "owner_membership_id": member["membership_id"],
                "due_on": _DUE,
                "note": "Check the supplier schedule",
                "source": {"kind": "negative_cash", "as_of": _CUTOFF},
            },
        )
    )
    assert case["evidence"]["expected_irr"] == "100"
    history = f"{work}/{case['id']}/history"
    assert _ok(manager.get(history))[0]["status"] == "open"
    permissions = f"{books.base}/members/{member['membership_id']}/permissions"
    _ok(
        change_access(
            admin,
            f"{permissions}/purchasing/view",
            json={"version": member["version"], "effect": "deny"},
        )
    )
    assert manager.get(history).status_code == 403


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
    collections = _ok(
        manager.get(
            f"{books.base}/financial-review/explanations/collections",
            params=scoped,
        )
    )
    amounts = {row["key"]: row["amount_irr"] for row in collections["facts"]}
    assert amounts["open_total"] == "450"
    assert amounts["overdue_total"] == "50"
    [overdue] = [row for row in collections["facts"] if row["key"] == "invoice_to_review"]
    assert overdue["source_id"] == old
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

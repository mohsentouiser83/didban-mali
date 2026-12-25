"""Supplier advance applications reconcile the posted source, payable, and history."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from tests import test_settlements_api as settlements
from tests.journal_helpers import post_zero_opening
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit

admin = settlements.admin
drafts = settlements.drafts
books = settlements.books


def _pay_advance(
    books: TradeDrafts,
    order: str,
    supplier: str,
    cash: str,
    *,
    day: str = "2026-12-13",
) -> str:
    root = f"{books.base}/settlements/payment"
    body = {
        "settlement_date": day,
        "purchase_order_id": order,
        "branch_id": books.north,
        "counterparty_id": supplier,
        "instrument_kind": "cash_box",
        "instrument_id": cash,
        "amount_irr": "180",
        "reference": "Advance linked to the supplier order",
    }
    settlement = _created(_submit(books.manager, root, body, "supplier-advance"))
    assert _created(_submit(books.manager, root, body, "supplier-advance")) == settlement
    draft = _ok(settlements._prepare(books, settlement, direction="payment"))
    path = f"{root}/{settlement['id']}"
    posted = _ok(books.manager.post(f"{path}/posting/post", json=_approval(draft)))
    assert posted["purchase_order_id"] == order
    assert posted["remaining_advance_irr"] == "180"
    return path


def _application(invoice: str, amount: str = "120", day: str = "2026-12-20") -> dict:
    return {
        "invoice_id": invoice,
        "document_date": day,
        "amount_irr": amount,
        "evidence": "Reconcile prepaid amount to the supplier invoice",
    }


def _outstanding(books: TradeDrafts, day: str) -> str:
    [item] = _ok(
        books.manager.get(
            f"{books.base}/settlements/payment/open-items",
            params={"as_of": day},
        )
    )
    return item["open_irr"]


def test_advance_can_be_applied_once_without_another_cash_movement(books: TradeDrafts) -> None:
    post_zero_opening(books)
    manager = books.manager
    order = _ok(manager.get(books.documents.removesuffix("/documents")))
    cash = settlements._cash_box(books)
    payment = _pay_advance(books, order["id"], order["counterparty_id"], cash)
    invoice, supplier = settlements._posted_bill(books)
    root = f"{payment}/advance-applications"
    body = _application(invoice)
    first, competing = (
        _created(_submit(manager, root, body, key)) for key in ("first", "competing")
    )
    assert _created(_submit(manager, root, body, "first")) == first
    assert _ok(manager.get(f"{root}/{first['id']}")) == first
    generic = f"{books.base}/journals/{first['journal']['id']}/post"
    assert manager.post(generic, json=_approval(first["journal"])).status_code == 409
    assert _outstanding(books, "2026-12-20") == "250"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(manager.post, f"{root}/{row['id']}/post", json=_approval(row["journal"]))
            for row in (first, competing)
        ]
        results = [future.result() for future in futures]
    assert sorted(result.status_code for result in results) == [200, 422]
    winner = next(result.json() for result in results if result.status_code == 200)
    assert (
        _ok(manager.post(f"{root}/{winner['id']}/post", json=_approval(winner["journal"])))
        == winner
    )
    assert _ok(manager.get(payment))["remaining_advance_irr"] == "60"
    assert _outstanding(books, "2026-12-19") == "250"
    assert _outstanding(books, "2026-12-20") == "130"

    last = _created(_submit(manager, root, _application(invoice, "60", "2026-12-21"), "last"))
    _ok(manager.post(f"{root}/{last['id']}/post", json=_approval(last["journal"])))
    assert _ok(manager.get(root, params={"limit": 1}))[0]["id"] == last["id"]
    assert _outstanding(books, "2026-12-21") == "70"
    assert _ok(manager.get(payment))["remaining_advance_irr"] == "0"
    _reject(
        _submit(manager, root, _application(invoice, "1", "2026-12-21"), "excess"), "amount_irr"
    )
    blocked = _submit(
        manager,
        f"{payment}/reversals",
        {"document_date": "2026-12-22", "reason": "Attempt to reverse consumed advance"},
        "applied-payment-reversal",
    )
    assert blocked.status_code == 409

    trial = _trial(books)
    assert trial[settlements._CASH_ACCOUNT] == ("0", "180")
    assert trial[settlements._PAYABLE_ACCOUNT] == ("0", "70")
    assert trial.get(settlements._SUPPLIER_ADVANCE_ACCOUNT, ("0", "0")) == ("0", "0")
    reconciled = _ok(manager.get(
        f"{books.base}/reconciliation/counterparty-ledger/payment",
        params={"through_date": "2026-12-21", "counterparty_id": supplier},
    ))
    assert reconciled["subledger_irr"] == reconciled["ledger_irr"] == "70"
    assert reconciled["status"] == "matched"
    further = _created(
        settlements._receipt(
            manager,
            books,
            "overpay-after-advance",
            supplier,
            cash,
            "71",
            direction="payment",
        )
    )
    _reject(
        settlements._prepare(books, further, (invoice, "71"), direction="payment"),
        "allocations.0.amount_irr",
    )


def test_order_link_cannot_be_applied_to_another_order_of_the_same_supplier(
    books: TradeDrafts,
) -> None:
    post_zero_opening(books)
    manager = books.manager
    original = _ok(manager.get(books.documents.removesuffix("/documents")))
    invoice, supplier = settlements._posted_bill(books)
    cash = settlements._cash_box(books)
    orders = f"{books.base}/trade/purchase/orders"
    other = _created(
        _submit(
            manager,
            orders,
            {
                "order_date": "2026-12-13",
                "branch_id": books.north,
                "counterparty_id": supplier,
                "lines": [
                    {
                        "item_id": original["lines"][0]["item_id"],
                        "quantity": "1",
                        "unit_price_irr": "200",
                    }
                ],
            },
            "other-order",
        )
    )
    payment = _pay_advance(books, other["id"], supplier, cash)
    _reject(
        _submit(manager, f"{payment}/advance-applications", _application(invoice), "wrong-order"),
        "invoice_id",
    )
    assert _ok(manager.get(payment))["remaining_advance_irr"] == "180"

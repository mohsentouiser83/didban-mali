"""Verify realized exchange differences against posted foreign invoice balances."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from tests import test_settlements_api
from tests.test_periods_api import _close_months
from tests.test_purchase_invoice_posting_api import _invoice_evidence, _post_receipt
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_sales_dispatch_posting_api import _DISPATCH_DATE, _sale_order
from tests.test_sales_dispatch_posting_api import _receipt as _receipt_with_date
from tests.test_sales_invoice_posting_api import _post_delivery, _review, _stock
from tests.test_trade_documents_api import TradeDrafts, _created, _document, _line, _reject, _submit

pytestmark = pytest.mark.usefixtures("opened_ledger")

admin = test_settlements_api.admin
drafts = test_settlements_api.drafts
books = test_settlements_api.books
sales_books = test_settlements_api.sales_books

_RATE_SOURCE = "corporate rates"
_TARGET_DATE = "2026-12-20"
_PRIOR_DATE = "2026-12-19"


def _rate(books: TradeDrafts, day: str, amount: str) -> dict:
    return _created(books.manager.post(
        f"{books.base}/fx-rates/USD",
        json={
            "effective_date": day,
            "rate_irr": amount,
            "source": _RATE_SOURCE,
            "source_evidence": "test rate sheet",
        },
    ))


def _confirm(books: TradeDrafts, target_date: str, rate_date: str) -> None:
    _ok(books.manager.post(
        f"{books.base}/fx-rates/USD/confirm",
        json={
            "target_date": target_date,
            "rate_effective_date": rate_date,
            "rate_version": 1,
            "source": _RATE_SOURCE,
            "evidence": "verified quoted rate",
            "reason": "No rate for the document date",
        },
    ))


def _assert_reconciled_carrying_balance(
    books: TradeDrafts, direction: str, party: str, carrying: str
) -> None:
    report = _ok(books.manager.get(
        f"{books.base}/reconciliation/counterparty-ledger/{direction}",
        params={"through_date": _TARGET_DATE, "counterparty_id": party},
    ))
    assert report["subledger_irr"] == report["ledger_irr"] == carrying
    assert report["status"] == "matched"


def _posted_foreign_invoice(
    books: TradeDrafts, direction: str, *, invoice_day: str | None = None,
    discount: bool = False, sale_order: tuple[str, str, str] | None = None,
    receipt_day: str | None = None,
) -> tuple[str, str, str]:
    if direction == "receipt":
        _stock(books, "4", "800")
        documents, source_line, party = sale_order or _sale_order(books, "fx-sale", "2")
        _, movement = _post_delivery(
            books, documents, source_line, "2", "fx-dispatch", day=_DISPATCH_DATE
        )
        day = invoice_day or "2026-12-17"
        rate_day, rate = (date.fromisoformat(day) - timedelta(days=1)).isoformat(), "400"
        review = _review("FX-SALE")
        matches = [(movement["lines"][0]["id"], "2")]
    else:
        documents = books.documents
        source_line = books.order_lines[0]
        party = _ok(books.manager.get(documents.removesuffix("/documents")))["counterparty_id"]
        day, rate = invoice_day or "2026-12-14", "200"
        if invoice_day is None:
            rate_day = "2026-12-13"
            movement = _post_receipt(books, "fx-receipt", "2", "400")
            matches = [(movement["lines"][0]["id"], "2")]
        else:
            rate_day = day
            matches = []
            for key in ("first", "second"):
                path, movement, draft = _receipt_with_date(
                    books, f"fx-receipt-{key}", receipt_day or day, (source_line, "1", "200"),
                )
                _ok(books.manager.post(f"{path}/post", json=_approval(draft)))
                matches.append((movement["lines"][0]["id"], "1"))
        review = _invoice_evidence("FX-BILL")
    _rate(books, rate_day, rate)
    invoices = f"{documents.removesuffix('/movement')}/invoice"
    line = _line(source_line, "2", *matches)
    document = _created(_submit(
        books.manager, invoices,
        {
            **_document(books.warehouse, {**line, "unit_price_currency": "1"}),
            "document_date": day,
            "currency_code": "USD",
            "rate_effective_date": rate_day,
            "rate_irr": rate,
            "rate_version": 1,
            "rate_source": _RATE_SOURCE,
        },
        "fx-invoice",
    ))
    if discount:
        review["discount"] = {
            "invoice_irr": "100", "evidence": "Reviewed contract allowance",
            "lines": [{"invoice_line_id": document["lines"][0]["id"], "amount_irr": "100"}],
        }
    path = f"{invoices}/{document['id']}/posting"
    if day != rate_day:
        _reject(books.manager.put(path, json=review), "rate_version")
        _confirm(books, day, rate_day)
    prepared = _ok(books.manager.put(path, json=review))
    if discount:
        assert prepared["receivable_original_amount"] == "1.5"
        line, = prepared["lines"]
        amounts = (line["line_discount_original_amount"], line["invoice_discount_original_amount"])
        assert amounts == ("0.25", "0.25")
    _ok(books.manager.post(f"{path}/post", json=_approval(prepared)))
    return document["id"], party, rate


def test_foreign_sales_discount_reduces_the_original_receivable_and_its_revaluation(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    client = books.manager
    _ok(client.put(
        f"{books.base}/master-data/currencies/USD",
        json={"name": "US dollar", "default_rate_source": _RATE_SOURCE, "version": 0},
    ))
    invoice, party, _ = _posted_foreign_invoice(books, "receipt", discount=True)
    root = f"{books.base}/settlements/receipt/open-items"
    [item] = _ok(client.get(root, params={"as_of": _TARGET_DATE}))
    assert (item["invoice_id"], item["open_irr"], item["open_original_amount"]) == (
        invoice, "600", "1.5",
    )
    _assert_reconciled_carrying_balance(books, "receipt", party, "600")
    _rate(books, _TARGET_DATE, "500")
    revaluation = _ok(client.get(f"{books.base}/fx-rates/revaluation/invoices", params={
        "as_of": _TARGET_DATE, "branch_id": books.north,
    }))
    [line] = revaluation["lines"]
    assert (line["original_open"], line["before_irr"], line["after_irr"]) == ("1.5", "600", "750")


@pytest.mark.parametrize("kind", ("refund", "offset"))
def test_excess_foreign_return_credit_revalues_and_can_be_settled(
    sales_books: TradeDrafts, kind: str,
) -> None:
    books = sales_books
    client, base = books.manager, books.base
    _ok(client.put(f"{base}/master-data/currencies/USD", json={
        "name": "US dollar", "default_rate_source": _RATE_SOURCE, "version": 0,
    }))
    invoice, party, _ = _posted_foreign_invoice(books, "receipt")
    receipts = f"{base}/settlements/receipt"
    [original] = _ok(client.get(f"{receipts}/open-items", params={"as_of": _TARGET_DATE}))
    source = _ok(client.get(
        f"{base}/trade/sale/orders/{original['order_id']}/documents/invoice/{invoice}",
    ))
    [line] = source["lines"]
    [match] = line["matches"]
    box = _created(client.post(f"{base}/master-data/cash_box", json={
        "code": "FX-CREDIT", "name": "USD cash", "currency_code": "USD",
    }))
    _collect_foreign_return_payment(books, invoice, party, box["id"])
    _rate(books, _TARGET_DATE, "600")
    root = f"{base}/stage2/sales-returns"
    returned = _created(_submit(client, root, {
        "invoice_id": invoice, "invoice_line_id": line["id"],
        "dispatch_line_id": match["document_line_id"], "document_date": _TARGET_DATE,
        "quantity": "1", "stock_state": "available", "reference": "Foreign return",
        "inspection_evidence": "Matched to the original dispatch",
    }, "foreign-excess-return"))
    accounts = _ok(client.get(f"{base}/chart-of-accounts/accounts"))
    liability = next(row["id"] for row in accounts if row["code"] == "30207")
    posting = f"{root}/{returned['id']}/posting"
    prepared = _ok(client.put(posting, json={"customer_credit_account_id": liability}))
    assert (prepared["receivable_reduction_irr"], prepared["customer_credit_irr"]) == ("200", "300")
    assert prepared["credit_original_amount"] == "0.5"
    _ok(client.post(f"{posting}/post", json=_approval(prepared)))
    assert _ok(client.get(f"{receipts}/open-items", params={"as_of": _TARGET_DATE})) == []
    credit_path = f"{root}/{returned['id']}/foreign-credit"
    assert _ok(client.get(credit_path, params={"as_of": _TARGET_DATE}))["open_irr"] == "300"

    closing, paid = "2026-12-21", "2026-12-22"
    _revalue_return_credit(books, closing)
    _rate(books, paid, "800")
    review = {"version": 1, "document_date": paid, "evidence": "Reviewed source credit",
              "source_return_id": returned["id"]}
    if kind == "refund":
        review.update(instrument_kind="cash_box", instrument_id=box["id"])
    else:
        review["target_invoice_id"] = _post_foreign_offset_invoice(books, party, paid)
    adjustments = f"{base}/stage2/settlement-adjustments"
    action = _ok(client.post(adjustments, json={
        "direction": kind, "counterparty_id": party, "source_invoice_id": invoice,
        "amount_irr": "400", "original_amount": "0.5", "reference": "Settle USD return credit",
    }))
    path = f"{adjustments}/{action['id']}/posting"
    draft = _ok(client.put(path, json=review))
    assert draft["adjustment_basis"]["foreign_credit"]["carrying_reduction_irr"] == "350"
    result = _ok(client.post(f"{path}/post", json=_approval(draft["journal"])))
    assert result["journal"]["status"] == "posted"
    closed = _ok(client.get(credit_path, params={"as_of": paid}))
    assert (closed["open_irr"], closed["open_original_amount"]) == ("0", "0")
    assert _ok(client.get(f"{receipts}/open-items", params={"as_of": paid})) == []
    instrument = _ok(client.get(f"{base}/fx-rates/revaluation/instruments", params={
        "as_of": paid, "branch_id": books.north,
    }))
    assert instrument["limitations"] == []
    [balance] = instrument["positions"]
    assert balance["original_balance"] == ("1" if kind == "refund" else "1.5")


def _revalue_return_credit(books: TradeDrafts, closing: str) -> None:
    client, base = books.manager, books.base
    _rate(books, closing, "700")
    revaluation = f"{base}/fx-rates/revaluation/invoices"
    filters = {"as_of": closing, "branch_id": books.north}
    preview = _ok(client.get(revaluation, params=filters))
    [position] = preview["lines"]
    assert position["customer_credit"]
    assert (position["original_open"], position["before_irr"], position["after_irr"]) == (
        "0.5", "300", "350",
    )
    draft = _created(client.post(revaluation, json={**filters, "digest": preview["digest"]}))
    journal = draft["journal"]
    _ok(client.post(f"{base}/journals/{journal['id']}/post", json=_approval(journal)))


def _collect_foreign_return_payment(books: TradeDrafts, invoice: str, party: str, box: str) -> None:
    client = books.manager
    receipts = f"{books.base}/settlements/receipt"
    _rate(books, _PRIOR_DATE, "500")
    receipt = _created(_submit(client, receipts, {
        "settlement_date": _PRIOR_DATE, "branch_id": books.north, "counterparty_id": party,
        "instrument_kind": "cash_box", "instrument_id": box, "amount_irr": "750",
        "currency_code": "USD", "original_amount": "1.5", "reference": "Collection before return",
        "settlement_rate_effective_date": _PRIOR_DATE, "settlement_rate_irr": "500",
        "settlement_rate_version": 1, "settlement_rate_source": _RATE_SOURCE,
    }, "fx-collection-before-return"))
    posting = f"{receipts}/{receipt['id']}/posting"
    prepared = _ok(client.put(posting, json={
        "version": None, "evidence": "Actual USD collection",
        "allocations": [{"invoice_id": invoice, "amount_irr": "600", "original_amount": "1.5"}],
    }))
    _ok(client.post(f"{posting}/post", json=_approval(prepared)))


def _post_foreign_offset_invoice(books: TradeDrafts, party: str, paid: str) -> str:
    client = books.manager
    docs, line_id, _ = _sale_order(books, "credit-offset-target", "1", customer_id=party)
    _, moved = _post_delivery(books, docs, line_id, "1", "offset-target-delivery", day=paid)
    invoices = f"{docs.removesuffix('/movement')}/invoice"
    target_line = _line(line_id, "1", (moved["lines"][0]["id"], "1"))
    target = _created(_submit(client, invoices, {
        **_document(books.warehouse, {**target_line, "unit_price_currency": "0.5"}),
        "document_date": paid, "currency_code": "USD", "rate_effective_date": paid,
        "rate_irr": "800", "rate_version": 1, "rate_source": _RATE_SOURCE,
    }, "credit-offset-target"))
    target_posting = f"{invoices}/{target['id']}/posting"
    draft = _ok(client.put(target_posting, json=_review("OFFSET-TARGET")))
    _ok(client.post(f"{target_posting}/post", json=_approval(draft)))
    return target["id"]


def test_foreign_receivable_carries_its_unsettled_amount_through_fiscal_opening(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    client, base = books.manager, books.base
    _created(client.post(f"{base}/periods", json={"fiscal_year": 1406}))
    _ok(client.put(f"{base}/master-data/currencies/USD", json={
        "name": "US dollar", "default_rate_source": _RATE_SOURCE, "version": 0,
    }))
    invoice, party, _ = _posted_foreign_invoice(books, "receipt", discount=True)
    year_end, next_year = "2027-03-20", "2027-03-21"
    _rate(books, year_end, "600")
    revaluations = f"{base}/fx-rates/revaluation/invoices"
    filters = {"as_of": year_end, "branch_id": books.north}
    preview = _ok(client.get(revaluations, params=filters))
    [line] = preview["lines"]
    assert (line["invoice_id"], line["original_open"], line["after_irr"]) == (invoice, "1.5", "900")
    closing = f"{base}/periods/1405/closing-draft"
    body = {"request_key": "review-fx-year", "reason": "Reconciled year-end foreign receivable"}
    assert client.post(closing, json=body).status_code == 409

    def post_journal(journal: dict) -> dict:
        return _ok(client.post(f"{base}/journals/{journal['id']}/post", json=_approval(journal)))

    draft = _created(client.post(revaluations, json={**filters, "digest": preview["digest"]}))
    post_journal(draft["journal"])
    close = post_journal(_created(client.post(closing, json=body)))
    [carry] = _ok(client.get(f"{base}/periods/1405/carryforwards"))
    assert carry["closing_journal_id"] == close["id"]
    _close_months(client, f"{base}/periods", 1405)
    _ok(client.put(f"{base}/periods/1405/lock", json={
        "version": 1, "is_closed": True, "reason": "Reconciled currency closing balance",
    }))
    opening = _ok(client.get(f"{base}/journals/{carry['opening_journal_id']}"))
    post_journal(opening)
    params = {"fiscal_year": 1406, "branch_id": books.north}
    report = _ok(client.get(f"{base}/ledger/trial-balance", params=params))
    [receivable] = [row for row in report["rows"] if row["account_code"] == "10301"]
    assert receivable["opening_debit_irr"] == "900"
    [item] = _ok(client.get(f"{base}/settlements/receipt/open-items", params={
        "as_of": next_year, "counterparty_id": party,
    }))
    assert (item["invoice_id"], item["open_original_amount"], item["open_irr"]) == (
        invoice, "1.5", "900",
    )
    _rate(books, next_year, "700")
    [line] = _ok(client.get(revaluations, params={**filters, "as_of": next_year}))["lines"]
    assert (line["before_irr"], line["after_irr"], line["delta_irr"]) == ("900", "1050", "150")


def test_closing_revaluation_becomes_the_carrying_rate_for_partials_and_next_close(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    client = books.manager
    _ok(client.put(
        f"{books.base}/master-data/currencies/USD",
        json={"name": "US dollar", "default_rate_source": _RATE_SOURCE, "version": 0},
    ))
    invoice, party, _ = _posted_foreign_invoice(books, "receipt")
    root = f"{books.base}/fx-rates/revaluation/invoices"
    as_of = {"as_of": _PRIOR_DATE, "branch_id": books.north}
    missing = _ok(client.get(root, params=as_of))
    assert missing["limitations"] == ["missing_closing_rate:USD"]
    _rate(books, _PRIOR_DATE, "500")

    def close(day: str, expected_delta: str) -> dict:
        params = {"as_of": day, "branch_id": books.north}
        preview = _ok(client.get(root, params=params))
        assert preview["limitations"] == []
        [line] = preview["lines"]
        assert line["delta_irr"] == expected_delta
        prepared = _created(client.post(root, json={**params, "digest": preview["digest"]}))
        journal = prepared["journal"]
        posted = _ok(client.post(
            f"{books.base}/journals/{journal['id']}/post", json=_approval(journal),
        ))
        assert posted["status"] == "posted"
        return posted

    first = close(_PRIOR_DATE, "200")
    assert first["total_credit_irr"] == "200"
    actual_rate = _rate(books, _TARGET_DATE, "550")
    box = _created(client.post(f"{books.base}/master-data/cash_box", json={
        "code": "FX-CLOSE", "name": "USD cash", "currency_code": "USD",
    }))
    path = f"{books.base}/settlements/receipt"
    created = _created(_submit(client, path, {
        "settlement_date": _TARGET_DATE, "branch_id": books.north, "counterparty_id": party,
        "instrument_kind": "cash_box", "instrument_id": box["id"], "amount_irr": "550",
        "currency_code": "USD", "original_amount": "1", "reference": "Collection after revaluation",
        "settlement_rate_effective_date": _TARGET_DATE, "settlement_rate_irr": "550",
        "settlement_rate_version": actual_rate["version"], "settlement_rate_source": _RATE_SOURCE,
    }, "fx-revalued-partial"))
    posting = f"{path}/{created['id']}/posting"
    draft = _ok(client.put(posting, json={
        "version": None, "evidence": "Actual USD collection",
        "allocations": [{"invoice_id": invoice, "amount_irr": "500", "original_amount": "1"}],
    }))
    assert draft["allocations"][0]["exchange_difference_irr"] == "50"
    _ok(client.post(f"{posting}/post", json=_approval(draft)))
    _assert_reconciled_carrying_balance(books, "receipt", party, "500")
    next_day = "2026-12-21"
    _rate(books, next_day, "580")
    close(next_day, "80")
    [latest] = _ok(client.get(f"{path}/open-items", params={"as_of": next_day}))
    assert (latest["open_irr"], latest["open_original_amount"]) == ("580", "1")
    credit = _ok(client.get(f"{books.base}/stage2/credit-snapshot", params={
        "counterparty_id": party, "as_of": next_day,
    }))
    assert Decimal(credit["open_receivables_irr"]) == 580
    [previous] = _ok(client.get(f"{path}/open-items", params={"as_of": _TARGET_DATE}))
    assert (previous["open_irr"], previous["carrying_rate_irr"]) == ("500", "500")

    _verify_cash_revaluation(books, box["id"], next_day)


def _verify_cash_revaluation(books: TradeDrafts, box_id: str, next_day: str) -> None:
    client = books.manager
    instruments = f"{books.base}/fx-rates/revaluation/instruments"

    def close_cash(day: str, original: str, carried: str, target: str) -> dict:
        params = {"as_of": day, "branch_id": books.north}
        basis = _ok(client.get(instruments, params=params))
        assert basis["limitations"] == []
        [position] = basis["positions"]
        assert position["instrument_id"] == box_id
        assert (
            position["original_balance"], position["before_irr"], position["after_irr"],
        ) == (original, carried, target)
        body = {**params, "digest": basis["digest"]}
        review = _created(client.post(instruments, json=body))
        assert _created(client.post(instruments, json=body)) == review
        journal = review["journal"]
        posting = f"{books.base}/journals/{journal['id']}/post"
        posted = _ok(client.post(posting, json=_approval(journal)))
        assert _ok(client.post(posting, json=_approval(journal))) == posted
        return posted

    _rate(books, next_day, "600")
    first_cash = close_cash(next_day, "1", "550", "580")
    assert first_cash["total_debit_irr"] == "30"
    assert _trial(books)["10101"] == ("580", "0")

    later_day = "2026-12-22"
    _rate(books, later_day, "560")
    second_cash = close_cash(later_day, "1", "580", "560")
    assert second_cash["total_credit_irr"] == "20"
    assert _trial(books)["10101"] == ("560", "0")

    reversal = _created(client.post(
        f"{books.base}/journals/{second_cash['id']}/corrections",
        json={
            **_approval(second_cash), "request_key": "undo-cash-revaluation",
            "document_date": later_day, "reason": "Recheck the closing-rate source",
        },
    ))
    _ok(client.post(f"{books.base}/journals/{reversal['id']}/post", json=_approval(reversal)))
    assert _trial(books)["10101"] == ("580", "0")


@pytest.mark.parametrize(("direction", "advance_account"), (
    ("receipt", "30301"), ("payment", "10601"),
))
def test_foreign_order_advance_keeps_its_historical_rate(
    sales_books: TradeDrafts, direction: str, advance_account: str,
) -> None:
    books = sales_books
    client = books.manager
    _ok(client.put(
        f"{books.base}/master-data/currencies/USD",
        json={"name": "US dollar", "default_rate_source": _RATE_SOURCE, "version": 0},
    ))
    _rate(books, _TARGET_DATE, "600")
    cash = _created(client.post(f"{books.base}/master-data/cash_box", json={
        "code": "FX-ADVANCE", "name": "USD cash", "currency_code": "USD",
    }))
    root = f"{books.base}/settlements/{direction}"
    if direction == "receipt":
        invoice, party, _ = _posted_foreign_invoice(books, "receipt")
        open_item, = _ok(client.get(f"{root}/open-items", params={"as_of": _TARGET_DATE}))
        order_link = {"sales_order_id": open_item["order_id"]}
        allocations = [{"invoice_id": invoice, "amount_irr": "400", "original_amount": "1"}]
    else:
        order = _ok(client.get(books.documents.removesuffix("/documents")))
        party = order["counterparty_id"]
        order_link = {"purchase_order_id": order["id"]}
        allocations = []
    settlement = _created(_submit(client, root, {
        **order_link,
        "settlement_date": _TARGET_DATE, "branch_id": books.north, "counterparty_id": party,
        "instrument_kind": "cash_box", "instrument_id": cash["id"], "amount_irr": "900",
        "currency_code": "USD", "original_amount": "1.5", "reference": "Reviewed advance",
        "settlement_rate_effective_date": _TARGET_DATE, "settlement_rate_irr": "600",
        "settlement_rate_version": 1, "settlement_rate_source": _RATE_SOURCE,
    }, "historical-order-advance"))
    path = f"{root}/{settlement['id']}"
    posting = f"{path}/posting"
    draft = _ok(client.put(posting, json={
        "version": None, "evidence": "Payment evidence", "allocations": allocations,
    }))
    amounts = ("300", "0.5") if allocations else ("900", "1.5")
    assert (draft["advance_irr"], draft["advance_original_amount"]) == amounts
    posted = _ok(client.post(f"{posting}/post", json=_approval(draft)))
    assert _ok(client.post(f"{posting}/post", json=_approval(draft))) == posted
    assert (posted["remaining_advance_irr"], posted["remaining_advance_original_amount"]) == amounts
    expected = ("0", amounts[0]) if allocations else (amounts[0], "0")
    assert _trial(books)[advance_account] == expected

    day = "2026-12-21"
    reversal = _created(client.post(
        f"{path}/reversals", headers={"Idempotency-Key": "reversed-order-advance"},
        json={"document_date": day, "reason": "Instrument payment reversed"},
    ))
    _ok(client.post(f"{path}/reversals/{reversal['id']}/post", json=_approval(reversal)))
    assert _ok(client.get(path))["remaining_advance_original_amount"] == "0"
    assert _trial(books).get(advance_account, ("0", "0")) == ("0", "0")



@pytest.mark.parametrize("direction", ("receipt", "payment"))
def test_apply_foreign_advance_at_the_matching_historical_rate(
    sales_books: TradeDrafts, direction: str,
) -> None:
    books = sales_books
    client = books.manager
    _ok(client.put(
        f"{books.base}/master-data/currencies/USD",
        json={"name": "US dollar", "default_rate_source": _RATE_SOURCE, "version": 0},
    ))
    invoice, party, rate = _posted_foreign_invoice(books, direction)
    root = f"{books.base}/settlements/{direction}"
    [original] = _ok(client.get(f"{root}/open-items", params={"as_of": _TARGET_DATE}))
    currency_leg = "sales_order_id" if direction == "receipt" else "purchase_order_id"
    advance_amount = str(int(rate) // 2)
    _rate(books, _TARGET_DATE, rate)
    cash = _created(client.post(f"{books.base}/master-data/cash_box", json={
        "code": f"ADVANCE-USD-{direction}", "name": "USD cash", "currency_code": "USD",
    }))
    source = _created(_submit(client, root, {
        currency_leg: original["order_id"], "settlement_date": _TARGET_DATE,
        "branch_id": books.north, "counterparty_id": party, "instrument_kind": "cash_box",
        "instrument_id": cash["id"], "amount_irr": advance_amount, "currency_code": "USD",
        "original_amount": "0.5", "reference": "Reviewed advance",
        "settlement_rate_effective_date": _TARGET_DATE, "settlement_rate_irr": rate,
        "settlement_rate_version": 1, "settlement_rate_source": _RATE_SOURCE,
    }, "source-matching-rate"))
    settlement = f"{root}/{source['id']}"
    posting = f"{settlement}/posting"
    prepared = _ok(client.put(posting, json={
        "version": None, "evidence": "Actual payment instrument", "allocations": [],
    }))
    _ok(client.post(f"{posting}/post", json=_approval(prepared)))
    applications = f"{settlement}/advance-applications"
    body = {
        "invoice_id": invoice, "document_date": _TARGET_DATE, "amount_irr": advance_amount,
        "evidence": "Matched to the delivered and billed order",
    }
    application = _created(_submit(client, applications, body, "matching-rate"))
    competitor = _created(_submit(client, applications, body, "competing-application"))
    approval = _approval(application["journal"])
    url = f"{applications}/{application['id']}/post"
    assert _ok(client.post(url, json=approval)) == _ok(client.post(url, json=approval))
    stale = client.post(
        f"{applications}/{competitor['id']}/post", json=_approval(competitor["journal"]),
    )
    assert stale.status_code in {409, 422}
    [item] = _ok(client.get(f"{root}/open-items", params={"as_of": _TARGET_DATE}))
    assert (item["open_original_amount"], item["open_irr"]) == (
        "1.5", str(int(rate) * 3 // 2),
    )
    assert _ok(client.get(settlement))["remaining_advance_original_amount"] == "0"
    _assert_reconciled_carrying_balance(books, direction, party, item["open_irr"])


@pytest.mark.parametrize(("advance_rate", "advance_irr", "revenue"), (
    ("200", "100", "700"), ("600", "300", "900"),
))
def test_differing_foreign_sales_advance_rates_adjust_delivered_revenue(
    sales_books: TradeDrafts, advance_rate: str, advance_irr: str, revenue: str,
) -> None:
    books = sales_books
    client = books.manager
    _ok(client.put(
        f"{books.base}/master-data/currencies/USD",
        json={"name": "US dollar", "default_rate_source": _RATE_SOURCE, "version": 0},
    ))
    buyer, agent = [
        _created(client.post(f"{books.base}/master-data/counterparty", json={
            "code": code, "name": code,
        }))["id"]
        for code in ("FX-ADVANCE-BUYER", "FX-ADVANCE-AGENT")
    ]
    contract = _ok(client.post(f"{books.base}/stage2/contracts", json={
        "counterparty_id": buyer, "contract_kind": "sale", "valid_from": "2026-12-01",
        "terms": {"reference": "Reviewed agreement"},
    }))
    accounts = _ok(client.get(f"{books.base}/chart-of-accounts/accounts"))
    liability = next(row["id"] for row in accounts if row["code"] == "30207")
    _ok(client.put(f"{books.base}/stage2/contracts/{contract['id']}/commission-terms", json={
        "contract_version": contract["version"], "payee_id": agent,
        "liability_account_id": liability, "rate_percent": "5", "evidence": "Agency fee schedule",
    }))
    order = _sale_order(books, "fx-sale", "2", customer_id=buyer, contract_id=contract["id"])
    invoice, party, _ = _posted_foreign_invoice(
        books, "receipt", invoice_day=_DISPATCH_DATE, sale_order=order,
    )
    root = f"{books.base}/settlements/receipt"
    [original] = _ok(client.get(f"{root}/open-items", params={"as_of": _DISPATCH_DATE}))
    prior = "2026-12-13"
    _rate(books, prior, advance_rate)
    cash = _created(client.post(f"{books.base}/master-data/cash_box", json={
        "code": "DELIVERY-USD", "name": "USD cash", "currency_code": "USD",
    }))
    source = _created(_submit(client, root, {
        "sales_order_id": original["order_id"], "settlement_date": prior,
        "branch_id": books.north, "counterparty_id": party, "instrument_kind": "cash_box",
        "instrument_id": cash["id"], "amount_irr": advance_irr, "currency_code": "USD",
        "original_amount": "0.5", "reference": "Reviewed advance",
        "settlement_rate_effective_date": prior, "settlement_rate_irr": advance_rate,
        "settlement_rate_version": 1, "settlement_rate_source": _RATE_SOURCE,
    }, "historical-delivery-advance"))
    settlement = f"{root}/{source['id']}"
    posting = f"{settlement}/posting"
    reviewed = _ok(client.put(posting, json={
        "version": None, "evidence": "Actual payment instrument", "allocations": [],
    }))
    _ok(client.post(f"{posting}/post", json=_approval(reviewed)))
    applications = f"{settlement}/advance-applications"
    body = {
        "invoice_id": invoice, "document_date": _DISPATCH_DATE, "amount_irr": advance_irr,
        "evidence": "Matched to the delivered and billed order",
    }
    late = _submit(client, applications, {**body, "document_date": _TARGET_DATE}, "late")
    _reject(late, "invoice_id")
    application = _created(_submit(client, applications, body, "historical-delivery-rate"))
    assert application["invoice_reduction_irr"] == "200"
    _ok(client.post(
        f"{applications}/{application['id']}/post", json=_approval(application["journal"]),
    ))
    [item] = _ok(client.get(f"{root}/open-items", params={"as_of": _DISPATCH_DATE}))
    assert (item["open_original_amount"], item["open_irr"]) == ("1.5", "600")
    assert _ok(client.get(settlement))["remaining_advance_original_amount"] == "0"
    assert _trial(books)["60101"] == ("0", revenue)
    _assert_reconciled_carrying_balance(books, "receipt", party, "600")
    report = _ok(client.get(
        f"{books.base}/financial-review/profitability/item",
        params={"start_date": _DISPATCH_DATE, "end_date": _DISPATCH_DATE},
    ))
    [item_group] = report["groups"]
    assert item_group["net_revenue_irr"] == revenue
    assert report["unallocated_ledger_irr"] == "0"
    [delivery] = _ok(client.get(item_group["evidence_path"]))["rows"]
    [effect] = delivery["advance_rate_adjustments"]
    assert effect["revenue_irr"] == str(int(revenue) - 800)
    _ok(client.get(effect["evidence_path"]))
    invoice_path = order[0].removesuffix("/movement") + f"/invoice/{invoice}"
    commission = _ok(client.get(f"{invoice_path}/commission", params={"as_of": _DISPATCH_DATE}))
    assert commission["change_irr"] == str(int(revenue) // 20)


@pytest.mark.parametrize(("advance_rate", "stock_value", "cogs"), (
    ("100", "300", "225"), ("300", "500", "375"),
))
@pytest.mark.parametrize("early_delivery", ("0", "0.5", "2"))
def test_differing_purchase_advance_rate_changes_approved_fifo_cost(
    sales_books: TradeDrafts, advance_rate: str, stock_value: str, cogs: str, early_delivery: str,
) -> None:
    books = sales_books
    client, base = books.manager, books.base
    _ok(client.put(f"{base}/master-data/currencies/USD", json={
        "name": "US dollar", "default_rate_source": _RATE_SOURCE, "version": 0,
    }))
    order = _ok(client.get(books.documents.removesuffix("/documents")))
    supplier = order["counterparty_id"]
    prior, day = "2026-12-13", "2026-12-14"
    _rate(books, prior, advance_rate)
    bank = _created(client.post(f"{base}/master-data/bank_account", json={
        "code": "ADVANCE-USD", "name": "USD bank", "currency_code": "USD",
    }))
    root = f"{base}/settlements/payment"
    source = _created(_submit(client, root, {
        "purchase_order_id": order["id"], "settlement_date": prior,
        "branch_id": books.north, "counterparty_id": supplier, "instrument_kind": "bank_account",
        "instrument_id": bank["id"], "amount_irr": advance_rate, "currency_code": "USD",
        "original_amount": "1", "reference": "Reviewed advance",
        "settlement_rate_effective_date": prior, "settlement_rate_irr": advance_rate,
        "settlement_rate_version": 1, "settlement_rate_source": _RATE_SOURCE,
    }, "historical-purchase-advance"))
    settlement = f"{root}/{source['id']}"
    posting = f"{settlement}/posting"
    prepared = _ok(client.put(posting, json={
        "version": None, "evidence": "Actual payment instrument", "allocations": [],
    }))
    _ok(client.post(f"{posting}/post", json=_approval(prepared)))
    invoice, _, _ = _posted_foreign_invoice(
        books, "payment", invoice_day=day, receipt_day=prior if early_delivery != "0" else day,
    )
    application_day = "2026-12-16" if early_delivery != "0" else day
    applications = f"{settlement}/advance-applications"
    body = {
        "invoice_id": invoice, "document_date": application_day, "amount_irr": advance_rate,
        "evidence": "Matched to both fully received and invoiced lines",
    }
    application = _created(_submit(client, applications, body, "apply-historical-purchase"))
    assert application["invoice_reduction_irr"] == "200"
    assert _trial(books)["10501"] == ("400", "0")
    unit = Decimal(stock_value) / 2
    early = Decimal(early_delivery)
    if early:
        documents, order_line, _ = _sale_order(books, "before-correction", early_delivery)
        _post_delivery(
            books, documents, order_line, early_delivery, "before-correction", day=_DISPATCH_DATE,
        )
        _reject(
            client.post(f"{applications}/{application['id']}/post",
                        json=_approval(application["journal"])), "version", status=409,
        )
        application = _created(_submit(client, applications, body, "apply-after-issued-stock"))
    endpoint = f"{applications}/{application['id']}/post"
    approval = _approval(application["journal"])
    posted = _ok(client.post(endpoint, json=approval))
    assert _ok(client.post(endpoint, json=approval)) == posted
    trial = _trial(books)
    after_application = int(Decimal(stock_value) - unit * early)
    assert trial.get("10501", ("0", "0")) == (str(after_application), "0")
    assert trial.get("70101", ("0", "0")) == (str(int(unit * early)), "0")
    assert _ok(client.get(settlement))["remaining_advance_original_amount"] == "0"
    [item] = _ok(client.get(f"{root}/open-items", params={"as_of": application_day}))
    assert (item["open_original_amount"], item["open_irr"]) == ("1", "200")
    _assert_reconciled_carrying_balance(books, "payment", supplier, "200")
    if early < 2:
        quantity = str(Decimal("1.5") - early)
        documents, order_line, _ = _sale_order(books, "adjusted-fifo", quantity)
        _post_delivery(
            books, documents, order_line, quantity, "adjusted-fifo-sale", day="2026-12-17",
        )
        assert _trial(books)["70101"] == (cogs, "0")
        stock = str(int(stock_value) - int(cogs))
    else:
        stock = "0"
    report = _ok(client.get(
        f"{base}/reconciliation/inventory-ledger", params={"through_date": "2026-12-17"},
    ))
    assert (report["status"], report["ledger_irr"], report["stock_irr"]) == (
        "matched", stock, stock,
    )


@pytest.mark.parametrize(
    ("direction", "cash_side", "invoice_side", "difference", "exchange_leg"),
    [
        ("receipt", "debit", "credit", "50", ("60302", "credit", "50")),
        ("payment", "credit", "debit", "-250", ("80401", "debit", "250")),
    ],
)
def test_foreign_partial_settlement_keeps_rate_and_both_open_balances(
    sales_books: TradeDrafts,
    direction: str,
    cash_side: str,
    invoice_side: str,
    difference: str,
    exchange_leg: tuple[str, str, str],
) -> None:
    books = sales_books
    manager = books.manager
    _ok(manager.put(
        f"{books.base}/master-data/currencies/USD",
        json={"name": "US dollar", "default_rate_source": _RATE_SOURCE, "version": 0},
    ))
    invoice, party, carrying = _posted_foreign_invoice(books, direction)
    _rate(books, _PRIOR_DATE, "450")
    instrument_kind = "cash_box" if direction == "receipt" else "bank_account"
    instrument = _created(manager.post(
        f"{books.base}/master-data/{instrument_kind}",
        json={"code": "FX", "name": "USD treasury account", "currency_code": "USD"},
    ))["id"]
    path = f"{books.base}/settlements/{direction}"
    body = {
        "settlement_date": _TARGET_DATE,
        "branch_id": books.north,
        "counterparty_id": party,
        "instrument_kind": instrument_kind,
        "instrument_id": instrument,
        "amount_irr": "450",
        "currency_code": "USD",
        "original_amount": "1",
        "settlement_rate_effective_date": _PRIOR_DATE,
        "settlement_rate_irr": "450",
        "settlement_rate_version": 1,
        "settlement_rate_source": _RATE_SOURCE,
        "reference": "FX settlement",
    }
    _reject(_submit(manager, path, {**body, "amount_irr": "449"}, "wrong-irr"), "amount_irr")
    _reject(
        _submit(manager, path, {**body, "settlement_rate_version": 2}, "wrong-rate"),
        "settlement_rate_version",
    )
    created = _created(_submit(manager, path, body, "first"))
    assert _created(_submit(manager, path, body, "first")) == created
    _reject(
        _submit(manager, path, {**body, "settlement_rate_version": 2}, "first"),
        "idempotency_key", status=409,
    )
    review_path = f"{path}/{created['id']}/posting"
    allocation = {"invoice_id": invoice, "amount_irr": carrying, "original_amount": "1"}
    review = {"version": None, "evidence": "FX cash voucher", "allocations": [allocation]}
    _reject(manager.put(review_path, json=review), "settlement_rate_version")
    _confirm(books, _TARGET_DATE, _PRIOR_DATE)
    _reject(manager.put(review_path, json={**review, "allocations": []}), "allocations")
    draft = _ok(manager.put(review_path, json=review))
    assert draft["status"] == "draft"
    assert draft["rate_confirmed_by"] and draft["rate_confirmed_at"]
    assert draft["allocated_irr"] == carrying
    assert draft["advance_irr"] == "0"
    assert draft["allocations"][0]["exchange_difference_irr"] == difference

    second = _created(_submit(manager, path, body, "second"))
    second_path = f"{path}/{second['id']}/posting"
    stale_draft = _ok(manager.put(second_path, json=review))
    approved = _ok(manager.post(f"{review_path}/post", json=_approval(draft)))
    assert _ok(manager.post(f"{review_path}/post", json=_approval(draft))) == approved
    invoice_account = "10301" if direction == "receipt" else "30101"
    instrument_account = "10101" if direction == "receipt" else "10103"
    assert {
        (item["account_code"], item["side"], item["amount_irr"]) for item in approved["entries"]
    } == {
        (instrument_account, cash_side, "450"),
        (invoice_account, invoice_side, carrying),
        exchange_leg,
    }

    def open_items(day: str) -> list[dict]:
        return _ok(manager.get(
            f"{path}/open-items", params={"as_of": day, "counterparty_id": party}
        ))

    assert open_items(_PRIOR_DATE)[0]["open_original_amount"] == "2"
    assert [(item["open_irr"], item["open_original_amount"], item["currency_code"])
            for item in open_items(_TARGET_DATE)] == [(carrying, "1", "USD")]
    _assert_reconciled_carrying_balance(books, direction, party, carrying)
    _reject(manager.post(f"{second_path}/post", json=_approval(stale_draft)), "version", status=409)
    fresh = _ok(manager.put(second_path, json={**review, "version": stale_draft["version"]}))
    _ok(manager.post(f"{second_path}/post", json=_approval(fresh)))
    assert open_items(_TARGET_DATE) == []

    reversal_date = "2026-12-21"
    reversals = f"{path}/{second['id']}/reversals"
    reversal = _created(_submit(
        manager, reversals, {"document_date": reversal_date, "reason": "Canceled FX voucher"},
        "reverse-fx",
    ))
    posted_reversal = _ok(
        manager.post(f"{reversals}/{reversal['id']}/post", json=_approval(reversal))
    )
    assert {
        (line["account_code"], line["side"], line["amount_irr"])
        for line in posted_reversal["lines"]
    } == {
        (
            line["account_code"],
            "debit" if line["side"] == "credit" else "credit",
            line["amount_irr"],
        )
        for line in approved["entries"]
    }
    assert open_items(_TARGET_DATE) == []
    assert [(item["open_irr"], item["open_original_amount"])
            for item in open_items(reversal_date)] == [(carrying, "1")]


def test_differing_purchase_advance_rate_reclassifies_stock_in_other_branch(
    sales_books: TradeDrafts, admin
) -> None:
    from uuid import uuid4

    from tests.test_trade_orders_api import _branch, _register

    books = sales_books
    client, base = books.manager, books.base
    _ok(
        client.put(
            f"{base}/master-data/currencies/USD",
            json={"name": "US dollar", "default_rate_source": _RATE_SOURCE, "version": 0},
        )
    )
    order = _ok(client.get(books.documents.removesuffix("/documents")))
    supplier, item = order["counterparty_id"], order["lines"][0]["item_id"]
    prior, day = "2026-12-13", "2026-12-14"
    _rate(books, prior, "100")
    bank = _created(
        client.post(
            f"{base}/master-data/bank_account",
            json={"code": "ADVANCE-BRANCH", "name": "USD bank", "currency_code": "USD"},
        )
    )
    root = f"{base}/settlements/payment"
    source = _created(
        _submit(
            client,
            root,
            {
                "purchase_order_id": order["id"],
                "settlement_date": prior,
                "branch_id": books.north,
                "counterparty_id": supplier,
                "instrument_kind": "bank_account",
                "instrument_id": bank["id"],
                "amount_irr": "100",
                "currency_code": "USD",
                "original_amount": "1",
                "reference": "Historical advance",
                "settlement_rate_effective_date": prior,
                "settlement_rate_irr": "100",
                "settlement_rate_version": 1,
                "settlement_rate_source": _RATE_SOURCE,
            },
            "branch-historical-advance",
        )
    )
    settlement = f"{root}/{source['id']}"
    posting = f"{settlement}/posting"
    prepared = _ok(
        client.put(
            posting,
            json={"version": None, "evidence": "Actual payment instrument", "allocations": []},
        )
    )
    _ok(client.post(f"{posting}/post", json=_approval(prepared)))
    invoice, _, _ = _posted_foreign_invoice(books, "payment", invoice_day=day, receipt_day=prior)
    south = _branch(admin, books.company, "Advance south")
    destination = _register(client, base, "warehouse", "Advance destination", branch_id=south)
    chart_path = f"{base}/chart-of-accounts"
    accounts = {row["code"]: row["id"] for row in _ok(client.get(f"{chart_path}/accounts"))}
    clearing = _created(
        client.post(
            f"{chart_path}/accounts",
            json={
                "code": "10599",
                "level": "subsidiary",
                "parent_id": accounts["105"],
                "normal_balance": "debit",
                "title": "Branch transfer clearing",
            },
        )
    )["id"]
    transfers = f"{base}/inventory/branch-transfers"
    dispatch = _ok(
        client.post(
            f"{transfers}/dispatch",
            json={
                "transfer_id": str(uuid4()),
                "source_warehouse_id": books.warehouse,
                "destination_warehouse_id": destination,
                "item_id": item,
                "quantity": "1.5",
                "document_date": "2026-12-15",
                "clearing_account_id": clearing,
                "reference": "Branch dispatch",
            },
        )
    )
    _ok(
        client.post(
            f"{transfers}/{dispatch['journal']['id']}/post", json=_approval(dispatch["journal"])
        )
    )
    received = _ok(
        client.post(
            f"{transfers}/{dispatch['journal']['id']}/receipt", json={"document_date": "2026-12-16"}
        )
    )
    _ok(
        client.post(
            f"{transfers}/{received['journal']['id']}/post", json=_approval(received["journal"])
        )
    )
    applications = f"{settlement}/advance-applications"
    application = _created(
        _submit(
            client,
            applications,
            {
                "invoice_id": invoice,
                "document_date": "2026-12-17",
                "amount_irr": "100",
                "evidence": "Matched to complete received and invoiced lines",
            },
            "branch-historical-apply",
        )
    )
    assert len(application["linked_cost_journals"]) == 2
    _ok(
        client.post(
            f"{applications}/{application['id']}/post", json=_approval(application["journal"])
        )
    )
    for branch, amount in ((books.north, "75"), (south, "225")):
        report = _ok(
            client.get(
                f"{base}/ledger/trial-balance", params={"fiscal_year": 1405, "branch_id": branch}
            )
        )
        assert (
            next(row for row in report["rows"] if row["account_code"] == "10501")[
                "closing_debit_irr"
            ]
            == amount
        )
    assert _trial(books).get("10599", ("0", "0")) == ("0", "0")


@pytest.mark.parametrize("kind", ["refund", "offset"])
@pytest.mark.parametrize("vat_treatment", ["none", "recoverable", "nonrecoverable"])
def test_foreign_service_purchase_return_and_refund(  # noqa: PLR0915
    books: TradeDrafts,
    kind: str,
    vat_treatment: str,
) -> None:
    from didban.ledger.journal_inputs import money

    factor = Decimal("1.1") if vat_treatment != "none" else Decimal(1)

    def amount(value: str) -> str:
        return money(Decimal(value) * factor)

    client, base = books.manager, books.base
    _ok(
        client.put(
            f"{base}/master-data/currencies/USD",
            json={
                "name": "US dollar",
                "default_rate_source": _RATE_SOURCE,
                "version": 0,
            },
        )
    )
    supplier = _ok(client.get(books.documents.removesuffix("/documents")))[
        "counterparty_id"
    ]
    accounts = _ok(client.get(f"{base}/chart-of-accounts/accounts"))
    expense = next(row["id"] for row in accounts if row["code"] == "80207")
    claim = next(row["id"] for row in accounts if row["code"] == "10404")
    service = _created(
        client.post(
            f"{base}/master-data/item",
            json={
                "code": "FX-SVC",
                "name": "Professional service",
                "unit": "hour",
                "is_service": True,
            },
        )
    )
    _rate(books, "2026-12-14", "400")
    body = {
        "document_date": "2026-12-14",
        "branch_id": books.north,
        "supplier_id": supplier,
        "currency_code": "USD",
        "rate_effective_date": "2026-12-14",
        "rate_irr": "400",
        "rate_version": 1,
        "rate_source": _RATE_SOURCE,
        "lines": [
            {
                "item_id": service["id"],
                "account_id": expense,
                "quantity": "2",
                "unit_price_currency": "1",
            }
        ],
        "review": _invoice_evidence("FX-SERVICE"),
    }
    if vat_treatment != "none":
        rule = _created(
            client.post(
                f"{base}/tax/vat/items/{service['id']}/purchase/rules",
                json={
                    "previous_version": 0,
                    "effective_from": "2026-12-01",
                    "effective_through": "2026-12-31",
                    "treatment": "taxable",
                    "rate_percent": "10",
                    "source_authority": "Synthetic",
                    "source_reference": "QA-FX-VAT",
                    "source_issued_on": "2026-11-30",
                    "scope_evidence": "Synthetic service VAT rate",
                },
            )
        )
        _ok(
            client.post(
                f"{base}/tax/vat/rules/{rule['id']}/approve",
                json={"digest": rule["digest"]},
            )
        )
        body["review"].update(
            no_vat_confirmed=False,
            expected_vat_original="0.2",
            recoverable_vat_confirmed=vat_treatment == "recoverable",
            nonrecoverable_vat_confirmed=vat_treatment == "nonrecoverable",
        )
    root = f"{base}/trade/purchase/service-invoices"
    created = _created(_submit(client, root, body, "fx-service"))
    assert _created(_submit(client, root, body, "fx-service")) == created
    order, draft = created["order_id"], created["posting"]
    invoice = draft["invoice_id"]
    path = f"{base}/trade/purchase/orders/{order}/documents/invoice/{invoice}/posting"
    _ok(client.post(f"{path}/post", json=_approval(draft)))
    payments = f"{base}/settlements/payment"
    [item] = _ok(client.get(f"{payments}/open-items", params={"as_of": _TARGET_DATE}))
    assert (item["open_original_amount"], item["open_irr"]) == (
        amount("2"),
        amount("800"),
    )
    assert draft["original_amount"] == amount("2")
    assert draft["vat_original_amount"] == ("0.2" if vat_treatment != "none" else None)
    box = _created(
        client.post(
            f"{base}/master-data/cash_box",
            json={
                "code": "FX-SVC",
                "name": "USD cash",
                "currency_code": "USD",
            },
        )
    )
    _rate(books, _PRIOR_DATE, "500")
    payment = _created(
        _submit(
            client,
            payments,
            {
                "settlement_date": _PRIOR_DATE,
                "branch_id": books.north,
                "counterparty_id": supplier,
                "instrument_kind": "cash_box",
                "instrument_id": box["id"],
                "amount_irr": amount("750"),
                "currency_code": "USD",
                "original_amount": amount("1.5"),
                "reference": "Service payment",
                "settlement_rate_effective_date": _PRIOR_DATE,
                "settlement_rate_irr": "500",
                "settlement_rate_version": 1,
                "settlement_rate_source": _RATE_SOURCE,
            },
            "fx-service-payment",
        )
    )
    posting = f"{payments}/{payment['id']}/posting"
    prepared = _ok(
        client.put(
            posting,
            json={
                "version": None,
                "evidence": "Actual USD payment",
                "allocations": [
                    {
                        "invoice_id": invoice,
                        "amount_irr": amount("600"),
                        "original_amount": amount("1.5"),
                    }
                ],
            },
        )
    )
    _ok(client.post(f"{posting}/post", json=_approval(prepared)))
    return_rate = None
    if vat_treatment == "nonrecoverable":
        return_rate = _ok(client.post(f"{base}/fx-rates/USD/confirm", json={
            "target_date": _TARGET_DATE, "source": _RATE_SOURCE, "rate_irr": "600",
            "evidence": "Synthetic return rate", "reason": "No default rate on return date",
        }))
    else:
        _rate(books, _TARGET_DATE, "600")
    returns = f"{base}/stage2/purchase-returns"
    returned = _created(
        _submit(
            client,
            returns,
            {
                "invoice_id": invoice,
                "invoice_line_id": draft["lines"][0]["invoice_line_id"],
                "document_date": _TARGET_DATE,
                "quantity": "1",
                "reference": "Foreign service return",
                "return_evidence": "Matched to service invoice",
            },
            "fx-service-return",
        )
    )
    posting = f"{returns}/{returned['id']}/posting"
    return_review = {"supplier_claim_account_id": claim}
    if return_rate:
        return_review.update(
            credit_rate_date=return_rate["effective_date"],
            credit_rate_version=return_rate["version"],
            credit_rate_irr=return_rate["rate_irr"],
            credit_rate_source=return_rate["source"],
        )
    review = _ok(client.put(posting, json=return_review))
    assert (review["payable_reduction_irr"], review["supplier_claim_irr"]) == (
        amount("200"),
        amount("300"),
    )
    assert (review["original_amount"], review["credit_original_amount"]) == (
        amount("1"),
        amount("0.5"),
    )
    assert review["exchange_difference_irr"] == amount("100")
    assert review["vat_original_amount"] == ("0" if vat_treatment == "none" else "0.1")
    assert review["service_cost_irr"] == (
        "440" if vat_treatment == "nonrecoverable" else "400"
    )
    _ok(client.post(f"{posting}/post", json=_approval(review)))
    assert not _ok(client.get(f"{payments}/open-items", params={"as_of": _TARGET_DATE}))
    credit = f"{returns}/{returned['id']}/foreign-credit"
    assert _ok(client.get(credit, params={"as_of": _TARGET_DATE}))[
        "open_irr"
    ] == amount("300")
    closing, paid = "2026-12-21", "2026-12-22"
    _rate(books, closing, "700")
    revaluation = f"{base}/fx-rates/revaluation/invoices"
    filters = {"as_of": closing, "branch_id": books.north}
    preview = _ok(client.get(revaluation, params=filters))
    [position] = preview["lines"]
    assert position["supplier_credit"]
    assert (position["before_irr"], position["after_irr"]) == (
        amount("300"),
        amount("350"),
    )
    journal = _created(
        client.post(revaluation, json={**filters, "digest": preview["digest"]})
    )["journal"]
    _ok(client.post(f"{base}/journals/{journal['id']}/post", json=_approval(journal)))
    if kind == "refund":
        refund_rate = _ok(client.post(f"{base}/fx-rates/USD/confirm", json={
            "target_date": paid, "source": _RATE_SOURCE, "rate_irr": "800",
            "evidence": "Synthetic manual rate", "reason": "No default rate on refund date",
        }))
    else:
        _rate(books, paid, "800")
        refund_rate = None
    adjustments = f"{base}/stage2/settlement-adjustments"
    action = _ok(
        client.post(
            adjustments,
            json={
                "direction": kind,
                "counterparty_id": supplier,
                "source_invoice_id": invoice,
                "amount_irr": amount("400"),
                "original_amount": amount("0.5"),
                "reference": "Recover USD claim",
            },
        )
    )
    posting = f"{adjustments}/{action['id']}/posting"
    review_body = {
        "version": 1,
        "document_date": paid,
        "evidence": "Reviewed source credit",
        "source_return_id": returned["id"],
    }
    if kind == "offset":
        target_body = {
            **body,
            "document_date": paid,
            "rate_effective_date": paid,
            "rate_irr": "800",
            "lines": [{**body["lines"][0], "quantity": "0.5"}],
            "review": _invoice_evidence("FX-OFFSET-TARGET"),
        }
        if vat_treatment != "none":
            target_body["review"].update(
                no_vat_confirmed=False,
                expected_vat_original="0.05",
                recoverable_vat_confirmed=vat_treatment == "recoverable",
                nonrecoverable_vat_confirmed=vat_treatment == "nonrecoverable",
            )
        target = _created(
            _submit(client, root, target_body, "fx-service-offset-target")
        )
        target_id = target["posting"]["invoice_id"]
        target_path = (
            f"{base}/trade/purchase/orders/{target['order_id']}"
            f"/documents/invoice/{target_id}/posting"
        )
        _ok(client.post(f"{target_path}/post", json=_approval(target["posting"])))
        review_body["target_invoice_id"] = target_id
    else:
        review_body.update(
            instrument_kind="cash_box", instrument_id=box["id"],
            refund_rate_date=refund_rate["effective_date"],
            refund_rate_version=refund_rate["version"],
            refund_rate_irr=refund_rate["rate_irr"], refund_rate_source=refund_rate["source"],
        )
    review = _ok(client.put(posting, json=review_body))
    assert review["adjustment_basis"]["foreign_credit"][
        "carrying_reduction_irr"
    ] == amount("350")
    _ok(client.post(f"{posting}/post", json=_approval(review["journal"])))
    assert _ok(client.get(credit, params={"as_of": paid}))["open_irr"] == "0"
    assert not _ok(client.get(f"{payments}/open-items", params={"as_of": paid}))
    vat_report = _ok(
        client.get(
            f"{base}/tax/vat/reconciliation",
            params={"through_date": paid},
        )
    )
    assert all(row["difference_irr"] == "0" for row in vat_report["controls"])


def test_foreign_service_partial_return_after_payable_revaluation(books: TradeDrafts) -> None:
    client, base = books.manager, books.base
    _ok(client.put(f"{base}/master-data/currencies/USD", json={
        "name": "US dollar", "default_rate_source": _RATE_SOURCE, "version": 0,
    }))
    supplier = _ok(client.get(books.documents.removesuffix("/documents")))["counterparty_id"]
    accounts = _ok(client.get(f"{base}/chart-of-accounts/accounts"))
    expense = next(row["id"] for row in accounts if row["code"] == "80207")
    service = _created(client.post(f"{base}/master-data/item", json={
        "code": "FX-SVC-CARRY", "name": "Service", "unit": "hour", "is_service": True,
    }))
    _rate(books, "2026-12-14", "400")
    created = _created(_submit(client, f"{base}/trade/purchase/service-invoices", {
        "document_date": "2026-12-14", "branch_id": books.north, "supplier_id": supplier,
        "currency_code": "USD", "rate_effective_date": "2026-12-14", "rate_irr": "400",
        "rate_version": 1, "rate_source": _RATE_SOURCE,
        "lines": [{"item_id": service["id"], "account_id": expense,
                   "quantity": "2", "unit_price_currency": "1"}],
        "review": _invoice_evidence("FX-SERVICE-CARRY"),
    }, "fx-service-carry"))
    draft = created["posting"]
    invoice = draft["invoice_id"]
    path = (
        f"{base}/trade/purchase/orders/{created['order_id']}"
        f"/documents/invoice/{invoice}/posting"
    )
    _ok(client.post(f"{path}/post", json=_approval(draft)))
    _rate(books, _PRIOR_DATE, "500")
    revaluation = f"{base}/fx-rates/revaluation/invoices"
    filters = {"as_of": _PRIOR_DATE, "branch_id": books.north}
    preview = _ok(client.get(revaluation, params=filters))
    journal = _created(client.post(revaluation, json={**filters, "digest": preview["digest"]}))[
        "journal"
    ]
    _ok(client.post(f"{base}/journals/{journal['id']}/post", json=_approval(journal)))
    returns = f"{base}/stage2/purchase-returns"
    returned = _created(_submit(client, returns, {
        "invoice_id": invoice, "invoice_line_id": draft["lines"][0]["invoice_line_id"],
        "document_date": _TARGET_DATE, "quantity": "0.5", "reference": "Partial service return",
        "return_evidence": "Matched to service invoice",
    }, "fx-service-carry-return"))
    posting = f"{returns}/{returned['id']}/posting"
    reviewed = _ok(client.put(posting, json={}))
    assert (reviewed["payable_reduction_irr"], reviewed["service_cost_irr"]) == ("250", "200")
    assert (reviewed["exchange_difference_irr"], reviewed["original_amount"]) == ("50", "0.5")
    _ok(client.post(f"{posting}/post", json=_approval(reviewed)))
    balance = _ok(client.get(path))
    assert (balance["open_original_amount"], balance["outstanding_irr"]) == ("1.5", "750")
    _rate(books, "2026-12-21", "600")
    box = _created(client.post(f"{base}/master-data/cash_box", json={
        "code": "CARRY-CASH", "name": "USD cash", "currency_code": "USD",
    }))
    payments = f"{base}/settlements/payment"
    payment = _created(_submit(client, payments, {
        "settlement_date": "2026-12-21", "branch_id": books.north, "counterparty_id": supplier,
        "instrument_kind": "cash_box", "instrument_id": box["id"], "amount_irr": "900",
        "currency_code": "USD", "original_amount": "1.5", "reference": "Service payment",
        "settlement_rate_effective_date": "2026-12-21", "settlement_rate_irr": "600",
        "settlement_rate_version": 1, "settlement_rate_source": _RATE_SOURCE,
    }, "fx-service-carry-payment"))
    posting = f"{payments}/{payment['id']}/posting"
    prepared = _ok(client.put(posting, json={
        "version": None, "evidence": "USD payment after credit",
        "allocations": [{"invoice_id": invoice, "amount_irr": "750", "original_amount": "1.5"}],
    }))
    _ok(client.post(f"{posting}/post", json=_approval(prepared)))
    balance = _ok(client.get(path))
    assert (balance["open_original_amount"], balance["outstanding_irr"]) == ("0", "0")

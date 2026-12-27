"""A posted sales return restores original stock and reconciles the originating invoice."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

from tests import test_sales_invoice_posting_api as sales_api
from tests import test_settlements_api as settlement_api
from tests.journal_helpers import post_zero_opening
from tests.test_journals_api import _OPENING_DATE, _create_journal
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_trade_documents_api import (
    TradeDrafts,
    _created,
    _document,
    _line,
    _register,
    _reject,
    _submit,
)
from tests.test_workbook_import_api import _confirm, _standard, _upload

admin = sales_api.admin
drafts = sales_api.drafts
books = sales_api.books
sales_books = sales_api.sales_books


def _sold(books: TradeDrafts, *, customer_id: str | None = None) -> tuple[str, dict, str]:
    sales_api._stock(books, "2", "401")
    documents, order_line, customer = sales_api._sale_order(
        books, "returned-sale", "2", customer_id=customer_id
    )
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


def _assert_registered_sale_return(
    books: TradeDrafts, posted: dict, duplicate: dict, invoice_id: str,
) -> None:
    assert posted == duplicate
    register = f"{books.base}/trade/sale/invoice-register"
    [source] = _ok(books.manager.get(register, params={"return_sources": True}))
    assert source["invoice_id"] == invoice_id
    [registered] = _ok(books.manager.get(register, params={"returns": True}))
    assert registered["id"] == posted["id"] and registered["amount_irr"] == "200"
    assert _ok(books.manager.get(register))[0]["invoice_id"] == invoice_id


def test_sales_return_restores_exact_fifo_and_leaves_excess_as_customer_credit(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    invoice_path, references, customer, opening_id = _sold_with_opening_balance(books)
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
    assert _ok(manager.get(root, params={"invoice_id": references["invoice_id"]})) == [first]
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
    _assert_registered_sale_return(books, first_posted, duplicate, references["invoice_id"])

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
    _check_return_variance(books)
    balances = _ok(manager.get(f"{books.base}/inventory/balances"))
    assert {stock["stock_state"]: Decimal(stock["quantity"]) for stock in balances} == {
        "available": Decimal("0.5"),
        "quarantined": Decimal("1.5"),
    }
    _check_remaining_capacity_and_resale(books, root, first_body)
    _check_refund_capacity(
        books, customer, cash, references["invoice_id"], second["id"], opening_id
    )


def test_invoice_discount_allocates_rounding_and_reduces_the_return_credit(
    sales_books: TradeDrafts,
) -> None:
    post_zero_opening(sales_books)
    books = sales_books
    manager = books.manager
    sales_api._stock(books, "2", "400")
    documents, order_line, _ = sales_api._sale_order(books, "discounted-sale", "2")
    deliveries = [
        sales_api._post_delivery(books, documents, order_line, "1", key, day="2026-12-15")[1]
        for key in ("discount-first", "discount-second")
    ]
    endpoint = f"{documents.removesuffix('/movement')}/invoice"
    invoice = _created(_submit(manager, endpoint, {
        "document_date": "2026-12-17", "warehouse_id": books.warehouse,
        "lines": [
            {"order_line_id": order_line, "quantity": "1", "unit_price_irr": "400",
             "matches": [{"document_line_id": movement["lines"][0]["id"], "quantity": "1"}]}
            for movement in deliveries
        ],
    }, "discount-invoice"))
    path = f"{endpoint}/{invoice['id']}/posting"
    review = _ok(manager.put(path, json={**sales_api._review("DISCOUNT-SALE"), "discount": {
        "invoice_irr": "101", "evidence": "Reviewed after-delivery price concession",
    }}))
    assert review["receivable_irr"] == "699"
    assert [row["invoice_discount_irr"] for row in review["lines"]] == ["51", "50"]
    _ok(manager.post(f"{path}/post", json=_approval(review)))
    assert _trial(books)["60103"] == ("101", "0")

    root = f"{books.base}/stage2/sales-returns"
    returned = _created(_submit(manager, root, {
        "invoice_id": invoice["id"], "invoice_line_id": invoice["lines"][0]["id"],
        "dispatch_line_id": deliveries[0]["lines"][0]["id"], "document_date": "2026-12-21",
        "quantity": "1", "stock_state": "available", "reference": "Returned discounted sale",
        "inspection_evidence": "Checked original item",
    }, "discounted-return"))
    posting = f"{root}/{returned['id']}/posting"
    draft = _ok(manager.put(posting, json={}))
    assert draft["receivable_reduction_irr"] == "349"
    _ok(manager.post(f"{posting}/post", json=_approval(draft)))
    assert _ok(manager.get(path))["outstanding_irr"] == "350"


def test_discounted_prebilling_relieves_net_obligation_and_supports_return(
    sales_books: TradeDrafts,
) -> None:
    post_zero_opening(sales_books)
    books = sales_books
    manager = books.manager
    sales_api._stock(books, "3", "600")
    documents, order_line, _ = sales_api._sale_order(books, "prebilled-return", "3")
    sales_api._map_delivery_obligation(books, sales_api._OBLIGATION_ACCOUNT, 0)
    path, invoice = sales_api._invoice(
        books, documents, order_line, "prebilled-invoice", "3", day="2026-12-14",
    )
    reviewed = _ok(manager.put(path, json={
        **sales_api._review("PREBILLED-DISCOUNT"),
        "billing_timing": "before_delivery",
        "delivery_obligation_evidence": "Reviewed advance billing right",
        "discount": {"invoice_irr": "101", "evidence": "Documented customer agreement"},
    }))
    posted = _ok(manager.post(f"{path}/post", json=_approval(reviewed)))
    assert posted["undelivered_irr"] == "1099"
    assert "60103" not in _trial(books)
    dispatch_path, delivery = sales_api._matched_dispatch(
        books, documents, order_line, invoice, "prebilled-first", "1", "1",
    )
    draft = _ok(manager.put(dispatch_path, json=sales_api._evidence()))
    assert draft["lines"][0]["invoice_matches"][0]["discount_irr"] == "34"
    _ok(manager.post(f"{dispatch_path}/post", json=_approval(draft)))
    assert _ok(manager.get(path))["undelivered_irr"] == "733"
    assert _trial(books)["60103"] == ("34", "0")

    root = f"{books.base}/stage2/sales-returns"
    returned = _created(_submit(manager, root, {
        "invoice_id": invoice["id"], "invoice_line_id": invoice["lines"][0]["id"],
        "dispatch_line_id": delivery["lines"][0]["id"], "document_date": "2026-12-21",
        "quantity": "1", "stock_state": "available", "reference": "Returned prebilled sale",
        "inspection_evidence": "Checked original item",
    }, "prebilled-return"))
    posting = f"{root}/{returned['id']}/posting"
    draft = _ok(manager.put(posting, json={}))
    assert draft["receivable_reduction_irr"] == "366"
    _ok(manager.post(f"{posting}/post", json=_approval(draft)))
    assert _ok(manager.get(path))["outstanding_irr"] == "733"


@pytest.mark.parametrize("closing_rate", [None, "600", "200"])
def test_commission_uses_contract_terms_and_adjusts_after_return(
    sales_books: TradeDrafts, closing_rate: str | None,
):
    post_zero_opening(sales_books)
    books, manager = sales_books, sales_books.manager
    sales_api._stock(books, "2", "400")
    purchase = _ok(manager.get(books.documents.removesuffix("/documents")))
    buyer, agent = [
        _created(manager.post(f"{books.base}/master-data/counterparty", json={
            "code": code, "name": code,
        }))["id"]
        for code in ("COMMISSION-BUYER", "COMMISSION-AGENT")
    ]
    contract = _ok(manager.post(f"{books.base}/stage2/contracts", json={
        "counterparty_id": buyer, "contract_kind": "sale", "valid_from": "2026-12-01",
        "terms": {"reference": "Reviewed agreement"},
    }))
    accounts = _ok(manager.get(f"{books.base}/chart-of-accounts/accounts"))
    liability = next(row["id"] for row in accounts if row["code"] == "30207")
    _ok(manager.put(f"{books.base}/stage2/contracts/{contract['id']}/commission-terms", json={
        "contract_version": contract["version"], "payee_id": agent,
        "liability_account_id": liability, "rate_percent": "5", "evidence": "Agency fee schedule",
    }))
    root = f"{books.base}/trade/sale/orders"
    order = _created(_submit(manager, root, {
        "counterparty_id": buyer, "contract_id": contract["id"], "order_date": "2026-12-13",
        "branch_id": books.north,
        "lines": [{"item_id": purchase["lines"][0]["item_id"], "quantity": "2",
                   "unit_price_irr": "400"}],
    }, "commission-sale"))
    documents = f"{root}/{order['id']}/documents/movement"
    line = order["lines"][0]["id"]
    _, delivery = sales_api._post_delivery(books, documents, line, "2", "commission-issue",
                                          day="2026-12-15")
    if closing_rate:
        path, invoice = _commission_foreign_invoice(books, documents, line, delivery)
    else:
        path, invoice = sales_api._invoice(
            books, documents, line, "commission-invoice", "2", (delivery, "2"),
        )
    review = _ok(manager.put(path, json={**sales_api._review("COMMISSION-SALE"), "discount": {
        "invoice_irr": "100", "evidence": "Approved customer concession",
    }}))
    _ok(manager.post(f"{path}/post", json=_approval(review)))
    commission = f"{path.removesuffix('/posting')}/commission"

    def assess(day: str, expected: str) -> dict:
        preview = _ok(manager.get(commission, params={"as_of": day}))
        assert preview["change_irr"] == expected
        draft = _created(manager.post(commission, json={"as_of": day, "digest": preview["digest"]}))
        endpoint = f"{commission}/{draft['id']}/post"
        result = _ok(manager.post(endpoint, json=_approval(draft)))
        assert _ok(manager.post(endpoint, json=_approval(draft))) == result
        return result

    assess("2026-12-18", "35")
    if closing_rate:
        _commission_revalue(books, closing_rate)
    returns = f"{books.base}/stage2/sales-returns"
    returned = _created(_submit(manager, returns, {
        "invoice_id": invoice["id"], "invoice_line_id": invoice["lines"][0]["id"],
        "dispatch_line_id": delivery["lines"][0]["id"], "document_date": "2026-12-21",
        "quantity": "1", "stock_state": "available", "reference": "Agency sale return",
        "inspection_evidence": "Matched to the original issue",
    }, "commission-return"))
    posting = f"{returns}/{returned['id']}/posting"
    draft = _ok(manager.put(posting, json={}))
    if closing_rate:
        carrying_value = str(int(Decimal(closing_rate) * Decimal("0.875")))
        assert (
            draft["receivable_reduction_irr"], draft["original_sale_value_irr"],
            draft["original_amount"], draft["carrying_rate_irr"],
        ) == (carrying_value, "350", "0.875", closing_rate)
    _ok(manager.post(f"{posting}/post", json=_approval(draft)))
    assess("2026-12-21", "-17")
    assert _trial(books)["80104"] == ("18", "0")
    if closing_rate:
        _verify_foreign_profitability(books)
        _verify_foreign_return_settlement(books, buyer, invoice["id"], closing_rate, carrying_value)


def _commission_foreign_invoice(
    books: TradeDrafts, documents: str, line: str, delivery: dict,
) -> tuple[str, dict]:
    from tests.test_fx_invoice_settlements_api import _RATE_SOURCE, _rate

    client = books.manager
    _ok(client.put(f"{books.base}/master-data/currencies/USD", json={
        "name": "US dollar", "default_rate_source": _RATE_SOURCE, "version": 0,
    }))
    day = "2026-12-17"
    _rate(books, day, "400")
    invoices = f"{documents.removesuffix('/movement')}/invoice"
    invoice = _created(_submit(client, invoices, {
        **_document(books.warehouse, {
            **_line(line, "2", (delivery["lines"][0]["id"], "2")), "unit_price_currency": "1",
        }),
        "document_date": day, "currency_code": "USD", "rate_effective_date": day,
        "rate_irr": "400", "rate_version": 1, "rate_source": _RATE_SOURCE,
    }, "commission-invoice"))
    return f"{invoices}/{invoice['id']}/posting", invoice


def _commission_revalue(books: TradeDrafts, closing_rate: str) -> None:
    from tests.test_fx_invoice_settlements_api import _rate

    client = books.manager
    day = "2026-12-20"
    _rate(books, day, closing_rate)
    root = f"{books.base}/fx-rates/revaluation/invoices"
    params = {"as_of": day, "branch_id": books.north}
    preview = _ok(client.get(root, params=params))
    draft = _created(client.post(root, json={**params, "digest": preview["digest"]}))["journal"]
    _ok(client.post(f"{books.base}/journals/{draft['id']}/post", json=_approval(draft)))


def _verify_foreign_profitability(books: TradeDrafts) -> None:
    report = _ok(books.manager.get(
        f"{books.base}/financial-review/profitability/item",
        params={"start_date": "2026-12-21", "end_date": "2026-12-21"},
    ))
    [item] = report["groups"]
    assert item["net_revenue_irr"] == "-350"
    assert report["unallocated_ledger_irr"] == "0"


def _verify_foreign_return_settlement(
    books: TradeDrafts, buyer: str, invoice: str, carrying_rate: str, carrying_value: str,
) -> None:
    from tests.test_fx_invoice_settlements_api import _RATE_SOURCE, _rate

    client = books.manager
    root = f"{books.base}/settlements/receipt"
    day = "2026-12-22"
    [item] = _ok(client.get(f"{root}/open-items", params={"as_of": day}))
    assert (item["open_irr"], item["open_original_amount"]) == (carrying_value, "0.875")
    _rate(books, day, carrying_rate)
    cash = _created(client.post(f"{books.base}/master-data/cash_box", json={
        "code": "RETURN-USD", "name": "USD cash", "currency_code": "USD",
    }))
    receipt = _created(_submit(client, root, {
        "settlement_date": day, "branch_id": books.north, "counterparty_id": buyer,
        "instrument_kind": "cash_box", "instrument_id": cash["id"], "amount_irr": carrying_value,
        "currency_code": "USD", "original_amount": "0.875", "reference": "Collection after return",
        "settlement_rate_effective_date": day, "settlement_rate_irr": carrying_rate,
        "settlement_rate_version": 1, "settlement_rate_source": _RATE_SOURCE,
    }, "commission-sale-collection"))
    posting = f"{root}/{receipt['id']}/posting"
    draft = _ok(client.put(posting, json={
        "version": None, "evidence": "Payment record",
        "allocations": [
            {"invoice_id": invoice, "amount_irr": carrying_value, "original_amount": "0.875"},
        ],
    }))
    _ok(client.post(f"{posting}/post", json=_approval(draft)))
    assert _ok(client.get(f"{root}/open-items", params={"as_of": day})) == []


def _check_refund_capacity(
    books: TradeDrafts, customer: str, cash: str, invoice_id: str, return_id: str, opening_id: str,
) -> None:
    manager = books.manager
    adjustment = f"{books.base}/stage2/settlement-adjustments"
    refund = _ok(manager.post(adjustment, json={
        "direction": "refund", "counterparty_id": customer, "amount_irr": "300",
        "reference": "Reviewed customer refund", "source_invoice_id": invoice_id,
    }))
    review_path = f"{adjustment}/{refund['id']}/posting"
    evidence = {
        "version": refund["version"], "document_date": "2026-12-24", "source_return_id": return_id,
        "instrument_kind": "cash_box", "instrument_id": cash, "evidence": "Actual cash refund",
    }
    refund_draft = _ok(manager.put(review_path, json=evidence))
    approval = _approval(refund_draft["journal"])
    refund_posted = _ok(manager.post(f"{review_path}/post", json=approval))
    assert {
        (line["account_code"], line["side"], line["amount_irr"])
        for line in refund_posted["journal"]["lines"]
    } == {("30207", "debit", "300"), ("10101", "credit", "300")}
    excess = _ok(manager.post(adjustment, json={
        "direction": "refund", "counterparty_id": customer, "amount_irr": "201",
        "reference": "Refund exceeding remaining balance",
        "source_invoice_id": invoice_id,
    }))
    _reject(manager.put(
        f"{adjustment}/{excess['id']}/posting", json={**evidence, "version": excess["version"]},
    ), "amount_irr")
    _check_credit_offset(books, customer, invoice_id, return_id, opening_id)


def _sold_with_opening_balance(books: TradeDrafts) -> tuple[str, dict, str, str]:
    # The customer's prior receivable belongs to the first journal, before stock and sales.
    customer = _register(books.manager, books.base, "counterparty", "customer-returned-sale")
    client, base = books.manager, books.base
    accounts = {
        row["code"]: row["id"] for row in _ok(client.get(f"{base}/chart-of-accounts/accounts"))
    }
    balanced = {"amount": "150", "unit": "rial"}
    opening = _created(_create_journal(client, base, {
        "request_key": "opening-balance-for-offset", "kind": "opening",
        "branch_id": books.north, "document_date": _OPENING_DATE,
        "description": "Open item from previous system", "lines": [
            {**balanced, "side": "debit", "account_id": accounts["10301"], "detail1_id": customer},
            {**balanced, "side": "credit", "account_id": accounts["50402"]},
        ],
    }))
    _ok(client.post(f"{base}/journals/{opening['id']}/post", json=_approval(opening)))
    invoice_path, references, customer = _sold(books, customer_id=customer)
    return invoice_path, references, customer, opening["id"]


def _check_credit_offset(
    books: TradeDrafts, customer: str, original_invoice: str, return_id: str, opening_id: str,
) -> None:
    client, base = books.manager, books.base
    path = f"{base}/imports/opening-invoices"
    preview = _upload(client, path, _standard(client, path, {
        "reference": "OPEN-OFFSET", "direction": "receipt", "counterparty_id": customer,
        "invoice_date": "2026-03-19", "amount_irr": "150", "source_journal_id": opening_id,
        "source_position": "1", "evidence": "Reviewed previous invoice evidence",
    }))
    [effect] = _confirm(client, path, preview)["effects"]
    path = f"{base}/stage2/settlement-adjustments"
    offset = _ok(client.post(path, json={
        "direction": "offset", "counterparty_id": customer, "amount_irr": "100",
        "reference": "Customer-approved offset", "source_invoice_id": original_invoice,
    }))
    review_path = f"{path}/{offset['id']}/posting"
    reviewed = _ok(client.put(review_path, json={
        "version": offset["version"], "document_date": "2026-12-24",
        "source_return_id": return_id, "target_invoice_id": effect["id"],
        "evidence": "Signed offset",
    }))
    _ok(client.post(f"{review_path}/post", json=_approval(reviewed["journal"])))
    items = _ok(client.get(
        f"{base}/settlements/receipt/open-items", params={"as_of": "2026-12-24"},
    ))
    target = next(item for item in items if item["invoice_id"] == effect["id"])
    assert (target["credited_irr"], target["open_irr"]) == ("100", "50")


def _check_return_variance(books: TradeDrafts) -> None:
    manager = books.manager
    variance = _ok(
        manager.get(
            f"{books.base}/financial-review/margin-variance",
            params={
                "start_date": "2026-12-21",
                "end_date": "2026-12-22",
                "comparison_start_date": "2026-12-15",
                "comparison_end_date": "2026-12-16",
            },
        )
    )
    assert variance["sales_return_change_irr"] == "-399"
    assert variance["delivery_effects_irr"]["assortment"] == "-399"
    assert variance["ledger_margin_change_irr"] == "-798"
    [item] = variance["items"]
    assert item["state"] == "comparison_only" and item["effects"]["mix"] is None
    assert (
        sum(
            int(row["amount_irr"])
            for row in _ok(manager.get(variance["evidence_path"]))["rows"]
            if row["kind"] == "sales_return"
        )
        == -399
    )
    grouped = _ok(
        manager.get(
            f"{books.base}/financial-review/profitability/item",
            params={"start_date": "2026-12-21", "end_date": "2026-12-22"},
        )
    )
    [item] = grouped["groups"]
    assert (item["net_revenue_irr"], item["net_cost_irr"], item["gross_profit_irr"]) == (
        "-800",
        "-401",
        "-399",
    )
    assert grouped["unallocated_ledger_irr"] == "0"
    evidence = _ok(manager.get(item["evidence_path"]))
    assert evidence["total"] == 2
    assert all(row["kind"] == "sales_return" and row["invoice_line_id"] for row in evidence["rows"])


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
    post_zero_opening(sales_books)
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

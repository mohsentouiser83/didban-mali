"""Verify Stage 2 commercial evidence through the normal API workflows."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import Engine, text

from tests import test_purchase_invoice_posting_api as purchases
from tests import test_sales_return_posting_api as sales
from tests import test_settlements_api as settlements
from tests.journal_helpers import post_zero_opening
from tests.test_inventory_reports_api import _post_landed_cost
from tests.test_journals_api import _OPENING_DATE
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_sales_dispatch_posting_api import _dispatch, _evidence
from tests.test_supplier_advance_applications_api import _pay_advance
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit
from tests.test_workbook_import_api import _confirm, _standard, _upload

admin = sales.admin
drafts = sales.drafts
books = sales.books
sales_books = sales.sales_books


def _post_opening_stock(books: TradeDrafts, item: str, *, quantity: str, value: str) -> None:
    manager = books.manager
    branches = _ok(manager.get(f"{books.base}/branches"))
    branch_code = next(branch["code"] for branch in branches if branch["id"] == books.north)
    source = {
        "date": _OPENING_DATE, "amount": value, "unit": "rial", "branch_code": branch_code,
    }
    path = f"{books.base}/imports/opening-inventory"
    preview = _upload(
        manager,
        path,
        _standard(
            manager,
            path,
            {
                **source,
                "side": "debit",
                "account_code": "10501",
                "stock_item_id": item,
                "stock_warehouse_id": books.warehouse,
                "stock_quantity": quantity,
            },
            {**source, "side": "credit", "account_code": "50402"},
        ),
    )
    [effect] = _confirm(manager, path, preview)["effects"]
    journal_path = f"{books.base}/journals/{effect['id']}"
    opening = _ok(manager.get(journal_path))
    _ok(manager.post(f"{journal_path}/post", json=_approval(opening)))


def test_confirmed_order_transfers_credit_to_delivery_and_invoice_once(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    documents, order_line, customer = sales.sales_api._sale_order(books, "credit-order", "2")
    order_path = documents.removesuffix("/documents/movement")
    item = _ok(manager.get(order_path))["lines"][0]["item_id"]
    _post_opening_stock(books, item, quantity="2", value="802")
    credit = f"{books.base}/stage2"
    _ok(
        manager.post(
            f"{credit}/credit-limits",
            json={
                "counterparty_id": customer,
                "limit_irr": "700",
                "valid_from": "2026-12-10",
            },
        )
    )
    limits = _ok(manager.get(f"{credit}/credit-limits", params={"counterparty_id": customer}))
    assert len(limits) == 1 and Decimal(limits[0]["limit_irr"]) == 700
    assert _ok(manager.get(f"{credit}/credit-limits")) == limits
    contract = _ok(
        manager.post(
            f"{credit}/contracts",
            json={
                "counterparty_id": customer,
                "contract_kind": "sale",
                "valid_from": "2026-12-10",
                "terms": {"reference": "test contract"},
            },
        )
    )
    contracts = _ok(manager.get(f"{credit}/contracts", params={"counterparty_id": customer}))
    assert [row["id"] for row in contracts] == [contract["id"]]
    assert _ok(manager.get(f"{credit}/contracts")) == contracts
    quote = _ok(manager.get(f"{order_path}/approval"))
    assert quote["approved_at"] is None
    approval = {key: quote[key] for key in ("version", "digest")}
    dispatch_path, delivery = _dispatch(books, documents, order_line, "1", "credit-dispatch")
    draft = _ok(manager.put(dispatch_path, json=_evidence()))
    assert manager.post(f"{dispatch_path}/post", json=_approval(draft)).status_code == 409
    _reject(
        manager.post(f"{order_path}/approve", json=approval),
        "exception_reason",
        status=409,
    )
    confirmed = _ok(
        manager.post(
            f"{order_path}/approve",
            json={
                **approval,
                "exception_reason": "Additional obligation approved against verified guarantee",
            },
        )
    )
    assert confirmed["credit_basis"]["after_irr"] == "800"
    assert _ok(manager.get(order_path))["status"] == "approved"
    _ok(manager.post(f"{dispatch_path}/post", json=_approval(draft)))

    def exposure() -> dict:
        return _ok(
            manager.get(
                f"{credit}/credit-snapshot",
                params={
                    "counterparty_id": customer,
                    "as_of": "2026-12-21",
                },
            )
        )

    partial = exposure()
    assert Decimal(partial["order_commitments_irr"]) == 400
    assert Decimal(partial["unbilled_deliveries_irr"]) == 400
    assert Decimal(partial["available_credit_irr"]) == -100
    invoice_path, _ = sales.sales_api._invoice(
        books,
        documents,
        order_line,
        "credit-invoice",
        "1",
        (delivery, "1"),
    )
    invoice = _ok(manager.put(invoice_path, json=sales.sales_api._review("CREDIT-INVOICE")))
    _ok(manager.post(f"{invoice_path}/post", json=_approval(invoice)))
    billed = exposure()
    assert Decimal(billed["order_commitments_irr"]) == 400
    assert Decimal(billed["open_receivables_irr"]) == 400
    assert Decimal(billed["unbilled_deliveries_irr"]) == 0
    assert Decimal(billed["available_credit_irr"]) == -100


def test_consignment_moves_physical_stock_at_zero_value_without_sellable_stock(
    books: TradeDrafts,
) -> None:
    client, base = books.manager, books.base
    order = _ok(client.get(books.documents.removesuffix("/documents")))
    root = f"{base}/stage2/consignments"
    record = _ok(
        client.post(
            root,
            json={
                "owner_id": order["counterparty_id"],
                "item_id": order["lines"][0]["item_id"],
                "warehouse_id": books.warehouse,
                "quantity": "3",
                "reference": "Custody receipt agreement",
            },
        )
    )
    assert [row["id"] for row in _ok(client.get(root))] == [record["id"]]
    movements = f"{root}/{record['id']}/movements"
    body = {"direction": "in", "quantity": "3", "document_date": "2026-12-15"}
    received = _created(_submit(client, movements, body, "consigned-in"))
    assert _created(_submit(client, movements, body, "consigned-in")) == received
    _reject(
        _submit(client, movements, {**body, "direction": "out", "quantity": "4"}, "over-return"),
        "quantity",
    )
    returned = _created(
        _submit(
            client,
            movements,
            {
                "direction": "out",
                "quantity": "1",
                "document_date": "2026-12-16",
            },
            "consigned-return",
        )
    )
    assert _ok(client.get(movements)) == [received, returned]
    endpoint = f"{base}/inventory/stock-documents"
    for direction, kind, expected in (
        ("in", "consignment_receipt", received), ("out", "consignment_return", returned),
    ):
        [row] = _ok(client.get(endpoint, params={"direction": direction, "document_type": kind}))
        assert row["id"] == expected["id"]
        assert Decimal(row["value_irr"]) == 0
        assert row["ownership"] == "consigned"
    [stock] = _ok(client.get(f"{base}/inventory/balances"))
    assert stock["ownership"] == "consigned"
    assert tuple(Decimal(stock[key]) for key in ("quantity", "value_irr", "sellable_quantity")) == (
        2,
        0,
        0,
    )
    assert _ok(client.get(f"{base}/journals")) == []


def test_inventory_allowance_posts_and_reverses_without_repricing_fifo(
    sales_books: TradeDrafts,
) -> None:
    post_zero_opening(sales_books)
    books = sales_books
    manager = books.manager
    sales.sales_api._stock(books, "2", "400")
    order = _ok(manager.get(books.documents.removesuffix("/documents")))
    base = f"{books.base}/stage2/valuation-actions"
    source = {
        "item_id": order["lines"][0]["item_id"],
        "warehouse_id": books.warehouse,
        "evidence": {"reference": "Reviewed market evidence"},
    }

    def adjust(kind: str, day: str, amount: str, nrv: str) -> dict:
        action = _ok(
            manager.post(
                base,
                json={
                    **source,
                    "action_kind": kind,
                    "as_of": day,
                    "amount_irr": amount,
                    "net_realizable_value_irr": nrv,
                },
            )
        )
        assert action["id"] in {row["id"] for row in _ok(manager.get(base))}
        path = f"{base}/{action['id']}/posting"
        draft = _ok(manager.put(path, json={"version": action["version"]}))
        approval = _approval(draft["journal"])
        denied = manager.post(f"{path}/post", json={**approval, "digest": "0" * 64})
        assert denied.status_code == 409
        posted = _ok(manager.post(f"{path}/post", json=approval))
        assert _ok(manager.post(f"{path}/post", json=approval)) == posted
        return posted

    posted = adjust("write_down", "2026-12-16", "100", "300")
    assert posted["valuation_basis"]["new_allowance_irr"] == "100"
    assert {line["side"] for line in posted["journal"]["lines"]} == {"debit", "credit"}
    restored = adjust("reversal", "2026-12-17", "100", "450")
    assert restored["valuation_basis"]["new_allowance_irr"] == "0"
    [stock] = _ok(manager.get(f"{books.base}/inventory/balances"))
    assert Decimal(stock["value_irr"]) == 400


def test_sale_of_opening_stock_requires_approval_of_the_fifo_margin_exception(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    documents, _, customer = sales.sales_api._sale_order(books, "opening-margin-party", "1")
    item = _ok(manager.get(documents.removesuffix("/documents/movement")))["lines"][0]["item_id"]
    _post_opening_stock(books, item, quantity="1", value="200")
    price = _ok(
        manager.post(
            f"{books.base}/stage2/price-rules",
            json={
                "item_id": item,
                "price_group": "wholesale",
                "valid_from": "2026-12-10",
                "min_quantity": "1",
                "unit_price_irr": "250",
                "margin_floor_irr": "75",
            },
        )
    )
    orders = f"{books.base}/trade/sale/orders"
    order = _created(
        _submit(
            manager,
            orders,
            {
                "order_date": "2026-12-13",
                "branch_id": books.north,
                "counterparty_id": customer,
                "lines": [
                    {
                        "item_id": item,
                        "quantity": "1",
                        "unit_price_irr": "250",
                        "price_rule_id": price["id"],
                    }
                ],
            },
            "opening-margin-sale",
        )
    )
    dispatch, _ = _dispatch(
        books,
        f"{orders}/{order['id']}/documents/movement",
        order["lines"][0]["id"],
        "1",
        "opening-margin-dispatch",
    )
    _reject(manager.put(dispatch, json=_evidence()), "margin_exception_reason")
    draft = _ok(
        manager.put(
            dispatch,
            json={
                **_evidence(),
                "margin_exception_reason": "Preapproved customer retention adjustment",
            },
        )
    )
    assert draft["margin_review"]["lines"][0]["margin_irr"] == "50"
    posted = _ok(manager.post(f"{dispatch}/post", json=_approval(draft)))
    assert posted["cost_irr"] == "200"


def test_posted_writeoff_consumes_allowance_and_reduces_the_open_receivable(
    sales_books: TradeDrafts,
) -> None:
    post_zero_opening(sales_books)
    books = sales_books
    _, invoice, customer = sales._sold(books)
    manager = books.manager
    root = f"{books.base}/stage2/settlement-adjustments"

    def adjust(kind: str, amount: str) -> dict:
        action = _ok(
            manager.post(
                root,
                json={
                    "direction": kind,
                    "counterparty_id": customer,
                    "amount_irr": amount,
                    "reference": "Reviewed debtor evidence",
                    "source_invoice_id": invoice["invoice_id"],
                },
            )
        )
        listed = _ok(manager.get(root, params={"source_invoice_id": invoice["invoice_id"]}))
        assert action["id"] in {row["id"] for row in listed}
        path = f"{root}/{action['id']}/posting"
        draft = _ok(
            manager.put(
                path,
                json={
                    "version": action["version"],
                    "document_date": "2026-12-20",
                    "evidence": "Reviewed invoice and recoverability evidence",
                },
            )
        )
        posted = _ok(manager.post(f"{path}/post", json=_approval(draft["journal"])))
        assert _ok(manager.post(f"{path}/post", json=_approval(draft["journal"]))) == posted
        return posted

    allowance = adjust("allowance", "200")
    assert allowance["adjustment_basis"]["allowance_delta_irr"] == "200"
    written_off = adjust("write_off", "300")
    assert written_off["adjustment_basis"]["allowance_delta_irr"] == "-200"
    [item] = _ok(
        manager.get(
            f"{books.base}/settlements/receipt/open-items",
            params={
                "as_of": "2026-12-21",
            },
        )
    )
    assert item["open_irr"] == "500"
    assert item["credited_irr"] == "300"
    credit = _ok(
        manager.get(
            f"{books.base}/stage2/credit-snapshot",
            params={
                "counterparty_id": customer,
                "as_of": "2026-12-21",
            },
        )
    )
    assert Decimal(credit["open_receivables_irr"]) == 500


def test_price_rule_tier_is_preserved_on_a_sales_order(sales_books: TradeDrafts) -> None:
    books = sales_books
    manager = books.manager
    source = _ok(manager.get(books.documents.removesuffix("/documents")))
    item = source["lines"][0]["item_id"]
    root = f"{books.base}/stage2"
    base_rule = {
        "item_id": item,
        "price_group": "wholesale",
        "valid_from": "2026-12-10",
        "valid_to": "2026-12-25",
        "min_quantity": "1",
        "unit_price_irr": "410",
    }
    standard = _ok(manager.post(f"{root}/price-rules", json=base_rule))
    bulk = _ok(
        manager.post(
            f"{root}/price-rules",
            json={**base_rule, "min_quantity": "5", "unit_price_irr": "380"},
        )
    )
    listed = _ok(manager.get(f"{root}/price-rules", params={"item_id": item}))
    assert {row["id"] for row in listed} == {standard["id"], bulk["id"]}
    assert _ok(manager.get(f"{root}/price-rules")) == listed
    criteria = {
        "item_id": item,
        "price_group": "wholesale",
        "order_date": "2026-12-14",
        "quantity": "5",
    }
    price = _ok(manager.get(f"{root}/effective-price", params=criteria))
    assert price["id"] == bulk["id"]
    assert Decimal(price["unit_price_irr"]) == 380
    assert (
        _ok(manager.get(f"{root}/effective-price", params={**criteria, "quantity": "4"}))["id"]
        == standard["id"]
    )
    assert (
        _ok(
            manager.get(
                f"{root}/effective-price",
                params={**criteria, "order_date": "2026-12-26"},
            )
        )
        is None
    )

    orders = f"{books.base}/trade/sale/orders"
    line = {"item_id": item, "quantity": "5", "unit_price_irr": "380", "price_rule_id": bulk["id"]}
    order = {
        "order_date": "2026-12-14",
        "branch_id": books.north,
        "counterparty_id": source["counterparty_id"],
        "lines": [line],
    }
    _reject(
        _submit(manager, orders, {**order, "lines": [{**line, "unit_price_irr": "381"}]}, "bad"),
        "lines.0.price_rule_id",
        status=409,
    )
    saved = _created(_submit(manager, orders, order, "priced-order"))
    assert saved["lines"][0]["price_rule_id"] == bulk["id"]
    assert saved["subtotal_irr"] == "1900"
    assert _created(_submit(manager, orders, order, "priced-order")) == saved

    quotes = f"{books.base}/trade/sale/quotes"
    quote_body = {
        "quoted_on": order["order_date"],
        "valid_until": "2026-12-24",
        "branch_id": books.north,
        "customer_id": source["counterparty_id"],
        "lines": [line],
    }
    offered = _created(_submit(manager, quotes, quote_body, "wholesale-quote"))
    assert _created(_submit(manager, quotes, quote_body, "wholesale-quote")) == offered
    path = f"{quotes}/{offered['id']}"
    _check_discount_scenarios(books, offered, path)
    channel = _created(
        manager.post(
            f"{books.base}/master-data/sales_channel",
            json={"code": "WHOLESALE", "name": "Wholesale"},
        )
    )
    acceptance = {
        "digest": offered["digest"],
        "order_date": "2026-12-18",
        "acceptance_evidence": "Customer acceptance references the quoted quantity and price",
        "sales_channel_id": channel["id"],
    }
    _reject(
        manager.post(f"{path}/convert", json={**acceptance, "digest": "0" * 64}),
        "digest",
        status=409,
    )
    converted = _ok(manager.post(f"{path}/convert", json=acceptance))
    assert _ok(manager.post(f"{path}/convert", json=acceptance)) == converted
    linked = _ok(manager.get(f"{orders}/{converted['order_id']}"))
    assert linked["subtotal_irr"] == "1900"
    assert linked["lines"][0]["price_rule_id"] == bulk["id"]
    assert (linked["sales_channel_id"], linked["sales_channel_name"]) == (
        channel["id"],
        "Wholesale",
    )
    assert (
        manager.post(f"{path}/convert", json={**acceptance, "sales_channel_id": None}).status_code
        == 409
    )


def _check_discount_scenarios(books: TradeDrafts, quote: dict, source_path: str) -> None:
    manager = books.manager
    path = f"{books.base}/financial-review/discount-scenarios"
    assumptions = {
        "quote_id": quote["id"],
        "quote_digest": quote["digest"],
        "line_position": 1,
        "alternatives": ["10"],
        "estimated_unit_cost_irr": "200",
    }
    comparison = _ok(manager.post(path, json=assumptions))
    assert comparison["source_path"] == source_path
    assert comparison["baseline"]["revenue_irr"] == "1900"
    assert comparison["alternatives"] == [
        {
            "discount_percent": "10",
            "unit_price_irr": "342",
            "revenue_irr": "1710",
            "discount_amount_irr": "190",
            "estimated_gross_margin_irr": "710",
        }
    ]
    unknown = _ok(manager.post(path, json={**assumptions, "estimated_unit_cost_irr": None}))
    assert unknown["alternatives"][0]["estimated_gross_margin_irr"] is None
    assert manager.post(path, json={**assumptions, "quote_digest": "0" * 64}).status_code == 409
    assert _ok(manager.get(source_path)) == quote


def test_matching_review_surfaces_exact_receipt_and_price_evidence(books: TradeDrafts) -> None:
    post_zero_opening(books)
    manager = books.manager
    order = _ok(manager.get(books.documents.removesuffix("/documents")))
    supplier = order["counterparty_id"]
    advance = _pay_advance(books, order["id"], supplier, settlements._cash_box(books))
    first = purchases._post_receipt(books, "receipt-one", "0.5", "100")
    second = purchases._post_receipt(books, "receipt-two", "0.75", "150")
    matches = ((first, "0.5"), (second, "0.75"))
    path, _ = purchases._invoice(books, "erroneous-price", "1.25", *matches, price="201")
    trial = _trial(books)
    reviewed = _ok(manager.get(f"{path}/match-review"))
    assert reviewed["match_status"] == "needs_review"
    assert reviewed["blocking_field"] == "lines.0.unit_price_irr"
    [line] = reviewed["lines"]
    assert (Decimal(line["unit_price_irr"]), Decimal(line["order_unit_price_irr"])) == (201, 200)
    assert {Decimal(row["received_value_irr"]) for row in line["matches"]} == {100, 150}
    assert _ok(manager.get(path)) is None
    assert _trial(books) == trial

    withdrawal = {"version": 1, "reason": "Supplier reissued the invoice at the agreed price"}
    released = _ok(manager.post(f"{path}/withdraw", json=withdrawal))
    assert _ok(manager.post(f"{path}/withdraw", json=withdrawal)) == released
    assert _ok(manager.get(f"{path}/match-review"))["match_status"] == "withdrawn"
    for receipt, available in ((first, "0.5"), (second, "0.75")):
        record = _ok(manager.get(f"{books.documents}/movement/{receipt['id']}"))
        assert Decimal(record["lines"][0]["available_match_quantity"]) == Decimal(available)
        assert record["lines"][0]["matches"]  # Withdrawn links remain historical evidence.
    _reject(
        manager.put(path, json=purchases._invoice_evidence("WITHDRAWN")),
        "version",
        status=409,
    )
    corrected, invoice = purchases._invoice(books, "corrected-price", "1.25", *matches)
    assert _ok(manager.get(f"{corrected}/match-review"))["match_status"] == "matched"
    draft = _ok(manager.put(corrected, json=purchases._invoice_evidence("CORRECTED")))
    posted = _ok(manager.post(f"{corrected}/post", json=_approval(draft)))
    assert posted["outstanding_irr"] == "250"
    assert _ok(manager.get(f"{corrected}/match-review"))["match_status"] == "posted"
    assert manager.post(f"{corrected}/withdraw", json=withdrawal).status_code == 409
    _reconcile_purchase(books, advance, corrected, invoice, first, second)


def _reconcile_purchase(
    books: TradeDrafts,
    advance: str,
    invoice_path: str,
    invoice: dict,
    first: dict,
    second: dict,
) -> None:
    manager = books.manager
    _post_landed_cost(books, second["lines"][0]["id"])
    root = f"{advance}/advance-applications"
    application = _created(
        _submit(
            manager,
            root,
            {
                "invoice_id": invoice["id"],
                "document_date": "2026-12-20",
                "amount_irr": "100",
                "evidence": "Apply the supplier advance to the corrected invoice",
            },
            "purchase-advance",
        )
    )
    _ok(manager.post(f"{root}/{application['id']}/post", json=_approval(application["journal"])))
    assert _ok(manager.get(invoice_path))["outstanding_irr"] == "150"
    returns = f"{books.base}/stage2/purchase-returns"
    returned = _created(
        _submit(
            manager,
            returns,
            {
                "invoice_id": invoice["id"],
                "invoice_line_id": invoice["lines"][0]["id"],
                "receipt_line_id": first["lines"][0]["id"],
                "document_date": "2026-12-22",
                "quantity": "0.25",
                "reference": "Returned from receipt one",
                "return_evidence": "Supplier accepted the return against the corrected invoice",
            },
            "purchase-return",
        )
    )
    path = f"{returns}/{returned['id']}/posting"
    draft = _ok(manager.put(path, json={}))
    _ok(manager.post(f"{path}/post", json=_approval(draft)))
    assert _ok(manager.get(invoice_path))["outstanding_irr"] == "100"
    assert _ok(manager.get(advance))["remaining_advance_irr"] == "80"
    trial = _trial(books)
    assert trial["10501"] == ("200", "0")
    assert trial["10598"] == ("80", "0")
    assert trial["30101"] == ("0", "100")


def _customer_advance(books: TradeDrafts, order_id: str, customer: str) -> str:
    manager = books.manager
    cash = settlements._cash_box(books)
    root = f"{books.base}/settlements/receipt"
    source = _created(
        _submit(
            manager,
            root,
            {
                "settlement_date": "2026-12-14",
                "sales_order_id": order_id,
                "branch_id": books.north,
                "counterparty_id": customer,
                "instrument_kind": "cash_box",
                "instrument_id": cash,
                "amount_irr": "300",
                "reference": "Paid before delivery",
            },
            "order-customer-advance",
        )
    )
    draft = _ok(settlements._prepare(books, source))
    path = f"{root}/{source['id']}"
    posted = _ok(manager.post(f"{path}/posting/post", json=_approval(draft)))
    assert posted["remaining_advance_irr"] == "300"
    return path


def test_sales_advance_and_return_reconcile_credit_inventory_and_ledger(
    sales_books: TradeDrafts,
) -> None:
    post_zero_opening(sales_books)
    books = sales_books
    manager = books.manager
    invoice_path, references, customer = sales._sold(books)
    order_id = invoice_path.split("/orders/", 1)[1].split("/", 1)[0]
    receipt = _customer_advance(books, order_id, customer)
    assert _ok(manager.get(invoice_path))["outstanding_irr"] == "800"
    root = f"{receipt}/advance-applications"
    application = _created(
        _submit(
            manager,
            root,
            {
                "invoice_id": references["invoice_id"],
                "document_date": "2026-12-20",
                "amount_irr": "300",
                "evidence": "Apply the advance on the same sales order",
            },
            "invoice-use",
        )
    )
    path = f"{root}/{application['id']}/post"
    posted = _ok(manager.post(path, json=_approval(application["journal"])))
    assert posted == _ok(manager.post(path, json=_approval(application["journal"])))
    assert _ok(manager.get(receipt))["remaining_advance_irr"] == "0"

    returned = _created(
        _submit(
            manager,
            f"{books.base}/stage2/sales-returns",
            {
                **references,
                "document_date": "2026-12-21",
                "quantity": "0.5",
                "stock_state": "available",
            },
            "return-after-advance",
        )
    )
    return_path = f"{books.base}/stage2/sales-returns/{returned['id']}/posting"
    return_draft = _ok(manager.put(return_path, json={}))
    _ok(manager.post(f"{return_path}/post", json=_approval(return_draft)))
    assert _ok(manager.get(invoice_path))["outstanding_irr"] == "300"

    as_of = f"{books.base}/settlements/receipt/open-items"
    [before] = _ok(manager.get(as_of, params={"as_of": "2026-12-19"}))
    assert before["open_irr"] == "800"
    [after] = _ok(manager.get(as_of, params={"as_of": "2026-12-21"}))
    assert (after["settled_irr"], after["credited_irr"], after["open_irr"]) == (
        "300",
        "200",
        "300",
    )
    trial = _trial(books)
    assert trial[settlements._CASH_ACCOUNT] == ("300", "0")
    assert trial[settlements._RECEIVABLE_ACCOUNT] == ("300", "0")
    assert trial.get(settlements._CUSTOMER_ADVANCE_ACCOUNT, ("0", "0")) == ("0", "0")

    credit = f"{books.base}/stage2"
    _ok(
        manager.post(
            f"{credit}/credit-limits",
            json={
                "counterparty_id": customer,
                "limit_irr": "600",
                "valid_from": "2026-12-14",
            },
        )
    )
    snapshot = _ok(
        manager.get(
            f"{credit}/credit-snapshot",
            params={
                "counterparty_id": customer,
                "as_of": "2026-12-21",
            },
        )
    )
    assert Decimal(snapshot["posted_headroom_irr"]) == 300
    before_invoice = _ok(
        manager.get(
            f"{credit}/credit-snapshot",
            params={
                "counterparty_id": customer,
                "as_of": "2026-12-16",
            },
        )
    )
    assert Decimal(before_invoice["open_receivables_irr"]) == 0
    assert Decimal(before_invoice["unbilled_deliveries_irr"]) == 800
    assert Decimal(snapshot["unbilled_deliveries_irr"]) == 0

    [stock] = _ok(
        manager.get(
            f"{books.base}/inventory/stock-watch",
            params={
                "as_of": "2026-12-22",
                "idle_days": 10,
                "expiry_days": 30,
            },
        )
    )
    assert Decimal(stock["quantity"]) == Decimal("0.5")
    assert Decimal(stock["sold_in_window"]) == 2
    assert stock["last_sale_on"] == "2026-12-15"
    assert stock["expiry_status"] == "unknown"
    assert not stock["idle"]


def test_approved_stocktake_surplus_supports_sale_and_return(sales_books: TradeDrafts) -> None:
    post_zero_opening(sales_books)
    books, manager = sales_books, sales_books.manager
    documents, order_line, _ = sales.sales_api._sale_order(books, "surplus-sale", "1")
    item = _ok(manager.get(documents.removesuffix("/documents/movement")))["lines"][0]["item_id"]
    chart = f"{books.base}/chart-of-accounts"
    accounts = {row["code"]: row["id"] for row in _ok(manager.get(f"{chart}/accounts"))}
    income = _created(
        manager.post(
            f"{chart}/accounts",
            json={
                "code": "60399",
                "parent_id": accounts["603"],
                "level": "subsidiary",
                "normal_balance": "credit",
                "title": "Stocktake surplus income",
            },
        )
    )["id"]
    base = f"{books.base}/stage2/stocktakes"
    count = _ok(
        manager.post(
            base,
            json={
                "warehouse_id": books.warehouse,
                "count_date": "2026-12-14",
                "reference": "Evidence A",
                "lines": [{"item_id": item, "counted_quantity": "1", "reason": "Verified surplus"}],
            },
        )
    )
    path = f"{base}/{count['id']}/posting"
    draft = _ok(
        manager.put(
            path,
            json={
                "count_version": 1,
                "journal_version": None,
                "income_account_id": income,
                "surpluses": [{"position": 1, "value_irr": "137", "evidence": "Cost evidence A"}],
            },
        )
    )
    _ok(manager.post(f"{path}/post", json={"count_version": 1, **_approval(draft)}))
    dispatch_path, delivery = _dispatch(books, documents, order_line, "1", "surplus-dispatch")
    dispatch = _ok(manager.put(dispatch_path, json=_evidence()))
    assert Decimal(dispatch["cost_irr"]) == 137
    _ok(manager.post(f"{dispatch_path}/post", json=_approval(dispatch)))
    invoice_path, invoice = sales.sales_api._invoice(
        books,
        documents,
        order_line,
        "surplus-invoice",
        "1",
        (delivery, "1"),
    )
    review = _ok(manager.put(invoice_path, json=sales.sales_api._review("SURPLUS-INVOICE")))
    _ok(manager.post(f"{invoice_path}/post", json=_approval(review)))
    returns = f"{books.base}/stage2/sales-returns"
    returned = _created(
        _submit(
            manager,
            returns,
            {
                "invoice_id": invoice["id"],
                "invoice_line_id": invoice["lines"][0]["id"],
                "dispatch_line_id": delivery["lines"][0]["id"],
                "reference": "Surplus item returned",
                "inspection_evidence": "Verified item",
                "document_date": "2026-12-21",
                "quantity": "1",
                "stock_state": "available",
            },
            "surplus-sale-return",
        )
    )
    return_path = f"{returns}/{returned['id']}/posting"
    return_draft = _ok(manager.put(return_path, json={}))
    assert Decimal(return_draft["restored_cost_irr"]) == 137
    _ok(manager.post(f"{return_path}/post", json=_approval(return_draft)))
    [balance] = _ok(manager.get(f"{books.base}/inventory/balances"))
    assert (Decimal(balance["quantity"]), Decimal(balance["value_irr"])) == (1, 137)


def test_price_rules_respect_branch_and_sales_channel_context(sales_books: TradeDrafts) -> None:
    books, manager = sales_books, sales_books.manager
    source = _ok(manager.get(books.documents.removesuffix("/documents")))
    item = source["lines"][0]["item_id"]
    channel = _created(
        manager.post(
            f"{books.base}/master-data/sales_channel",
            json={
                "code": "online-qa",
                "name": "Online QA",
            },
        )
    )["id"]
    root = f"{books.base}/stage2"
    price = {
        "item_id": item,
        "price_group": "retail",
        "valid_from": "2026-12-10",
        "min_quantity": "1",
        "unit_price_irr": "400",
    }
    common = _ok(manager.post(f"{root}/price-rules", json=price))
    north = _ok(
        manager.post(
            f"{root}/price-rules",
            json={
                **price,
                "branch_id": books.north,
                "unit_price_irr": "390",
            },
        )
    )
    online = _ok(
        manager.post(
            f"{root}/price-rules",
            json={
                **price,
                "branch_id": books.north,
                "sales_channel_id": channel,
                "unit_price_irr": "380",
            },
        )
    )
    criteria = {
        "item_id": item,
        "price_group": "retail",
        "order_date": "2026-12-14",
        "quantity": "2",
    }
    assert _ok(manager.get(f"{root}/effective-price", params=criteria))["id"] == common["id"]
    context = {**criteria, "branch_id": books.north}
    assert _ok(manager.get(f"{root}/effective-price", params=context))["id"] == north["id"]
    assert (
        _ok(
            manager.get(
                f"{root}/effective-price",
                params={
                    **context,
                    "sales_channel_id": channel,
                },
            )
        )["id"]
        == online["id"]
    )
    order = {
        "order_date": "2026-12-14",
        "counterparty_id": source["counterparty_id"],
        "branch_id": books.north,
        "sales_channel_id": channel,
        "lines": [
            {
                "item_id": item,
                "quantity": "2",
                "unit_price_irr": "390",
                "price_rule_id": north["id"],
            }
        ],
    }
    url = f"{books.base}/trade/sale/orders"
    _reject(_submit(manager, url, order, "wrong-context"), "lines.0.price_rule_id", status=409)
    order["lines"][0].update(unit_price_irr="380", price_rule_id=online["id"])
    saved = _created(_submit(manager, url, order, "right-context"))
    assert saved["subtotal_irr"] == "760"


def test_contract_price_is_applied_only_to_the_selected_contract(sales_books: TradeDrafts) -> None:
    from tests.test_trade_orders_api import _register

    books = sales_books
    manager = books.manager
    item = _ok(manager.get(books.documents.removesuffix("/documents")))["lines"][0]["item_id"]
    customer = _register(manager, books.base, "counterparty", "contract-price-customer")
    root = f"{books.base}/stage2"
    contract = _ok(
        manager.post(
            f"{root}/contracts",
            json={
                "counterparty_id": customer,
                "contract_kind": "sale",
                "valid_from": "2026-12-01",
                "terms": {"reference": "Contract price evidence"},
            },
        )
    )
    rule = {
        "item_id": item,
        "price_group": "Contract price",
        "valid_from": "2026-12-01",
        "min_quantity": "1",
        "unit_price_irr": "400",
    }
    general = _ok(manager.post(f"{root}/price-rules", json=rule))
    contracted = _ok(
        manager.post(
            f"{root}/price-rules",
            json={
                **rule,
                "contract_id": contract["id"],
                "unit_price_irr": "360",
            },
        )
    )
    params = {
        "item_id": item,
        "price_group": rule["price_group"],
        "order_date": "2026-12-19",
        "quantity": "2",
    }
    assert _ok(manager.get(f"{root}/effective-price", params=params))["id"] == general["id"]
    assert (
        _ok(
            manager.get(f"{root}/effective-price", params={**params, "contract_id": contract["id"]})
        )["id"]
        == contracted["id"]
    )
    body = {
        "order_date": "2026-12-19",
        "branch_id": books.north,
        "counterparty_id": customer,
        "lines": [
            {
                "item_id": item,
                "quantity": "2",
                "unit_price_irr": "360",
                "price_rule_id": contracted["id"],
            }
        ],
    }
    orders = f"{books.base}/trade/sale/orders"
    _reject(
        manager.post(
            orders, json=body, headers={"Idempotency-Key": "contract-price-without-contract"}
        ),
        "lines.0.price_rule_id",
        status=409,
    )
    order = _created(
        manager.post(
            orders,
            json={**body, "contract_id": contract["id"]},
            headers={"Idempotency-Key": "contract-price-order"},
        )
    )
    assert order["subtotal_irr"] == "720" and order["contract_id"] == contract["id"]


def test_legacy_group_limit_is_retired_and_personal_credit_is_enforced(
    sales_books: TradeDrafts, owner_engine: Engine,
) -> None:
    from tests.test_trade_orders_api import _register

    books = sales_books
    manager = books.manager
    customer = _register(manager, books.base, "counterparty", "legacy-credit-customer")
    profile_path = f"{books.base}/master-data/counterparty/{customer}/commercial-profile"
    profile = _ok(manager.put(
        profile_path,
        json={"version": 0, "role": "customer", "details": {"price_group": "retail"}},
    ))
    with owner_engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('didban.company_id', :company, true)"),
            {"company": books.company},
        )
        conn.execute(text("""
            UPDATE counterparty_commercial_profiles
            SET details = details || '{"credit_group": "Retail"}'::jsonb
            WHERE company_id = :company AND counterparty_id = :customer
        """), {"company": books.company, "customer": customer})
        conn.execute(text("""
            INSERT INTO commercial_credit_limits
                (id, company_id, credit_group, limit_irr, valid_from, version, created_by)
            SELECT gen_random_uuid(), company_id, 'Retail', 100, DATE '2026-12-01', 1, created_by
            FROM counterparty_commercial_profiles
            WHERE company_id = :company AND counterparty_id = :customer
        """), {"company": books.company, "customer": customer})

    assert _ok(manager.get(profile_path)) == profile
    assert _ok(manager.put(profile_path, json=profile)) == profile
    root = f"{books.base}/stage2"
    assert manager.get(f"{root}/credit-group-limits").status_code == 404
    assert manager.post(f"{root}/credit-group-limits", json={}).status_code == 404
    assert _ok(manager.get(f"{root}/credit-limits")) == []
    params = {"counterparty_id": customer, "as_of": "2026-12-19"}
    snapshot = _ok(manager.get(f"{root}/credit-snapshot", params=params))
    assert snapshot["limit_id"] is None and snapshot["available_credit_irr"] is None
    assert "credit_group" not in snapshot

    def approve(key: str):
        docs, _, _ = sales.sales_api._sale_order(books, key, "1", customer_id=customer)
        path = docs.removesuffix("/documents/movement")
        review = _ok(manager.get(f"{path}/approval"))
        return manager.post(f"{path}/approve", json={k: review[k] for k in ("version", "digest")})

    approval = _ok(approve("retired-group-order"))
    assert approval["credit_basis"]["limit_irr"] is None
    assert "credit_group" not in approval["credit_basis"]
    limit = _ok(manager.post(
        f"{root}/credit-limits",
        json={"counterparty_id": customer, "limit_irr": "500", "valid_from": "2026-12-01"},
    ))
    snapshot = _ok(manager.get(f"{root}/credit-snapshot", params=params))
    assert snapshot["limit_id"] == limit["id"]
    assert Decimal(snapshot["available_credit_irr"]) == 100
    _reject(approve("personal-limit-order"), "exception_reason", status=409)

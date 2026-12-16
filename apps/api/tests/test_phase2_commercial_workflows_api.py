"""Verify Stage 2 commercial evidence through the normal API workflows."""

from __future__ import annotations

from decimal import Decimal

from tests import test_purchase_invoice_posting_api as purchases
from tests import test_sales_return_posting_api as sales
from tests import test_settlements_api as settlements
from tests.test_inventory_reports_api import _post_landed_cost
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_supplier_advance_applications_api import _pay_advance
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit

admin = sales.admin
drafts = sales.drafts
books = sales.books
sales_books = sales.sales_books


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
    acceptance = {
        "digest": offered["digest"],
        "order_date": "2026-12-18",
        "acceptance_evidence": "Customer acceptance references the quoted quantity and price",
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


def test_matching_review_surfaces_exact_receipt_and_price_evidence(books: TradeDrafts) -> None:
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

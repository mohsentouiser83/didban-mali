"""VAT rule review and normalized fiscal evidence through the restricted API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests import test_purchase_invoice_posting_api as purchases
from tests import test_purchase_return_posting_api as returns
from tests import test_sales_invoice_posting_api as sales
from tests import test_settlements_api as settlements
from tests.reconciliation_helpers import inventory_control
from tests.test_access_api import _company
from tests.test_inventory_reports_api import _north_member
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_sales_dispatch_posting_api import _dispatch, _evidence, _receipt, _sale_order
from tests.test_trade_documents_api import TradeDrafts, _created, _document, _line, _reject, _submit
from tests.test_trade_orders_api import _branch, _register

pytestmark = pytest.mark.usefixtures("opened_ledger")

admin = purchases.admin
drafts = purchases.drafts
books = purchases.books
sales_books = settlements.sales_books


def _order(books: TradeDrafts) -> dict:
    return _ok(books.manager.get(books.documents.removesuffix("/documents")))


def _rule(
    books: TradeDrafts, *, amount: str = "10", direction: str = "purchase", **overrides
) -> dict:
    order = _order(books)
    item_id = order["lines"][0]["item_id"]
    root = f"{books.base}/tax/vat/items/{item_id}/{direction}/rules"
    return _created(
        books.manager.post(
            root,
            json={
                "previous_version": 0,
                "effective_from": "2026-12-01",
                "effective_through": "2026-12-31",
                "treatment": "taxable",
                "rate_percent": amount,
                "source_authority": "Synthetic rate authority for integration testing",
                "source_reference": "TEST-VAT-RULE-01",
                "source_issued_on": "2026-11-30",
                "scope_evidence": "Versioned test policy for the selected item and invoice dates",
                **overrides,
            },
        )
    )


def _approve_rule(books: TradeDrafts, rule: dict):
    return books.manager.post(
        f"{books.base}/tax/vat/rules/{rule['id']}/approve",
        json={"digest": rule["digest"]},
    )


def test_dated_vat_rate_versions_apply_to_the_posted_invoice_basis(
    books: TradeDrafts,
    admin: TestClient,
) -> None:
    manager = books.manager
    _, source, _ = returns._posted_bill(books)
    order = _order(books)
    preview = f"{books.base}/tax/vat/invoices/purchase/{order['id']}/{source['invoice_id']}/preview"
    trial = _trial(books)
    missing = _ok(manager.get(preview))
    assert missing["basis"] == "posted_invoice_lines"
    assert missing["basis_irr"] == "250"
    assert missing["calculated_vat_irr"] is None
    assert missing["lines"][0]["rule_id"] is None

    original = _rule(books)
    assert _rule(books) == original
    assert _ok(manager.get(preview))["calculated_vat_irr"] is None
    viewer = _north_member(admin, books, "tax-viewer", "viewer")
    path = f"{books.base}/tax/vat/rules/{original['id']}/approve"
    assert viewer.post(path, json={"digest": original["digest"]}).status_code == 403
    _reject(manager.post(path, json={"digest": "0" * 64}), "digest", status=409)
    assert _ok(_approve_rule(books, original)) == _ok(_approve_rule(books, original))
    priced = _ok(manager.get(preview))
    assert priced["calculated_vat_irr"] == "25"
    assert priced["lines"][0]["rule_version"] == 1

    overlapping = _rule(books, effective_from="2026-12-15", effective_through="2027-01-15")
    _reject(_approve_rule(books, overlapping), "effective_from", status=409)
    revised = _rule(books, amount="7.5", previous_version=1)
    listed = _ok(manager.get(f"{books.base}/tax/vat/rules"))
    assert {row["id"] for row in listed} == {original["id"], overlapping["id"], revised["id"]}
    assert _ok(manager.get(preview)) == priced
    _ok(_approve_rule(books, revised))
    exact = _ok(manager.get(preview))
    assert exact["calculated_vat_irr"] == "18.75"
    assert exact["fractional_rial"] is True
    assert exact["lines"][0]["rule_id"] == revised["id"]

    exempt = _rule(books, amount="0", previous_version=2, treatment="exempt")
    _ok(_approve_rule(books, exempt))
    result = _ok(manager.get(preview))
    assert result["lines"][0]["treatment"] == "exempt"
    assert result["calculated_vat_irr"] == "0"
    _ok(
        _approve_rule(
            books,
            _rule(
                books,
                amount="0",
                previous_version=3,
                treatment="exempt",
                effective_through="2026-12-10",
            ),
        )
    )
    assert _ok(manager.get(preview))["calculated_vat_irr"] is None
    assert _trial(books) == trial


def test_direct_purchase_discount_sets_stock_payable_and_vat_basis(books: TradeDrafts) -> None:
    manager, base = books.manager, books.base
    order = _order(books)
    day = "2026-12-14"
    lines = [{
        "item_id": order["lines"][0]["item_id"], "quantity": "2",
        "unit_price_irr": "250", "unit_discount": "50",
    }]
    preview = f"{base}/trade/purchase/direct-invoice-vat"
    body = {"document_date": day, "lines": lines}
    assert _ok(manager.post(preview, json=body)) == {
        "basis_irr": "400", "calculated_vat_irr": "0", "missing_rules": True,
        "fractional_rial": False,
    }
    _ok(_approve_rule(books, _rule(books)))
    assert _ok(manager.post(preview, json=body)) == {
        "basis_irr": "400", "calculated_vat_irr": "40", "missing_rules": False,
        "fractional_rial": False,
    }
    other = _register(manager, base, "item", "Unrated", unit="kg")
    mixed = {**body, "lines": [*lines, {**lines[0], "item_id": other}]}
    assert _ok(manager.post(preview, json=mixed)) == {
        "basis_irr": "800", "calculated_vat_irr": "40", "missing_rules": True,
        "fractional_rial": False,
    }
    direct = f"{base}/trade/purchase/direct-invoices"
    body.update(
        branch_id=books.north, warehouse_id=books.warehouse,
        counterparty_id=order["counterparty_id"],
    )
    _reject(_submit(manager, direct, {**body, "lines": [
        {**lines[0], "unit_discount": "251"},
    ]}, "invalid-discount"), "lines.0.unit_discount")
    result = _created(_submit(manager, direct, body, "discounted-purchase"))
    assert _created(_submit(manager, direct, body, "discounted-purchase")) == result
    invoice = result["invoice"]
    [line] = invoice["lines"]
    assert (line["unit_discount"], line["unit_price_irr"]) == ("50", "200")
    documents = f"{base}/trade/purchase/orders/{result['order_id']}/documents"
    receipt = _created(_submit(manager, f"{documents}/movement", _document(
        books.warehouse, _line(line["order_line_id"], "2", (line["id"], "2")),
    ), "discounted-receipt"))
    receipt_posting = f"{documents}/movement/{receipt['id']}/posting"
    draft = _ok(manager.put(receipt_posting, json=purchases._preparation(receipt, "400")))
    _ok(manager.post(f"{receipt_posting}/post", json=_approval(draft)))
    path = f"{documents}/invoice/{invoice['id']}/posting"
    evidence = {
        **purchases._invoice_evidence("DISCOUNTED-BILL"),
        "no_vat_confirmed": False, "recoverable_vat_confirmed": True,
    }
    _reject(manager.put(path, json={**evidence, "expected_vat_irr": "50"}), "expected_vat_irr")
    reviewed = _ok(manager.put(path, json={**evidence, "expected_vat_irr": "40"}))
    assert reviewed["payable_irr"] == "440"
    posted = _ok(manager.post(f"{path}/post", json=_approval(reviewed)))
    assert posted["outstanding_irr"] == "440"


def test_vat_preview_uses_the_discount_in_the_current_invoice_journal_draft(
    sales_books: TradeDrafts,
) -> None:
    books, manager = sales_books, sales_books.manager
    _ok(_approve_rule(books, _rule(books, direction="sale")))
    sales._stock(books, "2", "400")
    documents, order_line, _ = sales._sale_order(books, "discounted-tax", "2")
    _, movement = sales._post_delivery(
        books,
        documents,
        order_line,
        "2",
        "discounted-tax-dispatch",
        day=sales._DISPATCH_DATE,
    )
    posting, invoice = sales._invoice(
        books,
        documents,
        order_line,
        "discounted-tax-invoice",
        "2",
        (movement, "2"),
    )
    order_id = documents.split("/")[-3]
    path = f"{books.base}/tax/vat/invoices/sale/{order_id}/{invoice['id']}/preview"
    initial = _ok(manager.get(path))
    assert (initial["basis"], initial["calculated_vat_irr"]) == ("invoice_prices", "80")
    prepared = _ok(
        manager.put(
            posting,
            json={
                **sales._review("DISCOUNTED-TAX"),
                "discount": {"invoice_irr": "100", "evidence": "Reviewed agreement"},
            },
        )
    )
    reviewed = _ok(manager.get(path))
    assert (reviewed["basis"], reviewed["basis_irr"], reviewed["calculated_vat_irr"]) == (
        "prepared_invoice_lines",
        "700",
        "70",
    )
    assert (reviewed["journal_version"], reviewed["journal_digest"]) == (
        prepared["version"],
        prepared["digest"],
    )
    _ok(manager.post(f"{posting}/post", json=_approval(prepared)))
    assert _ok(manager.get(path)) == {**reviewed, "basis": "posted_invoice_lines"}


def test_posted_sales_vat_and_partial_return_use_the_discounted_line_basis(
    sales_books: TradeDrafts,
) -> None:
    books, manager = sales_books, sales_books.manager
    _ok(_approve_rule(books, _rule(books, direction="sale")))
    sales._stock(books, "2", "400")
    docs, source, _ = sales._sale_order(books, "taxable-sale", "2")
    _, movement = sales._post_delivery(
        books,
        docs,
        source,
        "2",
        "vat-dispatch",
        day=sales._DISPATCH_DATE,
    )
    posting, invoice = sales._invoice(books, docs, source, "vat-invoice", "2", (movement, "2"))
    evidence = {
        **sales._review("TAXABLE-SALE"),
        "no_vat_confirmed": False,
        "expected_vat_irr": "70",
        "vat_basis": "Reviewed taxable invoice with recorded discount",
        "discount": {"invoice_irr": "100", "evidence": "Reviewed agreement"},
    }
    _reject(manager.put(posting, json={**evidence, "expected_vat_irr": "80"}), "expected_vat_irr")
    prepared = _ok(manager.put(posting, json=evidence))
    assert (prepared["receivable_irr"], prepared["vat_irr"]) == ("770", "70")
    assert "30201" not in _trial(books)
    _ok(manager.post(f"{posting}/post", json=_approval(prepared)))
    assert _trial(books)["30201"] == ("0", "70")
    root = f"{books.base}/stage2/sales-returns"
    returned = _created(
        _submit(
            manager,
            root,
            {
                "invoice_id": invoice["id"],
                "invoice_line_id": invoice["lines"][0]["id"],
                "dispatch_line_id": movement["lines"][0]["id"],
                "document_date": "2026-12-21",
                "quantity": "1",
                "stock_state": "available",
                "reference": "Returned taxed sale",
                "inspection_evidence": "Checked original invoice and returned item",
            },
            "taxable-sales-return",
        )
    )
    correction = f"{root}/{returned['id']}/posting"
    draft = _ok(manager.put(correction, json={}))
    assert (draft["receivable_reduction_irr"], draft["vat_irr"]) == ("385", "35")
    _ok(manager.post(f"{correction}/post", json=_approval(draft)))
    assert _trial(books)["30201"] == ("0", "35")
    assert _ok(manager.get(posting))["outstanding_irr"] == "385"
    reconciliation = _ok(
        manager.get(
            f"{books.base}/tax/vat/reconciliation",
            params={"through_date": "2026-12-21", "branch_id": books.north},
        )
    )
    assert reconciliation["status"] == "matched"
    _, sales_vat = reconciliation["controls"]
    assert (sales_vat["source_irr"], sales_vat["ledger_irr"]) == ("35", "35")


def test_vat_on_billing_before_delivery_does_not_inflate_the_delivery_obligation(
    sales_books: TradeDrafts,
) -> None:
    books, manager = sales_books, sales_books.manager
    _ok(_approve_rule(books, _rule(books, direction="sale")))
    sales._stock(books, "2", "400")
    docs, source, _ = sales._sale_order(books, "taxable-before-delivery", "2")
    sales._map_delivery_obligation(books, sales._OBLIGATION_ACCOUNT, 0)
    posting, invoice = sales._invoice(
        books,
        docs,
        source,
        "vat-before-delivery",
        "2",
        day="2026-12-14",
    )
    reviewed = _ok(
        manager.put(
            posting,
            json={
                **sales._review("TAXABLE-PREBILL"),
                "billing_timing": "before_delivery",
                "delivery_obligation_evidence": "Reviewed advance billing right",
                "no_vat_confirmed": False,
                "expected_vat_irr": "80",
            },
        )
    )
    posted = _ok(manager.post(f"{posting}/post", json=_approval(reviewed)))
    assert (posted["undelivered_irr"], posted["receivable_irr"]) == ("800", "880")
    dispatch, _ = sales._matched_dispatch(
        books,
        docs,
        source,
        invoice,
        "taxable-matched-delivery",
        "2",
        "2",
    )
    draft = _ok(manager.put(dispatch, json=sales._evidence()))
    _ok(manager.post(f"{dispatch}/post", json=_approval(draft)))
    assert _ok(manager.get(posting))["undelivered_irr"] == "0"
    assert _trial(books)["30201"] == ("0", "80")


@pytest.mark.parametrize("recoverable", (True, False))
def test_posted_purchase_vat_and_partial_return_follow_the_reviewed_treatment(
    books: TradeDrafts,
    recoverable: bool,
) -> None:
    manager = books.manager
    _ok(_approve_rule(books, _rule(books)))
    movement = purchases._post_receipt(books, "vat-receipt", "1.25", "250")
    posting, invoice = purchases._invoice(books, "vat-bill", "1.25", (movement, "1.25"))
    evidence = {
        **purchases._invoice_evidence("VAT-BILL"),
        "no_vat_confirmed": False,
        "expected_vat_irr": "25",
        "vat_basis": "Reviewed recoverable tax evidence",
    }
    _reject(manager.put(posting, json=evidence), "recoverable_vat_confirmed")
    _reject(
        manager.put(
            posting,
            json={
                **evidence,
                "recoverable_vat_confirmed": True,
                "nonrecoverable_vat_confirmed": True,
            },
        ),
        "nonrecoverable_vat_confirmed",
    )
    field = "recoverable_vat_confirmed" if recoverable else "nonrecoverable_vat_confirmed"
    prepared = _ok(manager.put(posting, json={**evidence, field: True}))
    assert (prepared["payable_irr"], prepared["vat_irr"]) == ("275", "25")
    assert prepared["nonrecoverable_vat_irr"] == (None if recoverable else "25")
    _ok(manager.post(f"{posting}/post", json=_approval(prepared)))
    trial = _trial(books)
    assert trial.get("10401", ("0", "0")) == (("25", "0") if recoverable else ("0", "0"))
    assert trial["10501"] == (("250", "0") if recoverable else ("275", "0"))
    root = f"{books.base}/stage2/purchase-returns"
    returned = _created(
        _submit(
            manager,
            root,
            {
                "invoice_id": invoice["id"],
                "invoice_line_id": invoice["lines"][0]["id"],
                "receipt_line_id": movement["lines"][0]["id"],
                "document_date": "2026-12-21",
                "quantity": "0.5",
                "reference": "Returned taxed purchase",
                "return_evidence": "Checked supplier claim and original invoice",
            },
            "taxable-purchase-return",
        )
    )
    correction = f"{root}/{returned['id']}/posting"
    draft = _ok(manager.put(correction, json={}))
    assert (draft["payable_reduction_irr"], draft["inventory_cost_irr"], draft["vat_irr"]) == (
        "110",
        "100" if recoverable else "110",
        "10",
    )
    assert draft["nonrecoverable_vat_irr"] == (None if recoverable else "10")
    _ok(manager.post(f"{correction}/post", json=_approval(draft)))
    trial = _trial(books)
    assert trial.get("10401", ("0", "0")) == (("15", "0") if recoverable else ("0", "0"))
    assert trial["10501"] == (("150", "0") if recoverable else ("165", "0"))
    controls = _ok(
        manager.get(
            f"{books.base}/tax/vat/reconciliation",
            params={
                "through_date": "2026-12-21",
                "branch_id": books.north,
            },
        )
    )
    input_vat, _ = controls["controls"]
    expected = "15" if recoverable else "0"
    assert (controls["status"], input_vat["source_irr"], input_vat["ledger_irr"]) == (
        "matched",
        expected,
        expected,
    )
    assert _ok(manager.get(posting))["outstanding_irr"] == "165"


def test_late_nonrecoverable_vat_costs_are_split_and_reconciled(sales_books: TradeDrafts) -> None:
    books = sales_books
    manager = books.manager
    _ok(_approve_rule(books, _rule(books)))
    receipt_path, receipt, received = _receipt(
        books,
        "before-tax",
        "2026-12-13",
        (books.order_lines[0], "2", "400"),
    )
    _ok(manager.post(f"{receipt_path}/post", json=_approval(received)))
    order, line, _ = _sale_order(books, "before-vat", "0.5")
    _, early_issue = sales._post_delivery(
        books,
        order,
        line,
        "0.5",
        "before-vat",
        day="2026-12-14",
    )
    sale_path, sale_invoice = sales._invoice(
        books,
        order,
        line,
        "sale-before-vat",
        "0.5",
        (early_issue, "0.5"),
        day="2026-12-15",
    )
    sale = _ok(manager.put(sale_path, json=sales._review("SALE-BEFORE-VAT")))
    _ok(manager.post(f"{sale_path}/post", json=_approval(sale)))

    invoice_path, _ = purchases._invoice(books, "late-vat", "2", (receipt, "2"), day="2026-12-15")
    draft = _ok(
        manager.put(
            invoice_path,
            json={
                **purchases._invoice_evidence("LATE-VAT"),
                "no_vat_confirmed": False,
                "nonrecoverable_vat_confirmed": True,
                "expected_vat_irr": "40",
                "vat_basis": "Reviewed nonrecoverable purchase tax",
            },
        )
    )
    assert {
        (entry["account_code"], entry["side"], entry["amount_irr"]) for entry in draft["entries"]
    } >= {
        ("10501", "debit", "30"),
        ("70101", "debit", "10"),
        ("30101", "credit", "440"),
    }
    approval = _approval(draft)
    posted = _ok(manager.post(f"{invoice_path}/post", json=approval))
    assert _ok(manager.post(f"{invoice_path}/post", json=approval)) == posted

    order, line, _ = _sale_order(books, "after-vat", "1")
    sales._post_delivery(books, order, line, "1", "after-vat", day="2026-12-16")
    ledger = _trial(books)
    assert ledger["10501"] == ("110", "0")
    assert ledger["70101"] == ("330", "0")
    inventory = inventory_control(manager, books.base, "2026-12-16")
    assert (inventory["status"], inventory["ledger_irr"], inventory["stock_irr"]) == (
        "matched",
        "110",
        "110",
    )

    root = f"{books.base}/stage2/sales-returns"
    returned = _created(
        _submit(
            manager,
            root,
            {
                "invoice_id": sale_invoice["id"],
                "invoice_line_id": sale_invoice["lines"][0]["id"],
                "dispatch_line_id": early_issue["lines"][0]["id"],
                "document_date": "2026-12-17",
                "quantity": "0.5",
                "stock_state": "available",
                "reference": "Returned after the VAT cost",
                "inspection_evidence": "Checked original invoice and returned item",
            },
            "return-after-vat-cost",
        )
    )
    return_path = f"{root}/{returned['id']}/posting"
    review = _ok(manager.put(return_path, json={}))
    assert review["restored_cost_irr"] == "110"
    _ok(manager.post(f"{return_path}/post", json=_approval(review)))
    ledger = _trial(books)
    assert (ledger["10501"], ledger["70101"]) == (("220", "0"), ("220", "0"))


def test_late_purchase_vat_follows_transfer_stock_and_destination_sales(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    _ok(_approve_rule(books, _rule(books)))
    receipt_path, receipt, received = _receipt(
        books,
        "before-transfer",
        "2026-12-13",
        (books.order_lines[0], "2", "400"),
    )
    journal = _ok(manager.post(f"{receipt_path}/post", json=_approval(received)))
    invoice_path, _ = purchases._invoice(
        books,
        "tax-after-transfer",
        "2",
        (receipt, "2"),
        day="2026-12-17",
    )
    invoice_review = {
        **purchases._invoice_evidence("TAX-AFTER-TRANSFER"),
        "no_vat_confirmed": False,
        "nonrecoverable_vat_confirmed": True,
        "expected_vat_irr": "40",
    }
    before_transfer = _ok(manager.put(invoice_path, json=invoice_review))
    transfer_root = f"{books.base}/inventory/transfers"
    shared = {
        "document_id": str(uuid4()),
        "journal_id": journal["journal_id"],
        "item_id": _order(books)["lines"][0]["item_id"],
        "branch_id": books.north,
        "destination_warehouse_id": books.annex,
    }
    _created(
        manager.post(
            transfer_root,
            json={
                **shared,
                "line_id": str(uuid4()),
                "document_date": "2026-12-14",
                "source_warehouse_id": books.warehouse,
                "quantity": "1.5",
            },
        )
    )
    _ok(
        manager.post(
            f"{transfer_root}/receive",
            json={
                **shared,
                "line_id": str(uuid4()),
                "document_date": "2026-12-15",
                "transit_warehouse_id": books.annex,
                "quantity": "1",
            },
        )
    )
    order, line, _ = _sale_order(books, "annex-before-tax", "0.5")
    dispatch, _ = _dispatch(
        books,
        order,
        line,
        "0.5",
        "annex-before-tax",
        day="2026-12-16",
        warehouse=books.annex,
    )
    review = _ok(manager.put(dispatch, json=_evidence()))
    _ok(manager.post(f"{dispatch}/post", json=_approval(review)))

    _reject(
        manager.post(f"{invoice_path}/post", json=_approval(before_transfer)),
        "version",
        status=409,
    )
    prepared = _ok(
        manager.put(
            invoice_path,
            json={
                **invoice_review,
                "version": before_transfer["version"],
            },
        )
    )
    _ok(manager.post(f"{invoice_path}/post", json=_approval(prepared)))
    ledger = _trial(books)
    assert (ledger["10501"], ledger["70101"]) == (("330", "0"), ("110", "0"))
    for warehouse, expected in ((books.warehouse, "110"), (books.annex, "220")):
        cardex = _ok(
            manager.get(
                f"{books.base}/inventory/cardex",
                params={
                    "item_id": shared["item_id"],
                    "warehouse_id": warehouse,
                },
            )
        )
        assert cardex[-1]["value_balance_irr"] == expected
    received = _ok(
        manager.post(
            f"{transfer_root}/receive",
            json={
                **shared,
                "line_id": str(uuid4()),
                "document_date": "2026-12-18",
                "transit_warehouse_id": books.annex,
                "quantity": "0.5",
            },
        )
    )
    assert received["inbound"]["value_irr"] == "110"


def test_late_purchase_vat_uses_remaining_sold_quantity_after_an_earlier_return(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    _ok(_approve_rule(books, _rule(books)))
    receipt_path, receipt, received = _receipt(
        books,
        "before-return",
        "2026-12-13",
        (books.order_lines[0], "2", "400"),
    )
    _ok(manager.post(f"{receipt_path}/post", json=_approval(received)))
    order, line, _ = _sale_order(books, "before-return", "1")
    _, delivery = sales._post_delivery(books, order, line, "1", "before-return", day="2026-12-14")
    sale_path, sold_invoice = sales._invoice(
        books,
        order,
        line,
        "before-return",
        "1",
        (delivery, "1"),
        day="2026-12-15",
    )
    sale = _ok(manager.put(sale_path, json=sales._review("BEFORE-RETURN")))
    _ok(manager.post(f"{sale_path}/post", json=_approval(sale)))

    def return_part(day: str, expected: str) -> None:
        root = f"{books.base}/stage2/sales-returns"
        returned = _created(
            _submit(
                manager,
                root,
                {
                    "invoice_id": sold_invoice["id"],
                    "invoice_line_id": sold_invoice["lines"][0]["id"],
                    "dispatch_line_id": delivery["lines"][0]["id"],
                    "document_date": day,
                    "quantity": "0.25",
                    "stock_state": "available",
                    "reference": f"Returned on {day}",
                    "inspection_evidence": "Checked original invoice and returned item",
                },
                f"return-{day}",
            )
        )
        path = f"{root}/{returned['id']}/posting"
        review = _ok(manager.put(path, json={}))
        assert review["restored_cost_irr"] == expected
        _ok(manager.post(f"{path}/post", json=_approval(review)))

    return_part("2026-12-16", "50")
    invoice_path, _ = purchases._invoice(
        books,
        "vat-after-return",
        "2",
        (receipt, "2"),
        day="2026-12-17",
    )
    invoice = _ok(
        manager.put(
            invoice_path,
            json={
                **purchases._invoice_evidence("VAT-AFTER-RETURN"),
                "no_vat_confirmed": False,
                "nonrecoverable_vat_confirmed": True,
                "expected_vat_irr": "40",
            },
        )
    )
    _ok(manager.post(f"{invoice_path}/post", json=_approval(invoice)))
    ledger = _trial(books)
    assert (ledger["10501"], ledger["70101"]) == (("275", "0"), ("165", "0"))
    return_part("2026-12-18", "55")
    ledger = _trial(books)
    assert (ledger["10501"], ledger["70101"]) == (("330", "0"), ("110", "0"))


def test_purchase_vat_can_mix_recoverability_by_line_and_preserve_it_on_returns(
    books: TradeDrafts,
) -> None:
    manager = books.manager
    _ok(_approve_rule(books, _rule(books)))
    first = purchases._post_receipt(books, "recoverable-vat-receipt", "1", "200")
    second = purchases._post_receipt(books, "capitalized-vat-receipt", "1", "200")
    receipt_ids = [receipt["lines"][0]["id"] for receipt in (first, second)]
    invoices = f"{books.documents}/invoice"
    invoice = _created(
        _submit(
            manager,
            invoices,
            {
                **_document(
                    books.warehouse,
                    *[
                        _line(books.order_lines[0], "1", (receipt_id, "1"), price="200")
                        for receipt_id in receipt_ids
                    ],
                ),
                "document_date": "2026-12-14",
            },
            "mixed-vat-invoice",
        )
    )
    recoverable, capitalized = (line["id"] for line in invoice["lines"])
    path = f"{invoices}/{invoice['id']}/posting"
    review = {
        **purchases._invoice_evidence("MIXED-VAT"),
        "no_vat_confirmed": False,
        "expected_vat_irr": "40",
        "nonrecoverable_vat_line_ids": [capitalized],
    }
    _reject(manager.put(path, json=review), "recoverable_vat_confirmed")
    _reject(
        manager.put(
            path,
            json={
                **review,
                "nonrecoverable_vat_line_ids": [capitalized, capitalized],
            },
        ),
        "nonrecoverable_vat_line_ids",
    )
    prepared = _ok(manager.put(path, json={**review, "recoverable_vat_confirmed": True}))
    assert (prepared["payable_irr"], prepared["vat_irr"], prepared["nonrecoverable_vat_irr"]) == (
        "440",
        "40",
        "20",
    )
    assert prepared["nonrecoverable_vat_line_ids"] == [capitalized]
    _ok(manager.post(f"{path}/post", json=_approval(prepared)))
    ledger = _trial(books)
    assert (ledger["10501"], ledger["10401"]) == (("420", "0"), ("20", "0"))
    controls = _ok(
        manager.get(
            f"{books.base}/tax/vat/reconciliation",
            params={
                "through_date": "2026-12-20",
                "branch_id": books.north,
            },
        )
    )
    assert controls["status"] == "matched"
    assert controls["controls"][0]["source_irr"] == "20"

    return_root = f"{books.base}/stage2/purchase-returns"
    for idx, (invoice_line, quantity, inventory, vat) in enumerate(
        (
            (recoverable, "1", "200", "20"),
            (capitalized, "0.5", "110", "10"),
        )
    ):
        returned = _created(
            _submit(
                manager,
                return_root,
                {
                    "invoice_id": invoice["id"],
                    "invoice_line_id": invoice_line,
                    "receipt_line_id": receipt_ids[idx],
                    "document_date": f"2026-12-{21 + idx}",
                    "quantity": quantity,
                    "reference": "Returned taxed purchase",
                    "return_evidence": "Checked supplier claim and original invoice",
                },
                f"return-mixed-vat-{idx}",
            )
        )
        correction = f"{return_root}/{returned['id']}/posting"
        draft = _ok(manager.put(correction, json={}))
        assert (draft["inventory_cost_irr"], draft["vat_irr"], draft["nonrecoverable_vat_irr"]) == (
            inventory,
            vat,
            vat if invoice_line == capitalized else None,
        )
        _ok(manager.post(f"{correction}/post", json=_approval(draft)))
    ledger = _trial(books)
    assert ledger["10501"] == ("110", "0")
    assert ledger.get("10401", ("0", "0")) == ("0", "0")


def test_late_purchase_vat_excludes_goods_already_returned_to_supplier(books: TradeDrafts) -> None:
    manager = books.manager
    _ok(_approve_rule(books, _rule(books)))
    receipt = purchases._post_receipt(books, "before-supplier-return", "2", "400")
    receipt_line = receipt["lines"][0]["id"]
    path, first = purchases._invoice(books, "first-partial-bill", "1", (receipt, "1"))
    review = _ok(manager.put(path, json=purchases._invoice_evidence("FIRST-BILL")))
    _ok(manager.post(f"{path}/post", json=_approval(review)))

    def return_part(invoice: dict, day: str, quantity: str, expected: str) -> None:
        root = f"{books.base}/stage2/purchase-returns"
        returned = _created(
            _submit(
                manager,
                root,
                {
                    "invoice_id": invoice["id"],
                    "invoice_line_id": invoice["lines"][0]["id"],
                    "receipt_line_id": receipt_line,
                    "document_date": day,
                    "quantity": quantity,
                    "reference": "Returned purchase",
                    "return_evidence": "Checked supplier claim and original invoice",
                },
                f"supplier-return-{day}",
            )
        )
        path = f"{root}/{returned['id']}/posting"
        draft = _ok(manager.put(path, json={}))
        assert draft["inventory_cost_irr"] == expected
        _ok(manager.post(f"{path}/post", json=_approval(draft)))

    return_part(first, "2026-12-15", "1", "200")
    path, later = purchases._invoice(
        books,
        "later-partial-bill",
        "1",
        (receipt, "1"),
        day="2026-12-16",
    )
    review = _ok(
        manager.put(
            path,
            json={
                **purchases._invoice_evidence("LATER-BILL"),
                "no_vat_confirmed": False,
                "nonrecoverable_vat_confirmed": True,
                "expected_vat_irr": "20",
            },
        )
    )
    _ok(manager.post(f"{path}/post", json=_approval(review)))
    assert _trial(books)["10501"] == ("220", "0")
    return_part(later, "2026-12-17", "0.5", "110")
    assert _trial(books)["10501"] == ("110", "0")


def _return_shared_sale(books: TradeDrafts, sold_invoice: dict, dispatch: dict) -> None:
    manager = books.manager
    root = f"{books.base}/stage2/sales-returns"
    sale_return = _created(
        _submit(
            manager,
            root,
            {
                "invoice_id": sold_invoice["id"],
                "invoice_line_id": sold_invoice["lines"][0]["id"],
                "dispatch_line_id": dispatch["lines"][0]["id"],
                "document_date": "2026-12-18",
                "quantity": "1",
                "stock_state": "available",
                "reference": "Returned sale from shared stock",
                "inspection_evidence": "Reviewed original sale and supplier return adjustment",
            },
            "sale-return-shared-receipt",
        )
    )
    endpoint = f"{root}/{sale_return['id']}/posting"
    review = _ok(manager.put(endpoint, json={}))
    assert review["restored_cost_irr"] == "200"
    _ok(manager.post(f"{endpoint}/post", json=_approval(review)))


@pytest.mark.parametrize(("returned_index", "sell_first"), ((0, False), (1, False), (1, True)))
def test_mixed_purchase_vat_can_share_a_fifo_receipt(
    sales_books: TradeDrafts,
    returned_index: int,
    sell_first: bool,
) -> None:
    books = sales_books
    manager = books.manager
    _ok(_approve_rule(books, _rule(books)))
    receipt = purchases._post_receipt(books, "shared-vat-receipt", "2", "400")
    receipt_line_id = receipt["lines"][0]["id"]
    invoices = f"{books.documents}/invoice"
    line = _line(books.order_lines[0], "1", (receipt_line_id, "1"), price="200")
    invoice = _created(
        _submit(
            manager,
            invoices,
            {
                **_document(books.warehouse, line, line),
                "document_date": "2026-12-14",
            },
            "shared-vat-invoice",
        )
    )
    recoverable, capitalized = (line["id"] for line in invoice["lines"])
    path = f"{invoices}/{invoice['id']}/posting"
    review = _ok(
        manager.put(
            path,
            json={
                **purchases._invoice_evidence("SHARED-VAT"),
                "no_vat_confirmed": False,
                "expected_vat_irr": "40",
                "nonrecoverable_vat_line_ids": [capitalized],
                "recoverable_vat_confirmed": True,
            },
        )
    )
    _ok(manager.post(f"{path}/post", json=_approval(review)))
    trial = _trial(books)
    assert (trial["10501"], trial["10401"]) == (("420", "0"), ("20", "0"))
    if sell_first:
        order, order_line, _ = _sale_order(books, "before-shared-vat-return", "1")
        _, dispatch = sales._post_delivery(
            books,
            order,
            order_line,
            "1",
            "before-shared-vat-return",
            day="2026-12-15",
        )
        sale_path, sold_invoice = sales._invoice(
            books,
            order,
            order_line,
            "shared-vat-sale",
            "1",
            (dispatch, "1"),
            day="2026-12-16",
        )
        sale = _ok(manager.put(sale_path, json=sales._review("SHARED-VAT-SALE")))
        _ok(manager.post(f"{sale_path}/post", json=_approval(sale)))
        assert _trial(books)["70101"] == ("210", "0")

    def return_line(line_id: str, day: str) -> dict:
        root = f"{books.base}/stage2/purchase-returns"
        record = _created(
            _submit(
                manager,
                root,
                {
                    "invoice_id": invoice["id"],
                    "invoice_line_id": line_id,
                    "receipt_line_id": receipt_line_id,
                    "document_date": day,
                    "quantity": "1",
                    "reference": "Returned from a shared receipt",
                    "return_evidence": "Reviewed source line and supplier tax credit",
                },
                f"return-shared-vat-{day}",
            )
        )
        endpoint = f"{root}/{record['id']}/posting"
        draft = _ok(manager.put(endpoint, json={}))
        approval = _approval(draft)
        posted = _ok(manager.post(f"{endpoint}/post", json=approval))
        assert _ok(manager.post(f"{endpoint}/post", json=approval)) == posted
        return posted

    invoice_lines = (recoverable, capitalized)
    returned = return_line(invoice_lines[returned_index], "2026-12-17")
    assert (
        returned["inventory_cost_irr"],
        returned["payable_reduction_irr"],
        returned["vat_irr"],
    ) == ("210", "220", "20")
    assert returned["vat_cost_reallocation_irr"] == ("10" if returned_index == 0 else "-10")
    trial = _trial(books)
    expected = "0" if sell_first else "220" if returned_index == 0 else "200"
    assert trial.get("10501", ("0", "0")) == (expected, "0")
    assert trial.get("10401", ("0", "0")) == ("20" if returned_index == 1 else "0", "0")
    if sell_first:
        assert trial["70101"] == ("200", "0")
        _return_shared_sale(books, sold_invoice, dispatch)
        expected = "200"
    else:
        final = return_line(invoice_lines[1 - returned_index], "2026-12-18")
        assert final["inventory_cost_irr"] == expected
        assert final["vat_cost_reallocation_irr"] is None
        expected = "0"
    report = inventory_control(manager, books.base, "2026-12-18")
    assert (report["status"], report["ledger_irr"], report["stock_irr"]) == (
        "matched",
        expected,
        expected,
    )


def _observation(books: TradeDrafts) -> dict:
    return {
        "direction": "purchase",
        "branch_id": books.north,
        "fiscal_id": "ABC1230000000000000000",
        "subject": "original",
        "source_sha256": "a" * 64,
        "source_row": 18,
        "observation": {
            "report_version": "Synthetic workspace export v1",
            "document_date": "2026-12-13",
            "net_irr": "250",
            "vat_irr": "0",
            "other_levies_irr": "0",
            "gross_irr": "250",
            "observed_status": "unknown",
            "status_reference": "Original inquiry TEST-42",
        },
    }


def test_fiscal_comparison_preserves_unlinked_evidence_and_links_an_exact_posted_version(
    books: TradeDrafts,
    admin: TestClient,
) -> None:
    manager = books.manager
    posted_path, source, _ = returns._posted_bill(books)
    journal = _ok(manager.get(posted_path))
    trial = _trial(books)
    link = {
        "order_id": _order(books)["id"],
        "invoice_id": source["invoice_id"],
        "journal_version": journal["version"],
        "journal_digest": journal["digest"],
    }
    root = f"{books.base}/tax/fiscal-comparisons"
    unmatched = f"{books.base}/tax/fiscal-unmatched-invoices"
    scope = {"direction": "purchase", "fiscal_year": 1405, "branch_id": books.north}
    [pending] = _ok(manager.get(unmatched, params=scope))
    assert pending["invoice_id"] == source["invoice_id"]
    assert pending["journal_digest"] == journal["digest"]
    evidence = _observation(books)
    evidence["observation"]["vat_irr"] = "25"
    evidence["observation"]["gross_irr"] = "275"
    with ThreadPoolExecutor(max_workers=2) as pool:
        writes = [pool.submit(manager.post, root, json=evidence) for _ in range(2)]
        first, replay = [_created(write.result()) for write in writes]
    assert first == replay
    assert first["invoice_id"] is None
    assert first["snapshot"]["comparison_status"] == "unlinked"
    link_path = f"{root}/{first['id']}/link-invoice"
    _reject(
        manager.post(link_path, json={**link, "journal_digest": "0" * 64}), "invoice", status=409
    )
    linked = _created(manager.post(link_path, json=link))
    assert _created(manager.post(link_path, json=link)) == linked
    assert linked["supersedes_id"] == first["id"]
    assert linked["version"] == 2
    assert linked["journal_id"] == journal["journal_id"]
    assert _ok(manager.get(unmatched, params=scope)) == []
    assert linked["observed"]["observed_status"] == "unknown"
    assert linked["snapshot"]["comparison_status"] == "differences"
    assert set(linked["snapshot"]["differences"]) == {"document_date", "vat_irr", "gross_irr"}
    assert "counterparty_economic_code" in linked["snapshot"]["coverage_gaps"]
    assert _ok(manager.get(f"{root}/{first['id']}")) == first
    assert _ok(manager.get(root, params={"direction": "purchase"})) == [linked]
    _reject(
        manager.post(
            root,
            json={
                **evidence,
                "observation": {**evidence["observation"], "observed_status": "accepted"},
            },
        ),
        "source_row",
        status=409,
    )

    correction = _created(
        manager.post(
            root,
            json={
                **evidence,
                "source_row": 19,
                "fiscal_id": "ABC1230000000000000001",
                "subject": "correction",
                "reference_fiscal_id": evidence["fiscal_id"],
                "observation": {
                    **evidence["observation"],
                    "reason": "Corrected the reported tax amount",
                },
            },
        )
    )
    assert correction["snapshot"]["reference_found"] is True
    assert correction["snapshot"]["comparison_status"] == "unlinked"
    assert _trial(books) == trial

    south = _branch(admin, books.company, "South tax unit")
    other = _created(
        manager.post(
            root,
            json={
                **evidence,
                "branch_id": south,
                "source_row": 20,
                "fiscal_id": "ABC1230000000000000002",
            },
        )
    )
    viewer = _north_member(admin, books, "fiscal-viewer", "viewer")
    assert viewer.get(f"{root}/{other['id']}").status_code == 403
    assert len(_ok(viewer.get(root, params={"direction": "purchase"}))) == 2
    other_company = _company(admin, "Unrelated fiscal tenant")
    assert (
        manager.get(
            f"/api/companies/{other_company}/tax/fiscal-comparisons/{linked['id']}"
        ).status_code
        == 404
    )


def test_sale_fiscal_match_keeps_observed_acceptance_separate_from_local_posting(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    invoice_id, _ = settlements._posted_invoice(books, "fiscal-out")
    unmatched = f"{books.base}/tax/fiscal-unmatched-invoices"
    query = {"fiscal_year": 1405, "direction": "sale"}
    [source] = _ok(manager.get(unmatched, params=query))
    assert source["invoice_id"] == invoice_id
    _ok(_approve_rule(books, _rule(books, direction="sale", amount="0", treatment="zero_rated")))
    preview = _ok(
        manager.get(
            f"{books.base}/tax/vat/invoices/sale/{source['order_id']}/{invoice_id}/preview",
        )
    )
    assert preview["basis_irr"] == "800"
    assert preview["lines"][0]["treatment"] == "zero_rated"
    trial = _trial(books)
    root = f"{books.base}/tax/fiscal-comparisons"
    external = _observation(books)
    external["observation"].update(
        document_date=source["document_date"],
        net_irr="800",
        gross_irr="800",
        observed_status="accepted",
        status_reference="Observed test workspace result",
    )
    link = {
        field: source[field]
        for field in (
            "order_id",
            "invoice_id",
            "journal_version",
            "journal_digest",
        )
    }
    observed = _created(manager.post(root, json={**external, "direction": "sale", "invoice": link}))
    assert observed["snapshot"]["comparison_status"] == "matched_available_fields"
    assert observed["observed"]["observed_status"] == "accepted"
    assert observed["snapshot"]["journal_digest"] == source["journal_digest"]
    assert _ok(manager.get(unmatched, params=query)) == []
    assert _trial(books) == trial


def test_late_purchase_tax_routes_to_original_promotional_expense(books: TradeDrafts) -> None:
    manager = books.manager
    _ok(_approve_rule(books, _rule(books)))
    receipt_path, receipt, received = _receipt(
        books,
        "gift-before-tax",
        "2026-12-13",
        (books.order_lines[0], "2", "400"),
    )
    _ok(manager.post(f"{receipt_path}/post", json=_approval(received)))
    accounts = {
        row["code"]: row["id"]
        for row in _ok(manager.get(f"{books.base}/chart-of-accounts/accounts"))
    }
    root = f"{books.base}/inventory/promotional-issues"
    promotion = _ok(
        manager.post(
            root,
            json={
                "issue_id": str(uuid4()),
                "warehouse_id": books.warehouse,
                "item_id": _order(books)["lines"][0]["item_id"],
                "document_date": "2026-12-14",
                "quantity": "0.5",
                "expense_account_id": accounts["80102"],
                "reference": "Reviewed promotional gift before invoice",
            },
        )
    )
    journal = promotion["journal"]
    _ok(manager.post(f"{root}/{journal['id']}/post", json=_approval(journal)))
    invoice_path, _ = purchases._invoice(
        books, "gift-late-vat", "2", (receipt, "2"), day="2026-12-15"
    )
    draft = _ok(
        manager.put(
            invoice_path,
            json={
                **purchases._invoice_evidence("GIFT-LATE-VAT"),
                "no_vat_confirmed": False,
                "nonrecoverable_vat_confirmed": True,
                "expected_vat_irr": "40",
                "vat_basis": "Reviewed nonrecoverable purchase tax",
            },
        )
    )
    assert {
        (entry["account_code"], entry["side"], entry["amount_irr"]) for entry in draft["entries"]
    } >= {
        ("10501", "debit", "30"),
        ("80102", "debit", "10"),
        ("30101", "credit", "440"),
    }
    _ok(manager.post(f"{invoice_path}/post", json=_approval(draft)))
    balances = _trial(books)
    assert balances["10501"] == ("330", "0")
    assert balances["80102"] == ("110", "0")


def test_purchase_transit_capitalized_vat_reclassifies_on_physical_arrival(
    books: TradeDrafts,
) -> None:
    from tests.test_purchase_receipt_posting_api import _preparation
    from tests.test_purchase_receipt_posting_api import _receipt as receipt_draft

    manager = books.manager
    _ok(_approve_rule(books, _rule(books)))
    path, receipt = receipt_draft(books, "vat-transit", (books.order_lines[0], "2"))
    evidence = _preparation(receipt, "400")
    evidence.update(
        in_transit=True, control_evidence="Confirmed supplier invoice and control transfer"
    )
    draft = _ok(manager.put(path, json=evidence))
    _ok(manager.post(f"{path}/post", json=_approval(draft)))
    invoice_path, _ = purchases._invoice(books, "vat-transit-invoice", "2", (receipt, "2"))
    invoice = _ok(
        manager.put(
            invoice_path,
            json={
                **purchases._invoice_evidence("TAXED-TRANSIT"),
                "no_vat_confirmed": False,
                "expected_vat_irr": "40",
                "nonrecoverable_vat_confirmed": True,
                "vat_basis": "Approved nonrecoverable purchase tax",
            },
        )
    )
    _ok(manager.post(f"{invoice_path}/post", json=_approval(invoice)))
    assert _trial(books)["10502"] == ("440", "0")
    arrival = _ok(
        manager.post(
            f"{path}/arrivals",
            json={
                "arrival_id": str(uuid4()),
                "receipt_line_id": receipt["lines"][0]["id"],
                "document_date": "2026-12-17",
                "quantity": "1.5",
                "evidence": "Signed partial delivery",
            },
        )
    )
    journal = arrival["journal"]
    _ok(manager.post(f"{path}/arrivals/{journal['id']}/post", json=_approval(journal)))
    assert _trial(books)["10501"] == ("330", "0")
    assert _trial(books)["10502"] == ("110", "0")


def test_purchase_transit_late_capitalized_vat_routes_to_delivered_and_transit_stock(
    books: TradeDrafts,
) -> None:
    from tests.test_purchase_receipt_posting_api import _preparation
    from tests.test_purchase_receipt_posting_api import _receipt as receipt_draft

    manager = books.manager
    _ok(_approve_rule(books, _rule(books)))
    path, receipt = receipt_draft(books, "vat-after-transit", (books.order_lines[0], "2"))
    review = _preparation(receipt, "400")
    review.update(
        in_transit=True, control_evidence="Confirmed supplier invoice and control transfer"
    )
    draft = _ok(manager.put(path, json=review))
    _ok(manager.post(f"{path}/post", json=_approval(draft)))
    arrival = _ok(
        manager.post(
            f"{path}/arrivals",
            json={
                "arrival_id": str(uuid4()),
                "receipt_line_id": receipt["lines"][0]["id"],
                "document_date": "2026-12-15",
                "quantity": "1.5",
                "evidence": "Signed partial delivery",
            },
        )
    )
    journal = arrival["journal"]
    _ok(manager.post(f"{path}/arrivals/{journal['id']}/post", json=_approval(journal)))
    invoice_path, _ = purchases._invoice(
        books, "vat-after-arrival", "2", (receipt, "2"), day="2026-12-17"
    )
    invoice = _ok(
        manager.put(
            invoice_path,
            json={
                **purchases._invoice_evidence("TAXED-AFTER-TRANSIT"),
                "no_vat_confirmed": False,
                "expected_vat_irr": "40",
                "nonrecoverable_vat_confirmed": True,
                "vat_basis": "Approved nonrecoverable purchase tax",
            },
        )
    )
    assert len(invoice["linked_cost_journals"]) == 1
    _ok(manager.post(f"{invoice_path}/post", json=_approval(invoice)))
    assert _trial(books)["10501"] == ("330", "0")
    assert _trial(books)["10502"] == ("110", "0")


def test_supplier_return_reallocates_vat_after_partial_transit_arrival(books: TradeDrafts) -> None:
    from tests.test_purchase_receipt_posting_api import _preparation
    from tests.test_purchase_receipt_posting_api import _receipt as receipt_draft

    manager = books.manager
    _ok(_approve_rule(books, _rule(books)))
    path, receipt = receipt_draft(books, "return-transit-vat", (books.order_lines[0], "2"))
    review = _preparation(receipt, "400")
    review.update(in_transit=True, control_evidence="Documented control before receipt")
    draft = _ok(manager.put(path, json=review))
    _ok(manager.post(f"{path}/post", json=_approval(draft)))
    invoice_path, invoice = purchases._invoice(books, "partial-vat-transit", "1", (receipt, "1"))
    draft = _ok(
        manager.put(
            invoice_path,
            json={
                **purchases._invoice_evidence("PARTIAL-VAT-TRANSIT"),
                "no_vat_confirmed": False,
                "expected_vat_irr": "20",
                "nonrecoverable_vat_confirmed": True,
                "vat_basis": "Reviewed purchase tax",
            },
        )
    )
    _ok(manager.post(f"{invoice_path}/post", json=_approval(draft)))
    arrival = _ok(
        manager.post(
            f"{path}/arrivals",
            json={
                "arrival_id": str(uuid4()),
                "receipt_line_id": receipt["lines"][0]["id"],
                "document_date": "2026-12-17",
                "quantity": "1.5",
                "evidence": "Confirmed delivery",
            },
        )
    )
    journal = arrival["journal"]
    _ok(manager.post(f"{path}/arrivals/{journal['id']}/post", json=_approval(journal)))
    root = f"{books.base}/stage2/purchase-returns"
    returned = _created(
        _submit(
            manager,
            root,
            {
                "invoice_id": invoice["id"],
                "invoice_line_id": invoice["lines"][0]["id"],
                "receipt_line_id": receipt["lines"][0]["id"],
                "document_date": "2026-12-18",
                "quantity": "0.5",
                "reference": "Returned after arrival",
                "return_evidence": "Supplier credit",
            },
            "return-transit-vat",
        )
    )
    endpoint = f"{root}/{returned['id']}/posting"
    draft = _ok(manager.put(endpoint, json={}))
    assert draft["inventory_cost_irr"] == "105"
    assert draft["vat_cost_reallocation_irr"] == "-5"
    assert draft["payable_reduction_irr"] == "110"
    _ok(manager.post(f"{endpoint}/post", json=_approval(draft)))
    trial = _trial(books)
    assert sum(Decimal(trial[code][0]) for code in ("10501", "10502")) == 310

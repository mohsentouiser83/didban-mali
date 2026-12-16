"""Supplier returns reconcile the original receipt, payable and FIFO stock."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from tests import test_purchase_invoice_posting_api as purchase_api
from tests import test_sales_dispatch_posting_api as sales_api
from tests import test_settlements_api as settlement_api
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit

admin = purchase_api.admin
drafts = purchase_api.drafts
books = purchase_api.books


def _posted_bill(books: TradeDrafts, *, earlier_stock: bool = False) -> tuple[str, dict, str]:
    if earlier_stock:
        purchase_api._post_receipt(books, "earlier-fifo", "0.5", "100")
    receipt = purchase_api._post_receipt(books, "returned-receipt", "1.25", "250")
    path, invoice = purchase_api._invoice(books, "returned-bill", "1.25", (receipt, "1.25"))
    prepared = _ok(books.manager.put(path, json=purchase_api._invoice_evidence("RETURNED-BILL")))
    _ok(books.manager.post(f"{path}/post", json=_approval(prepared)))
    order = _ok(books.manager.get(books.documents.removesuffix("/documents")))
    return (
        path,
        {
            "invoice_id": invoice["id"],
            "invoice_line_id": invoice["lines"][0]["id"],
            "receipt_line_id": receipt["lines"][0]["id"],
            "reference": "Supplier merchandise return",
            "return_evidence": "Supplier accepted the return of the inspected receipt goods",
        },
        order["counterparty_id"],
    )


def _pay(books: TradeDrafts, invoice: str, supplier: str, cash: str, amount: str) -> None:
    manager = books.manager
    receipt = _created(
        settlement_api._receipt(
            manager,
            books,
            "prior-payment",
            supplier,
            cash,
            amount,
            direction="payment",
        )
    )
    prepared = _ok(settlement_api._prepare(books, receipt, (invoice, amount), direction="payment"))
    _ok(
        manager.post(
            f"{books.base}/settlements/payment/{receipt['id']}/posting/post",
            json=_approval(prepared),
        )
    )


def test_supplier_return_reduces_payable_and_records_supplier_claim(books: TradeDrafts) -> None:
    manager = books.manager
    invoice_path, source, supplier = _posted_bill(books)
    cash = settlement_api._cash_box(books)
    _pay(books, source["invoice_id"], supplier, cash, "150")
    root = f"{books.base}/stage2/purchase-returns"
    first = {**source, "document_date": "2026-12-21", "quantity": "0.25"}
    returned = _created(_submit(manager, root, first, "purchase-first"))
    assert _created(_submit(manager, root, first, "purchase-first")) == returned
    assert returned["receipt_line_id"] == source["receipt_line_id"]
    path = f"{root}/{returned['id']}/posting"
    draft = _ok(manager.put(path, json={}))
    assert (draft["payable_reduction_irr"], draft["inventory_cost_irr"]) == ("50", "50")
    assert (
        manager.post(
            f"{books.base}/journals/{draft['journal_id']}/post", json=_approval(draft)
        ).status_code
        == 409
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        posts = [
            pool.submit(manager.post, f"{path}/post", json=_approval(draft)) for _ in range(2)
        ]
        posted, replayed = [_ok(future.result()) for future in posts]
    assert posted == replayed
    assert _ok(manager.get(invoice_path))["outstanding_irr"] == "50"

    aging = f"{books.base}/settlements/payment/open-items"
    [after] = _ok(manager.get(aging, params={"as_of": "2026-12-21"}))
    assert (after["settled_irr"], after["credited_irr"], after["open_irr"]) == ("150", "50", "50")
    [before] = _ok(manager.get(aging, params={"as_of": "2026-12-20"}))
    assert before["open_irr"] == "100"
    other = _created(
        settlement_api._receipt(
            manager,
            books,
            "extra-payment",
            supplier,
            cash,
            "51",
            direction="payment",
        )
    )
    _reject(
        settlement_api._prepare(books, other, (source["invoice_id"], "51"), direction="payment"),
        "allocations.0.amount_irr",
    )

    second = _created(
        _submit(
            manager,
            root,
            {
                **source,
                "document_date": "2026-12-22",
                "quantity": "1",
            },
            "purchase-second",
        )
    )
    path = f"{root}/{second['id']}/posting"
    _reject(manager.put(path, json={}), "supplier_claim_account_id")
    accounts = _ok(manager.get(f"{books.base}/chart-of-accounts/accounts"))
    claim = next(row["id"] for row in accounts if row["code"] == "10404")
    review = _ok(manager.put(path, json={"supplier_claim_account_id": claim}))
    second_posted = _ok(manager.post(f"{path}/post", json=_approval(review)))
    assert (
        second_posted["payable_reduction_irr"],
        second_posted["supplier_claim_irr"],
        second_posted["inventory_cost_irr"],
    ) == ("50", "150", "200")
    assert _ok(manager.get(invoice_path))["outstanding_irr"] == "0"
    assert _ok(manager.get(aging, params={"as_of": "2026-12-22"})) == []
    trial = _trial(books)
    assert trial["10404"] == ("150", "0")
    assert trial["10101"] == ("0", "150")
    assert trial.get("10501", ("0", "0")) == ("0", "0")
    assert trial.get("30101", ("0", "0")) == ("0", "0")
    reconciled = _ok(manager.get(
        f"{books.base}/reconciliation/counterparty-ledger/payment",
        params={"through_date": "2026-12-22", "counterparty_id": supplier},
    ))
    assert reconciled["subledger_irr"] == reconciled["ledger_irr"] == "0"
    assert reconciled["status"] == "matched"
    later = _created(
        _submit(manager, root, {**first, "document_date": "2026-12-23"}, "over-return")
    )
    _reject(manager.put(f"{root}/{later['id']}/posting", json={}), "quantity")


def test_supplier_return_respects_fifo_and_existing_reservations(books: TradeDrafts) -> None:
    manager = books.manager
    _, source, _ = _posted_bill(books, earlier_stock=True)
    root = f"{books.base}/stage2/purchase-returns"
    returned = _created(
        _submit(
            manager,
            root,
            {
                **source,
                "document_date": "2026-12-22",
                "quantity": "0.25",
            },
            "wrong-fifo-layer",
        )
    )
    path = f"{root}/{returned['id']}/posting"
    _reject(manager.put(path, json={}), "receipt_line_id")

    documents, order_line, _ = sales_api._sale_order(books, "reserved-supplier-stock", "1.75")
    order = _ok(manager.get(documents.removesuffix("/documents/movement")))
    _created(
        manager.post(
            f"{books.base}/inventory/reservations",
            json={
                "order_id": order["id"],
                "order_line_id": order_line,
                "item_id": order["lines"][0]["item_id"],
                "warehouse_id": books.warehouse,
                "branch_id": books.north,
                "quantity": "1.75",
            },
        )
    )
    _reject(manager.put(path, json={}), "quantity")
    assert _ok(manager.get(f"{root}/{returned['id']}"))["journal_id"] is None
    [balance] = _ok(manager.get(f"{books.base}/inventory/balances"))
    assert Decimal(balance["quantity"]) == Decimal("1.75")
    assert Decimal(balance["reserved_quantity"]) == Decimal("1.75")


def test_payment_after_return_review_requires_fresh_approval(books: TradeDrafts) -> None:
    manager = books.manager
    invoice_path, source, supplier = _posted_bill(books)
    root = f"{books.base}/stage2/purchase-returns"
    returned = _created(
        _submit(
            manager,
            root,
            {**source, "document_date": "2026-12-21", "quantity": "1.25"},
            "return-reviewed-before-payment",
        )
    )
    path = f"{root}/{returned['id']}/posting"
    draft = _ok(manager.put(path, json={}))
    assert draft["payable_reduction_irr"] == "250"

    _pay(books, source["invoice_id"], supplier, settlement_api._cash_box(books), "150")
    _reject(manager.post(f"{path}/post", json=_approval(draft)), "version", status=409)
    assert _ok(manager.get(invoice_path))["outstanding_irr"] == "100"

    accounts = _ok(manager.get(f"{books.base}/chart-of-accounts/accounts"))
    claim_account = next(row["id"] for row in accounts if row["code"] == "10404")
    reviewed = _ok(
        manager.put(
            path,
            json={"version": draft["version"], "supplier_claim_account_id": claim_account},
        )
    )
    assert reviewed["digest"] != draft["digest"]
    _reject(manager.post(f"{path}/post", json=_approval(draft)), "version", status=409)
    posted = _ok(manager.post(f"{path}/post", json=_approval(reviewed)))
    assert (posted["payable_reduction_irr"], posted["supplier_claim_irr"]) == ("100", "150")

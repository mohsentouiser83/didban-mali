"""Supplier returns reconcile the original receipt, payable and FIFO stock."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

from tests import test_purchase_invoice_posting_api as purchase_api
from tests import test_sales_dispatch_posting_api as sales_api
from tests import test_settlements_api as settlement_api
from tests.reconciliation_helpers import trade_control
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit

pytestmark = pytest.mark.usefixtures("opened_ledger")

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
    register = f"{books.base}/trade/purchase/invoice-register"
    [candidate] = _ok(manager.get(register, params={"return_sources": True}))
    assert candidate["invoice_id"] == source["invoice_id"]
    cash = settlement_api._cash_box(books)
    _pay(books, source["invoice_id"], supplier, cash, "150")
    root = f"{books.base}/stage2/purchase-returns"
    first = {**source, "document_date": "2026-12-21", "quantity": "0.25"}
    returned = _created(_submit(manager, root, first, "purchase-first"))
    assert _created(_submit(manager, root, first, "purchase-first")) == returned
    assert returned["receipt_line_id"] == source["receipt_line_id"]
    assert _ok(manager.get(root, params={"invoice_id": source["invoice_id"]})) == [returned]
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
        posts = [pool.submit(manager.post, f"{path}/post", json=_approval(draft)) for _ in range(2)]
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
    reconciled = trade_control(manager, books.base, "2026-12-22", "payment", supplier)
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


def test_purchase_return_disposes_landed_cost_with_expense_and_separate_claim(
    books: TradeDrafts,
) -> None:
    from tests.test_inventory_reports_api import _post_landed_cost

    manager = books.manager
    invoice_path, source, supplier = _posted_bill(books)
    _post_landed_cost(books, source["receipt_line_id"], amount="100")
    chart = f"{books.base}/chart-of-accounts"
    accounts = {row["code"]: row["id"] for row in _ok(manager.get(f"{chart}/accounts"))}
    expense = _created(
        manager.post(
            f"{chart}/accounts",
            json={
                "code": "80199",
                "parent_id": accounts["801"],
                "level": "subsidiary",
                "normal_balance": "debit",
                "title": "Unrecoverable purchase freight",
            },
        )
    )["id"]
    root = f"{books.base}/stage2/purchase-returns"
    returned = _created(
        _submit(
            manager,
            root,
            {**source, "document_date": "2026-12-21", "quantity": "0.5"},
            "landed-return",
        )
    )
    path = f"{root}/{returned['id']}/posting"
    _reject(manager.put(path, json={}), "landed_evidence")
    draft = _ok(
        manager.put(
            path,
            json={
                "landed_expense_account_id": expense,
                "landed_claim_account_id": accounts["10404"],
                "landed_claim_counterparty_id": supplier,
                "landed_claim_irr": 15,
                "landed_evidence": (
                    "Carrier accepted 15 rial claim; remaining freight unrecoverable"
                ),
            },
        )
    )
    assert (
        draft["payable_reduction_irr"],
        draft["inventory_cost_irr"],
        draft["landed_expense_irr"],
        draft["landed_claim_irr"],
    ) == ("100", "140", "25", "15")
    _ok(manager.post(f"{path}/post", json=_approval(draft)))
    trial = _trial(books)
    assert trial["10501"] == ("150", "0")
    assert trial["10598"] == ("60", "0")
    assert trial["80199"] == ("25", "0")
    assert trial["10404"] == ("15", "0")
    assert _ok(manager.get(invoice_path))["outstanding_irr"] == "150"


def test_purchase_transit_landed_cost_follows_arrival_and_supplier_return(
    books: TradeDrafts,
) -> None:
    from uuid import uuid4

    from tests.test_inventory_reports_api import _post_landed_cost
    from tests.test_purchase_receipt_posting_api import _preparation, _receipt

    manager = books.manager
    path, receipt = _receipt(books, "transit-landed", (books.order_lines[0], "2"))
    review = _preparation(receipt, "400")
    review.update(in_transit=True, control_evidence="Supplier invoice and transfer of control")
    draft = _ok(manager.put(path, json=review))
    _ok(manager.post(f"{path}/post", json=_approval(draft)))
    invoice_path, invoice = purchase_api._invoice(
        books, "transit-landed-invoice", "2", (receipt, "2")
    )
    prepared = _ok(manager.put(invoice_path, json=purchase_api._invoice_evidence("TRANSIT-LANDED")))
    _ok(manager.post(f"{invoice_path}/post", json=_approval(prepared)))
    _post_landed_cost(books, receipt["lines"][0]["id"], amount="80")
    arrival = _ok(
        manager.post(
            f"{path}/arrivals",
            json={
                "arrival_id": str(uuid4()),
                "receipt_line_id": receipt["lines"][0]["id"],
                "document_date": "2026-12-17",
                "quantity": "1.5",
                "evidence": "Signed physical delivery",
            },
        )
    )
    assert Decimal(arrival["value_irr"]) == 360
    assert Decimal(arrival["journal"]["total_debit_irr"]) == 300
    journal = arrival["journal"]
    _ok(manager.post(f"{path}/arrivals/{journal['id']}/post", json=_approval(journal)))
    chart = f"{books.base}/chart-of-accounts"
    accounts = {row["code"]: row["id"] for row in _ok(manager.get(f"{chart}/accounts"))}
    expense = _created(
        manager.post(
            f"{chart}/accounts",
            json={
                "code": "80199",
                "parent_id": accounts["801"],
                "level": "subsidiary",
                "normal_balance": "debit",
                "title": "Unrecoverable purchase freight",
            },
        )
    )["id"]
    root = f"{books.base}/stage2/purchase-returns"
    returned = _created(
        _submit(
            manager,
            root,
            {
                "invoice_id": invoice["id"],
                "invoice_line_id": invoice["lines"][0]["id"],
                "receipt_line_id": receipt["lines"][0]["id"],
                "document_date": "2026-12-21",
                "quantity": "0.5",
                "reference": "Transit purchase return",
                "return_evidence": "Supplier accepts return",
            },
            "transit-landed-return",
        )
    )
    return_path = f"{root}/{returned['id']}/posting"
    draft = _ok(
        manager.put(
            return_path,
            json={
                "landed_expense_account_id": expense,
                "landed_evidence": "Freight not recoverable",
            },
        )
    )
    assert Decimal(draft["inventory_cost_irr"]) == 120
    assert Decimal(draft["landed_expense_irr"]) == 20
    _ok(manager.post(f"{return_path}/post", json=_approval(draft)))
    trial = _trial(books)
    assert trial["10501"] == ("200", "0") and trial["10502"] == ("100", "0")
    assert trial["10598"] == ("60", "0") and trial["80199"] == ("20", "0")


def test_freight_after_supplier_return_allocates_expense_claim_and_fifo(books: TradeDrafts) -> None:
    from uuid import uuid4

    from tests.test_inventory_reports_api import _map_cost_roles

    manager = books.manager
    _, source, supplier = _posted_bill(books)
    root = f"{books.base}/stage2/purchase-returns"
    returned = _created(
        _submit(
            manager,
            root,
            {**source, "document_date": "2026-12-21", "quantity": "0.5"},
            "before-freight",
        )
    )
    path = f"{root}/{returned['id']}/posting"
    draft = _ok(manager.put(path, json={}))
    _ok(manager.post(f"{path}/post", json=_approval(draft)))
    _map_cost_roles(books)
    chart = f"{books.base}/chart-of-accounts"
    accounts = {row["code"]: row["id"] for row in _ok(manager.get(f"{chart}/accounts"))}
    clearing = _created(
        manager.post(
            f"{chart}/accounts",
            json={
                "code": "10599",
                "parent_id": accounts["105"],
                "level": "subsidiary",
                "normal_balance": "debit",
                "title": "Branch clearing",
            },
        )
    )["id"]
    expense = _created(
        manager.post(
            f"{chart}/accounts",
            json={
                "code": "80199",
                "parent_id": accounts["801"],
                "level": "subsidiary",
                "normal_balance": "debit",
                "title": "Returned freight expense",
            },
        )
    )["id"]
    costs = f"{books.base}/inventory/linked-purchase-costs"
    value = {
        "correction_id": str(uuid4()),
        "receipt_line_id": source["receipt_line_id"],
        "document_date": "2026-12-22",
        "amount_irr": 100,
        "clearing_account_id": clearing,
        "reference": "Late freight",
        "returned_freight": True,
        "returned_expense_account_id": expense,
        "returned_claim_account_id": accounts["10404"],
        "returned_claim_counterparty_id": supplier,
        "returned_claim_irr": 15,
        "returned_evidence": "Carrier approved 15 rial claim; remaining share nonrecoverable",
    }
    review = _ok(manager.post(costs, json=value))
    assert review[0]["returned_share_irr"] == "40"
    approvals = [
        {"journal_id": row["journal"]["id"], **_approval(row["journal"])} for row in review
    ]
    _ok(manager.post(f"{costs}/{value['correction_id']}/post", json={"approvals": approvals}))
    trial = _trial(books)
    assert trial["10501"] == ("210", "0")
    assert trial["80199"] == ("25", "0")
    assert trial["10404"] == ("15", "0")
    assert trial["30198"] == ("0", "100")


@pytest.mark.parametrize(
    ("corrections", "freight", "claim", "carrying", "difference_irr", "inventory", "paid"),
    [
        ((100,), 30, 15, "140", "10", "210", False),
        ((100,), 30, 15, "140", "10", "210", True),
        ((-100,), 0, 0, "60", "-40", "90", False),
        ((100, -150), 30, 15, "80", "-50", "120", False),
    ],
)
def test_supplier_return_preserves_credit_after_linked_cost_correction(
    books: TradeDrafts, corrections, freight, claim, carrying, difference_irr, inventory, paid
) -> None:
    from uuid import uuid4

    from tests.test_inventory_reports_api import _map_cost_roles

    manager = books.manager
    _, source, supplier = _posted_bill(books)
    if paid:
        _pay(books, source["invoice_id"], supplier, settlement_api._cash_box(books), "250")
    _map_cost_roles(books)
    chart = f"{books.base}/chart-of-accounts"
    accounts = {row["code"]: row["id"] for row in _ok(manager.get(f"{chart}/accounts"))}

    def account(code: str, title: str) -> str:
        return _created(
            manager.post(
                f"{chart}/accounts",
                json={
                    "code": code,
                    "parent_id": accounts[code[:3]],
                    "level": "subsidiary",
                    "normal_balance": "debit",
                    "title": title,
                },
            )
        )["id"]

    clearing = account("10599", "Branch clearing")
    expense = account("80199", "Returned freight expense")
    difference = account("80198", "Return price difference")
    costs = f"{books.base}/inventory/linked-purchase-costs"
    for adjustment in corrections:
        key = str(uuid4())
        review = _ok(
            manager.post(
                costs,
                json={
                    "correction_id": key,
                    "receipt_line_id": source["receipt_line_id"],
                    "document_date": "2026-12-21",
                    "amount_irr": adjustment,
                    "clearing_account_id": clearing,
                    "reference": "Reviewed cost correction",
                },
            )
        )
        _ok(
            manager.post(
                f"{costs}/{key}/post",
                json={
                    "approvals": [
                        {"journal_id": row["journal"]["id"], **_approval(row["journal"])}
                        for row in review
                    ]
                },
            )
        )
    root = f"{books.base}/stage2/purchase-returns"
    returned = _created(
        _submit(
            manager,
            root,
            {
                **source,
                "document_date": "2026-12-22",
                "quantity": "0.5",
            },
            "after-correction",
        )
    )
    path = f"{root}/{returned['id']}/posting"
    assert manager.put(path, json={}).status_code in (400, 422)
    draft = _ok(
        manager.put(
            path,
            json={
                "supplier_claim_account_id": accounts["10404"] if paid else None,
                "linked_freight_irr": freight,
                "linked_claim_irr": claim,
                "landed_expense_account_id": expense,
                "landed_claim_account_id": accounts["10404"],
                "landed_claim_counterparty_id": supplier,
                "price_difference_account_id": difference,
                "linked_evidence": "Reviewed freight and independent supplier credit",
            },
        )
    )
    assert draft["inventory_cost_irr"] == carrying
    assert draft["payable_reduction_irr"] == ("0" if paid else "100")
    assert draft["supplier_claim_irr"] == ("100" if paid else "0")
    assert draft["linked_freight_expense_irr"] == str(freight - claim)
    assert draft["linked_freight_claim_irr"] == str(claim)
    assert draft["price_difference_irr"] == difference_irr
    _ok(manager.post(f"{path}/post", json=_approval(draft)))
    trial = _trial(books)
    assert trial["10501"] == (inventory, "0")
    assert trial.get("80199", ("0", "0")) == (str(freight - claim), "0")
    assert trial["80198"] == (str(max(0, int(difference_irr))), str(max(0, -int(difference_irr))))
    assert trial.get("10404", ("0", "0")) == (str(claim + (100 if paid else 0)), "0")

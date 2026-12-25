"""Cash settlement corrections preserve evidence and reopen dated invoice balances."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from tests import test_purchase_return_posting_api as purchase_return
from tests import test_sales_return_posting_api as sales_return
from tests import test_settlements_api as settlements
from tests.test_access_api import _login, _user
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit
from tests.test_trade_orders_api import _branch

pytestmark = pytest.mark.usefixtures("opened_ledger")

admin = settlements.admin
drafts = settlements.drafts
books = settlements.books
sales_books = settlements.sales_books

_REVERSAL_DATE = "2026-12-22"


def _two_bills(books: TradeDrafts) -> tuple[str, list[tuple[str, str]]]:
    results = []
    for key, quantity, amount in (("one", "0.5", "100"), ("two", "0.75", "150")):
        receipt = settlements._post_receipt(books, f"receipt-{key}", quantity, amount)
        path, invoice = settlements._purchase_invoice(
            books, f"bill-{key}", quantity, (receipt, quantity)
        )
        draft = _ok(books.manager.put(path, json=settlements._invoice_evidence(f"BILL-{key}")))
        _ok(books.manager.post(f"{path}/post", json=_approval(draft)))
        results.append((invoice["id"], amount))
    order = _ok(books.manager.get(books.documents.removesuffix("/documents")))
    return order["counterparty_id"], results


def _payment(
    books: TradeDrafts,
    supplier: str,
    cash: str,
    allocations: list[tuple[str, str]],
    *,
    key: str,
    amount: str,
) -> tuple[str, dict]:
    manager = books.manager
    settlement = _created(
        settlements._receipt(manager, books, key, supplier, cash, amount, direction="payment")
    )
    path = f"{books.base}/settlements/payment/{settlement['id']}"
    draft = _ok(settlements._prepare(books, settlement, *allocations, direction="payment"))
    return path, _ok(manager.post(f"{path}/posting/post", json=_approval(draft)))


def _reversal_body() -> dict[str, str]:
    return {"document_date": _REVERSAL_DATE, "reason": "Correct an erroneous cash posting"}


def test_reversal_reopens_both_invoices_and_preserves_prior_aging(books: TradeDrafts) -> None:
    manager = books.manager
    supplier, invoices = _two_bills(books)
    cash = settlements._cash_box(books)
    path, payment = _payment(books, supplier, cash, invoices, key="both-bills", amount="260")
    body = _reversal_body()
    root = f"{path}/reversals"
    reversal = _created(_submit(manager, root, body, "reverse-both"))
    assert reversal["reverses_id"] == payment["journal_id"]
    assert reversal["status"] == "draft"
    assert _created(_submit(manager, root, body, "reverse-both")) == reversal
    endpoint = f"{root}/{reversal['id']}"
    assert _ok(manager.get(endpoint)) == reversal

    aging = f"{books.base}/settlements/payment/open-items"
    assert _ok(manager.get(aging, params={"as_of": _REVERSAL_DATE})) == []
    rejected = manager.post(
        f"{books.base}/journals/{reversal['id']}/post", json=_approval(reversal)
    )
    assert rejected.status_code == 409
    _reject(
        manager.post(
            f"{endpoint}/post", json={"version": reversal["version"], "digest": "0" * 64}
        ),
        "version",
        status=409,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        posts = [
            pool.submit(manager.post, f"{endpoint}/post", json=_approval(reversal))
            for _ in range(2)
        ]
        posted, replayed = [_ok(future.result()) for future in posts]
    assert posted == replayed
    assert posted["status"] == "posted"
    assert _created(_submit(manager, root, body, "reverse-both")) == posted

    settlement = _ok(manager.get(path))
    assert (settlement["status"], settlement["reversal_id"]) == ("reversed", posted["id"])
    assert settlement["allocations"] == payment["allocations"]
    assert settlement["advance_irr"] == "10"
    assert _ok(manager.get(aging, params={"as_of": "2026-12-21"})) == []
    opened = _ok(manager.get(aging, params={"as_of": _REVERSAL_DATE}))
    assert {item["invoice_id"]: item["open_irr"] for item in opened} == dict(invoices)
    assert {item["settled_irr"] for item in opened} == {"0"}

    trial = _trial(books)
    assert trial[settlements._PAYABLE_ACCOUNT] == ("0", "250")
    assert trial.get(settlements._CASH_ACCOUNT, ("0", "0")) == ("0", "0")
    assert trial.get(settlements._SUPPLIER_ADVANCE_ACCOUNT, ("0", "0")) == ("0", "0")

    _verify_replacement_payment(books, supplier, cash, invoices[0])


def _verify_replacement_payment(
    books: TradeDrafts,
    supplier: str,
    cash: str,
    invoice: tuple[str, str],
) -> None:
    manager = books.manager
    backdated = _created(
        settlements._receipt(
            manager, books, "too-early", supplier, cash, invoice[1], direction="payment"
        )
    )
    _reject(
        settlements._prepare(books, backdated, invoice, direction="payment"),
        "allocations.0.invoice_id",
    )
    root = f"{books.base}/settlements/payment"
    replacement = _created(
        _submit(
            manager,
            root,
            {
                "settlement_date": _REVERSAL_DATE,
                "branch_id": books.north,
                "counterparty_id": supplier,
                "instrument_kind": "cash_box",
                "instrument_id": cash,
                "amount_irr": invoice[1],
                "reference": "Replacement payment",
            },
            "replacement-payment",
        )
    )
    reviewed = _ok(settlements._prepare(books, replacement, invoice, direction="payment"))
    result = _ok(
        manager.post(f"{root}/{replacement['id']}/posting/post", json=_approval(reviewed))
    )
    assert result["allocated_irr"] == invoice[1]


def test_posted_return_blocks_previously_reviewed_settlement_reversal(books: TradeDrafts) -> None:
    manager = books.manager
    _, source, supplier = purchase_return._posted_bill(books)
    cash = settlements._cash_box(books)
    path, payment = _payment(
        books, supplier, cash, [(source["invoice_id"], "150")], key="prior-payment", amount="150"
    )
    root = f"{path}/reversals"
    reversal = _created(_submit(manager, root, _reversal_body(), "reverse-payment"))

    returns = f"{books.base}/stage2/purchase-returns"
    returned = _created(
        _submit(
            manager,
            returns,
            {**source, "document_date": "2026-12-21", "quantity": "0.25"},
            "return-depends-on-payment",
        )
    )
    return_path = f"{returns}/{returned['id']}/posting"
    review = _ok(manager.put(return_path, json={}))
    _ok(manager.post(f"{return_path}/post", json=_approval(review)))

    endpoint = f"{root}/{reversal['id']}"
    assert manager.post(f"{endpoint}/post", json=_approval(reversal)).status_code == 409
    assert _ok(manager.get(endpoint))["status"] == "draft"
    assert _ok(manager.get(path)) == payment


def test_customer_return_uses_receivable_reopened_by_cash_receipt_reversal(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    invoice_path, source, customer = sales_return._sold(books)
    cash = settlements._cash_box(books)
    receipt = _created(settlements._receipt(manager, books, "collect", customer, cash, "800"))
    path = f"{books.base}/settlements/receipt/{receipt['id']}"
    draft = _ok(settlements._prepare(books, receipt, (source["invoice_id"], "800")))
    _ok(manager.post(f"{path}/posting/post", json=_approval(draft)))
    assert _ok(manager.get(invoice_path))["outstanding_irr"] == "0"
    reversal = _created(_submit(manager, f"{path}/reversals", _reversal_body(), "reverse-receipt"))
    _ok(manager.post(f"{path}/reversals/{reversal['id']}/post", json=_approval(reversal)))
    assert _ok(manager.get(invoice_path))["outstanding_irr"] == "800"

    body = {**source, "quantity": "0.5", "stock_state": "available"}
    returns = f"{books.base}/stage2/sales-returns"
    older = _created(
        _submit(manager, returns, {**body, "document_date": "2026-12-21"}, "before-reversal")
    )
    _reject(manager.put(f"{returns}/{older['id']}/posting", json={}), "document_date", status=409)
    returned = _created(
        _submit(manager, returns, {**body, "document_date": _REVERSAL_DATE}, "after-reversal")
    )
    return_path = f"{returns}/{returned['id']}/posting"
    review = _ok(manager.put(return_path, json={}))
    posted = _ok(manager.post(f"{return_path}/post", json=_approval(review)))
    assert posted["receivable_reduction_irr"] == "200"
    assert _ok(manager.get(invoice_path))["outstanding_irr"] == "600"


def test_reversal_approval_requires_access_to_allocated_invoice_branch(
    admin: TestClient, books: TradeDrafts
) -> None:
    manager = books.manager
    other_branch = _branch(admin, books.company, "Settlement branch")
    invoice, supplier = settlements._posted_bill(books)
    cash = settlements._cash_box(books)
    root = f"{books.base}/settlements/payment"
    payment = _created(
        _submit(
            manager,
            root,
            {
                "settlement_date": settlements._SETTLEMENT_DATE,
                "branch_id": other_branch,
                "counterparty_id": supplier,
                "instrument_kind": "cash_box",
                "instrument_id": cash,
                "amount_irr": "250",
                "reference": "Payment allocated across branches",
            },
            "cross-branch-settlement",
        )
    )
    path = f"{root}/{payment['id']}"
    draft = _ok(settlements._prepare(books, payment, (invoice, "250"), direction="payment"))
    _ok(manager.post(f"{path}/posting/post", json=_approval(draft)))
    reversal = _created(
        _submit(manager, f"{path}/reversals", _reversal_body(), "cross-branch-reversal")
    )
    _user(admin, "settlement-branch-manager")
    _created(
        admin.post(
            f"{books.base}/members",
            json={
                "email": "settlement-branch-manager@example.com",
                "profile_ids": ["finance_manager"],
                "branch_scope": "selected",
                "branch_ids": [other_branch],
            },
        )
    )
    restricted = _login("settlement-branch-manager@example.com")
    endpoint = f"{path}/reversals/{reversal['id']}"
    assert _ok(restricted.get(endpoint))["status"] == "draft"
    denied = restricted.post(f"{endpoint}/post", json=_approval(reversal))
    assert denied.status_code == 403
    assert _ok(manager.get(path))["status"] == "posted"
    assert _ok(manager.post(f"{endpoint}/post", json=_approval(reversal)))["status"] == "posted"

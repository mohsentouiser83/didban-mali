"""Verify approved delivery revenue and FIFO cost through the sales workflow."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import UUID

import pytest
from httpx import Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from tests import test_purchase_receipt_posting_api
from tests.test_purchase_receipt_posting_api import (
    _CLEARING_ACCOUNT,
    _INVENTORY_ACCOUNT,
    _approval,
    _assert_no_generic_correction,
    _ok,
    _preparation,
    _trial,
)
from tests.test_trade_documents_api import TradeDrafts, _created, _document, _line, _reject, _submit
from tests.test_trade_orders_api import _register

admin = test_purchase_receipt_posting_api.admin
drafts = test_purchase_receipt_posting_api.drafts
books = test_purchase_receipt_posting_api.books

_UNBILLED_ACCOUNT = "10405"
_REVENUE_ACCOUNT = "60101"
_COGS_ACCOUNT = "70101"
_ORDER_DATE = "2026-12-13"
_LATER_RECEIPT_DATE = "2026-12-14"
_DISPATCH_DATE = "2026-12-15"


@pytest.fixture
def sales_books(books: TradeDrafts) -> TradeDrafts:
    chart = f"{books.base}/chart-of-accounts"
    response = books.manager.get(f"{chart}/accounts")
    assert response.status_code == 200, response.text
    parent = next(account["id"] for account in response.json() if account["code"] == "104")
    account = _created(
        books.manager.post(
            f"{chart}/accounts",
            json={
                "code": _UNBILLED_ACCOUNT,
                "parent_id": parent,
                "level": "subsidiary",
                "normal_balance": "debit",
                "title": "Unbilled sales to customers",
                "detail1": {"type": "counterparty", "required": True},
            },
        )
    )
    _ok(
        books.manager.put(
            f"{chart}/roles/unbilled_sales", json={"account_id": account["id"], "version": 0}
        )
    )
    return books


def _receipt(
    books: TradeDrafts, key: str, day: str, *lines: tuple[str, str, str]
) -> tuple[str, dict, dict]:
    movements = f"{books.documents}/movement"
    raw_lines = [_line(order_line, quantity) for order_line, quantity, _ in lines]
    body = {**_document(books.warehouse, *raw_lines), "document_date": day}
    receipt = _created(_submit(books.manager, movements, body, key))
    path = f"{movements}/{receipt['id']}/posting"
    values = [value for _, _, value in lines]
    draft = _ok(books.manager.put(path, json=_preparation(receipt, *values)))
    return path, receipt, draft


def _sale_order(books: TradeDrafts, key: str, quantity: str) -> tuple[str, str, str]:
    purchase = _ok(books.manager.get(books.documents.removesuffix("/documents")))
    item = purchase["lines"][0]["item_id"]
    customer = _register(books.manager, books.base, "counterparty", f"customer-{key}")
    orders = f"{books.base}/trade/sale/orders"
    order = _created(
        _submit(
            books.manager,
            orders,
            {
                "order_date": _ORDER_DATE,
                "branch_id": books.north,
                "counterparty_id": customer,
                "lines": [{"item_id": item, "quantity": quantity, "unit_price_irr": "400"}],
            },
            f"sale-{key}",
        )
    )
    return f"{orders}/{order['id']}/documents/movement", order["lines"][0]["id"], customer


def _dispatch(
    books: TradeDrafts,
    documents: str,
    line: str,
    quantity: str,
    key: str,
    *,
    day: str = _DISPATCH_DATE,
    warehouse: str | None = None,
) -> tuple[str, dict]:
    body = {**_document(warehouse or books.warehouse, _line(line, quantity)), "document_date": day}
    movement = _created(_submit(books.manager, documents, body, key))
    return f"{documents}/{movement['id']}/posting", movement


def _evidence() -> dict:
    return {
        "version": None,
        "control_confirmed": True,
        "control_evidence": "Signed proof of delivery and transfer of control",
        "contract_confirmed": True,
        "contract_evidence": "Reviewed customer contract and agreed delivery price",
        "no_vat_confirmed": True,
        "vat_basis": "Reviewed contract and supporting no-VAT evidence for this test case",
    }


def _allocations(books: TradeDrafts) -> dict[tuple[UUID, UUID], tuple[Decimal, Decimal]]:
    from didban.persistence.database import transaction
    from didban.persistence.sales_dispatch_models import SalesDispatchAllocation

    with transaction(UUID(books.company)) as session:
        return {
            (row.dispatch_line_id, row.receipt_line_id): (row.quantity, row.cost_irr)
            for row in session.scalars(select(SalesDispatchAllocation))
        }


def test_dispatch_reconciles_fifo_delivery_revenue_and_cost_once(sales_books: TradeDrafts) -> None:
    books = sales_books
    manager = books.manager
    first, second = books.order_lines
    newer_path, newer, newer_draft = _receipt(
        books, "newer-stock", _LATER_RECEIPT_DATE, (first, "1.5", "450")
    )
    _ok(manager.post(f"{newer_path}/post", json=_approval(newer_draft)))
    older_path, older, older_draft = _receipt(
        books, "older-stock", _ORDER_DATE, (first, "0.5", "50"), (second, "1", "200")
    )
    _ok(manager.post(f"{older_path}/post", json=_approval(older_draft)))

    documents, order_line, customer = _sale_order(books, "fifo-sale", "2.5")
    path, movement = _dispatch(books, documents, order_line, "2", "initial-delivery")
    draft = _ok(manager.put(path, json=_evidence()))
    generic = f"{books.base}/journals/{draft['journal_id']}"
    assert manager.post(f"{generic}/post", json=_approval(draft)).status_code == 409
    assert _allocations(books) == {}
    posted = _ok(manager.post(f"{path}/post", json=_approval(draft)))
    assert posted["status"] == "posted"
    assert (posted["revenue_irr"], posted["unbilled_irr"], posted["cost_irr"]) == (
        "800",
        "800",
        "400",
    )
    assert _ok(manager.get(path)) == posted
    (line,) = posted["lines"]
    assert line["layers"] == [
        {"received_on": _ORDER_DATE, "quantity": "0.5", "cost_irr": "50"},
        {"received_on": _ORDER_DATE, "quantity": "1", "cost_irr": "200"},
        {"received_on": _LATER_RECEIPT_DATE, "quantity": "0.5", "cost_irr": "150"},
    ]
    movement_line = UUID(movement["lines"][0]["id"])
    assert _allocations(books) == {
        (movement_line, UUID(older["lines"][0]["id"])): (Decimal("0.5"), Decimal("50")),
        (movement_line, UUID(older["lines"][1]["id"])): (Decimal("1"), Decimal("200")),
        (movement_line, UUID(newer["lines"][0]["id"])): (Decimal("0.5"), Decimal("150")),
    }
    journal = _ok(manager.get(generic))
    unbilled = next(
        entry for entry in journal["lines"] if entry["account_code"] == _UNBILLED_ACCOUNT
    )
    assert unbilled["detail1_id"] == customer
    _assert_no_generic_correction(manager, generic)
    assert _trial(books) == {
        _INVENTORY_ACCOUNT: ("300", "0"),
        _CLEARING_ACCOUNT: ("0", "700"),
        _UNBILLED_ACCOUNT: ("800", "0"),
        _REVENUE_ACCOUNT: ("0", "800"),
        _COGS_ACCOUNT: ("400", "0"),
    }

    followup, _ = _dispatch(books, documents, order_line, "0.25", "followup")
    next_draft = _ok(manager.put(followup, json=_evidence()))
    assert _ok(manager.post(f"{followup}/post", json=_approval(next_draft)))["cost_irr"] == "75"
    assert _ok(manager.post(f"{path}/post", json=_approval(draft))) == posted
    excessive, _ = _dispatch(books, documents, order_line, "0.5", "over-order")
    _reject(manager.put(excessive, json=_evidence()), "lines.0.quantity")


def test_scope_and_concurrent_dispatches_prevent_negative_fifo_stock(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    receipt_path, _, receipt_draft = _receipt(
        books, "limited-stock", _LATER_RECEIPT_DATE, (books.order_lines[0], "1.5", "300")
    )
    _ok(manager.post(f"{receipt_path}/post", json=_approval(receipt_draft)))
    documents, order_line, _ = _sale_order(books, "stock-a", "1")
    second_docs, second_line, _ = _sale_order(books, "stock-b", "1")
    early, _ = _dispatch(books, documents, order_line, "1", "early", day=_ORDER_DATE)
    _reject(manager.put(early, json=_evidence()), "lines.0.quantity")
    wrong_warehouse, _ = _dispatch(
        books, documents, order_line, "1", "other-warehouse", warehouse=books.annex
    )
    _reject(manager.put(wrong_warehouse, json=_evidence()), "lines.0.quantity")
    first, _ = _dispatch(books, documents, order_line, "1", "race-a")
    second, _ = _dispatch(books, second_docs, second_line, "1", "race-b")
    candidates = [(path, _ok(manager.put(path, json=_evidence()))) for path in (first, second)]

    def post(candidate: tuple[str, dict]) -> Response:
        path, draft = candidate
        return manager.post(f"{path}/post", json=_approval(draft))

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(post, candidates))
    assert sorted(response.status_code for response in responses) == [200, 422], [
        response.text for response in responses
    ]
    loser = next(index for index, response in enumerate(responses) if response.status_code == 422)
    _reject(responses[loser], "lines.0.quantity")
    assert _ok(manager.get(candidates[loser][0]))["status"] == "draft"
    assert list(_allocations(books).values()) == [(Decimal("1"), Decimal("200"))]
    assert _trial(books) == {
        _INVENTORY_ACCOUNT: ("100", "0"),
        _CLEARING_ACCOUNT: ("0", "300"),
        _UNBILLED_ACCOUNT: ("400", "0"),
        _REVENUE_ACCOUNT: ("0", "400"),
        _COGS_ACCOUNT: ("200", "0"),
    }

    _reject(manager.put(early, json=_evidence()), "document_date", status=409)
    receipt, _, backdated_draft = _receipt(
        books, "backdated-receipt", _ORDER_DATE, (books.order_lines[0], "0.5", "100")
    )
    _reject(
        manager.post(f"{receipt}/post", json=_approval(backdated_draft)),
        "document_date",
        status=409,
    )
    fractional_day = "2026-12-16"
    receipt, _, fractional_draft = _receipt(
        books, "fractional-stock", fractional_day, (books.order_lines[0], "0.3", "100")
    )
    _ok(manager.post(f"{receipt}/post", json=_approval(fractional_draft)))
    losing_order, losing_line = ((documents, order_line), (second_docs, second_line))[loser]
    fractional_issue, _ = _dispatch(
        books, losing_order, losing_line, "0.6", "fractional-cost", day=fractional_day
    )
    # The last 0.1 unit comes from the 100-rial layer and costs 100/3 rial.
    rejected = manager.put(fractional_issue, json=_evidence())
    _reject(rejected, "lines.0.quantity")
    assert rejected.json()["error"]["message"] == "FIFO cost does not equal a whole rial amount"
    assert list(_allocations(books).values()) == [(Decimal("1"), Decimal("200"))]


def test_database_rolls_back_sales_journal_without_revenue_and_stock_effects(
    sales_books: TradeDrafts,
) -> None:
    from didban.access import service
    from didban.http.security import SESSION_COOKIE
    from didban.ledger import journals
    from didban.persistence.database import transaction

    books = sales_books
    receipt, _, acquisition = _receipt(
        books, "atomic-stock", _ORDER_DATE, (books.order_lines[0], "1.25", "250")
    )
    _ok(books.manager.post(f"{receipt}/post", json=_approval(acquisition)))
    documents, order_line, _ = _sale_order(books, "atomic-stock", "1")
    path, dispatch = _dispatch(books, documents, order_line, "1", "atomic-issue")
    prepared = _ok(books.manager.put(path, json=_evidence()))
    company_id = UUID(books.company)
    with (
        pytest.raises(IntegrityError, match="requires its revenue and FIFO allocations"),
        transaction(company_id) as session,
    ):
        actor = service.resolve_session(session, books.manager.cookies.get(SESSION_COOKIE))
        assert actor is not None
        access = service.load_access(session, actor, company_id)
        journals.post(
            session,
            access,
            journal_id=UUID(prepared["journal_id"]),
            version=prepared["version"],
            approved_digest=prepared["digest"],
            sales_dispatch_id=UUID(dispatch["id"]),
        )
    assert _allocations(books) == {}
    assert _trial(books) == {_INVENTORY_ACCOUNT: ("250", "0"), _CLEARING_ACCOUNT: ("0", "250")}
    assert _ok(books.manager.get(path))["status"] == "draft"

"""Supplier quotes are compared on one requisition and awarded through purchase drafts."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient

from tests import test_purchase_requisitions_api as replenishment
from tests.test_inventory_reports_api import _north_member
from tests.test_purchase_receipt_posting_api import _ok, _trial
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit
from tests.test_trade_orders_api import _branch, _register

admin = replenishment.admin
drafts = replenishment.drafts
books = replenishment.books
sales_books = replenishment.sales_books


def _pending(books: TradeDrafts) -> tuple[str, dict, str]:
    root, policy, source = replenishment._configure(books)
    body = replenishment._proposal(books.manager, root, policy)
    requests = f"{root}/requests"
    pending = _created(_submit(books.manager, requests, body, "requisition-for-quotes"))
    return f"{requests}/{pending['id']}", pending, source["counterparty_id"]


def _offer(supplier: str, reference: str, price: str) -> dict:
    return {
        "supplier_id": supplier,
        "reference": reference,
        "quoted_on": "2026-12-17",
        "valid_until": "2026-12-25",
        "expected_delivery_date": "2026-12-24",
        "quantity": "6",
        "unit_price_irr": price,
        "evidence": "Dated supplier offer for the full requested quantity",
    }


def _award(comparison: dict, quote: dict) -> dict:
    return {
        "action": "convert_quote",
        "version": comparison["version"],
        "quote_id": quote["id"],
        "comparison_digest": comparison["comparison_digest"],
        "reason": "The supplier can deliver earlier",
    }


def test_comparison_awards_selected_terms_to_one_purchase_draft(sales_books: TradeDrafts) -> None:
    books = sales_books
    manager = books.manager
    path, pending, supplier = _pending(books)
    quotes = f"{path}/supplier-quotes"
    orders = f"{books.base}/trade/purchase/orders"
    before = len(_ok(manager.get(orders)))
    trial = _trial(books)
    other_supplier = _register(manager, books.base, "counterparty", "alternate-supplier")

    price_offer = _offer(supplier, "OFFER-A", "100.25")
    lower = _created(_submit(manager, quotes, price_offer, "offer-a"))
    assert _created(_submit(manager, quotes, price_offer, "offer-a")) == lower
    _reject(
        _submit(manager, quotes, {**price_offer, "unit_price_irr": "105"}, "offer-a"),
        "idempotency_key",
        status=409,
    )
    _reject(_submit(manager, quotes, price_offer, "duplicate-reference"), "reference", status=409)
    early_offer = {
        **_offer(other_supplier, "OFFER-B", "130.25"),
        "expected_delivery_date": "2026-12-21",
    }
    early = _created(_submit(manager, quotes, early_offer, "offer-b"))

    comparison = _ok(manager.get(quotes))
    assert comparison["planned_order_date"] == "2026-12-20"
    assert Decimal(comparison["quantity"]) == Decimal(pending["quantity"])
    assert [row["id"] for row in comparison["quotes"]] == [lower["id"], early["id"]]
    assert [Decimal(row["total_irr"]) for row in comparison["quotes"]] == [
        Decimal("601.50"),
        Decimal("781.50"),
    ]
    decision = _award(comparison, early)
    with ThreadPoolExecutor(max_workers=2) as pool:
        calls = [pool.submit(manager.post, f"{path}/review", json=decision) for _ in range(2)]
        awarded, replayed = [_ok(call.result()) for call in calls]
    assert awarded == replayed
    assert awarded["selected_quote_id"] == early["id"]
    assert awarded["quote_comparison_digest"] == comparison["comparison_digest"]
    assert awarded["quote_selection_reason"] == decision["reason"]
    assert _ok(manager.get(quotes))["comparison_digest"] == comparison["comparison_digest"]
    assert _created(_submit(manager, quotes, early_offer, "offer-b")) == early
    _reject(
        _submit(manager, quotes, {**price_offer, "reference": "OFFER-C"}, "late-quote"),
        "version",
        status=409,
    )
    order_path = f"{orders}/{awarded['purchase_order_id']}"
    order = _ok(manager.get(order_path))
    assert order["counterparty_id"] == other_supplier
    assert order["status"] == "draft"
    assert order["lines"][0]["unit_price_irr"] == "130.25"
    assert order["subtotal_irr"] == "781.5"
    assert len(_ok(manager.get(orders))) == before + 1
    ready = _ok(manager.get(f"{order_path}/approval"))
    confirmation = _ok(
        manager.post(
            f"{order_path}/approve",
            json={
                "version": ready["version"],
                "digest": ready["digest"],
                "warehouse_id": books.warehouse,
                "expected_receipt_date": early["expected_delivery_date"],
            },
        )
    )
    assert confirmation["approval"]["expected_receipt_date"] == "2026-12-21"
    assert _trial(books) == trial


def test_comparison_requires_current_quotes_and_a_valid_offer(
    sales_books: TradeDrafts,
    admin: TestClient,
) -> None:
    books = sales_books
    manager = books.manager
    path, pending, supplier = _pending(books)
    quotes = f"{path}/supplier-quotes"
    good = _offer(supplier, "CURRENT", "91")
    _reject(_submit(manager, quotes, {**good, "quantity": "3"}, "partial"), "quantity")
    unknown = _offer(str(uuid4()), "UNKNOWN", "91")
    _reject(_submit(manager, quotes, unknown, "unknown-supplier"), "supplier_id")
    current = _created(_submit(manager, quotes, good, "valid-offer"))
    first_comparison = _ok(manager.get(quotes))
    old = {**_offer(supplier, "EXPIRED", "80"), "valid_until": "2026-12-19"}
    expired = _created(_submit(manager, quotes, old, "expired-offer"))
    assert expired["date_status"] == "expired"
    _reject(
        manager.post(f"{path}/review", json=_award(first_comparison, current)),
        "comparison_digest",
        status=409,
    )
    latest = _ok(manager.get(quotes))
    _reject(manager.post(f"{path}/review", json=_award(latest, expired)), "quote_id")
    manual = {
        "action": "convert",
        "version": 1,
        "counterparty_id": supplier,
        "unit_price_irr": "70",
    }
    _reject(manager.post(f"{path}/review", json=manual), "action", status=409)
    assert _ok(manager.get(path)) == pending

    other_branch = _branch(admin, books.company, "Outside quotes")
    other = _north_member(
        admin, replace(books, north=other_branch), "outside-quotes", "finance_manager"
    )
    assert other.get(quotes).status_code == 404
    assert _submit(other, quotes, good, "outside-write").status_code == 404
    viewer = _north_member(admin, books, "read-only-quotes", "viewer")
    assert _ok(viewer.get(quotes)) == latest
    assert viewer.post(f"{path}/review", json=_award(latest, current)).status_code == 403

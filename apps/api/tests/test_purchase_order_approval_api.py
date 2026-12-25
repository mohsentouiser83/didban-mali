"""Exercise purchase approval and dated inbound supply through the application role."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from didban.ledger.journal_inputs import digest
from didban.persistence.database import transaction
from didban.persistence.trade_models import PurchaseRequisition
from tests import test_sales_dispatch_posting_api as dispatch_api
from tests.test_inventory_reports_api import _north_member
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_purchase_requisitions_api import _configure, _proposal
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit

admin = dispatch_api.admin
drafts = dispatch_api.drafts
books = dispatch_api.books
sales_books = dispatch_api.sales_books


def _preview(books: TradeDrafts, root: str, day: str) -> dict:
    [row] = _ok(books.manager.get(f"{root}/preview", params={"order_date": day}))["rows"]
    return row


def _post_receipt(
    books: TradeDrafts, key: str, day: str, *lines: tuple[str, str, str]
) -> None:
    path, _, draft = dispatch_api._receipt(books, key, day, *lines)
    _ok(books.manager.post(f"{path}/post", json=_approval(draft)))


@pytest.mark.usefixtures("opened_ledger")
def test_approved_order_supplies_its_window_and_only_its_unreceived_quantity(
    sales_books: TradeDrafts, admin: TestClient,
) -> None:
    books = sales_books
    manager = books.manager
    root, policy, order = _configure(books)
    path = books.documents.removesuffix("/documents")
    draft = _ok(manager.get(f"{path}/approval"))
    assert draft["approval"] is None
    assert Decimal(draft["remaining_value_irr"]) == 1360
    assert Decimal(_preview(books, root, "2026-12-20")["proposed_quantity"]) == 6
    assert Decimal(_preview(books, root, "2026-12-20")["open_purchase_quantity"]) == 0
    pending = _created(_submit(
        manager, f"{root}/requests", _proposal(manager, root, policy), "preview-before-approval",
    ))

    approve = {
        "version": draft["version"], "digest": draft["digest"], "warehouse_id": books.warehouse,
        "expected_receipt_date": "2026-12-22",
    }
    viewer = _north_member(admin, books, "purchase-approval-viewer", "viewer")
    assert viewer.post(f"{path}/approve", json=approve).status_code == 403
    _reject(manager.post(f"{path}/approve", json={**approve, "digest": "0" * 64}),
            "version", status=409)
    early = manager.post(f"{path}/approve", json={**approve, "expected_receipt_date": "2025-01-01"})
    _reject(early, "expected_receipt_date")
    trial = _trial(books)
    with ThreadPoolExecutor(max_workers=2) as pool:
        approvals = [pool.submit(manager.post, f"{path}/approve", json=approve) for _ in range(2)]
        first, replay = [_ok(future.result()) for future in approvals]
    assert first == replay
    assert first["approval"]["expected_receipt_date"] == "2026-12-22"
    invalid_change = manager.post(f"{path}/approve", json={
        **approve, "expected_receipt_date": "2026-12-24",
    })
    assert invalid_change.status_code == 409
    assert _trial(books) == trial
    assert _ok(manager.get(path))["status"] == "approved"
    orders = _ok(manager.get(path.rsplit("/", 1)[0]))
    assert orders[0]["status"] == "approved"

    preview = _preview(books, root, "2026-12-20")
    assert Decimal(preview["scheduled_purchase_quantity"]) == 7
    assert preview["proposed_quantity"] is None
    due_later = _preview(books, root, "2026-12-17")
    assert Decimal(due_later["open_purchase_quantity"]) == 7
    assert Decimal(due_later["scheduled_purchase_quantity"]) == 0
    overdue = _preview(books, root, "2026-12-23")
    assert Decimal(overdue["overdue_purchase_quantity"]) == 7
    assert Decimal(overdue["proposed_quantity"]) == 6

    _reject(manager.post(f"{root}/requests/{pending['id']}/review", json={
        "action": "convert", "version": 1, "counterparty_id": order["counterparty_id"],
        "unit_price_irr": "200",
    }), "review_digest", status=409)

    first_line, second_line = books.order_lines
    _post_receipt(books, "approved-main-receipt", "2026-12-20", (first_line, "2.5", "500"))
    after_receipt = _preview(books, root, "2026-12-20")
    assert Decimal(after_receipt["on_hand_quantity"]) == Decimal("2.5")
    assert Decimal(after_receipt["scheduled_purchase_quantity"]) == Decimal("4.5")
    _post_receipt(replace(books, warehouse=books.annex), "approved-annex-receipt", "2026-12-21",
                  (first_line, "2.5", "500"), (second_line, "1.5", "270"))
    after_annex = _preview(books, root, "2026-12-20")
    assert Decimal(after_annex["on_hand_quantity"]) == Decimal("2.5")
    assert Decimal(after_annex["scheduled_purchase_quantity"]) == Decimal("0.5")
    detail = _ok(manager.get(f"{path}/approval"))
    assert [Decimal(line["remaining_quantity"]) for line in detail["lines"]] == [0, Decimal("0.5")]
    assert Decimal(detail["remaining_value_irr"]) == 90


def test_pending_requisition_from_before_purchase_approvals_remains_reviewable(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    root, policy, order = _configure(books)
    # This is the persisted preview evidence format in migration 0039.
    snapshot = {
        "policy_id": policy["id"], "policy_version": 1, "order_date": "2026-12-20",
        "planned_receipt_date": "2026-12-22", "minimum_quantity": "3", "maximum_quantity": "6",
        "lead_time_days": 2, "on_hand_quantity": "0", "quarantined_quantity": "0",
        "reserved_quantity": "0", "sellable_quantity": "0", "uncovered_reservation_quantity": "0",
        "in_transit_quantity": "0", "proposed_quantity": "6",
        "proposed_quantity_after_transfers": "6",
        "purchase_commitments_included": False, "transfer_arrivals_dated": False,
    }
    company_id = UUID(books.company)
    request_id = uuid4()
    actor = UUID(_ok(manager.get("/api/auth/me"))["user"]["user_id"])
    with transaction(company_id) as session:
        session.add(PurchaseRequisition(
            id=request_id, company_id=company_id, policy_id=UUID(policy["id"]), policy_version=1,
            order_date=date.fromisoformat(snapshot["order_date"]), basis="current_stock",
            quantity=Decimal(6), evidence=snapshot, preview_digest=digest(snapshot),
            request_key="pre-approval-request", status="pending", version=1,
            created_by=actor,
        ))
    response = _ok(manager.post(f"{root}/requests/{request_id}/review", json={
        "action": "convert", "version": 1, "counterparty_id": order["counterparty_id"],
        "unit_price_irr": "200",
    }))
    assert response["status"] == "converted"
    assert response["evidence"] == snapshot


@pytest.mark.usefixtures("opened_ledger")
def test_purchase_workflow_tracks_posted_receipts_and_invoices(sales_books: TradeDrafts) -> None:
    from tests.test_purchase_invoice_posting_api import _invoice_evidence
    from tests.test_trade_documents_api import _document, _line

    books = sales_books
    manager = books.manager
    order_path = books.documents.removesuffix("/documents")
    workflow = f"{books.base}/trade/purchase/workflow"

    def status() -> str:
        [row] = _ok(manager.get(workflow))
        return row["status"]

    assert status() == "draft"
    draft = _ok(manager.get(f"{order_path}/approval"))
    _ok(manager.post(f"{order_path}/approve", json={
        "version": draft["version"], "digest": draft["digest"], "warehouse_id": books.warehouse,
        "expected_receipt_date": "2026-12-22",
    }))
    assert status() == "approved"
    first, second = books.order_lines
    path, receipt, reviewed = dispatch_api._receipt(
        books, "workflow-first", "2026-12-20", (first, "5", "1000"),
    )
    assert status() == "approved"
    _ok(manager.post(f"{path}/post", json=_approval(reviewed)))
    assert status() == "partial_receipt"
    path, other_receipt, reviewed = dispatch_api._receipt(
        books, "workflow-second", "2026-12-21", (second, "2", "360"),
    )
    _ok(manager.post(f"{path}/post", json=_approval(reviewed)))
    assert status() == "full_receipt"

    invoice_path = f"{books.documents}/invoice"
    bill = _created(_submit(manager, invoice_path, {
        **_document(books.warehouse,
            _line(first, "5", (receipt["lines"][0]["id"], "5"), price="200"),
            _line(second, "2", (other_receipt["lines"][0]["id"], "2"), price="180"),
        ), "document_date": "2026-12-22",
    }, "workflow-invoice"))
    posting = f"{invoice_path}/{bill['id']}/posting"
    review = _ok(manager.put(posting, json=_invoice_evidence("workflow-complete")))
    assert status() == "full_receipt"
    _ok(manager.post(f"{posting}/post", json=_approval(review)))
    assert status() == "completed"
    assert _ok(manager.get(workflow, params={"status": "full_receipt"})) == []
    assert len(_ok(manager.get(workflow, params={"status": "completed"}))) == 1

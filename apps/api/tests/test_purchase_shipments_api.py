"""Shipment milestones and receipt evidence through purchasing and inventory APIs."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from tests import test_purchase_receipt_posting_api as receipt_api
from tests.test_access_api import _company, _login, _member, _user
from tests.test_purchase_receipt_posting_api import _approval, _ok, _preparation, _receipt, _trial
from tests.test_trade_documents_api import TradeDrafts, _created, _submit
from tests.test_trade_orders_api import _branch

admin = receipt_api.admin
drafts = receipt_api.drafts
books = receipt_api.books


def _approve_order(books: TradeDrafts) -> None:
    order = books.documents.removesuffix("/documents")
    pending = _ok(books.manager.get(f"{order}/approval"))
    _ok(books.manager.post(f"{order}/approve", json={
        "version": pending["version"], "digest": pending["digest"], "warehouse_id": books.warehouse,
        "expected_receipt_date": "2026-12-13",
    }))


def _registration(reference: str) -> dict:
    return {
        "reference": reference, "carrier": "Fixture carrier", "transport_reference": "BL-01",
        "opened_on": "2026-12-13", "evidence": "Signed freight booking",
    }


def _event(kind: str, version: int, **fields: str) -> dict:
    return {
        "kind": kind, "version": version, "occurred_on": "2026-12-13",
        "reference": "SOURCE-01", "evidence": "Verified fixture document", **fields,
    }


def test_shipment_captures_versioned_evidence_without_creating_accounting_effects(
    books: TradeDrafts,
) -> None:
    manager = books.manager
    root = f"{books.documents.removesuffix('/documents')}/shipments"
    register = _registration("SHIP-01")
    assert _submit(manager, root, register, "ship-a").status_code == 409
    _approve_order(books)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, replay = pool.map(
            lambda _: _created(_submit(manager, root, register, "ship-a")), range(2),
        )
    assert first == replay
    assert _submit(manager, root, register, "ship-duplicate").status_code == 409

    path = f"{root}/{first['id']}"
    events = f"{path}/events"
    assert manager.post(events, json=_event("arrived", 1)).status_code == 409
    filed = _event("customs_filed", 1)
    assert _created(manager.post(events, json=filed))["version"] == 2
    assert manager.post(events, json=_event("dispatched", 1)).status_code == 409
    for version, kind in enumerate(("dispatched", "arrived", "customs_cleared"), start=2):
        assert _created(manager.post(events, json=_event(kind, version)))["version"] == version + 1
    assert _created(manager.post(events, json=filed))["version"] == 2
    assert _trial(books) == {}

    receipt_path, receipt = _receipt(books, "shipment-receipt", (books.order_lines[0], "1"))
    link = _event("receipt_linked", 5, receipt_id=receipt["id"])
    assert manager.post(events, json=link).status_code == 409
    draft = _ok(manager.put(receipt_path, json=_preparation(receipt, "200")))
    _ok(manager.post(f"{receipt_path}/post", json=_approval(draft)))
    posted_trial = _trial(books)
    assert _created(manager.post(events, json=link))["receipt_id"] == receipt["id"]
    assert _created(manager.post(events, json=link))["version"] == 6
    assert _ok(manager.get(path))["version"] == 6
    assert [row["kind"] for row in _ok(manager.get(path))["events"]] == [
        "customs_filed", "dispatched", "arrived", "customs_cleared", "receipt_linked",
    ]
    assert _trial(books) == posted_trial
    assert manager.post(events, json=_event("cancelled", 6)).status_code == 409


def test_shipment_reads_check_current_company_and_purchase_permissions(
    books: TradeDrafts, admin: TestClient,
) -> None:
    _approve_order(books)
    root = f"{books.documents.removesuffix('/documents')}/shipments"
    shipment = _created(_submit(books.manager, root, _registration("SHIP-A"), "request"))
    path = f"{root}/{shipment['id']}"
    _user(admin, "shipment-viewer")
    _member(admin, books.company, "shipment-viewer", "viewer")
    viewer = _login("shipment-viewer@example.com")
    assert _ok(viewer.get(path))["id"] == shipment["id"]
    assert viewer.post(f"{path}/events", json=_event("dispatched", 1)).status_code == 403
    other = _company(admin, "Other import company")
    _member(admin, other, "shipment-viewer", "viewer")
    assert viewer.get(path.replace(books.company, other)).status_code == 404
    assert _ok(books.manager.get(root, params={"offset": 1})) == []
    member = next(
        row for row in _ok(admin.get(f"{books.base}/members"))
        if row["email"] == "shipment-viewer@example.com"
    )
    changed = admin.patch(f"{books.base}/members/{member['membership_id']}", json={
        "version": member["version"], "branch_scope": "selected",
        "branch_ids": [_branch(admin, books.company, "South")],
    })
    assert changed.status_code == 200, changed.text
    assert viewer.get(path).status_code == 404

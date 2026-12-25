"""Verify own-instrument transfers post dispatch and receipt through funds in transit (D39)."""

from __future__ import annotations

from httpx2 import Response

from tests.journal_helpers import post_zero_opening
from tests.test_journals_api import (
    _CORRECTION_DATE,
    _DOCUMENT_DATE,
    Books,
    _created,
    _ok,
    books,
)

__all__ = ["books"]

_CASH_ACCOUNT = "10101"
_BANK_ACCOUNT = "10103"
_TRANSIT_ACCOUNT = "10104"


def _reject(response: Response, field: str, *, status: int = 422) -> None:
    assert response.status_code == status, response.text
    assert response.json()["error"]["field"] == field


def _bank(books: Books) -> str:
    body = {"code": "B01", "name": "Bank B01", "currency_code": "IRR"}
    return _created(books.manager.post(f"{books.base}/master-data/bank_account", json=body))[
        "id"
    ]


def _transfer(books: Books, key: str, source: str, destination: str, amount: str, client=None):
    return (client or books.manager).post(
        f"{books.base}/treasury-transfers",
        json={
            "transfer_date": _DOCUMENT_DATE,
            "source_kind": "cash_box",
            "source_id": source,
            "destination_kind": "bank_account" if source != destination else "cash_box",
            "destination_id": destination,
            "amount_irr": amount,
            "reference": f"TRF-{key}",
        },
        headers={"Idempotency-Key": key},
    )


def _prepare(books: Books, transfer: dict, stage: str, stage_date: str | None = None) -> Response:
    body: dict = {"version": None, "evidence": "Signed cash deposit slip"}
    if stage_date is not None:
        body["stage_date"] = stage_date
    return books.manager.put(f"{books.base}/treasury-transfers/{transfer['id']}/{stage}", json=body)


def _post_stage(books: Books, transfer: dict, stage: str) -> Response:
    record = transfer[stage]
    return books.manager.post(
        f"{books.base}/treasury-transfers/{transfer['id']}/{stage}/post",
        json={"version": record["version"], "digest": record["digest"]},
    )


def _entries(stage: dict) -> list[tuple[str, str, str]]:
    return [(e["account_code"], e["side"], e["amount_irr"]) for e in stage["entries"]]


def test_transfer_moves_exact_amount_through_funds_in_transit(books: Books) -> None:
    post_zero_opening(books)
    cash, bank = books.cash_box_id, _bank(books)

    created = _created(_transfer(books, "first", cash, bank, "500"))
    assert created["status"] == "unprepared"
    assert _created(_transfer(books, "first", cash, bank, "500"))["id"] == created["id"]
    _reject(_transfer(books, "first", cash, bank, "499"), "idempotency_key", status=409)
    _reject(_transfer(books, "same", cash, cash, "500"), "destination_id")
    assert _transfer(books, "owner", cash, bank, "500", books.owner).status_code == 403

    # The receipt cannot be prepared before the dispatch is posted.
    _reject(_prepare(books, created, "receipt", _CORRECTION_DATE), "stage", status=409)
    _reject(_prepare(books, created, "dispatch", _CORRECTION_DATE), "stage_date")

    drafted = _ok(_prepare(books, created, "dispatch"))
    assert drafted["status"] == "dispatch_draft"
    assert drafted["dispatch"]["stage_date"] == _DOCUMENT_DATE
    assert _entries(drafted["dispatch"]) == [
        (_TRANSIT_ACCOUNT, "debit", "500"),
        (_CASH_ACCOUNT, "credit", "500"),
    ]
    dispatch = drafted["dispatch"]
    generic = books.manager.post(
        f"{books.base}/journals/{dispatch['journal_id']}/post",
        json={"version": dispatch["version"], "digest": dispatch["digest"]},
    )
    assert generic.status_code == 409, generic.text

    in_transit = _ok(_post_stage(books, drafted, "dispatch"))
    assert in_transit["status"] == "in_transit"
    assert in_transit["dispatch"]["status"] == "posted"
    assert _ok(_post_stage(books, drafted, "dispatch"))["status"] == "in_transit"

    _reject(_prepare(books, created, "receipt"), "stage_date")
    _reject(_prepare(books, created, "receipt", "2026-04-03"), "stage_date")
    receiving = _ok(_prepare(books, created, "receipt", _CORRECTION_DATE))
    assert receiving["status"] == "receipt_draft"
    assert _entries(receiving["receipt"]) == [
        (_BANK_ACCOUNT, "debit", "500"),
        (_TRANSIT_ACCOUNT, "credit", "500"),
    ]

    received = _ok(_post_stage(books, receiving, "receipt"))
    assert received["status"] == "received"
    assert received["receipt"]["stage_date"] == _CORRECTION_DATE
    listed = _ok(books.manager.get(f"{books.base}/treasury-transfers"))
    assert [item["id"] for item in listed] == [created["id"]]


def test_bank_transfer_fee_has_its_own_approved_document(books: Books) -> None:
    post_zero_opening(books)
    body = {
        "transfer_date": _DOCUMENT_DATE,
        "source_kind": "bank_account",
        "source_id": _bank(books),
        "destination_kind": "cash_box",
        "destination_id": books.cash_box_id,
        "amount_irr": "500",
        "bank_fee_irr": "25",
        "reference": "TRF-FEE",
    }
    url = f"{books.base}/treasury-transfers"
    headers = {"Idempotency-Key": "transfer-with-fee"}
    transfer = _created(books.manager.post(url, json=body, headers=headers))
    assert transfer["bank_fee_irr"] == "25"
    assert _created(books.manager.post(url, json=body, headers=headers)) == transfer
    _reject(books.manager.post(
        url, json={**body, "bank_fee_irr": "26"}, headers=headers
    ), "idempotency_key", status=409)
    dispatch = _ok(_prepare(books, transfer, "dispatch"))
    assert _entries(dispatch["dispatch"]) == [
        (_TRANSIT_ACCOUNT, "debit", "500"),
        (_BANK_ACCOUNT, "credit", "500"),
    ]
    _ok(_post_stage(books, dispatch, "dispatch"))
    receipt = _ok(_prepare(books, transfer, "receipt", _CORRECTION_DATE))
    assert _entries(receipt["receipt"]) == [
        (_CASH_ACCOUNT, "debit", "500"),
        (_TRANSIT_ACCOUNT, "credit", "500"),
    ]
    _ok(_post_stage(books, receipt, "receipt"))
    fee_url = f"{books.base}/treasury/documents/{transfer['bank_fee_document_id']}"
    fee = _ok(books.manager.get(fee_url))
    assert fee["payload"]["transfer_id"] == transfer["id"]
    assert fee["status"] == "recorded"
    draft = _ok(books.manager.put(f"{fee_url}/prepare", json={}))
    assert _entries(draft) == [("80302", "debit", "25"), (_BANK_ACCOUNT, "credit", "25")]
    approval = {"version": draft["journal_version"], "digest": draft["journal_digest"]}
    stale = books.manager.post(f"{fee_url}/post", json={**approval, "digest": "0" * 64})
    assert stale.status_code == 409
    posted = _ok(books.manager.post(f"{fee_url}/post", json=approval))
    assert posted["status"] == "posted"
    assert _ok(books.manager.post(f"{fee_url}/post", json=approval)) == posted

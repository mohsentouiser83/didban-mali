"""Treasury ledger effects through the approved HTTP entry points."""

from __future__ import annotations

import pytest
from sqlalchemy import Engine, text

from tests.journal_helpers import post_zero_opening
from tests.test_journals_api import (
    _CORRECTION_DATE,
    _DOCUMENT_DATE,
    Books,
    _create_journal,
    _created,
    _ok,
    _post,
    books,
)
from tests.test_treasury_transfers_api import _bank, _post_stage, _prepare, _transfer

__all__ = ["books"]


def _base(books: Books) -> str:
    return f"{books.base}/treasury"


def _create(books: Books, kind: str, reference: str, scope: str, amount: str, **extra) -> dict:
    return _created(
        books.manager.post(
            f"{_base(books)}/documents",
            json={
                "kind": kind,
                "scope_id": scope,
                "amount_irr": amount,
                "reference": reference,
                "document_date": _DOCUMENT_DATE,
                "evidence": f"Evidence {reference}",
                **extra,
            },
            headers={"Idempotency-Key": reference},
        )
    )


def _prepare_document(books: Books, document: dict, **extra) -> dict:
    return _ok(
        books.manager.put(
            f"{_base(books)}/documents/{document['id']}/prepare",
            json=extra,
        )
    )


def _post_document(books: Books, draft: dict):
    return books.manager.post(
        f"{_base(books)}/documents/{draft['id']}/post",
        json={"version": draft["journal_version"], "digest": draft["journal_digest"]},
    )


def _entries(record: dict) -> set[tuple[str, str, str]]:
    return {(row["account_code"], row["side"], row["amount_irr"]) for row in record["entries"]}


def _journal(books: Books, reference: str, debit_account_id: str, amount: str) -> dict:
    draft = _created(
        books.manager.post(
            f"{books.base}/journals",
            json={
                "request_key": reference,
                "kind": "manual",
                "document_date": _DOCUMENT_DATE,
                "description": reference,
                "lines": [
                    {
                        "account_id": debit_account_id,
                        "side": "debit",
                        "amount": amount,
                        "unit": "rial",
                    },
                    {
                        "account_id": books.chart["50402"],
                        "side": "credit",
                        "amount": amount,
                        "unit": "rial",
                    },
                ],
            },
        )
    )
    return _ok(_post(books, draft))


def test_count_reconciles_cash_book_and_requires_the_exact_adjustment(books: Books) -> None:
    opening = _created(
        _create_journal(
            books.manager, books.base, books.draft("opening treasury cash", "100", opening=True),
        )
    )
    _ok(_post(books, opening))
    balanced = _create(books, "cash_count", "COUNT-1", books.cash_box_id, "1000")
    assert balanced["status"] == "balanced"
    count = _create(books, "cash_count", "COUNT-2", books.cash_box_id, "950")
    assert count["payload"]["book_irr"] == "1000"
    assert count["payload"]["difference_irr"] == "-50"
    draft = _prepare_document(books, count, counter_account_id=books.chart["80207"])
    assert _entries(draft) == {("10101", "credit", "50"), ("80207", "debit", "50")}
    approval = {"version": draft["journal_version"], "digest": draft["journal_digest"]}
    generic_post = books.manager.post(
        f"{books.base}/journals/{draft['journal_id']}/post",
        json=approval,
    )
    assert generic_post.status_code == 409
    posted = _ok(_post_document(books, draft))
    assert _ok(_post_document(books, draft)) == posted
    assert posted["status"] == "posted"
    verified = _create(books, "cash_count", "COUNT-3", books.cash_box_id, "950")
    assert verified["status"] == "balanced"
    activity = _ok(
        books.manager.get(
            f"{_base(books)}/activity/cash_box/{books.cash_box_id}",
            params={"start_date": _DOCUMENT_DATE, "end_date": _DOCUMENT_DATE},
        )
    )
    assert activity["ledger_position"]["closing_debit_irr"] == "950"
    assert [row["journal_id"] for row in activity["rows"]] == [posted["journal_id"]]
    listed = _ok(books.manager.get(
        f"{_base(books)}/activity/cash_box",
        params={"start_date": _DOCUMENT_DATE, "end_date": _DOCUMENT_DATE},
    ))
    listed_activity = next(row for row in listed if row["instrument_id"] == books.cash_box_id)
    assert listed_activity["basis"].pop("calculated_at")
    assert activity["basis"].pop("calculated_at")
    assert listed_activity == activity


def test_retired_funding_rejects_writes_and_preserves_private_history(
    books: Books, owner_engine: Engine
) -> None:
    url = f"{_base(books)}/documents"
    employee = _created(books.manager.post(
        f"{books.base}/master-data/employee", json={"code": "P01", "name": "Custodian"}
    ))["id"]
    body = {
        "kind": "petty_funding",
        "scope_id": employee,
        "instrument_kind": "cash_box",
        "instrument_id": books.cash_box_id,
        "amount_irr": "400",
        "reference": "PC-1",
        "document_date": _DOCUMENT_DATE,
        "evidence": "Historical evidence",
    }
    response = books.manager.post(url, json=body, headers={"Idempotency-Key": "PC-1"})
    assert response.status_code == 422
    assert books.manager.get(url, params={"kind": "petty_funding"}).status_code == 422
    assert _ok(books.manager.get(url)) == []

    # Simulate a source recorded before retirement using the existing immutable schema.
    source = _create(books, "cash_count", "CC-1", books.cash_box_id, "0")
    with owner_engine.begin() as conn:
        old_id = conn.execute(text("""
            INSERT INTO treasury_documents (
                id, company_id, kind, scope_id, document_date, reference, evidence,
                payload, request_key, request_digest, created_by
            )
            SELECT gen_random_uuid(), company_id, 'petty_funding', :employee, :day,
                   'PC-1', 'Historical evidence', '{"amount_irr":"400"}',
                   'PC-1', repeat('0', 64), created_by
            FROM treasury_documents WHERE id = :source
            RETURNING id
        """), {
            "employee": employee,
            "day": _DOCUMENT_DATE,
            "source": source["id"],
        }).scalar_one()

    detail = f"{url}/{old_id}"
    assert _ok(books.manager.get(detail))["evidence"] == body["evidence"]
    assert books.owner.get(detail).status_code == 404
    assert books.manager.put(f"{detail}/prepare", json={}).status_code == 409
    assert books.manager.post(
        f"{detail}/post", json={"version": 1, "digest": "0" * 64}
    ).status_code == 409


def test_petty_cash_expense_and_return_preserve_custodian_capacity(books: Books) -> None:
    employee = _created(
        books.manager.post(
            f"{books.base}/master-data/employee",
            json={"code": "P01", "name": "Custodian"},
        )
    )["id"]
    instrument = {"instrument_kind": "cash_box", "instrument_id": books.cash_box_id}
    opening = books.draft("opening", "40", opening=True)
    opening["lines"][0].update(account_id=books.chart["10102"], detail1_id=employee)
    draft = _created(_create_journal(books.manager, books.base, opening))
    _ok(_post(books, draft))

    expense = _create(
        books,
        "petty_expense",
        "PC-2",
        employee,
        "120",
        counter_account_id=books.chart["80207"],
    )
    draft = _prepare_document(books, expense)
    assert _entries(draft) == {("80207", "debit", "120"), ("10102", "credit", "120")}
    _ok(_post_document(books, draft))
    returned = _create(books, "petty_return", "PC-3", employee, "100", **instrument)
    _ok(_post_document(books, _prepare_document(books, returned)))
    insufficient = _create(books, "petty_return", "PC-4", employee, "181", **instrument)
    reject = books.manager.put(f"{_base(books)}/documents/{insufficient['id']}/prepare", json={})
    assert reject.status_code == 409, reject.text
    movement = _ok(
        books.manager.get(
            f"{_base(books)}/activity/employee/{employee}",
            params={"start_date": _DOCUMENT_DATE, "end_date": _DOCUMENT_DATE},
        )
    )
    assert movement["ledger_position"]["closing_debit_irr"] == "180"
    assert books.owner.get(f"{_base(books)}/documents/{expense['id']}").status_code == 404


def _assert_channel_bank_reconciliation(
    books: Books, channel_id: str, bank: str, payout: dict
) -> None:
    manager = books.manager
    recon_path = f"{books.base}/reconciliation/channels/{channel_id}/payouts"

    def report(day: str) -> dict:
        (row,) = _ok(manager.get(recon_path, params={"through_date": day}))["payouts"]
        return row

    pending = report(_DOCUMENT_DATE)
    assert pending["payout_id"] == payout["id"]
    assert (pending["net_irr"], pending["fee_irr"], pending["gross_irr"]) == ("880", "20", "900")
    assert pending["allocated_receipts_irr"] == "900"
    assert len(pending["receipt_ids"]) == 2
    assert pending["status"] == "unmatched"

    bank_lines = f"{books.base}/reconciliation/bank-lines"
    line = _created(manager.post(
        bank_lines,
        headers={"Idempotency-Key": "payout-statement"},
        json={
            "bank_account_id": bank, "value_date": _CORRECTION_DATE, "amount_irr": "880",
            "external_id": "PAYOUT-TX", "description": "Net payment provider deposit",
        },
    ))
    matches = f"{bank_lines}/{line['id']}/matches"
    assisted_path = f"{books.base}/reconciliation/assisted/bank-lines/{line['id']}"
    assisted = _ok(manager.get(assisted_path))
    assert assisted["likely_cause"] == "possible_channel_payout"
    [evidence] = assisted["channel_evidence"]
    assert evidence["payout"] == report(_CORRECTION_DATE)
    assert evidence["date_distance_days"] > 0
    assert manager.get(evidence["source_path"]).status_code == 200
    assert assisted["match_path"] == matches
    assert assisted["match_input"] == {
        "journal_id": payout["journal_id"], "journal_version": payout["journal_version"],
        "journal_position": 1, "amount_irr": "880",
        "note": "تطبیق واریز خالص کانال پرداخت پس از بررسی مدارک",
    }
    for amount, status, remaining in (("400", "partial", "480"), ("480", "matched", "0")):
        _ok(manager.post(
            matches,
            json={
                "journal_id": payout["journal_id"], "journal_version": payout["journal_version"],
                "journal_position": 1, "amount_irr": amount,
            },
        ))
        result = report(_CORRECTION_DATE)
        assert result["statement_line_ids"] == [line["id"]]
        assert (result["status"], result["unmatched_irr"]) == (status, remaining)
    assert _ok(manager.get(assisted_path))["match_input"] is None
    assert report(_DOCUMENT_DATE)["matched_irr"] == "0"
    for position in range(1, 3):
        _ok(manager.post(f"{matches}/{position}/reverse", json={"reason": "Payout corrected"}))
    assert report(_CORRECTION_DATE)["status"] == "unmatched"


@pytest.mark.parametrize("kind", ["pos", "gateway"])
def test_payout_reconciles_net_fee_and_receipts_then_reversal_restores_capacity(
    books: Books, kind: str
) -> None:
    post_zero_opening(books)
    bank = _bank(books)
    clearing = _created(
        books.manager.post(
            f"{books.base}/chart-of-accounts/accounts",
            json={
                "level": "subsidiary",
                "parent_id": books.chart["101"],
                "code": "10109",
                "title": "Channel clearing",
                "normal_balance": "debit",
            },
        )
    )["id"]
    channel = _created(
        books.manager.post(
            f"{_base(books)}/channels",
            json={"kind": kind, "code": "CH1", "name": "Channel", "clearing_account_id": clearing},
        )
    )
    receipts_path = f"{_base(books)}/channels/{channel['id']}/receipts"
    receipts = []
    for reference, amount in (("PAY-1", "700"), ("PAY-2", "500")):
        journal = _journal(books, reference, clearing, amount)
        receipt_input = {
            "journal_id": journal["id"],
            "journal_position": 1,
            "journal_version": journal["version"],
            "reference": reference,
        }
        receipt = _created(books.manager.post(receipts_path, json=receipt_input))
        assert _created(books.manager.post(receipts_path, json=receipt_input)) == receipt
        receipts.append(receipt)
    first, second = receipts
    payout = _create(
        books,
        "channel_payout",
        "BATCH",
        channel["id"],
        "880",
        instrument_id=bank,
        fee_irr="20",
        allocations={first["id"]: "700", second["id"]: "200"},
    )
    prepared = _prepare_document(books, payout)
    assert ("10103", "debit", "880") in _entries(prepared)
    assert ("10109", "credit", "900") in _entries(prepared)
    posted = _ok(_post_document(books, prepared))
    assert posted["status"] == "posted"
    _assert_channel_bank_reconciliation(books, channel["id"], bank, posted)
    actual = _ok(books.manager.get(receipts_path))
    assert sum(int(row["unsettled_irr"]) for row in actual) == 300
    blocked = books.manager.post(
        f"{receipts_path}/{first['id']}/void",
        json={"reason": "Provider correction"},
    )
    assert blocked.status_code == 409
    reverse_path = f"{_base(books)}/documents/{payout['id']}/reversals"
    reverse = _created(
        books.manager.post(
            reverse_path,
            json={"document_date": _CORRECTION_DATE, "reason": "Payout reversed"},
            headers={"Idempotency-Key": "batch-reversal"},
        )
    )
    _ok(
        books.manager.post(
            f"{reverse_path}/{reverse['id']}/post",
            json={"version": reverse["version"], "digest": reverse["digest"]},
        )
    )
    actual = _ok(books.manager.get(receipts_path))
    assert sum(int(row["unsettled_irr"]) for row in actual) == 1200
    recon_path = f"{books.base}/reconciliation/channels/{channel['id']}/payouts"
    after_reversal = _ok(books.manager.get(recon_path, params={"through_date": _CORRECTION_DATE}))
    assert after_reversal["payouts"] == []
    shortage = _create(
        books,
        "channel_shortage",
        "SHORTAGE",
        channel["id"],
        "50",
        counter_account_id=books.chart["80207"],
        allocations={second["id"]: "50"},
    )
    _ok(_post_document(books, _prepare_document(books, shortage)))
    actual = _ok(books.manager.get(receipts_path))
    updated = next(row for row in actual if row["id"] == second["id"])
    assert (updated["unsettled_irr"], updated["payout_irr"], updated["adjusted_shortage_irr"]) == (
        "450",
        "0",
        "50",
    )
    overage = _create(
        books,
        "channel_overage",
        "OVERAGE",
        channel["id"],
        "45",
        instrument_id=bank,
        counter_account_id=books.chart["50402"],
    )
    excess = _ok(_post_document(books, _prepare_document(books, overage)))
    assert _entries(excess) == {("10103", "debit", "45"), ("50402", "credit", "45")}
    void = _ok(
        books.manager.post(
            f"{receipts_path}/{first['id']}/void",
            json={"reason": "Provider correction"},
        )
    )
    assert void["void_reason"] == "Provider correction"
    assert void["unsettled_irr"] == "0"


def test_completed_transfer_reverses_both_stages_and_can_be_replaced(books: Books) -> None:
    post_zero_opening(books)
    bank, cash = _bank(books), books.cash_box_id
    transfer = _created(_transfer(books, "transfer", cash, bank, "500"))
    dispatch = _ok(_prepare(books, transfer, "dispatch"))
    _ok(_post_stage(books, dispatch, "dispatch"))
    in_transit = _ok(
        books.manager.get(
            f"{_base(books)}/in-transit",
            params={"through_date": _DOCUMENT_DATE},
        )
    )
    assert in_transit["total_irr"] == "500"
    receipt = _ok(_prepare(books, transfer, "receipt", _CORRECTION_DATE))
    _ok(_post_stage(books, receipt, "receipt"))
    date = _CORRECTION_DATE
    path = f"{books.base}/treasury-transfers/{transfer['id']}"
    reversal = _created(
        books.manager.post(
            f"{path}/reversals",
            json={"document_date": date, "reason": "Wrong deposit instruction"},
            headers={"Idempotency-Key": "transfer-reversal"},
        )
    )
    assert _ok(books.manager.get(f"{path}/reversals")) == [reversal]
    assert _ok(books.owner.get(f"{path}/reversals")) == [reversal]
    auth = {
        stage: {
            "version": reversal[f"{stage}_reversal"]["version"],
            "digest": reversal[f"{stage}_reversal"]["digest"],
        }
        for stage in ("dispatch", "receipt")
    }
    url = f"{path}/reversals/{reversal['id']}/post"
    bad = books.manager.post(
        url, json={**auth, "dispatch": {**auth["dispatch"], "digest": "0" * 64}}
    )
    assert bad.status_code == 409 and _ok(books.manager.get(path))["status"] == "received"
    generic = books.manager.post(
        f"{books.base}/journals/{reversal['receipt_reversal']['journal_id']}/post",
        json=auth["receipt"],
    )
    assert generic.status_code == 409
    final = _ok(books.manager.post(url, json=auth))
    assert final["receipt_reversal"]["status"] == final["dispatch_reversal"]["status"] == "posted"
    assert _ok(books.manager.post(url, json=auth)) == final
    assert _ok(books.manager.get(path))["status"] == "reversed"
    assert _ok(books.manager.get(f"{path}/reversals")) == [final]
    replacement = _created(
        books.manager.post(
            f"{books.base}/treasury-transfers",
            headers={"Idempotency-Key": "replacement"},
            json={
                "transfer_date": date,
                "source_kind": "cash_box",
                "source_id": cash,
                "destination_kind": "bank_account",
                "destination_id": bank,
                "amount_irr": "400",
                "reference": "Corrected transfer",
                "replaces_transfer_id": transfer["id"],
            },
        )
    )
    assert replacement["replaces_transfer_id"] == transfer["id"]


def test_bank_fee_posts_separately_and_requires_release_of_bank_match_before_reversal(
    books: Books,
) -> None:
    post_zero_opening(books)
    bank = _bank(books)
    fee = _create(books, "bank_fee", "FEE-B01", bank, "25")
    posted = _ok(_post_document(books, _prepare_document(books, fee)))
    assert ("10103", "credit", "25") in _entries(posted)
    bank_lines = f"{books.base}/reconciliation/bank-lines"
    line = _created(
        books.manager.post(
            bank_lines,
            headers={"Idempotency-Key": "bank-fee-evidence"},
            json={
                "bank_account_id": bank,
                "value_date": _DOCUMENT_DATE,
                "amount_irr": "-25",
                "external_id": "FEE-TX",
                "description": "Bank fee",
            },
        )
    )
    match = _ok(
        books.manager.post(
            f"{bank_lines}/{line['id']}/matches",
            json={
                "journal_id": posted["journal_id"],
                "journal_version": posted["journal_version"],
                "journal_position": 2,
                "amount_irr": "25",
            },
        )
    )
    assert match["status"] == "matched"
    reversal_path = f"{_base(books)}/documents/{fee['id']}/reversals"
    request = {
        "json": {"document_date": _CORRECTION_DATE, "reason": "Bank fee corrected"},
        "headers": {"Idempotency-Key": "bank-fee-reverse"},
    }
    assert books.manager.post(reversal_path, **request).status_code == 409
    _ok(
        books.manager.post(
            f"{bank_lines}/{line['id']}/matches/1/reverse",
            json={"reason": "Fee reversed"},
        )
    )
    reversal = _created(books.manager.post(reversal_path, **request))
    assert _ok(books.manager.get(reversal_path)) == [reversal]
    posted_reversal = _ok(
        books.manager.post(
            f"{reversal_path}/{reversal['id']}/post",
            json={"version": reversal["version"], "digest": reversal["digest"]},
        )
    )
    assert _ok(books.manager.get(f"{_base(books)}/documents/{fee['id']}"))["status"] == "reversed"
    assert _ok(books.manager.get(reversal_path)) == [posted_reversal]

"""Verify actual loan and guarantee effects through normal treasury routes."""

from __future__ import annotations

from tests.journal_helpers import post_zero_opening
from tests.test_journals_api import _CORRECTION_DATE, _DOCUMENT_DATE, Books, _created, _ok, books
from tests.test_treasury_transfers_api import _bank

__all__ = ["books"]


def _party(books: Books) -> str:
    return _created(
        books.manager.post(
            f"{books.base}/master-data/counterparty", json={"code": "P", "name": "Contract party"}
        )
    )["id"]


def _commitment(books: Books, party: str, kind: str, **fields) -> dict:
    return _created(
        books.manager.post(
            f"{books.base}/treasury/commitments",
            headers={"Idempotency-Key": kind},
            json={
                "kind": kind,
                "counterparty_id": party,
                "document_date": _DOCUMENT_DATE,
                "maturity_date": _CORRECTION_DATE,
                "amount_irr": "1000",
                "reference": kind,
                "evidence": "Approved contract",
                **fields,
            },
        )
    )


def _document(books: Books, row: dict, kind: str, amount: str, **fields) -> dict:
    return _created(
        books.manager.post(
            f"{books.base}/treasury/documents",
            headers={"Idempotency-Key": kind},
            json={
                "kind": kind,
                "scope_id": row["id"],
                "document_date": (
                    _DOCUMENT_DATE
                    if kind in {"loan_draw", "guarantee_record"}
                    else _CORRECTION_DATE
                ),
                "amount_irr": amount,
                "reference": kind,
                "evidence": "Verified source",
                **fields,
            },
        )
    )


def _post(books: Books, document: dict) -> dict:
    path = f"{books.base}/treasury/documents/{document['id']}"
    draft = _ok(books.manager.put(f"{path}/prepare", json={}))
    return _ok(
        books.manager.post(
            f"{path}/post",
            json={"version": draft["journal_version"], "digest": draft["journal_digest"]},
        )
    )


def _legs(document: dict) -> set[tuple[str, str, str]]:
    return {(r["account_code"], r["side"], r["amount_irr"]) for r in document["entries"]}


def test_loan_instalment_keeps_principal_interest_and_penalty_distinct(books: Books) -> None:
    post_zero_opening(books)
    party, bank = _party(books), _bank(books)
    loan = _commitment(
        books,
        party,
        "loan",
        bank_account_id=bank,
        loan_class="short_term",
        installments=[
            {
                "due_date": _CORRECTION_DATE,
                "principal_irr": "1000",
                "interest_irr": "100",
                "penalty_irr": "20",
            },
        ],
    )
    draw = _post(books, _document(books, loan, "loan_draw", "1000"))
    assert _legs(draw) == {("10103", "debit", "1000"), ("30501", "credit", "1000")}
    payment = _post(
        books,
        _document(
            books,
            loan,
            "loan_payment",
            "570",
            installment_position=1,
            principal_irr="500",
            interest_irr="50",
            penalty_irr="20",
            interest_account_id=books.chart["80301"],
            penalty_account_id=books.chart["80207"],
        ),
    )
    assert _legs(payment) == {
        ("10103", "credit", "570"),
        ("30501", "debit", "500"),
        ("80301", "debit", "50"),
        ("80207", "debit", "20"),
    }
    _assert_verified_bank_balance_tracks_reconciliation(books, bank, draw, payment)
    scope = f"{books.base}/treasury/documents"
    scoped_documents = _ok(books.manager.get(scope, params={"scope_id": loan["id"]}))
    assert {row["id"] for row in scoped_documents} == {draw["id"], payment["id"]}
    assert _ok(books.manager.get(scope, params={"scope_id": bank})) == []
    current = _ok(books.manager.get(f"{books.base}/treasury/commitments/{loan['id']}"))
    assert current["installments"][0]["remaining"] == {
        "principal_irr": "500",
        "interest_irr": "50",
        "penalty_irr": "0",
    }
    forecast = f"{books.base}/liquidity/forecast"
    earlier = _ok(books.manager.get(forecast, params={"as_of": _DOCUMENT_DATE}))["baseline"]
    due = next(day for day in earlier["days"] if day["day"] == _CORRECTION_DATE)
    assert due["known_outflow_irr"] == "1120"
    assert due["drivers"][0]["source_id"] == loan["id"]
    later = _ok(books.manager.get(forecast, params={"as_of": _CORRECTION_DATE}))["baseline"]
    overdue = next(row for row in later["unknown_drivers"] if row["source_id"] == loan["id"])
    assert (overdue["amount_irr"], overdue["missing"]) == ("550", "expected_date_elapsed")


def _assert_verified_bank_balance_tracks_reconciliation(
    books: Books, bank: str, opening: dict, payment: dict
) -> None:
    manager = books.manager
    balances = f"{books.base}/liquidity/balances"
    proof = _created(manager.post(
        f"{balances}/{bank}/verify",
        json={
            "balance_date": _DOCUMENT_DATE, "version": 0, "balance_irr": "1000",
            "restricted_irr": "200", "evidence": "Confirmed bank balance",
        },
    ))

    def account(day: str = _DOCUMENT_DATE) -> dict:
        rows = _ok(manager.get(balances, params={"as_of": day}))["accounts"]
        return next(row for row in rows if row["instrument_id"] == bank)

    assert account()["verification"] == proof
    bank_lines = f"{books.base}/reconciliation/bank-lines"
    line = _created(manager.post(
        bank_lines,
        headers={"Idempotency-Key": "opening-balance-evidence"},
        json={
            "bank_account_id": bank, "value_date": _DOCUMENT_DATE, "amount_irr": "1000",
            "external_id": "BANK-LOAN-DRAW", "description": "Receipt from lender",
        },
    ))
    assert account()["status"] == "unreconciled_bank_activity"
    _ok(manager.post(
        f"{bank_lines}/{line['id']}/matches",
        json={
            "journal_id": opening["journal_id"], "journal_version": opening["journal_version"],
            "journal_position": 1, "amount_irr": "1000",
        },
    ))
    assert account()["status"] == "verified"
    assert account(_CORRECTION_DATE)["status"] == "unreconciled_bank_activity"
    withdrawal = _created(manager.post(
        bank_lines,
        headers={"Idempotency-Key": "loan-withdrawal-evidence"},
        json={
            "bank_account_id": bank, "value_date": _CORRECTION_DATE, "amount_irr": "-570",
            "external_id": "BANK-LOAN-PAYMENT", "description": "Installment sent",
        },
    ))
    bank_line = next(
        position for position, row in enumerate(payment["entries"], start=1)
        if row["account_code"] == "10103"
    )
    _ok(manager.post(
        f"{bank_lines}/{withdrawal['id']}/matches",
        json={
            "journal_id": payment["journal_id"], "journal_version": payment["journal_version"],
            "journal_position": bank_line, "amount_irr": "570",
        },
    ))
    rolled = account(_CORRECTION_DATE)
    assert rolled["status"] == "derived_from_verification"
    assert rolled["current_balance_irr"] == "430"


def test_guarantee_memorandum_release_offsets_the_original_pair(books: Books) -> None:
    post_zero_opening(books)
    guarantee = _commitment(books, _party(books), "guarantee_received")
    registered = _post(books, _document(books, guarantee, "guarantee_record", "1000"))
    assert _legs(registered) == {("90103", "debit", "1000"), ("90104", "credit", "1000")}
    released = _post(books, _document(books, guarantee, "guarantee_release", "1000"))
    assert _legs(released) == {("90103", "credit", "1000"), ("90104", "debit", "1000")}
    detail = _ok(books.manager.get(f"{books.base}/treasury/commitments/{guarantee['id']}"))
    assert detail["status"] == "released"

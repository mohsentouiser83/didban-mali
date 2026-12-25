"""Bank statement lines reconcile to exact posted bank journal lines without posting."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import pytest
from httpx2 import Response
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from didban.persistence.database import transaction
from tests.journal_helpers import post_zero_opening
from tests.test_journals_api import (
    _DOCUMENT_DATE,
    _PASSPHRASE,
    Books,
    _client,
    _created,
    _ok,
    _post,
    books,
)

__all__ = ["books"]


def _reject(response: Response, field: str, *, status: int = 422) -> None:
    assert response.status_code == status, response.text
    assert response.json()["error"]["field"] == field


def _bank(books: Books, code: str = "B01", branch_id: str | None = None) -> str:
    body: dict = {"code": code, "name": f"Bank {code}", "currency_code": "IRR"}
    if branch_id is not None:
        body["branch_id"] = branch_id
    return _created(books.manager.post(f"{books.base}/master-data/bank_account", json=body))[
        "id"
    ]


def _bank_journal(
    books: Books,
    bank: str,
    key: str,
    amount: str,
    *,
    post: bool = True,
    branch_id: str | None = None,
    document_date: str = _DOCUMENT_DATE,
    employee_id: str | None = None,
) -> dict:
    draft = _created(
        books.manager.post(
            f"{books.base}/journals",
            json={
                "request_key": key,
                "kind": "manual",
                "document_date": document_date,
                "branch_id": branch_id,
                "description": key,
                "lines": [
                    {
                        "account_id": books.chart["10103"],
                        "side": "debit",
                        "amount": amount,
                        "unit": "rial",
                        "detail1_id": bank,
                    },
                    {
                        "account_id": books.chart["10102" if employee_id else "50402"],
                        "side": "credit",
                        "amount": amount,
                        "unit": "rial",
                        "detail1_id": employee_id,
                    },
                ],
            },
        )
    )
    return _ok(_post(books, draft)) if post else draft


def _line(
    books: Books,
    bank: str,
    key: str,
    amount: str,
    external_id: str,
    client=None,
    *,
    value_date: str = _DOCUMENT_DATE,
) -> Response:
    return (client or books.manager).post(
        f"{books.base}/reconciliation/bank-lines",
        json={
            "bank_account_id": bank,
            "value_date": value_date,
            "amount_irr": amount,
            "external_id": external_id,
            "description": f"Statement {external_id}",
        },
        headers={"Idempotency-Key": key},
    )


def _match(
    books: Books, line: dict, journal: dict, position: int, amount: str, client=None
) -> Response:
    return (client or books.manager).post(
        f"{books.base}/reconciliation/bank-lines/{line['id']}/matches",
        json={
            "journal_id": journal["id"],
            "journal_version": journal["version"],
            "journal_position": position,
            "amount_irr": amount,
        },
    )


def test_bank_difference_case_records_the_observed_unmatched_amount_without_posting(
    books: Books,
) -> None:
    post_zero_opening(books)
    bank = _bank(books)
    line = _created(_line(books, bank, "case-deposit", "800", "CASE-DEPOSIT"))
    journal = _bank_journal(books, bank, "Partial bank evidence", "300")
    manager = books.manager
    work = f"{books.base}/finance-work"
    payload = {
        "request_key": "follow-bank-difference",
        "owner_membership_id": books.manager_membership,
        "due_on": "2026-04-10",
        "note": "Review remaining bank evidence",
        "source": {"kind": "bank_difference", "source_id": line["id"]},
    }
    initial = _created(manager.post(work, json=payload))
    assert _created(manager.post(work, json=payload)) == initial
    evidence = initial["evidence"]
    assert evidence["expected_irr"] == "800"
    assert evidence["financial_basis"] == "bank_statement_unmatched_amount"
    assert evidence["source"]["as_of"] == line["value_date"]
    assert _ok(manager.get(evidence["source_path"]))["id"] == line["id"]
    _ok(_match(books, line, journal, 1, "300"))
    journals = _ok(manager.get(f"{books.base}/journals"))
    closing = {
        "version": 1,
        "status": "resolved",
        "owner_membership_id": books.manager_membership,
        "due_on": payload["due_on"],
        "note": "Matched part and recorded remaining exposure",
    }
    case = f"{work}/{initial['id']}"
    assert manager.put(case, json={**closing, "observed_irr": "0"}).status_code == 422
    resolved = _ok(manager.put(case, json=closing))
    assert resolved["evidence"] == evidence
    assert resolved["current"]["observed_irr"] == "500"
    assert resolved["current"]["difference_irr"] == "-300"
    assert _ok(manager.get(f"{books.base}/journals")) == journals
    assert _ok(manager.get(evidence["source_path"]))["status"] == "partial"


def test_statement_line_matches_posted_bank_line_within_both_amounts(books: Books) -> None:
    post_zero_opening(books)
    bank = _bank(books)
    journal = _bank_journal(books, bank, "bank deposit", "1000")
    trial_before = _ok(
        books.manager.get(f"{books.base}/ledger/trial-balance", params={"fiscal_year": 1405})
    )

    deposit = _created(_line(books, bank, "line-1", "1000", "TX-1"))
    assert deposit["status"] == "unmatched"
    assert deposit["remaining_irr"] == "1000"
    assert _created(_line(books, bank, "line-1", "1000", "TX-1"))["id"] == deposit["id"]
    _reject(_line(books, bank, "line-dup", "1000", "TX-1"), "external_id", status=409)

    # The credit line and the wrong direction are rejected.
    _reject(_match(books, deposit, journal, 2, "100"), "journal_position")
    withdrawal = _created(_line(books, bank, "line-2", "-400", "TX-2"))
    _reject(_match(books, withdrawal, journal, 1, "400"), "journal_position")

    partial = _ok(_match(books, deposit, journal, 1, "600"))
    assert (partial["status"], partial["matched_irr"], partial["remaining_irr"]) == (
        "partial",
        "600",
        "400",
    )
    _reject(_match(books, deposit, journal, 1, "500"), "amount_irr")
    matched = _ok(_match(books, deposit, journal, 1, "400"))
    assert matched["status"] == "matched"
    assert [m["matched_amount_irr"] for m in matched["matches"]] == ["600", "400"]

    # The journal line is fully consumed; another deposit cannot reuse it.
    second = _created(_line(books, bank, "line-3", "1000", "TX-3"))
    _reject(_match(books, second, journal, 1, "1"), "amount_irr")

    open_items = _ok(
        books.manager.get(
            f"{books.base}/reconciliation/open-items", params={"bank_account_id": bank}
        )
    )
    assert {item["external_id"] for item in open_items} == {"TX-2", "TX-3"}

    # Reconciliation compares evidence and never posts an entry.
    trial_after = _ok(
        books.manager.get(f"{books.base}/ledger/trial-balance", params={"fiscal_year": 1405})
    )
    trial_before.pop("calculated_at", None)
    trial_after.pop("calculated_at", None)
    assert trial_after == trial_before


def test_unposted_journal_permissions_and_company_isolation(books: Books) -> None:
    bank = _bank(books)
    draft = _bank_journal(books, bank, "draft deposit", "500", post=False)
    line = _created(_line(books, bank, "line-1", "500", "TX-1"))
    _reject(_match(books, line, draft, 1, "500"), "journal_id")

    path = f"{books.base}/reconciliation/bank-lines"
    assert len(_ok(books.owner.get(path))) == 1
    denied = books.owner.post(
        path,
        json={
            "bank_account_id": bank,
            "value_date": _DOCUMENT_DATE,
            "amount_irr": "10",
            "external_id": "TX-owner",
            "description": "owner",
        },
        headers={"Idempotency-Key": "owner"},
    )
    assert denied.status_code == 403, denied.text
    assert books.manager.get(f"{books.other}/reconciliation/bank-lines").status_code == 404


def _scoped_member(books: Books, branch: str):
    email = "north@example.com"
    _created(
        books.admin.post(
            "/api/users",
            json={"email": email, "display_name": "North", "passphrase": _PASSPHRASE},
        )
    )
    _created(
        books.admin.post(
            f"{books.base}/members",
            json={
                "email": email,
                "profile_ids": ["advisor"],
                "branch_scope": "selected",
                "branch_ids": [branch],
            },
        )
    )
    client = _client()
    _ok(client.post("/api/auth/login", json={"email": email, "passphrase": _PASSPHRASE}))
    return client


def test_branch_scope_follows_the_bank_account_and_the_journal(books: Books) -> None:
    post_zero_opening(books)
    base, manager = books.base, books.manager
    north = _created(manager.post(f"{base}/branches", json={"code": "001", "name": "North"}))
    south = _created(manager.post(f"{base}/branches", json={"code": "002", "name": "South"}))
    bank_north = _bank(books, "BN", north["id"])
    bank_south = _bank(books, "BS", south["id"])
    bank_company = _bank(books, "BC")
    north_deposit = _bank_journal(books, bank_north, "north", "300", branch_id=north["id"])
    south_deposit = _bank_journal(books, bank_company, "south", "200", branch_id=south["id"])
    line_north = _created(_line(books, bank_north, "n", "300", "TX-N"))
    line_south = _created(_line(books, bank_south, "s", "500", "TX-S"))
    line_company = _created(_line(books, bank_company, "c", "200", "TX-C"))
    assert (line_north["branch_id"], line_company["branch_id"]) == (north["id"], None)

    scoped = _scoped_member(books, north["id"])
    path = f"{base}/reconciliation/bank-lines"
    assert {row["id"] for row in _ok(scoped.get(path))} == {line_north["id"], line_company["id"]}
    assert scoped.get(f"{path}/{line_south['id']}").status_code == 404
    open_south = scoped.get(
        f"{base}/reconciliation/open-items", params={"bank_account_id": bank_south}
    )
    assert _ok(open_south) == []
    _reject(_line(books, bank_south, "scoped", "10", "TX-S2", scoped), "bank_account_id")
    assert _match(books, line_south, north_deposit, 1, "1", scoped).status_code == 404

    # A company-wide account is visible, but a journal of another branch is not.
    suggestions = f"{path}/{line_company['id']}/suggestions"
    assert _ok(scoped.get(suggestions))["candidates"] == []
    assert _ok(manager.get(suggestions))["candidates"][0]["journal_id"] == south_deposit["id"]
    _reject(_match(books, line_company, south_deposit, 1, "200", scoped), "journal_id")
    matched = _ok(_match(books, line_company, south_deposit, 1, "200"))
    assert matched["status"] == "matched"
    reverse = f"{path}/{line_company['id']}/matches/{matched['matches'][0]['position']}/reverse"
    assert _ok(scoped.get(f"{path}/{line_company['id']}"))["matches"] == []
    assert scoped.post(reverse, json={"reason": "Wrong reference"}).status_code == 404
    _ok(manager.post(reverse, json={"reason": "Wrong reference"}))
    assert _ok(scoped.get(f"{path}/{line_company['id']}"))["reversed_matches"] == []
    assert _ok(_match(books, line_north, north_deposit, 1, "300", scoped))["status"] == "matched"

    employee = _created(
        manager.post(f"{base}/master-data/employee", json={"code": "P01", "name": "Payroll"})
    )
    private = _bank_journal(
        books, bank_north, "private", "25", branch_id=north["id"], employee_id=employee["id"]
    )
    private_line = _created(_line(books, bank_north, "private", "25", "TX-PRIVATE"))
    _ok(_match(books, private_line, private, 1, "25"))
    private_detail = f"{path}/{private_line['id']}"
    assert _ok(scoped.get(private_detail))["matches"] == []
    assert scoped.post(
        f"{private_detail}/matches/1/reverse", json={"reason": "Wrong reference"}
    ).status_code == 404


def test_explanation_closes_only_an_unmatched_line_without_posting(books: Books) -> None:
    post_zero_opening(books)
    bank = _bank(books)
    journal = _bank_journal(books, bank, "deposit", "1000")
    trial_path = f"{books.base}/ledger/trial-balance"
    trial_before = _ok(books.manager.get(trial_path, params={"fiscal_year": 1405}))
    fee = _created(_line(books, bank, "fee", "-150", "FEE-1"))
    path = f"{books.base}/reconciliation/bank-lines/{fee['id']}/explanation"
    reason = {"reason": "Monthly bank fee; expense voucher pending"}

    assert books.owner.post(path, json=reason).status_code == 403
    explained = _ok(books.manager.post(path, json=reason))
    assert (explained["status"], explained["explanation"]) == ("explained", reason["reason"])
    assert explained["explained_at"] is not None
    assert _ok(books.manager.post(path, json=reason))["explained_at"] == explained["explained_at"]
    _reject(books.manager.post(path, json={"reason": "changed"}), "reason", status=409)
    _reject(_match(books, fee, journal, 2, "150"), "status", status=409)

    deposit = _created(_line(books, bank, "deposit", "1000", "TX-1"))
    _ok(_match(books, deposit, journal, 1, "400"))
    deposit_path = f"{books.base}/reconciliation/bank-lines/{deposit['id']}/explanation"
    _reject(books.manager.post(deposit_path, json=reason), "status", status=409)

    lines = f"{books.base}/reconciliation/bank-lines"
    open_items = _ok(
        books.manager.get(
            f"{books.base}/reconciliation/open-items", params={"bank_account_id": bank}
        )
    )
    assert [item["external_id"] for item in open_items] == ["TX-1"]
    explained_only = _ok(books.manager.get(lines, params={"status": "explained"}))
    assert [item["external_id"] for item in explained_only] == ["FEE-1"]

    trial_after = _ok(books.manager.get(trial_path, params={"fiscal_year": 1405}))
    trial_before.pop("calculated_at", None)
    trial_after.pop("calculated_at", None)
    assert trial_after == trial_before


def test_suggestions_rank_reference_and_capacity_until_matched(books: Books) -> None:
    post_zero_opening(books)
    bank = _bank(books)
    reference = _bank_journal(books, bank, "tx-123", "600", document_date="2026-04-06")
    exact = _bank_journal(books, bank, "exact", "500")
    _bank_journal(books, bank, "outside window", "500", document_date="2026-04-20")
    _bank_journal(books, bank, "still draft", "500", post=False)
    _bank_journal(books, _bank(books, "OTHER"), "other bank", "500")
    used = _created(_line(books, bank, "reserved", "200", "USED"))
    _ok(_match(books, used, reference, 1, "200"))

    line = _created(_line(books, bank, "candidate", "500", "TX-123"))
    detail = f"{books.base}/reconciliation/bank-lines/{line['id']}"
    path = f"{detail}/suggestions"
    result = _ok(books.manager.get(path))
    assert not result["truncated"]
    assert [
        (
            candidate["journal_id"],
            candidate["date_distance_days"],
            candidate["journal_remaining_irr"],
            candidate["suggested_amount_irr"],
            candidate["reference_match"],
            candidate["exact_amount"],
        )
        for candidate in result["candidates"]
    ] == [
        (reference["id"], 2, "400", "400", True, False),
        (exact["id"], 0, "500", "500", False, True),
    ]
    same_day = _ok(books.manager.get(path, params={"window_days": 0}))
    assert [candidate["journal_id"] for candidate in same_day["candidates"]] == [exact["id"]]
    assert _ok(books.manager.get(detail)) == line
    assert books.manager.get(path, params={"window_days": 32}).status_code == 422
    assert _ok(_match(books, line, exact, 1, "500"))["status"] == "matched"
    assert _ok(books.manager.get(path))["candidates"] == []


def test_reversal_restores_both_capacities_and_concurrent_retries_have_one_effect(
    books: Books,
) -> None:
    post_zero_opening(books)
    bank = _bank(books)
    journal = _bank_journal(books, bank, "transfer", "1000")
    base = f"{books.base}/reconciliation/bank-lines"
    trial_path = f"{books.base}/ledger/trial-balance"
    trial_params = {"fiscal_year": 1405}
    before = _ok(books.manager.get(trial_path, params=trial_params))
    deposit = _created(_line(books, bank, "original", "1000", "TX-ORIGINAL"))
    other = _created(_line(books, bank, "second", "400", "TX-SECOND"))
    _ok(_match(books, deposit, journal, 1, "600"))
    matched = _ok(_match(books, deposit, journal, 1, "400"))
    _reject(_match(books, other, journal, 1, "400"), "amount_irr")

    target = matched["matches"][1]
    path = f"{base}/{deposit['id']}/matches/{target['position']}/reverse"
    request = {"reason": "Duplicated allocation"}
    assert books.owner.post(path, json=request).status_code == 403
    other_company_path = path.replace(books.base, books.other)
    assert books.manager.post(other_company_path, json=request).status_code == 404

    def reverse() -> dict:
        return _ok(books.manager.post(path, json=request))

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(reverse)
        retry = pool.submit(reverse)
        reversed_once = first.result()
        assert retry.result() == reversed_once
    assert reversed_once["status"] == "partial"
    assert (reversed_once["matched_irr"], reversed_once["remaining_irr"]) == ("600", "400")
    assert reversed_once["matches"] == matched["matches"][:1]
    [evidence] = reversed_once["reversed_matches"]
    assert evidence["match"] == target
    assert evidence["reason"] == request["reason"]
    assert evidence["reversed_by"] and evidence["reversed_at"]
    _reject(books.manager.post(path, json={"reason": "Changed"}), "reason", status=409)
    audit = _ok(books.manager.get(f"{books.base}/access-audit"))
    events = [event for event in audit if event["event"] == "reconciliation.match_reversed"]
    assert [event["detail"] for event in events] == [
        {"statement_line_id": deposit["id"], "match_position": target["position"]}
    ]

    suggestion = _ok(books.manager.get(f"{base}/{other['id']}/suggestions"))["candidates"][0]
    assert suggestion["journal_id"] == journal["id"]
    assert suggestion["journal_remaining_irr"] == suggestion["suggested_amount_irr"] == "400"
    assert _ok(_match(books, other, journal, 1, "400"))["status"] == "matched"
    remaining = _ok(
        books.manager.post(f"{base}/{deposit['id']}/matches/1/reverse", json=request)
    )
    assert (remaining["status"], remaining["matched_irr"], remaining["remaining_irr"]) == (
        "unmatched", "0", "1000"
    )
    assert len(remaining["reversed_matches"]) == 2
    rematched = _ok(_match(books, deposit, journal, 1, "600"))
    assert rematched["matches"][0]["position"] == 3
    assert len(rematched["reversed_matches"]) == 2
    after = _ok(books.manager.get(trial_path, params=trial_params))
    assert {k: v for k, v in after.items() if k != "calculated_at"} == {
        k: v for k, v in before.items() if k != "calculated_at"
    }


def test_database_requires_statement_status_to_agree_with_match_reversal(books: Books) -> None:
    post_zero_opening(books)
    bank = _bank(books)
    journal = _bank_journal(books, bank, "deposit", "500")
    deposit = _created(_line(books, bank, "line", "500", "TX-1"))
    _ok(_match(books, deposit, journal, 1, "500"))

    company_id = uuid.UUID(books.base.rsplit("/", 1)[1])
    with (
        pytest.raises(IntegrityError, match="statement status does not match"),
        transaction(company_id) as session,
    ):
        session.execute(
            text(
                "INSERT INTO reconciliation_match_reversals "
                "(company_id, statement_line_id, position, reason, reversed_by) "
                "SELECT company_id, statement_line_id, position, 'Stale status', matched_by "
                "FROM reconciliation_matches WHERE statement_line_id = :line_id"
            ),
            {"line_id": uuid.UUID(deposit["id"])},
        )
    detail = f"{books.base}/reconciliation/bank-lines/{deposit['id']}"
    current = _ok(books.manager.get(detail))
    assert current["status"] == "matched" and current["reversed_matches"] == []


def test_account_status_reports_exact_directions_and_current_review_through_value_date(
    books: Books,
) -> None:
    post_zero_opening(books)
    bank = _bank(books)
    report_base = f"{books.base}/reconciliation"
    bank_journal = _bank_journal(books, bank, "Bank evidence", "2000")
    deposit = _created(_line(books, bank, "full", "1000", "TX1", value_date="2026-04-01"))
    partial = _created(_line(books, bank, "partial", "800", "TX2", value_date="2026-04-03"))
    fee = _created(_line(books, bank, "fee", "-150", "FEE", value_date="2026-04-02"))
    withdrawal = _created(_line(books, bank, "open", "-500", "TX3"))
    _created(_line(books, bank, "future", "950", "TX4", value_date="2026-04-08"))
    _ok(_match(books, deposit, bank_journal, 1, "1000"))
    _ok(_match(books, partial, bank_journal, 1, "300"))
    _ok(
        books.manager.post(
            f"{report_base}/bank-lines/{fee['id']}/explanation",
            json={"reason": "Fee awaits a voucher"},
        )
    )

    url = f"{report_base}/bank-account-status"
    params = {"bank_account_id": bank, "through_value_date": "2026-04-04"}
    report = _ok(books.manager.get(url, params=params))
    assert report["through_value_date"] == "2026-04-04"
    [account] = report["accounts"]
    assert account["bank_account_id"] == bank
    assert account["statement_status"] == "open_items"
    assert account["balance_limitation"] == "missing_verified_balance_anchor"
    assert account["verified_balance_irr"] is None and account["verified_balance_date"] is None
    assert account["statement_activity"] == {
        "first_value_date": "2026-04-01",
        "last_value_date": "2026-04-04",
        "oldest_open_value_date": "2026-04-03",
        "line_count": 4,
        "matched_line_count": 1,
        "partial_line_count": 1,
        "unmatched_line_count": 1,
        "explained_line_count": 1,
        "recorded": {"deposits_irr": "1800", "withdrawals_irr": "650"},
        "matched": {"deposits_irr": "1300", "withdrawals_irr": "0"},
        "open": {"deposits_irr": "500", "withdrawals_irr": "500"},
        "explained": {"deposits_irr": "0", "withdrawals_irr": "150"},
    }
    assert [
        row["id"] for row in _ok(books.manager.get(f"{report_base}/open-items", params=params))
    ] == [partial["id"], withdrawal["id"]]
    response = books.manager.get(f"{books.base}/exports/reconciliation/open-items", params=params)
    assert response.status_code == 200, response.text
    workbook = load_workbook(BytesIO(response.content), read_only=True)
    try:
        exported = list(workbook.worksheets[0].values)[1:]
    finally:
        workbook.close()
    assert [row[9] for row in exported] == [partial["id"], withdrawal["id"]]
    assert [(row[4], row[6]) for row in exported] == [("800", "500"), ("-500", "500")]
    recorded = _ok(books.manager.get(f"{report_base}/bank-lines", params=params))
    assert {row["id"] for row in recorded} == {
        deposit["id"], partial["id"], fee["id"], withdrawal["id"]
    }

    earlier = _ok(books.manager.get(url, params={**params, "through_value_date": "2026-04-01"}))
    [all_matched] = earlier["accounts"]
    assert all_matched["statement_status"] == "recorded_lines_matched"
    assert all_matched["statement_activity"]["open"] == {
        "deposits_irr": "0", "withdrawals_irr": "0"
    }
    assert all_matched["verified_balance_irr"] is None
    explained = _ok(books.manager.get(url, params={**params, "through_value_date": "2026-04-02"}))
    assert explained["accounts"][0]["statement_status"] == "explained_items"

    _ok(
        books.manager.post(
            f"{report_base}/bank-lines/{partial['id']}/matches/1/reverse",
            json={"reason": "Wrong bank reference"},
        )
    )
    revised = _ok(books.manager.get(url, params=params))["accounts"][0]["statement_activity"]
    assert revised["matched"]["deposits_irr"] == "1000"
    assert revised["open"]["deposits_irr"] == "800"
    assert (revised["partial_line_count"], revised["unmatched_line_count"]) == (0, 2)


def test_account_status_distinguishes_missing_evidence_and_scopes_accounts(books: Books) -> None:
    base = books.base
    north = _created(books.manager.post(f"{base}/branches", json={"code": "01", "name": "North"}))
    south = _created(books.manager.post(f"{base}/branches", json={"code": "02", "name": "South"}))
    north_bank = _bank(books, "N", north["id"])
    south_bank = _bank(books, "S", south["id"])
    _created(_line(books, south_bank, "south", "250", "TX-HIDDEN"))
    _ok(
        books.admin.put(
            f"{base}/master-data/currencies/USD",
            json={"name": "US dollar", "default_rate_source": "test", "version": 0},
        )
    )
    foreign = _created(
        books.manager.post(
            f"{base}/master-data/bank_account",
            json={"code": "USD", "name": "Foreign bank", "currency_code": "USD"},
        )
    )
    scoped = _scoped_member(books, north["id"])
    url = f"{base}/reconciliation/bank-account-status"
    params = {"through_value_date": _DOCUMENT_DATE}
    response = _ok(scoped.get(url, params=params))
    assert [row["bank_account_id"] for row in response["accounts"]] == [north_bank, foreign["id"]]
    missing, unsupported = response["accounts"]
    assert missing["statement_status"] == "no_statement_lines"
    assert missing["statement_activity"] is None and missing["verified_balance_irr"] is None
    assert unsupported["statement_status"] == "unsupported_currency"
    assert unsupported["statement_activity"] is None
    assert scoped.get(url, params={**params, "bank_account_id": south_bank}).status_code == 404
    assert books.manager.get(url, params={"through_value_date": "20260404"}).status_code == 422
    assert books.manager.get(url.replace(base, books.other), params=params).status_code == 404

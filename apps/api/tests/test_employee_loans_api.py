"""Staff loan and salary capacities through normal confidential API entry points."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from tests.journal_helpers import post_zero_opening
from tests.test_journals_api import _PERIOD, Books, _created, _ok, _post, books
from tests.test_payroll_accruals_api import _agreement, _employee_path
from tests.test_trade_documents_api import _reject, _submit

__all__ = ["books"]


def _approval(record: dict) -> dict:
    return {key: record["journal"][key] for key in ("version", "digest")}


def _salary(books: Books, employee: str) -> str:
    manager = books.manager
    _created(manager.post(f"{employee}/agreements", json=_agreement(0, "2026-04-01")))
    path = f"{employee}/payslips/{_PERIOD}/1"
    draft = _ok(
        manager.put(
            path,
            json={
                "version": None,
                "components": {"base_wage_irr": "1000"},
                "attendance_evidence": "Reviewed complete month",
                "rates_evidence": "Reviewed source calculation",
                "payment_due_date": "2026-04-25",
            },
        )
    )
    _ok(manager.post(f"{path}/post", json=_approval(draft)))
    return path


def _approved_loan(books: Books, employee: str, cash: dict) -> str:
    manager = books.manager
    root = f"{employee}/loans"
    terms = {
        "kind": "loan",
        "agreed_on": "2026-04-04",
        "principal_irr": "700",
        "reference": "STAFF-001",
        "evidence": "Employee and company agreed to the collection dates",
        "installments": [
            {"due_on": "2026-04-25", "principal_irr": "300"},
            {"due_on": "2026-05-25", "principal_irr": "400"},
        ],
    }
    loan = _created(_submit(manager, root, terms, "loan-registration"))
    assert _created(_submit(manager, root, terms, "loan-registration")) == loan
    assert books.owner.get(root).status_code == 403
    assert manager.get(root.replace(books.base, books.other)).status_code == 404
    assert not loan["disbursed"]
    path = f"{root}/{loan['id']}"
    disbursement = _created(
        _submit(
            manager,
            f"{path}/events",
            {
                **cash,
                "kind": "disbursement",
                "amount_irr": "700",
            },
            "disbursement",
        )
    )
    assert _post(books, disbursement["journal"]).status_code == 409
    assert (
        books.owner.get(f"{books.base}/journals/{disbursement['journal']['id']}").status_code == 404
    )
    assert _ok(_post_event(books, path, disbursement))["journal"]["posted_at"]
    assert _ok(manager.get(path))["outstanding_irr"] == "700"
    return path


def _post_event(books: Books, path: str, record: dict):
    endpoint = f"{path}/events/{record['journal']['id']}/post"
    return books.manager.post(endpoint, json=_approval(record))


def test_employee_loan_cash_and_salary_repayments_reconcile_with_payroll_payable(books: Books):
    post_zero_opening(books)
    manager = books.manager
    employee = _employee_path(books)
    slip = _salary(books, employee)
    cash = {
        "document_date": "2026-04-05",
        "instrument_kind": "cash_box",
        "instrument_id": books.cash_box_id,
        "evidence": "Approved treasury receipt",
    }
    path = _approved_loan(books, employee, cash)
    events = f"{path}/events"
    repayment = _created(
        _submit(
            manager,
            events,
            {
                **cash,
                "kind": "cash_repayment",
                "document_date": "2026-04-21",
                "amount_irr": "100",
                "installment_position": 1,
            },
            "cash-repayment",
        )
    )
    _ok(_post_event(books, path, repayment))
    operation = {
        "kind": "salary_offset",
        "document_date": "2026-04-22",
        "installment_position": 1,
        "fiscal_year": _PERIOD,
        "fiscal_month": 1,
        "amount_irr": "200",
        "evidence": "Employee-approved payroll deduction",
    }
    offsets = [
        _created(_submit(manager, events, operation, key))
        for key in ("offset-primary", "offset-competing")
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda row: _post_event(books, path, row), offsets))
    assert sorted(result.status_code for result in results) == [200, 409]
    posted = next(result.json() for result in results if result.status_code == 200)
    assert _ok(_post_event(books, path, posted)) == posted
    assert {
        (line["account_code"], line["side"], line["amount_irr"])
        for line in posted["journal"]["lines"]
    } == {
        ("30204", "debit", "200"),
        ("10403", "credit", "200"),
    }
    found = _ok(manager.get(path))
    assert found["outstanding_irr"] == "400" and found["installments"][0]["remaining_irr"] == "0"
    forecast = _ok(manager.get(f"{books.base}/liquidity/forecast", params={"as_of": "2026-04-24"}))
    assert forecast["baseline"]["days"][0]["known_outflow_irr"] == "800"
    payout = {
        "payment_date": "2026-04-25",
        "instrument_kind": cash["instrument_kind"],
        "instrument_id": cash["instrument_id"],
        "amount_irr": "801",
        "reference": "Remaining salary",
        "evidence": "Approved payment evidence",
    }
    _reject(_submit(manager, f"{slip}/payments", payout, "too-high"), "amount_irr")
    draft = _created(_submit(manager, f"{slip}/payments", {**payout, "amount_irr": "800"}, "net"))
    _ok(manager.post(f"{slip}/payments/{draft['id']}/post", json=_approval(draft)))
    last = _created(
        _submit(
            manager,
            events,
            {
                **cash,
                "kind": "cash_repayment",
                "document_date": "2026-04-25",
                "amount_irr": "400",
                "installment_position": 2,
            },
            "final-repayment",
        )
    )
    _ok(_post_event(books, path, last))
    closed = _ok(manager.get(path))
    assert closed["outstanding_irr"] == "0" and len(closed["posted_journal_ids"]) == 4
    trial = _ok(manager.get(f"{books.base}/ledger/trial-balance", params={"fiscal_year": _PERIOD}))
    assert all(
        row["closing_debit_irr"] == row["closing_credit_irr"] == "0"
        for row in trial["rows"]
        if row["account_code"] in {"10403", "30204"}
    )

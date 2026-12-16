"""Preserve employment evidence and post only the approved confidential payslip."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from tests.test_access_api import _login, _member, _user
from tests.test_journals_api import _PERIOD, Books, _created, _ok, _post, books
from tests.test_trade_documents_api import _reject

__all__ = ["books"]


def _employee_path(books: Books) -> str:
    row = _created(
        books.manager.post(
            f"{books.base}/master-data/employee",
            json={"code": "EMP", "name": "Payroll test worker"},
        )
    )
    return f"{books.base}/payroll/employees/{row['id']}"


def _agreement(version: int, starts: str, amount: str = "1000") -> dict:
    return {
        "version": version,
        "reference": "Reviewed agreement",
        "signed_on": starts,
        "effective_from": starts,
        "job_title": "Accounts clerk",
        "workplace": "Main office",
        "wage_basis": "monthly",
        "base_wage_irr": amount,
        "working_terms": "Recorded working hours, holidays and leave terms",
        "evidence": "Approved employment agreement",
    }


def _attendance(version: int, minutes: int = 480) -> dict:
    return {
        "version": version,
        "regular_minutes": minutes,
        "overtime_minutes": 30,
        "evidence": "Reviewed attendance record",
    }


def test_employment_history_keeps_amendments_and_effective_attendance_separate(
    books: Books,
) -> None:
    manager = books.manager
    path = _employee_path(books)
    root = f"{path}/agreements"
    initial = _created(manager.post(root, json=_agreement(0, "2026-04-01")))
    revised = _created(manager.post(root, json=_agreement(1, "2026-04-05", "1100")))
    assert _ok(manager.get(root)) == [revised, initial]
    _reject(manager.post(root, json=_agreement(1, "2026-04-08")), "version", status=409)
    attendance = f"{path}/attendance"
    prior = _ok(manager.put(f"{attendance}/2026-04-04", json=_attendance(0)))
    later = _ok(manager.put(f"{attendance}/2026-04-06", json=_attendance(0)))
    assert prior["agreement_version"] == 1
    assert later["agreement_version"] == 2
    corrected = _ok(manager.put(f"{attendance}/2026-04-06", json=_attendance(1, 420)))
    assert corrected["version"] == 2
    assert corrected["regular_minutes"] == 420
    _reject(manager.put(f"{attendance}/2026-04-06", json=_attendance(1)), "version", status=409)
    assert _ok(
        manager.get(attendance, params={"start_date": "2026-04-04", "end_date": "2026-04-06"})
    ) == [prior, corrected, later]
    assert books.owner.get(root).status_code == 403
    assert manager.get(root.replace(books.base, books.other)).status_code == 404


def test_payroll_posts_exact_reviewed_components_by_confidential_workflow_once(
    books: Books,
) -> None:
    manager = books.manager
    path = _employee_path(books)
    _created(manager.post(f"{path}/agreements", json=_agreement(0, "2026-04-01")))
    attendance = f"{path}/attendance/2026-04-04"
    _ok(manager.put(attendance, json=_attendance(0)))

    payslip = f"{path}/payslips/{_PERIOD}/1"
    before = _ok(manager.get(f"{books.base}/ledger/trial-balance", params={"fiscal_year": _PERIOD}))
    assert before["rows"] == []
    request = {
        "version": None,
        "components": {
            "base_wage_irr": "1000",
            "overtime_irr": "120",
            "benefits_irr": "30",
            "bonus_irr": "50",
            "employee_insurance_irr": "70",
            "employer_insurance_irr": "100",
            "payroll_tax_irr": "50",
        },
        "attendance_evidence": "Approved period timesheet",
        "rates_evidence": "Approved period calculation and deduction evidence",
    }
    preview = _ok(manager.put(payslip, json=request))
    journal = preview["journal"]
    assert preview["evidence"]["amounts"]["net_irr"] == "1080"
    assert preview["evidence"]["source"]["agreement_versions"] == [1]
    assert books.owner.get(f"{books.base}/journals/{journal['id']}").status_code == 404
    assert journal["posted_at"] is None
    assert _post(books, journal).status_code == 409
    generic = books.draft("generic alteration", "100")
    generic.pop("request_key")
    generic.pop("kind")
    assert (
        manager.put(
            f"{books.base}/journals/{journal['id']}",
            json={**generic, "version": journal["version"]},
        ).status_code
        == 409
    )

    _ok(manager.put(attendance, json=_attendance(1, 420)))
    approval = {"version": journal["version"], "digest": journal["digest"]}
    _reject(manager.post(f"{payslip}/post", json=approval), "version", status=409)
    revised = _ok(manager.put(payslip, json={**request, "version": journal["version"]}))
    corrected = revised["journal"]
    approval = {"version": corrected["version"], "digest": corrected["digest"]}
    assert revised["evidence"]["source"]["attendance_versions"] == [
        {"date": "2026-04-04", "version": 2}
    ]
    assert corrected["version"] == 2
    posted = _ok(manager.post(f"{payslip}/post", json=approval))
    assert _ok(manager.post(f"{payslip}/post", json=approval)) == posted
    assert posted["journal"]["posted_at"]
    assert {
        (line["account_code"], line["side"], line["amount_irr"])
        for line in posted["journal"]["lines"]
    } == {
        ("80201", "debit", "1200"),
        ("80202", "debit", "100"),
        ("30204", "credit", "1080"),
        ("30203", "credit", "170"),
        ("30202", "credit", "50"),
    }
    assert manager.put(attendance, json=_attendance(2)).status_code == 409
    assert manager.post(f"{path}/agreements", json=_agreement(1, "2026-04-05")).status_code == 409
    assert books.owner.get(payslip).status_code == 403
    assert books.owner.get(f"{books.base}/journals/{corrected['id']}").status_code == 404
    _user(books.admin, "payroll-viewer")
    _member(books.admin, books.base.rsplit("/", 1)[-1], "payroll-viewer", "viewer")
    viewer = _login("payroll-viewer@example.com")
    assert viewer.get(payslip).status_code == 403
    assert viewer.get(f"{books.base}/journals/{corrected['id']}").status_code == 404


def test_payroll_disbursements_apply_once_and_cannot_exceed_net_salary(books: Books) -> None:
    manager = books.manager
    employee = _employee_path(books)
    _created(manager.post(f"{employee}/agreements", json=_agreement(0, "2026-04-01")))
    payslip = f"{employee}/payslips/{_PERIOD}/1"
    accrued = _ok(
        manager.put(
            payslip,
            json={
                "version": None,
                "components": {"base_wage_irr": "1080"},
                "attendance_evidence": "Reviewed complete month",
                "rates_evidence": "Reviewed source calculation",
                "payment_due_date": "2026-04-23",
            },
        )
    )["journal"]
    root = f"{payslip}/payments"

    def create_payment(key: str, amount: str):
        return manager.post(
            root,
            headers={"Idempotency-Key": key},
            json={
                "payment_date": "2026-04-22",
                "instrument_kind": "cash_box",
                "instrument_id": books.cash_box_id,
                "amount_irr": amount,
                "reference": key,
                "evidence": "Approved disbursement receipt",
            },
        )

    assert create_payment("before", "800").status_code == 409
    _ok(
        manager.post(
            f"{payslip}/post",
            json={"version": accrued["version"], "digest": accrued["digest"]},
        )
    )
    first = _created(create_payment("first", "800"))
    assert _created(create_payment("first", "800")) == first
    _reject(create_payment("first", "799"), "idempotency_key", status=409)
    other = _created(create_payment("other", "800"))
    assert _post(books, first["journal"]).status_code == 409

    def post_payment(record: dict):
        journal = record["journal"]
        return manager.post(
            f"{root}/{record['id']}/post",
            json={"version": journal["version"], "digest": journal["digest"]},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(post_payment, (first, other)))
    assert sorted(result.status_code for result in results) == [200, 422]
    posted = next(result.json() for result in results if result.status_code == 200)
    assert _ok(post_payment(posted)) == posted
    assert {
        (line["account_code"], line["side"], line["amount_irr"])
        for line in posted["journal"]["lines"]
    } == {("30204", "debit", "800"), ("10101", "credit", "800")}
    _reject(create_payment("over", "281"), "amount_irr")
    forecast = f"{books.base}/liquidity/forecast"
    params = {"as_of": "2026-04-22"}
    due = _ok(manager.get(forecast, params=params))["baseline"]["days"][0]
    assert due["known_outflow_irr"] == "280"
    assert due["drivers"][0]["kind"] == "wages_due"
    remaining = _created(create_payment("balance", "280"))
    _ok(post_payment(remaining))
    _reject(create_payment("paid", "1"), "amount_irr")
    assert _ok(manager.get(forecast, params=params))["baseline"]["days"][0]["drivers"] == []
    assert books.owner.get(root).status_code == 403

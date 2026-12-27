"""Preserve employment evidence and post only the approved confidential payslip."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import pytest
from openpyxl import load_workbook

from tests.access_helpers import change_access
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

    exports = path.replace(books.base, f"{books.base}/exports")
    dates = {"start_date": "2026-04-04", "end_date": "2026-04-06"}
    for kind, params, expected in (
        ("agreements", {}, [(2, "1100"), (1, "1000")]),
        ("attendance", dates, [(1, 480), (2, 420), (1, 480)]),
    ):
        url = f"{exports}/{kind}"
        response = manager.get(url, params=params)
        assert response.status_code == 200, response.text
        book = load_workbook(BytesIO(response.content), read_only=True)
        try:
            data = list(book.worksheets[0].values)[1:]
        finally:
            book.close()
        indexes = (0, 8) if kind == "agreements" else (1, 3)
        assert [(row[indexes[0]], row[indexes[1]]) for row in data] == expected
        assert books.owner.get(url, params=params).status_code == 403
        assert manager.get(url.replace(books.base, books.other), params=params).status_code == 404


@pytest.mark.usefixtures("opened_ledger")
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

    _check_remittance(books)
    _check_deduction_lists(books)
    assert manager.put(attendance, json=_attendance(2)).status_code == 409
    assert manager.post(f"{path}/agreements", json=_agreement(1, "2026-04-05")).status_code == 409
    assert books.owner.get(payslip).status_code == 403
    assert books.owner.get(f"{books.base}/journals/{corrected['id']}").status_code == 404
    _user(books.admin, "payroll-viewer")
    _member(books.admin, books.base.rsplit("/", 1)[-1], "payroll-viewer", "viewer")
    viewer = _login("payroll-viewer@example.com")
    assert viewer.get(payslip).status_code == 403
    summaries = f"{books.base}/payroll/deduction-lists/{_PERIOD}/insurance/summaries"
    assert viewer.get(summaries).status_code == 403
    branch = _created(manager.post(f"{books.base}/branches", json={"name": "Scoped", "code": "SC"}))
    _user(books.admin, "scoped-payroll")
    _created(
        books.admin.post(
            f"{books.base}/members",
            json={
                "email": "scoped-payroll@example.com",
                "profile_ids": ["finance_manager"],
                "branch_scope": "selected",
                "branch_ids": [branch["id"]],
            },
        )
    )
    scoped = _login("scoped-payroll@example.com")
    assert _ok(scoped.get(summaries)) == []
    assert viewer.get(f"{books.base}/journals/{corrected['id']}").status_code == 404


def _rules() -> dict:
    return {
        "effective_from": "2026-03-21", "effective_through": "2026-04-20",
        "evidence": "Synthetic period rates", "employee_bps": 700, "employer_bps": 2300,
        "insurance_excluded_irr": "0", "insurance_cap_irr": "30000",
        "tax_excluded_irr": "0", "tax_bands": [
            {"upper_irr": "10000", "rate_bps": 0},
            {"upper_irr": "20000", "rate_bps": 1000},
            {"upper_irr": None, "rate_bps": 2000},
        ],
        "overtime_bps": 14000, "bonus_irr": "0", "payment_due_date": None,
    }


def _monthly_segment(version: int, days: int) -> dict:
    return {
        "agreement_version": version, "worked_days": days, "paid_days": days,
        "absence_days": 0, "regular_minutes": days * 440, "overtime_minutes": 0,
        "paid_leave_minutes": 0, "unpaid_leave_minutes": 0, "shortage_minutes": 0,
    }


def test_monthly_work_uses_one_source_and_exact_amendment_intervals(
    books: Books, opened_ledger: None,
) -> None:
    manager = books.manager
    employee = _employee_path(books)
    path = f"{employee}/monthly-work/{_PERIOD}/1"
    terms = {"fixed_benefits_irr": "3000", "wage_day_minutes": 440}
    _created(manager.post(f"{employee}/agreements", json={
        **_agreement(0, "2026-03-21", "30000"), **terms,
    }))
    _created(manager.post(f"{employee}/agreements", json={
        **_agreement(1, "2026-04-01", "60000"), **terms,
    }))
    _ok(manager.put(f"{employee}/attendance/2026-04-02", json=_attendance(0)))
    state = _ok(manager.get(path))
    assert [row["days"] for row in state["segments"]] == [11, 20]
    assert books.owner.get(path).status_code == 403
    entry = {
        "version": 0, "source_digest": state["source_digest"], "evidence": "Timesheet",
        "method": "direct", "segments": [_monthly_segment(1, 11)],
    }
    _reject(manager.put(path, json=entry), "segments")
    entry["segments"].append({**_monthly_segment(2, 20), "overtime_minutes": 440})
    saved = _ok(manager.put(path, json=entry))
    assert saved["version"] == 1
    assert saved["segments"][1]["daily"]["overtime_minutes"] == 30
    _reject(manager.put(path, json=entry), "version", status=409)
    request = {"version": 1, "rules": _rules()}
    preview = _ok(manager.post(f"{path}/preview", json=request))
    amounts = preview["amounts"]
    assert amounts["base_wage_irr"] == "51000"
    assert amounts["overtime_irr"] == "2800"
    assert amounts["benefits_irr"] == "3100"
    assert amounts["employee_insurance_irr"] == "2100"
    assert amounts["payroll_tax_irr"] == "8380"
    assert amounts["net_irr"] == "46420"
    for field in ("base_wage_irr", "overtime_irr", "benefits_irr"):
        assert sum(int(row[field]) for row in preview["breakdown"]) == int(amounts[field])
    approval = {**request, "digest": preview["digest"]}
    _reject(manager.post(f"{path}/confirm", json={
        **approval, "rules": {**_rules(), "bonus_irr": "1"},
    }), "digest", status=409)
    result = _ok(manager.post(f"{path}/confirm", json=approval))
    assert result["evidence"]["amounts"] == amounts
    assert result["journal"]["posted_at"] is None
    assert _ok(manager.get(path))["confirmed"]
    _reject(manager.post(f"{path}/confirm", json=approval), "digest", status=409)
    assert books.owner.get(f"{books.base}/journals/{result['journal']['id']}").status_code == 404
    payslip = f"{employee}/payslips/{_PERIOD}/1"
    journal = result["journal"]
    assert manager.put(payslip, json={
        "version": journal["version"], "components": {"base_wage_irr": "1"},
        "attendance_evidence": "manual", "rates_evidence": "manual",
    }).status_code == 409
    posted = _ok(manager.post(f"{payslip}/post", json={
        "version": journal["version"], "digest": journal["digest"],
    }))
    assert posted["journal"]["posted_at"]
    annual_salary = _ok(manager.get(f"{employee}/calculations/{_PERIOD}/salary"))
    assert annual_salary["approved_irr"] == "56900"
    assert annual_salary["rows"][0]["journal_version"] == journal["version"]
    assert annual_salary["balance_irr"] is None
    assert manager.put(path, json={**entry, "version": 1}).status_code == 409


def test_independent_payroll_approvals_and_annual_balance(books: Books) -> None:
    manager = books.manager
    employee = _employee_path(books)
    rules_path = f"{books.base}/payroll/annual-rules/{_PERIOD}"
    rules = {
        "version": 0, "minimum_daily_irr": "500", "annual_leave_days": 26,
        "severance_days": 30, "overtime_bps": 14000, "include_fixed_benefits": False,
        "evidence": "Reviewed annual rates",
    }
    assert books.owner.put(rules_path, json=rules).status_code == 403
    _ok(manager.put(rules_path, json=rules))
    _reject(manager.put(rules_path, json=rules), "version", status=409)
    _created(manager.post(f"{employee}/agreements", json={
        **_agreement(0, "2026-03-21", "30000"), "fixed_benefits_irr": "3000",
        "wage_day_minutes": 440, "effective_through": "2026-05-21",
    }))
    base = f"{employee}/calculations/{_PERIOD}"
    for month in (1, 2):
        path = f"{employee}/monthly-work/{_PERIOD}/{month}"
        state = _ok(manager.get(path))
        segment = _monthly_segment(1, 31)
        if month == 1:
            segment.update(worked_days=30, regular_minutes=13200, paid_leave_minutes=440)
        _ok(manager.put(path, json={
            "version": 0, "source_digest": state["source_digest"], "evidence": "Timesheet",
            "method": "direct", "segments": [segment],
        }))
        if month == 1:
            partial = _ok(manager.get(f"{base}/holiday"))
            assert not partial["complete"] and partial["balance_irr"] is None
            assert manager.post(f"{base}/holiday/approve", json={
                "digest": partial["digest"],
            }).status_code == 409
    assert books.owner.get(f"{base}/holiday").status_code == 403
    stale = _ok(manager.get(f"{base}/holiday?month=1"))
    _ok(manager.put(rules_path, json={**rules, "version": 1}))
    _reject(manager.post(f"{base}/holiday/approve?month=1", json={
        "digest": stale["digest"],
    }), "digest", status=409)
    for kind in ("holiday", "severance", "leave"):
        monthly = _ok(manager.get(f"{base}/{kind}?month=1"))
        annual = _ok(manager.get(f"{base}/{kind}"))
        assert annual["approved_irr"] == "0"
        request = {"digest": monthly["digest"]}
        path = f"{base}/{kind}/approve?month=1"
        approved = _ok(manager.post(path, json=request))
        assert _ok(manager.post(path, json=request)) == approved
        review = _ok(manager.get(f"{base}/{kind}"))
        assert review["approved_irr"] == monthly["total_irr"]
        assert int(review["balance_irr"]) == int(annual["total_irr"]) - int(monthly["total_irr"])
        assert _ok(manager.post(f"{base}/{kind}/approve", json={
            "digest": review["digest"],
        }))["approved_at"]
        assert _ok(manager.get(f"{base}/{kind}?month=2"))["locked"]
    assert _ok(manager.get(f"{base}/holiday"))["total_irr"] == "7644"
    assert _ok(manager.get(f"{base}/severance"))["total_irr"] == "5096"
    assert _ok(manager.get(f"{base}/leave"))["total_irr"] == "3416"
    assert _ok(manager.get(f"{base}/salary"))["total_irr"] == "68200"


def test_daily_rollup_requires_coverage_and_rejects_stale_approval(books: Books) -> None:
    manager = books.manager
    employee = _employee_path(books)
    path = f"{employee}/monthly-work/{_PERIOD}/1"
    _created(manager.post(f"{employee}/agreements", json={
        **_agreement(0, "2026-03-21", "6000"), "wage_basis": "hourly",
        "fixed_benefits_irr": "0", "wage_day_minutes": 440,
    }))
    daily = f"{employee}/attendance/2026-04-02"
    _ok(manager.put(daily, json={**_attendance(0, 360), "paid_leave_minutes": 60}))
    state = _ok(manager.get(path))
    entry = {
        "version": 0, "method": "daily", "source_digest": state["source_digest"],
        "evidence": "Daily attendance", "segments": [
            {"agreement_version": 1, "paid_rest_days": 0, "absence_days": 0, "unpaid_days": 0},
        ],
    }
    _reject(manager.put(path, json=entry), "paid_rest_days")
    entry["segments"][0]["unpaid_days"] = 30
    _ok(manager.put(path, json=entry))
    request = {"version": 1, "rules": _rules()}
    preview = _ok(manager.post(f"{path}/preview", json=request))
    assert preview["amounts"]["base_wage_irr"] == "42000"
    assert preview["amounts"]["overtime_irr"] == "4200"
    approval = {**request, "digest": preview["digest"]}
    result = _ok(manager.post(f"{path}/confirm", json=approval))
    _ok(manager.put(daily, json=_attendance(1, 420)))
    state = _ok(manager.get(path))
    assert state["stale"] and not state["confirmed"]
    _reject(manager.post(f"{path}/confirm", json=approval), "version", status=409)
    payslip = f"{employee}/payslips/{_PERIOD}/1"
    journal = result["journal"]
    _reject(manager.post(f"{payslip}/post", json={
        "version": journal["version"], "digest": journal["digest"],
    }), "version", status=409)
    entry.update(version=1, source_digest=state["source_digest"])
    saved = _ok(manager.put(path, json=entry))
    assert saved["saved"]["segments"][0]["regular_minutes"] == 420
    assert saved["saved"]["segments"][0]["paid_leave_minutes"] == 0
    assert not saved["confirmed"]
    revised = _ok(manager.post(f"{path}/preview", json={**request, "version": 2}))
    assert revised["amounts"] == preview["amounts"]


def _check_remittance(books: Books) -> None:
    manager = books.manager
    remittances = f"{books.base}/payroll/remittances"
    remittance = {
        "year": _PERIOD,
        "month": 1,
        "kind": "insurance",
        "paid_on": "2026-04-22",
        "instrument_kind": "cash_box",
        "instrument_id": books.cash_box_id,
        "amount_irr": "110",
        "reference": "Reviewed insurer payment",
        "evidence": "Payment acknowledgement",
    }
    key = {"Idempotency-Key": "insurance-remittance"}
    prepared = _created(manager.post(remittances, json=remittance, headers=key))
    assert books.owner.get(f"{remittances}/{prepared['journal']['id']}").status_code == 403
    paid = _ok(_post(books, prepared["journal"]))
    assert {(row["account_code"], row["side"], row["amount_irr"]) for row in paid["lines"]} == {
        ("30203", "debit", "110"),
        ("10101", "credit", "110"),
    }
    assert _ok(_post(books, prepared["journal"])) == paid
    _reject(
        manager.post(
            remittances,
            json={**remittance, "amount_irr": "61"},
            headers={"Idempotency-Key": "insurance-over-capacity"},
        ),
        "amount_irr",
    )


def _check_deduction_lists(books: Books) -> None:
    manager = books.manager
    root = f"{books.base}/payroll/deduction-lists"
    for kind, expected in (("insurance", "170"), ("tax", "50")):
        target = f"{root}/{_PERIOD}/1/{kind}"
        basis = _ok(manager.get(f"{target}/preview"))
        assert basis["snapshot"]["totals"]["liability_irr"] == expected
        assert basis["snapshot"]["pending_slip_ids"] == []
        assert books.owner.get(f"{target}/preview").status_code == 403
        _reject(manager.post(target, json={"digest": "0" * 64}), "digest", status=409)
        confirmation = {"digest": basis["digest"]}
        draft = _created(manager.post(target, json=confirmation))
        assert _created(manager.post(target, json=confirmation)) == draft
        saved = f"{root}/{draft['id']}"
        workbook = f"{saved}/accounting-workbook"
        assert manager.get(workbook).status_code == 409
        assert books.owner.get(saved).status_code == 403
        approved = _ok(manager.post(f"{saved}/approve", json=confirmation))
        assert approved["approved_at"] is not None
        assert _ok(manager.post(f"{saved}/approve", json=confirmation)) == approved
        assert _ok(manager.get(saved)) == approved
        assert _ok(manager.get(target)) == [approved]
        assert _ok(manager.get(target, params={"offset": 1})) == []
        summaries = f"{root}/{_PERIOD}/{kind}/summaries"
        assert _ok(manager.get(summaries)) == [
            {
                "id": approved["id"],
                "fiscal_month": 1,
                "branch_id": None,
                "branch_name": None,
                "liability_irr": expected,
                "created_at": approved["created_at"],
                "approved_at": approved["approved_at"],
            }
        ]
        assert books.owner.get(summaries).status_code == 403
        assert manager.get(summaries.replace(books.base, books.other)).status_code == 404
        assert books.owner.get(target).status_code == 403
        response = manager.get(workbook)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        book = load_workbook(BytesIO(response.content), read_only=True)
        try:
            data = list(book.worksheets[0].values)[1:]
            assert [(row[0], row[-1]) for row in data] == [("EMP", expected)]
        finally:
            book.close()


@pytest.mark.usefixtures("opened_ledger")
def test_final_payslip_applies_the_employees_posted_severance_provision(books: Books) -> None:
    client, base = books.manager, books.base
    employee = _employee_path(books)
    employee_id = employee.rsplit("/", 1)[-1]
    _created(
        client.post(
            f"{employee}/agreements",
            json={
                **_agreement(0, "2026-04-01"),
                "effective_through": "2026-04-10",
            },
        )
    )
    accrual = books.draft("provision for employee", "80")
    accrual.update(
        document_date="2026-04-02",
        lines=[
            {"account_id": books.chart["80203"], "side": "debit", "amount": "80", "unit": "rial"},
            {
                "account_id": books.chart["40201"],
                "side": "credit",
                "amount": "80",
                "unit": "rial",
                "detail1_id": employee_id,
            },
        ],
    )
    _ok(_post(books, _created(client.post(f"{base}/journals", json=accrual))))
    path = f"{employee}/payslips/{_PERIOD}/1"
    body = {
        "version": None,
        "components": {"base_wage_irr": "300", "severance_irr": "100"},
        "attendance_evidence": "Reviewed final attendance",
        "rates_evidence": "Reviewed final amounts",
        "termination": {
            "agreement_version": 1,
            "last_work_day": "2026-04-10",
            "provision_irr": "80",
            "evidence": "Signed final settlement",
        },
    }
    _reject(
        client.put(
            path,
            json={
                **body,
                "termination": {**body["termination"], "provision_irr": "81"},
            },
        ),
        "provision_irr",
    )
    draft = _ok(client.put(path, json=body))
    assert draft["evidence"]["termination"]["last_work_day"] == "2026-04-10"
    approval = {key: draft["journal"][key] for key in ("version", "digest")}
    posted = _ok(client.post(f"{path}/post", json=approval))
    assert {
        (line["account_code"], line["side"], line["amount_irr"])
        for line in posted["journal"]["lines"]
    } == {
        ("80201", "debit", "300"),
        ("40201", "debit", "80"),
        ("80203", "debit", "20"),
        ("30204", "credit", "400"),
    }


@pytest.mark.usefixtures("opened_ledger")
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
    export_path = root.replace("/payroll/", "/exports/payroll/", 1)
    assert books.owner.get(export_path).status_code == 403
    response = manager.get(export_path)
    assert response.status_code == 200 and response.content.startswith(b"PK")
    _ok(
        change_access(
            books.admin,
            f"{books.base}/members/{books.manager_membership}/permissions/payroll/export",
            json={"version": 1, "effect": "deny"},
        )
    )
    assert manager.get(root).status_code == 200
    assert manager.get(export_path).status_code == 403

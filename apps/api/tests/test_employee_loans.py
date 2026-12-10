"""Employee loans/advances: schedule, payroll reservation, defer/cancel and deduction on posting."""

from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import select

from didban import loan_service
from didban import models as m
from didban import payroll_service as service
from didban.errors import DomainError
from didban.payroll_models import EmployeeLoanInstallment


@pytest.fixture
def payroll_env(db_session):
    user = m.User(id=str(uuid4()), email="loan_admin@example.com", name="مدیر حقوق", password_hash="fake")
    company = m.Company(id=str(uuid4()), name="شرکت آزمایشی وام")
    member = m.Membership(id=str(uuid4()), user_id=user.id, company_id=company.id, role="finance_manager")
    period = m.Period(
        id=str(uuid4()), company_id=company.id, name="۱۴۰۳", start=date(2024, 3, 20), end=date(2025, 3, 20)
    )
    db_session.add_all([user, company, member, period])
    db_session.flush()
    return {"user": user, "company": company.id, "period": period}


def _employee_with_contract(db, company, user, code, end_date=None):
    emp = service.add_employee(db, company, user, {"employee_code": code, "first_name": "رضا", "last_name": code})
    contract = {
        "employee_id": emp["id"],
        "contract_number": f"CON-{code}",
        "contract_type": "full_time",
        "start_date": date(2024, 3, 20),
        "base_salary": "100000000",
    }
    if end_date:
        contract["end_date"] = end_date
    service.add_contract(db, company, user, contract)
    return emp


def _loan(db, company, user, employee_id, **overrides):
    data = {
        "employee_id": employee_id,
        "kind": "loan",
        "principal": "10000001",
        "installment_count": 3,
        "first_year": 1403,
        "first_month": 1,
        "grant_date": date(2024, 3, 25),
    }
    return loan_service.create_loan(db, company, user, data | overrides)


def test_split_schedule_whole_units_and_remainder():
    from decimal import Decimal

    assert loan_service.split_schedule(Decimal("10000001"), 3) == [
        Decimal("3333333"),
        Decimal("3333333"),
        Decimal("3333335"),
    ]
    assert loan_service.from_month_index(loan_service.month_index(1403, 12) + 1) == (1404, 1)
    with pytest.raises(DomainError):
        loan_service.split_schedule(Decimal("2"), 3)


def test_loan_reserved_by_run_override_defer_and_cancel(db_session, payroll_env):
    db, company, user, period = db_session, payroll_env["company"], payroll_env["user"], payroll_env["period"]
    emp = _employee_with_contract(db, company, user, "L1")

    loan = _loan(db, company, user, emp["id"])
    assert loan["loan_number"] == "LN-001"
    assert [i["amount"] for i in loan["installments"]] == ["3333333", "3333333", "3333335"]
    assert [(i["due_year"], i["due_month"]) for i in loan["installments"]] == [(1403, 1), (1403, 2), (1403, 3)]
    assert loan["outstanding_total"] == "10000001"

    run = service.create_payroll_run(db, company, user, {
        "period_id": period.id, "title": "فروردین", "year": 1403, "month": 1,
        "calculation_date": date(2024, 4, 20),
    })
    slip = service.get_payroll_run(db, company, run["id"])["slips"][0]
    assert slip["loan_installment"] == "3333333"
    detail = loan_service.get_loan(db, company, user, loan["id"])
    first = detail["installments"][0]
    assert first["status"] == "reserved" and first["payroll_slip_id"] == slip["id"]
    assert detail["installments"][1]["status"] == "pending"

    # Managed field cannot be overridden manually; the same value is accepted.
    with pytest.raises(DomainError) as managed:
        with db.begin_nested():
            service.update_slip_timesheet(db, company, user, run["id"], slip["id"], {"loan_installment": "1"})
    assert managed.value.code == "loan_field_managed"
    same = service.update_slip_timesheet(
        db, company, user, run["id"], slip["id"], {"loan_installment": "3333333", "overtime_hours": 2}
    )
    assert same["loan_installment"] == "3333333"

    # Defer the reserved installment: it leaves the slip and moves after the last month.
    deferred = loan_service.defer_installment(db, company, user, loan["id"], first["id"], detail["version"])
    moved = next(i for i in deferred["installments"] if i["id"] == first["id"])
    assert moved["status"] == "pending" and (moved["due_year"], moved["due_month"]) == (1403, 4)
    assert service.get_payroll_run(db, company, run["id"])["slips"][0]["loan_installment"] == "0"
    with pytest.raises(DomainError) as stale:
        loan_service.defer_installment(db, company, user, loan["id"], first["id"], detail["version"])
    assert stale.value.code == "version_conflict"

    # A new advance due this month is attached to the open run automatically.
    advance = _loan(db, company, user, emp["id"], kind="advance", principal="2000000", installment_count=1)
    assert advance["loan_number"] == "LN-002"
    assert advance["installments"][0]["status"] == "reserved"
    slip = service.get_payroll_run(db, company, run["id"])["slips"][0]
    assert slip["advance_payment"] == "2000000"

    with pytest.raises(DomainError) as no_reason:
        loan_service.cancel_loan(db, company, user, advance["id"], advance["version"], "  ")
    assert no_reason.value.code == "cancel_reason_required"
    cancelled = loan_service.cancel_loan(db, company, user, advance["id"], advance["version"], "اشتباه ثبت شد")
    assert cancelled["status"] == "cancelled"
    assert {i["status"] for i in cancelled["installments"]} == {"cancelled"}
    slip = service.get_payroll_run(db, company, run["id"])["slips"][0]
    assert slip["advance_payment"] == "0"
    assert int(slip["net_pay"]) > 0

    listing = loan_service.list_loans(db, company, user, employee_id=emp["id"])
    assert listing["total"] == 2 and "installments" not in listing["items"][0]


def test_employee_with_loan_is_deactivated_not_deleted(db_session, payroll_env):
    db, company, user = db_session, payroll_env["company"], payroll_env["user"]
    emp = service.add_employee(db, company, user, {"employee_code": "L2", "first_name": "مینا", "last_name": "کاظمی"})
    _loan(db, company, user, emp["id"], kind="advance", principal="1000000", installment_count=1)
    result = service.delete_employee(db, company, user, emp["id"])
    assert result["status"] == "deactivated"


def test_posting_deducts_reserved_installments_and_settles(db_session, payroll_env):
    from didban.accounting_models import Account
    from didban.accounting_setup_models import CompanyAccountingSetup
    from didban.operation_service import catalogue
    from didban.payroll_rate_seed import LEGACY_PAYROLL_RATE_SEEDS
    from didban.payroll_rate_service import create_rate_set_draft, verify_rate_set
    from didban.posting_service import post_batch, preview

    db, company, user, period = db_session, payroll_env["company"], payroll_env["user"], payroll_env["period"]
    db.add(CompanyAccountingSetup(company_id=company, mode="primary"))
    roles = next(item for item in catalogue()["items"] if item["kind"] == "payroll")["roles"]
    accounts = {
        role["key"]: Account(company_id=company, code=str(index), name=role["label"])
        for index, role in enumerate(roles)
    }
    db.add_all(accounts.values())
    db.flush()
    rs = create_rate_set_draft(db, company, user, dict(LEGACY_PAYROLL_RATE_SEEDS[0]))
    verify_rate_set(db, company, user, rs["id"], expected_version=rs["version"])

    emp = _employee_with_contract(db, company, user, "L3", end_date=date(2024, 4, 19))
    advance = _loan(db, company, user, emp["id"], kind="advance", principal="3000000", installment_count=1)
    run = service.create_payroll_run(db, company, user, {
        "period_id": period.id, "title": "حقوق", "year": 1403, "month": 1,
        "calculation_date": date(2024, 4, 20),
    })
    assert service.get_payroll_run(db, company, run["id"])["slips"][0]["advance_payment"] == "3000000"

    prepared = service.create_payroll_operation_draft(
        db, company, user, run["id"], {r: a.id for r, a in accounts.items()}, expected_version=run["version"],
    )
    draft_id = prepared["operation"]["draft"]["id"]
    review = preview(db, company, user, draft_id)
    journal = post_batch(db, company, user, [{
        "draft_id": draft_id, "expected_version": review["expected_version"], "digest": review["digest"],
    }])["items"][0]

    item = db.scalar(select(EmployeeLoanInstallment).where(EmployeeLoanInstallment.loan_id == advance["id"]))
    assert item.status == "deducted" and item.journal_id == journal["id"] and item.deducted_at is not None
    settled = loan_service.get_loan(db, company, user, advance["id"])
    assert settled["status"] == "settled" and settled["deducted_total"] == "3000000"
    with pytest.raises(DomainError) as not_active:
        loan_service.cancel_loan(db, company, user, advance["id"], settled["version"], "دیر")
    assert not_active.value.code == "loan_not_active"

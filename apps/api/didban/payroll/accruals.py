"""Reviewed monthly payslip amounts and confidential payroll accruals."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from typing import Final

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, LineInput, Side, money, required_text
from didban.ledger.journal_references import branch_visible
from didban.ledger.ledger_reports import posted_lines_query
from didban.payroll import personnel, remittances
from didban.persistence.journal_models import JournalLine, JournalVersion
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import ChartAccount, ChartAccountRole, FiscalMonth
from didban.persistence.payroll_models import (
    EmploymentAgreement,
    MonthlyWork,
    PayrollAttendance,
    PayrollSlip,
)
from didban.trade.orders import lock_current_membership

MAX_LEDGER_AMOUNT: Final = 10**24


@dataclass(frozen=True)
class Components:
    base_wage_irr: str
    overtime_irr: str = "0"
    benefits_irr: str = "0"
    bonus_irr: str = "0"
    severance_irr: str = "0"
    employee_insurance_irr: str = "0"
    employer_insurance_irr: str = "0"
    payroll_tax_irr: str = "0"


@dataclass(frozen=True)
class Termination:
    agreement_version: int
    last_work_day: date
    evidence: str
    provision_irr: str = "0"


@dataclass(frozen=True)
class Preparation:
    version: int | None
    components: Components
    attendance_evidence: str
    rates_evidence: str
    payment_due_date: date | None = None
    termination: Termination | None = None


@dataclass(frozen=True)
class PayslipRecord:
    slip: PayrollSlip
    journal: journals.JournalRecord
    evidence: dict[str, object]


def _slip(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    year: int,
    month: int,
) -> PayrollSlip | None:
    slip = session.scalar(
        select(PayrollSlip).where(
            PayrollSlip.company_id == access.company_id,
            PayrollSlip.employee_id == employee_id,
            PayrollSlip.fiscal_year == year,
            PayrollSlip.fiscal_month == month,
        )
    )
    if slip is not None and not branch_visible(access, slip.branch_id):
        raise NotFoundError("payslip not found")
    return slip


def _month(session: Session, access: CompanyAccess, year: int, month: int) -> FiscalMonth:
    period = session.get(FiscalMonth, (access.company_id, year, month))
    if period is None:
        raise NotFoundError("payroll fiscal month not found")
    return period


@dataclass(frozen=True)
class WorkSource:
    evidence: dict
    terms: dict[int, EmploymentAgreement]
    days: dict[date, int]
    attendance: list[PayrollAttendance]


def work_source(
    session: Session,
    access: CompanyAccess,
    worker: MasterDataRecord,
    period: FiscalMonth,
    *,
    allow_empty: bool = False,
) -> WorkSource:
    agreement = EmploymentAgreement
    history = list(
        session.scalars(
            select(agreement)
            .where(
                agreement.company_id == access.company_id,
                agreement.employee_id == worker.id,
                agreement.effective_from <= period.end_date,
            )
            .order_by(agreement.effective_from, agreement.version)
        )
    )
    revisions = {row.effective_from: row for row in history}
    dated_terms = list(revisions.values())
    applicable: dict[date, int] = {}
    day = period.start_date
    while day <= period.end_date:
        for term in reversed(dated_terms):
            if term.effective_from <= day:
                if term.effective_through is None or day <= term.effective_through:
                    if term.branch_id != worker.branch_id:
                        raise ConflictError("the payroll period crosses employment branches")
                    applicable[day] = term.version
                break
        day += timedelta(days=1)
    if not applicable and not allow_empty:
        raise InvalidInputError(
            "the employee needs employment evidence for this month", field_name="fiscal_month"
        )
    entry = PayrollAttendance
    attendance = list(
        session.scalars(
            personnel.attendance_query(access, worker.id, period.start_date, period.end_date)
            .distinct(entry.work_date)
            .order_by(entry.work_date, entry.version.desc())
        )
    )
    if any(applicable.get(row.work_date) != row.agreement_version for row in attendance):
        raise ConflictError("review attendance recorded under earlier employment terms")
    versions = set(applicable.values())
    evidence = {
        "employee_id": str(worker.id),
        "employee_version": worker.version,
        "branch_id": str(worker.branch_id) if worker.branch_id is not None else None,
        "fiscal_year": period.fiscal_year,
        "fiscal_month": period.month,
        "start_date": period.start_date.isoformat(),
        "end_date": period.end_date.isoformat(),
        "agreement_versions": sorted(versions),
        "attendance_versions": [
            {"date": row.work_date.isoformat(), "version": row.version} for row in attendance
        ],
    }

    terms = {term.version: term for term in dated_terms if term.version in versions}
    return WorkSource(evidence, terms, applicable, attendance)


def latest_work(
    session: Session, access: CompanyAccess, worker: MasterDataRecord, period: FiscalMonth,
) -> MonthlyWork | None:
    row = session.scalar(select(MonthlyWork).where(
        MonthlyWork.company_id == access.company_id,
        MonthlyWork.employee_id == worker.id,
        MonthlyWork.fiscal_year == period.fiscal_year,
        MonthlyWork.fiscal_month == period.month,
    ).order_by(MonthlyWork.version.desc()).limit(1))
    if row is not None and row.branch_id != worker.branch_id:
        raise ConflictError("the payroll period crosses employment branches")
    return row


def calculate_amounts(
    values: Components, *, severance_provision: int = 0,
) -> tuple[dict[str, str], tuple[tuple[str, Side, int], ...]]:
    amounts = {key: personnel.rial(value, key) for key, value in asdict(values).items()}
    wage = sum(
        amounts[key] for key in ("base_wage_irr", "overtime_irr", "benefits_irr", "bonus_irr")
    )
    severance = amounts["severance_irr"]
    if severance_provision > severance:
        raise InvalidInputError("provision exceeds reviewed severance", field_name="provision_irr")
    insurance_employee = amounts["employee_insurance_irr"]
    insurance_employer = amounts["employer_insurance_irr"]
    tax = amounts["payroll_tax_irr"]
    gross = wage + severance
    net = gross - insurance_employee - tax
    if not 0 < gross < MAX_LEDGER_AMOUNT - insurance_employer or net < 0:
        raise InvalidInputError("review the gross amounts and deductions", field_name="components")
    entries: tuple[tuple[str, Side, int], ...] = (
        ("payroll_expense", "debit", wage),
        ("severance_expense", "debit", severance - severance_provision),
        ("severance_provision", "debit", severance_provision),
        ("employer_insurance", "debit", insurance_employer),
        ("payroll_payable", "credit", net),
        ("insurance_payable", "credit", insurance_employee + insurance_employer),
        ("payroll_tax_payable", "credit", tax),
    )
    amounts.update(gross_irr=gross, net_irr=net)
    return {key: money(amount) for key, amount in amounts.items()}, entries


def _mappings(
    session: Session, access: CompanyAccess, roles: set[str]
) -> dict[str, tuple[ChartAccount, int]]:
    chart.lock_chart(session, access.company_id, for_posting=True)
    mapped = {
        row.role: (account, row.version)
        for row, account in session.execute(
            select(ChartAccountRole, ChartAccount)
            .join(
                ChartAccount,
                and_(
                    ChartAccount.company_id == ChartAccountRole.company_id,
                    ChartAccount.id == ChartAccountRole.account_id,
                ),
            )
            .where(
                ChartAccountRole.company_id == access.company_id, ChartAccountRole.role.in_(roles)
            )
            .execution_options(populate_existing=True)
        )
    }
    if mapped.keys() != roles:
        raise InvalidInputError(
            "configure the payroll ledger accounts", field_name="account_mapping"
        )
    return mapped


def _mapping_evidence(mappings: dict[str, tuple[ChartAccount, int]]) -> dict[str, object]:
    return {
        role: {
            "account_id": str(account.id),
            "account_version": account.version,
            "role_version": version,
        }
        for role, (account, version) in mappings.items()
    }


def _lines(
    employee_id: uuid.UUID,
    entries: tuple[tuple[str, Side, int], ...],
    mappings: dict[str, tuple[ChartAccount, int]],
) -> tuple[LineInput, ...]:
    lines = []
    for role, side, amount in entries:
        if not amount:
            continue
        account, _ = mappings[role]
        detail1 = employee_id if account.detail1_type == "employee" else None
        detail2 = employee_id if account.detail2_type == "employee" else None
        if (
            not account.is_active
            or account.normal_balance != ("credit" if role == "severance_provision" else side)
            or (role == "payroll_payable" and detail1 is None and detail2 is None)
            or (role == "severance_provision" and detail1 is None and detail2 is None)
        ):
            raise InvalidInputError(
                "select payroll accounts with compatible balances and employee detail",
                field_name="account_mapping",
            )
        lines.append(LineInput(account.id, side, money(amount), "rial", detail1, detail2))
    return tuple(lines)


def _termination_evidence(
    session: Session, access: CompanyAccess, worker: MasterDataRecord, period: FiscalMonth,
    source: dict[str, object], termination: Termination,
) -> dict[str, object]:
    term = session.get(
        EmploymentAgreement, (access.company_id, worker.id, termination.agreement_version),
    )
    if (
        term is None or term.effective_through != termination.last_work_day
        or term.version not in source["agreement_versions"]
        or not period.start_date <= termination.last_work_day <= period.end_date
        or session.scalar(select(EmploymentAgreement.version).where(
            EmploymentAgreement.company_id == access.company_id,
            EmploymentAgreement.employee_id == worker.id,
            EmploymentAgreement.effective_from > termination.last_work_day,
            EmploymentAgreement.effective_from <= period.end_date,
        ).limit(1)) is not None
    ):
        raise InvalidInputError(
            "select the final employment agreement ending in this period",
            field_name="termination.agreement_version",
        )
    return {
        "agreement_version": term.version, "last_work_day": termination.last_work_day.isoformat(),
        "evidence": required_text(termination.evidence, "termination.evidence", maximum=240),
        "provision_irr": money(personnel.rial(termination.provision_irr, "provision_irr")),
    }


def _require_provision(
    session: Session, access: CompanyAccess, worker: MasterDataRecord, account_id: uuid.UUID,
    cutoff: date, amount: int, *, excluding: uuid.UUID | None = None,
) -> None:
    line = JournalLine
    value = case((line.side == "credit", line.amount_irr), else_=-line.amount_irr)
    query = posted_lines_query(
        select(func.coalesce(func.sum(value), 0)), access, cutoff,
    ).where(
        line.account_id == account_id,
        or_(line.detail1_id == worker.id, line.detail2_id == worker.id),
        JournalVersion.branch_id.is_not_distinct_from(worker.branch_id),
        line.journal_id != excluding if excluding is not None else True,
    )
    if amount > session.scalar(query):
        raise InvalidInputError(
            "provision exceeds the posted employee balance", field_name="provision_irr",
        )


def _record(slip: PayrollSlip, journal: journals.JournalRecord | None) -> PayslipRecord:
    if journal is None or journal.revision.operation is None:
        raise NotFoundError("payslip draft not found")
    return PayslipRecord(slip, journal, journal.revision.operation)


def get(
    session: Session, access: CompanyAccess, employee_id: uuid.UUID, year: int, month: int
) -> PayslipRecord:
    access.require("payslips", "view")
    slip = _slip(session, access, employee_id, year, month)
    if slip is None:
        raise NotFoundError("payslip draft not found")
    return _record(slip, journals.payroll_detail(session, access, slip.id))


def prepare(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    year: int,
    month: int,
    review: Preparation,
    *,
    calculation: dict | None = None,
) -> PayslipRecord:
    access = lock_current_membership(session, access)
    access.require("payslips", "create")
    personnel.lock_employee(session, access, employee_id)
    remittances.lock_month(session, access.company_id, year, month)
    worker = personnel.employee(session, access, employee_id, write=True)
    period = _month(session, access, year, month)
    if review.payment_due_date is not None and review.payment_due_date < period.end_date:
        raise InvalidInputError(
            "the payment due date precedes the accrual date", field_name="payment_due_date"
        )
    source = work_source(session, access, worker, period).evidence
    work = latest_work(session, access, worker, period)
    if work is not None and calculation is None:
        if review.termination is None:
            raise ConflictError("use confirmed monthly work to calculate payroll")
        previous = get(session, access, employee_id, year, month)
        calculation = previous.evidence.get("calculation")
        if not calculation or previous.evidence["source"] != {
            **source, "monthly_work_version": work.version,
        }:
            raise ConflictError("use confirmed monthly work to calculate payroll")
        if review.version != previous.journal.version:
            raise ConflictError("payslip version changed", field_name="version")
        # A final settlement may add severance to the reviewed earnings only.
        components = Components(**{
            key: calculation["amounts"][key] for key in Components.__dataclass_fields__
        })
        review = replace(
            review,
            components=replace(components, severance_irr=review.components.severance_irr),
            attendance_evidence=previous.evidence["attendance_evidence"],
            rates_evidence=previous.evidence["rates_evidence"],
        )
    if calculation is not None:
        if work is None or work.version != calculation["work_version"]:
            raise ConflictError("monthly work changed")
        source["monthly_work_version"] = work.version
    termination = _termination_evidence(
        session, access, worker, period, source, review.termination,
    ) if review.termination is not None else None
    used_provision = int(termination["provision_irr"]) if termination else 0
    amounts, entries = calculate_amounts(review.components, severance_provision=used_provision)
    slip = _slip(session, access, employee_id, year, month)
    if slip is None:
        slip = PayrollSlip(
            id=uuid.uuid4(),
            company_id=access.company_id,
            employee_id=worker.id,
            branch_id=worker.branch_id,
            fiscal_year=year,
            fiscal_month=month,
            created_by=access.actor.user_id,
        )
        session.add(slip)
        session.flush()
    if slip.branch_id != worker.branch_id:
        raise ConflictError("the payslip belongs to a different employment branch")
    mappings = _mappings(session, access, {role for role, _, amount in entries if amount})
    if used_provision:
        _require_provision(
            session, access, worker, mappings["severance_provision"][0].id,
            period.end_date, used_provision,
        )
    operation = {
        "payroll_slip_id": str(slip.id),
        "source": source,
        "amounts": amounts,
        "attendance_evidence": required_text(
            review.attendance_evidence, "attendance_evidence", maximum=240
        ),
        "rates_evidence": required_text(review.rates_evidence, "rates_evidence", maximum=240),
        "payment_due_date": (
            review.payment_due_date.isoformat() if review.payment_due_date is not None else None
        ),
        "accounts": _mapping_evidence(mappings),
        **({"calculation": calculation} if calculation is not None else {}),
        **({"termination": termination} if termination is not None else {}),
    }
    journal = journals.prepare_payroll(
        session,
        access,
        slip_id=slip.id,
        expected_version=review.version,
        operation=operation,
        draft=DraftInput(
            period.end_date,
            worker.branch_id,
            "تعهد حقوق و دستمزد",
            _lines(employee_id, entries, mappings),
        ),
    )
    return _record(slip, journal)


def post(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    year: int,
    month: int,
    *,
    version: int,
    digest: str,
) -> PayslipRecord:
    access = lock_current_membership(session, access)
    access.require("payslips", "approve")
    access.require("payslips", "post")
    access.require("journals", "approve")
    access.require("journals", "post")
    personnel.lock_employee(session, access, employee_id)
    current = get(session, access, employee_id, year, month)
    if current.journal.version != version or current.journal.digest != digest:
        raise ConflictError("payslip version changed", field_name="version")
    if current.journal.journal.posted_at is not None:
        return current
    remittances.lock_accrual(session, current.slip)
    worker = personnel.employee(session, access, employee_id, write=True)
    period = _month(session, access, year, month)
    source = work_source(session, access, worker, period).evidence
    work = latest_work(session, access, worker, period)
    if work is not None:
        source["monthly_work_version"] = work.version
    if current.evidence["source"] != source:
        raise ConflictError(
            "prepare the payslip with current employment and attendance evidence",
            field_name="version",
        )
    termination = current.evidence.get("termination")
    if termination is not None:
        _termination_evidence(session, access, worker, period, source, Termination(
            termination["agreement_version"], date.fromisoformat(termination["last_work_day"]),
            termination["evidence"], termination["provision_irr"],
        ))
    posted = journals.post(
        session,
        access,
        journal_id=current.journal.id,
        version=version,
        approved_digest=digest,
        payroll_slip_id=current.slip.id,
    )
    accounts = current.evidence["accounts"]
    if _mapping_evidence(_mappings(session, access, set(accounts))) != accounts:
        raise ConflictError("payroll account mapping changed", field_name="version")
    if termination is not None and (amount := int(termination["provision_irr"])):
        _require_provision(
            session, access, worker, uuid.UUID(accounts["severance_provision"]["account_id"]),
            period.end_date, amount, excluding=posted.id,
        )
    record_audit(
        session,
        access,
        event="payroll.accrued",
        detail={"slip_id": str(current.slip.id), "journal_id": str(posted.id), "version": version},
    )
    return _record(current.slip, posted)

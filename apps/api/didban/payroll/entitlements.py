"""Company-year payroll rules and independent, immutable benefit calculations."""

import uuid
from dataclasses import asdict, dataclass
from fractions import Fraction
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company.jalali import MONTHS
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger import periods
from didban.ledger.journal_inputs import digest, required_text
from didban.payroll import accruals, calculation, personnel
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import FiscalMonth, FiscalPeriod
from didban.persistence.payroll_models import PayrollAnnualRules, PayrollBenefitApproval
from didban.trade.orders import lock_current_membership

Kind = Literal["salary", "holiday", "severance", "leave"]
POLICY = "ir-payroll-entitlements-v1"


@dataclass(frozen=True)
class Rules:
    version: int
    minimum_daily_irr: str
    annual_leave_days: int
    severance_days: int
    overtime_bps: int
    include_fixed_benefits: bool
    evidence: str


def _year(session: Session, access: CompanyAccess, year: int) -> FiscalPeriod:
    access.require("payroll", "view")
    access.require("periods", "view")
    period = session.get(FiscalPeriod, (access.company_id, year))
    if period is None:
        raise NotFoundError("fiscal period not found")
    return period


def rules_for_year(session: Session, access: CompanyAccess, year: int) -> dict | None:
    _year(session, access, year)
    return session.scalar(
        select(PayrollAnnualRules.rules)
        .where(
            PayrollAnnualRules.company_id == access.company_id,
            PayrollAnnualRules.fiscal_year == year,
        )
        .order_by(PayrollAnnualRules.version.desc())
        .limit(1)
    )


def save_rules(session: Session, access: CompanyAccess, year: int, rules: Rules) -> dict:
    access = lock_current_membership(session, access)
    access.require("payroll", "view")
    access.require("company_settings", "edit")
    if access.branch_scope != "all":
        raise PermissionDeniedError("company-wide payroll settings require all branches")
    period = _year(session, access, year)
    periods.require_open_for_commit(
        session, access, year=year, document_date=period.end_date, exclusive_year=True,
    )
    prior = rules_for_year(session, access, year)
    if rules.version != (prior["version"] if prior else 0):
        raise ConflictError("payroll annual rules changed", field_name="version")
    personnel.rial(rules.minimum_daily_irr, "minimum_daily_irr", positive=True)
    values = {
        **asdict(rules), "version": rules.version + 1,
        "evidence": required_text(rules.evidence, "evidence", maximum=240),
    }
    session.add(PayrollAnnualRules(
        company_id=access.company_id, fiscal_year=year, version=values["version"],
        rules=values, created_by=access.actor.user_id,
    ))
    record_audit(session, access, event="payroll.annual_rules_saved", detail={
        "year": year, "version": values["version"], "digest": digest(values),
    })
    session.flush()
    return values


def _daily_wage(segment: dict, rules: dict) -> Fraction:
    wage = Fraction(int(segment["base_wage_irr"]))
    basis = segment["wage_basis"]
    if basis == "monthly":
        wage /= 30
    elif basis == "hourly":
        wage *= Fraction(segment["wage_day_minutes"], 60)
    if rules["include_fixed_benefits"]:
        wage += Fraction(int(segment["fixed_benefits_irr"]), 30)
    return wage


def _benefit(kind: Kind, rows: list[dict], rules: dict, year_days: int) -> dict:
    segments = [segment for row in rows for segment in row["work"]["segments"]]
    days = sum(segment["paid_days"] for segment in segments)
    wage = _daily_wage(segments[-1], rules)
    service = Fraction(days, year_days)
    leave = Fraction()
    if kind == "holiday":
        annual = min(wage * 60, int(rules["minimum_daily_irr"]) * 90)
        amount = annual * service
        if len(rows) == 1:
            amount = min(amount, Fraction(int(rules["minimum_daily_irr"]) * 90, 12))
    elif kind == "severance":
        amount = wage * rules["severance_days"] * service
    else:
        used = sum(
            Fraction(segment["paid_leave_minutes"], segment["wage_day_minutes"])
            for segment in segments
        )
        leave = max(Fraction(), rules["annual_leave_days"] * service - used)
        amount = wage * leave
    return {
        "paid_days": days, "daily_wage": str(wage), "leave_days": str(leave),
        "exact_irr": str(amount), "total_irr": str(calculation._round(amount)),
    }


def _salary(
    session: Session, access: CompanyAccess, worker: MasterDataRecord, period: FiscalMonth,
) -> dict | None:
    slip = accruals._slip(session, access, worker.id, period.fiscal_year, period.month)
    if not slip:
        return None
    record = accruals.get(session, access, worker.id, period.fiscal_year, period.month)
    if record.slip.branch_id != worker.branch_id:
        raise ConflictError("the payroll period crosses employment branches")
    journal = record.journal
    if not journal.journal.posted_at:
        return None
    amounts = record.evidence["amounts"]
    salary = sum(int(amounts[key]) for key in ("base_wage_irr", "overtime_irr", "benefits_irr"))
    return {
        "status": "posted", "amount_irr": str(salary),
        "journal_version": journal.version, "journal_digest": journal.digest,
        "journal_id": str(journal.id),
        "work_version": record.evidence["source"].get("monthly_work_version"),
    }


def _earnings(work: dict, rules: dict) -> dict:
    try:
        amounts, _, _ = calculation.earnings(work, rules["overtime_bps"])
    except InvalidInputError:
        return {"status": "terms"}
    return {"status": "calculated", "amount_irr": str(sum(amounts.values()))}


def _month(
    session: Session, access: CompanyAccess, worker: MasterDataRecord, period: FiscalMonth,
    kind: Kind, rules: dict | None,
) -> dict:
    row = {
        "month": period.month, "start": period.start_date.isoformat(),
        "end": period.end_date.isoformat(), "closed": period.is_closed,
        "status": "missing", "amount_irr": None, "work": None, "work_version": None,
    }
    if kind == "salary":
        posted = _salary(session, access, worker, period)
        if posted:
            return {**row, **posted}
    work = accruals.latest_work(session, access, worker, period)
    source = accruals.work_source(session, access, worker, period, allow_empty=True)
    if not source.days:
        return {**row, "status": "outside"}
    if not work or work.snapshot["source"] != source.evidence:
        return {**row, "status": "stale" if work else "missing"}
    row.update(work_version=work.version, work=work.snapshot)
    segments = work.snapshot["segments"]
    if any(s["wage_day_minutes"] is None or s["fixed_benefits_irr"] is None for s in segments):
        return {**row, "status": "terms"}
    if not rules:
        row["status"] = "rules"
    elif kind == "salary":
        row.update(_earnings(work.snapshot, rules))
    else:
        row["status"] = "terms" if segments[-1]["wage_basis"] == "piecework" else "calculated"
    return row


def _approvals(
    session: Session, access: CompanyAccess, worker: MasterDataRecord, year: int, kind: Kind,
) -> dict[int | None, PayrollBenefitApproval]:
    model = PayrollBenefitApproval
    rows = session.scalars(select(model).where(
        model.company_id == access.company_id, model.employee_id == worker.id,
        model.fiscal_year == year, model.kind == kind,
    ))
    result = {}
    for row in rows:
        if row.branch_id != worker.branch_id:
            raise ConflictError("the payroll period crosses employment branches")
        result[row.fiscal_month] = row
    return result


def _approved(row: PayrollBenefitApproval) -> dict:
    return {
        **row.snapshot, "digest": row.digest, "approved_at": row.approved_at.isoformat(),
        "approved_by": str(row.approved_by),
    }


def preview(
    session: Session, access: CompanyAccess, employee_id: uuid.UUID, year: int,
    kind: Kind, month: int | None,
) -> dict:
    access.require("payslips", "view")
    access.require("attendance", "view")
    access.require("employment_agreements", "view")
    if kind == "salary":
        access.require("journals", "view")
        if month is not None:
            raise InvalidInputError("use monthly payroll calculation", field_name="month")
    worker = personnel.employee(session, access, employee_id)
    period = _year(session, access, year)
    rules = rules_for_year(session, access, year)
    approved = _approvals(session, access, worker, year, kind)
    if month in approved:
        return _approved(approved[month])
    months = (
        [accruals._month(session, access, year, month)] if month is not None
        else periods.month_rows(session, access, year=year)
    )
    rows = [_month(session, access, worker, item, kind, rules) for item in months]
    active = [row for row in rows if row["status"] != "outside"]
    complete = bool(active) and all(row["status"] in ("calculated", "posted") for row in active)
    if month is None and len(rows) != MONTHS:
        complete = False
    year_days = (period.end_date - period.start_date).days + 1
    total = None
    deducted = 0
    details = {}
    for row in rows:
        prior = approved.get(row["month"])
        if prior:
            row["approved_digest"] = prior.digest
            row["approved_irr"] = prior.snapshot["total_irr"]
            deducted += int(row["approved_irr"])
        elif row["status"] == "posted":
            row["approved_irr"] = row["amount_irr"]
            deducted += int(row["amount_irr"])
        if kind != "salary" and rules and row["status"] == "calculated":
            row["amount_irr"] = _benefit(kind, [row], rules, year_days)["total_irr"]
    if kind == "salary":
        amounts = [int(row["amount_irr"]) for row in rows if row["amount_irr"] is not None]
        total = sum(amounts) if amounts else None
    elif complete and rules:
        details = _benefit(kind, active, rules, year_days)
        total = int(details["total_irr"])
    else:
        complete = False
    result = {
        "company_id": str(access.company_id), "employee_id": str(worker.id),
        "year": year, "month": month, "kind": kind, "policy": POLICY,
        "rules": rules, "year_days": year_days, "rows": rows, "details": details,
        "complete": complete, "total_irr": str(total) if total is not None else None,
        "approved_irr": str(deducted),
        "balance_irr": str(total - deducted) if complete and total is not None else None,
        "locked": period.is_closed or months[-1].is_closed or None in approved,
    }
    return {**result, "digest": digest(result)}


def approve(
    session: Session, access: CompanyAccess, employee_id: uuid.UUID, year: int,
    kind: Kind, month: int | None, expected: str,
) -> dict:
    access = lock_current_membership(session, access)
    access.require("payslips", "approve")
    access.require("payslips", "create")
    personnel.lock_employee(session, access, employee_id)
    worker = personnel.employee(session, access, employee_id, write=True)
    period = _year(session, access, year)
    end = accruals._month(session, access, year, month).end_date if month else period.end_date
    periods.require_open_for_commit(session, access, year=year, document_date=end)
    review = preview(session, access, employee_id, year, kind, month)
    if review["digest"] != expected:
        raise ConflictError("payroll calculation changed", field_name="digest")
    if review.get("approved_at"):
        return review
    if not review["complete"] or review["locked"] or kind == "salary":
        raise ConflictError("payroll calculation is incomplete or locked")
    snapshot = {key: value for key, value in review.items() if key != "digest"}
    row = PayrollBenefitApproval(
        company_id=access.company_id, id=uuid.uuid4(), employee_id=employee_id,
        branch_id=worker.branch_id, fiscal_year=year, fiscal_month=month, kind=kind,
        rules_version=review["rules"]["version"], digest=expected, snapshot=snapshot,
        approved_by=access.actor.user_id, membership_id=access.membership_id,
    )
    session.add(row)
    record_audit(session, access, event="payroll.benefit_approved", detail={
        "employee_id": str(employee_id), "year": year, "month": month, "kind": kind,
        "digest": expected, "rules_version": row.rules_version,
    })
    session.flush()
    return _approved(row)

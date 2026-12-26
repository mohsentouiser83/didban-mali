"""Version monthly work and bind an exact calculation to a confidential payroll draft."""

import uuid
from dataclasses import asdict, dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError
from didban.ledger import periods
from didban.ledger.journal_inputs import digest, money, required_text
from didban.payroll import accruals, calculation, personnel, remittances
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import FiscalMonth, FiscalPeriod
from didban.persistence.payroll_models import MonthlyWork
from didban.trade.orders import lock_current_membership

Method = Literal["direct", "daily"]


@dataclass(frozen=True)
class Totals:
    agreement_version: int
    worked_days: int
    paid_days: int
    paid_rest_days: int
    absence_days: int
    regular_minutes: int
    overtime_minutes: int
    paid_leave_minutes: int
    unpaid_leave_minutes: int
    shortage_minutes: int
    units: int


@dataclass(frozen=True)
class DailyCoverage:
    agreement_version: int
    paid_rest_days: int
    absence_days: int
    unpaid_days: int
    units: int


@dataclass(frozen=True)
class Entry:
    version: int
    source_digest: str
    evidence: str
    method: Method
    segments: list[Totals] | list[DailyCoverage]


def _segments(source: accruals.WorkSource) -> list[dict]:
    result = []
    for version, term in source.terms.items():
        days = [day for day, effective in source.days.items() if effective == version]
        rows = [row for row in source.attendance if row.agreement_version == version]
        paid = [row for row in rows if row.regular_minutes or row.paid_leave_minutes]
        result.append(
            {
                "agreement_version": version,
                "start_date": min(days).isoformat(),
                "end_date": max(days).isoformat(),
                "days": len(days),
                "wage_basis": term.wage_basis,
                "base_wage_irr": money(term.base_wage_irr),
                "fixed_benefits_irr": (
                    money(term.fixed_benefits_irr) if term.fixed_benefits_irr is not None else None
                ),
                "wage_day_minutes": term.wage_day_minutes,
                "recorded_days": len(rows),
                "unclassified_days": len(days)
                - sum(
                    bool(row.regular_minutes or row.paid_leave_minutes or row.unpaid_leave_minutes)
                    for row in rows
                ),
                "daily": asdict(
                    Totals(
                        agreement_version=version,
                        worked_days=sum(row.regular_minutes > 0 for row in rows),
                        paid_days=len(paid),
                        paid_rest_days=0,
                        absence_days=0,
                        regular_minutes=sum(row.regular_minutes for row in rows),
                        overtime_minutes=sum(row.overtime_minutes for row in rows),
                        paid_leave_minutes=sum(row.paid_leave_minutes for row in rows),
                        unpaid_leave_minutes=sum(row.unpaid_leave_minutes for row in rows),
                        shortage_minutes=sum(row.unpaid_leave_minutes for row in paid),
                        units=0,
                    )
                ),
            }
        )
    return result


def _work_state(
    session: Session,
    access: CompanyAccess,
    worker: MasterDataRecord,
    period: FiscalMonth,
) -> dict:
    source = accruals.work_source(session, access, worker, period)
    work = accruals.latest_work(session, access, worker, period)
    year = session.get(FiscalPeriod, (access.company_id, period.fiscal_year))
    slip = accruals._slip(session, access, worker.id, period.fiscal_year, period.month)
    journal = None
    if slip is not None and access.can("payslips", "view") and access.can("journals", "view"):
        journal = accruals.get(session, access, worker.id, period.fiscal_year, period.month).journal
    approved_source = journal.revision.operation["source"] if journal else None
    expected_source = {**source.evidence, "monthly_work_version": work.version} if work else None
    direct = session.scalar(
        select(MonthlyWork)
        .where(
            MonthlyWork.company_id == access.company_id,
            MonthlyWork.employee_id == worker.id,
            MonthlyWork.fiscal_year == period.fiscal_year,
            MonthlyWork.fiscal_month == period.month,
            MonthlyWork.method == "direct",
        )
        .order_by(MonthlyWork.version.desc())
        .limit(1)
    )
    return {
        "source": source.evidence,
        "source_digest": digest(source.evidence),
        "segments": _segments(source),
        "version": work.version if work else 0,
        "saved": work.snapshot if work else None,
        "direct": direct.snapshot if direct and direct.branch_id == worker.branch_id else None,
        "stale": bool(work and work.snapshot["source"] != source.evidence),
        "closed": period.is_closed or year.is_closed or bool(journal and journal.journal.posted_at),
        "journal_version": journal.version if journal else None,
        "confirmed": bool(work and approved_source == expected_source),
    }


def state(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    year: int,
    month: int,
) -> dict:
    access.require("attendance", "view")
    access.require("employment_agreements", "view")
    worker = personnel.employee(session, access, employee_id)
    return _work_state(session, access, worker, accruals._month(session, access, year, month))


def _locked(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    year: int,
    month: int,
) -> tuple[CompanyAccess, MasterDataRecord, FiscalMonth]:
    access = lock_current_membership(session, access)
    access.require("attendance", "view")
    access.require("employment_agreements", "view")
    personnel.lock_employee(session, access, employee_id)
    remittances.lock_month(session, access.company_id, year, month)
    worker = personnel.employee(session, access, employee_id, write=True)
    period = accruals._month(session, access, year, month)
    periods.require_open_for_commit(session, access, year=year, document_date=period.end_date)
    personnel._require_unaccrued(session, access, employee_id, period.end_date)
    return access, worker, period


def _daily(segment: dict, coverage: DailyCoverage) -> dict:
    missing = segment["unclassified_days"]
    if not segment["recorded_days"]:
        raise InvalidInputError("no daily work for this contract interval", field_name="segments")
    if coverage.paid_rest_days + coverage.absence_days + coverage.unpaid_days != missing:
        raise InvalidInputError("classify all missing days", field_name="paid_rest_days")
    return {
        **segment["daily"],
        "paid_days": segment["daily"]["paid_days"] + coverage.paid_rest_days,
        "paid_rest_days": coverage.paid_rest_days,
        "absence_days": coverage.absence_days,
        "units": coverage.units,
    }


def _validate(segment: dict, values: dict) -> None:
    days = segment["days"]
    if (
        not values["worked_days"] + values["paid_rest_days"]
        <= values["paid_days"]
        <= (days - values["absence_days"])
    ):
        raise InvalidInputError("review paid and absent days", field_name="paid_days")
    if values["worked_days"] > values["regular_minutes"]:
        raise InvalidInputError("work exceeds recorded days", field_name="regular_minutes")
    if values["regular_minutes"] > values["worked_days"] * personnel.DAY_MINUTES:
        raise InvalidInputError("work exceeds recorded days", field_name="regular_minutes")
    minutes = sum(
        values[key]
        for key in (
            "regular_minutes",
            "overtime_minutes",
            "paid_leave_minutes",
            "unpaid_leave_minutes",
        )
    )
    if minutes > days * personnel.DAY_MINUTES:
        raise InvalidInputError("work exceeds the contract interval", field_name="regular_minutes")
    active_days = values["paid_days"] - values["paid_rest_days"]
    if values["shortage_minutes"] > active_days * (
        segment["wage_day_minutes"] or personnel.DAY_MINUTES
    ):
        raise InvalidInputError("shortage exceeds paid time", field_name="shortage_minutes")
    if values["units"] and segment["wage_basis"] != "piecework":
        raise InvalidInputError("units require a piecework contract", field_name="units")
    if values["paid_leave_minutes"] > active_days * personnel.DAY_MINUTES:
        raise InvalidInputError("review paid and absent days", field_name="paid_days")


def save(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    year: int,
    month: int,
    entry: Entry,
) -> dict:
    access, worker, period = _locked(session, access, employee_id, year, month)
    access.require("attendance", "edit" if entry.version else "create")
    current = _work_state(session, access, worker, period)
    if entry.version != current["version"] or entry.source_digest != current["source_digest"]:
        raise ConflictError("monthly work changed", field_name="version")
    by_version = {row.agreement_version: row for row in entry.segments}
    if len(by_version) != len(entry.segments) or set(by_version) != {
        row["agreement_version"] for row in current["segments"]
    }:
        raise InvalidInputError("split work by contract interval", field_name="segments")
    segments = []
    for segment in current["segments"]:
        values = by_version[segment["agreement_version"]]
        if isinstance(values, DailyCoverage):
            totals = _daily(segment, values)
        else:
            totals = asdict(values)
        _validate(segment, totals)
        segments.append({**segment, **totals})
    snapshot = {
        "source": current["source"],
        "method": entry.method,
        "evidence": required_text(entry.evidence, "evidence", maximum=240),
        "segments": segments,
        "input": [asdict(row) for row in entry.segments],
    }
    version = entry.version + 1
    session.add(
        MonthlyWork(
            company_id=access.company_id,
            employee_id=worker.id,
            branch_id=worker.branch_id,
            fiscal_year=year,
            fiscal_month=month,
            version=version,
            method=entry.method,
            snapshot=snapshot,
            created_by=access.actor.user_id,
        )
    )
    session.flush()
    record_audit(
        session,
        access,
        event="payroll.monthly_work_recorded",
        detail={
            "employee_id": str(worker.id),
            "year": year,
            "month": month,
            "version": version,
            "method": entry.method,
        },
    )
    return _work_state(session, access, worker, period)


def preview(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    year: int,
    month: int,
    version: int,
    rules: calculation.Rules,
) -> dict:
    access.require("payslips", "view")
    access.require("payslips", "create")
    access.require("journals", "view")
    access.require("journals", "create")
    current = state(session, access, employee_id, year, month)
    if current["closed"]:
        raise ConflictError("payroll month is closed")
    if current["version"] != version or current["stale"] or current["saved"] is None:
        raise ConflictError("monthly work changed", field_name="version")
    snapshot = current["saved"]
    result = calculation.calculate(snapshot, rules)
    result.update(work_version=version, work=snapshot, journal_version=current["journal_version"])
    return {**result, "digest": digest(result)}


def confirm(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    year: int,
    month: int,
    version: int,
    rules: calculation.Rules,
    approval: str,
) -> accruals.PayslipRecord:
    access, _, _ = _locked(session, access, employee_id, year, month)
    result = preview(session, access, employee_id, year, month, version, rules)
    if approval != result["digest"]:
        raise ConflictError("payroll calculation changed", field_name="digest")
    snapshot = result["work"]
    components = accruals.Components(
        **{key: result["amounts"][key] for key in accruals.Components.__dataclass_fields__}
    )
    record = accruals.prepare(
        session,
        access,
        employee_id,
        year,
        month,
        accruals.Preparation(
            result["journal_version"],
            components,
            snapshot["evidence"],
            rules.evidence,
            rules.payment_due_date,
        ),
        calculation={**result, "confirmed_by": str(access.actor.user_id)},
    )
    record_audit(
        session,
        access,
        event="payroll.monthly_work_confirmed",
        detail={
            "employee_id": str(employee_id),
            "year": year,
            "month": month,
            "version": version,
            "journal_id": str(record.journal.id),
            "journal_version": record.journal.version,
            "digest": approval,
        },
    )
    return record

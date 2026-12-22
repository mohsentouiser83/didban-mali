"""Review and retain the accounting basis for monthly payroll filings."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, case, cast, func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, NotFoundError
from didban.ledger.journal_inputs import digest
from didban.ledger.journal_references import branch_visible, require_branch
from didban.payroll import remittances
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import Branch, FiscalMonth
from didban.persistence.payroll_models import (
    PayrollDeductionList,
    PayrollDeductionListApproval,
    PayrollSlip,
)
from didban.trade.orders import lock_current_membership

_COLUMNS = {
    "insurance": ("gross_irr", "employee_insurance_irr", "employer_insurance_irr"),
    "tax": ("gross_irr", "payroll_tax_irr"),
}
_PAYABLE = {"insurance": "insurance_payable", "tax": "payroll_tax_payable"}


@dataclass(frozen=True)
class Scope:
    fiscal_year: int
    fiscal_month: int
    branch_id: uuid.UUID | None
    kind: remittances.Kind


@dataclass(frozen=True)
class Review:
    digest: str
    snapshot: dict


def _source_rows(session: Session, company_id: uuid.UUID, scope: Scope):
    employee, slip, revision, line = MasterDataRecord, PayrollSlip, JournalVersion, JournalLine
    account = revision.operation["accounts"][_PAYABLE[scope.kind]]["account_id"].astext
    liability = func.coalesce(func.sum(case(
        (and_(line.side == "credit", line.account_id == cast(account, line.account_id.type)),
         line.amount_irr),
        else_=0,
    )), 0)
    return session.execute(
        select(
            slip.id, employee.id, employee.code, employee.name, Journal.id, Journal.posted_at,
            revision.version, revision.digest, revision.operation, liability,
        )
        .select_from(slip)
        .join(employee, and_(
            employee.company_id == slip.company_id, employee.id == slip.employee_id,
        ))
        .outerjoin(Journal, and_(
            Journal.company_id == slip.company_id, Journal.payroll_slip_id == slip.id,
        ))
        .outerjoin(revision, and_(
            revision.company_id == Journal.company_id, revision.journal_id == Journal.id,
            revision.version == Journal.current_version,
        ))
        .outerjoin(line, and_(
            line.company_id == revision.company_id, line.journal_id == revision.journal_id,
            line.version == revision.version, line.is_replacement.is_(False),
        ))
        .where(
            slip.company_id == company_id, slip.fiscal_year == scope.fiscal_year,
            slip.fiscal_month == scope.fiscal_month,
            slip.branch_id.is_not_distinct_from(scope.branch_id),
        )
        .group_by(slip.id, employee.id, Journal.id, revision.company_id, revision.journal_id,
                  revision.version)
        .order_by(employee.code, employee.id)
    )


def preview(session: Session, access: CompanyAccess, scope: Scope) -> Review:
    access.require("payroll", "view")
    require_branch(session, access, scope.branch_id, allow_inactive=True)
    month = session.get(FiscalMonth, (access.company_id, scope.fiscal_year, scope.fiscal_month))
    if month is None:
        raise NotFoundError("payroll fiscal month not found")
    columns = _COLUMNS[scope.kind]
    totals = dict.fromkeys((*columns, "liability_irr"), 0)
    rows, pending = [], []
    for slip, employee, code, name, journal, posted, version, checksum, evidence, accrual in (
        _source_rows(session, access.company_id, scope)
    ):
        if posted is None:
            pending.append(str(slip))
            continue
        amounts = {column: int(evidence["amounts"][column]) for column in columns}
        liability = sum(amounts[key] for key in columns if key != "gross_irr")
        if liability != accrual:
            raise ConflictError("payroll list does not reconcile with the posted liability")
        amounts["liability_irr"] = liability
        for key, amount in amounts.items():
            totals[key] += amount
        rows.append({
            "slip_id": str(slip), "employee_id": str(employee), "employee_code": code,
            "employee_name": name, "journal_id": str(journal), "journal_version": version,
            "journal_digest": checksum, **{key: str(amount) for key, amount in amounts.items()},
        })
    payload = {
        "basis": "posted_payroll_accruals",
        "fiscal_year": scope.fiscal_year, "fiscal_month": scope.fiscal_month,
        "branch_id": str(scope.branch_id) if scope.branch_id else None, "kind": scope.kind,
        "start_date": month.start_date.isoformat(), "end_date": month.end_date.isoformat(),
        "rows": rows, "pending_slip_ids": sorted(pending),
        "totals": {key: str(amount) for key, amount in totals.items()},
    }
    return Review(digest(payload), payload)


def get(
    session: Session, access: CompanyAccess, identifier: uuid.UUID,
) -> tuple[PayrollDeductionList, PayrollDeductionListApproval | None]:
    access.require("payroll", "view")
    row = session.get(PayrollDeductionList, (access.company_id, identifier))
    if row is None or not branch_visible(access, row.branch_id):
        raise NotFoundError("payroll deduction list not found")
    return row, session.get(PayrollDeductionListApproval, (access.company_id, identifier))


def history(
    session: Session, access: CompanyAccess, scope: Scope, *, offset: int, limit: int,
) -> list[tuple[PayrollDeductionList, PayrollDeductionListApproval | None]]:
    access.require("payroll", "view")
    require_branch(session, access, scope.branch_id, allow_inactive=True)
    row, approval = PayrollDeductionList, PayrollDeductionListApproval
    records = session.execute(
        select(row, approval).outerjoin(approval, and_(
            approval.company_id == row.company_id, approval.list_id == row.id,
        )).where(
            row.company_id == access.company_id, row.fiscal_year == scope.fiscal_year,
            row.fiscal_month == scope.fiscal_month, row.kind == scope.kind,
            row.branch_id.is_not_distinct_from(scope.branch_id),
        ).order_by(row.created_at.desc(), row.id).offset(offset).limit(limit)
    ).all()
    return [(saved, approved) for saved, approved in records]


@dataclass(frozen=True)
class ListSummary:
    id: uuid.UUID
    fiscal_month: int
    branch_id: uuid.UUID | None
    branch_name: str | None
    liability_irr: str
    created_at: datetime
    approved_at: datetime | None


def list_summaries(
    session: Session, access: CompanyAccess, fiscal_year: int, kind: remittances.Kind,
) -> list[ListSummary]:
    access.require("payroll", "view")
    row, approval = PayrollDeductionList, PayrollDeductionListApproval
    query = select(
        row.id, row.fiscal_month, row.branch_id, Branch.name,
        row.snapshot["totals"]["liability_irr"].astext, row.created_at, approval.approved_at,
    ).outerjoin(approval, and_(
        approval.company_id == row.company_id, approval.list_id == row.id,
    )).outerjoin(Branch, and_(
        Branch.company_id == row.company_id, Branch.id == row.branch_id,
    )).where(
        row.company_id == access.company_id, row.fiscal_year == fiscal_year, row.kind == kind,
    )
    if access.branch_scope != "all":
        query = query.where(row.branch_id.in_(access.branch_ids))
    return [ListSummary(*values) for values in session.execute(
        query.order_by(row.created_at.desc(), row.id)
    )]


def save(
    session: Session, access: CompanyAccess, scope: Scope, approved_basis: str,
) -> tuple[PayrollDeductionList, PayrollDeductionListApproval | None]:
    access = lock_current_membership(session, access)
    access.require("payroll", "create")
    remittances.lock_month(session, access.company_id, scope.fiscal_year, scope.fiscal_month)
    review = preview(session, access, scope)
    if review.digest != approved_basis or not review.snapshot["rows"]:
        raise ConflictError("review the current posted payroll basis", field_name="digest")
    existing = session.scalar(select(PayrollDeductionList.id).where(
        PayrollDeductionList.company_id == access.company_id,
        PayrollDeductionList.digest == review.digest,
    ))
    if existing is not None:
        return get(session, access, existing)
    row = PayrollDeductionList(
        id=uuid.uuid4(), company_id=access.company_id, fiscal_year=scope.fiscal_year,
        fiscal_month=scope.fiscal_month, branch_id=scope.branch_id, kind=scope.kind,
        digest=review.digest, snapshot=review.snapshot, created_by=access.actor.user_id,
    )
    session.add(row)
    record_audit(
        session, access, event="payroll.deduction_list_saved",
        detail={"list_id": str(row.id), "digest": row.digest},
    )
    session.flush()
    return row, None


def approve(
    session: Session, access: CompanyAccess, identifier: uuid.UUID, approved_digest: str,
) -> tuple[PayrollDeductionList, PayrollDeductionListApproval]:
    access = lock_current_membership(session, access)
    access.require("payroll", "approve")
    row, _ = get(session, access, identifier)
    remittances.lock_month(session, access.company_id, row.fiscal_year, row.fiscal_month)
    if row.digest != approved_digest:
        raise ConflictError("payroll deduction list digest changed", field_name="digest")
    _, existing = get(session, access, identifier)
    if existing is not None:
        return row, existing
    scope = Scope(row.fiscal_year, row.fiscal_month, row.branch_id, row.kind)
    review = preview(session, access, scope)
    if review.digest != row.digest or review.snapshot["pending_slip_ids"]:
        raise ConflictError("review current payroll accruals before approval", field_name="digest")
    approval = PayrollDeductionListApproval(
        company_id=access.company_id, list_id=row.id, digest=row.digest,
        approved_by=access.actor.user_id, membership_id=access.membership_id,
    )
    session.add(approval)
    record_audit(
        session, access, event="payroll.deduction_list_approved",
        detail={"list_id": str(row.id), "digest": row.digest},
    )
    session.flush()
    return row, approval


def export_rows(
    session: Session, access: CompanyAccess, identifier: uuid.UUID,
) -> tuple[PayrollDeductionList, tuple[str, ...]]:
    access.require("payroll", "export")
    row, approved = get(session, access, identifier)
    if approved is None:
        raise ConflictError("approve the payroll deduction list before export")
    return row, _COLUMNS[row.kind]

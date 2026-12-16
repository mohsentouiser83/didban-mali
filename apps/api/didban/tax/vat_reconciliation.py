"""Reconcile invoice and return VAT evidence to its posted control accounts."""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.ledger.fiscal_carryforward import line_branch
from didban.ledger.journal_inputs import money
from didban.ledger.journal_references import require_branch
from didban.ledger.journals import allowed_revisions, current_revision_join
from didban.ledger.ledger_reports import posted_lines_query
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.models import ChartAccountRole
from didban.tax.invoice_vat import capitalized_amount

ROLES = ("input_vat", "output_vat")
Status = Literal["matched", "differences", "no_activity", "incomplete"]


@dataclass(frozen=True)
class Control:
    role: str
    account_ids: tuple[uuid.UUID, ...]
    source_irr: str
    ledger_irr: str
    difference_irr: str


@dataclass(frozen=True)
class Reconciliation:
    through_date: date
    branch_id: uuid.UUID | None
    status: Status
    controls: tuple[Control, ...]


def report(
    session: Session, access: CompanyAccess, through_date: date, branch_id: uuid.UUID | None = None,
) -> Reconciliation:
    for module in ("tax", "reconciliation", "journals", "reports"):
        access.require(module, "view")
    if branch_id is not None:
        require_branch(session, access, branch_id, allow_inactive=True)
    role, journal, revision = ChartAccountRole, Journal, JournalVersion
    current = dict(session.execute(select(role.role, role.account_id).where(
        role.company_id == access.company_id, role.role.in_(ROLES),
    )).tuples().all())
    accounts = {name: {current[name]} if name in current else set() for name in ROLES}
    expected = defaultdict(int)
    operation = revision.operation
    purchase = or_(
        journal.purchase_invoice_id.is_not(None), journal.purchase_return_id.is_not(None),
    )
    query = select(
        purchase, operation,
    ).join(revision, current_revision_join()).where(
        journal.company_id == access.company_id, journal.posted_at.is_not(None),
        revision.document_date <= through_date, *allowed_revisions(access),
        or_(operation["vat"].is_not(None), operation["vat_account_id"].is_not(None)),
    )
    if branch_id is not None:
        query = query.where(revision.branch_id == branch_id)
    for is_purchase, evidence in session.execute(query):
        area = "input_vat" if is_purchase else "output_vat"
        vat = evidence.get("vat") or {}
        identity = vat.get("account_id") or evidence.get("vat_account_id")
        if identity:
            accounts[area].add(uuid.UUID(identity))
            reported = int(vat.get("total_irr", 0)) - capitalized_amount(vat)
            expected[area] += reported - int(evidence.get("vat_irr", 0))
    line = JournalLine
    signed_debit = func.sum(case((line.side == "debit", line.amount_irr), else_=-line.amount_irr))
    ledger = posted_lines_query(
        select(line.account_id, signed_debit), access, through_date,
    ).where(line.account_id.in_(accounts["input_vat"] | accounts["output_vat"]))
    if branch_id is not None:
        ledger = ledger.where(line_branch() == branch_id)
    booked = dict(session.execute(ledger.group_by(line.account_id)).tuples().all())
    rows = []
    for area in ROLES:
        recorded = sum(int(booked.get(identity, 0)) for identity in accounts[area])
        recorded = recorded if area == "input_vat" else -recorded
        rows.append(Control(
            area, tuple(sorted(accounts[area])), str(expected[area]),
            str(recorded), money(recorded - expected[area]),
        ))
    status: Status = "matched"
    if len(current) != len(ROLES) or accounts["input_vat"] & accounts["output_vat"]:
        status = "incomplete"
    elif any(int(row.difference_irr) for row in rows):
        status = "differences"
    elif not booked and not expected:
        status = "no_activity"
    return Reconciliation(through_date, branch_id, status, tuple(rows))

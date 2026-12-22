"""Confidential recording of paid payroll taxes and insurance from posted accruals."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Literal

from sqlalchemy import and_, select, text
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError
from didban.ledger.journal_inputs import DraftInput, digest, money, required_text
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import require_branch
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.payroll_models import PayrollSlip
from didban.trade.orders import lock_current_membership

if TYPE_CHECKING:
    from didban.ledger.journals import JournalRecord

Kind = Literal["insurance", "tax"]
InstrumentKind = Literal["cash_box", "bank_account"]
WORKFLOW = "payroll_remittance"


@dataclass(frozen=True)
class RemittanceInput:
    year: int
    month: int
    branch_id: uuid.UUID | None
    kind: Kind
    paid_on: date
    instrument_kind: InstrumentKind
    instrument_id: uuid.UUID
    amount_irr: str
    reference: str
    evidence: str


def managed(operation: dict | None) -> bool:
    return operation is not None and operation.get("workflow") == WORKFLOW


def lock_month(session: Session, company_id: uuid.UUID, year: int, month: int) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.payroll.remittances:{company_id}:{year}:{month}"},
    )


def lock_accrual(session: Session, slip: PayrollSlip) -> None:
    lock_month(session, slip.company_id, slip.fiscal_year, slip.fiscal_month)


def _releases(
    session: Session,
    access: CompanyAccess,
    values: RemittanceInput,
    excluding: uuid.UUID | None,
) -> dict[LedgerLeg, int]:
    reversal = aliased(Journal)
    line, version = JournalLine, JournalVersion
    operation = version.operation
    query = (
        select(line, version.document_date)
        .join(
            version,
            and_(
                version.company_id == line.company_id,
                version.journal_id == line.journal_id,
                version.version == line.version,
            ),
        )
        .join(
            Journal,
            and_(
                Journal.company_id == version.company_id,
                Journal.id == version.journal_id,
                Journal.current_version == version.version,
            ),
        )
        .where(
            Journal.company_id == access.company_id,
            Journal.posted_at.is_not(None),
            Journal.id != excluding if excluding is not None else True,
            line.side == "debit",
            version.branch_id.is_not_distinct_from(values.branch_id),
            operation["workflow"].as_string() == WORKFLOW,
            operation["year"].as_integer() == values.year,
            operation["month"].as_integer() == values.month,
            operation["kind"].as_string() == values.kind,
            ~select(reversal.id)
            .where(
                reversal.company_id == access.company_id,
                reversal.reverses_id == Journal.id,
                reversal.posted_at.is_not(None),
            )
            .exists(),
        )
    )
    released: dict[LedgerLeg, int] = defaultdict(int)
    for debit, paid_on in session.execute(query):
        if paid_on > values.paid_on:
            raise ConflictError(
                "remittance date precedes a later posted payment", field_name="paid_on"
            )
        released[LedgerLeg.from_line(debit)] += int(debit.amount_irr)
    return released


def _capacity(
    session: Session,
    access: CompanyAccess,
    values: RemittanceInput,
    excluding: uuid.UUID | None,
) -> tuple[dict[LedgerLeg, int], dict[str, str]]:
    role = "payroll_tax_payable" if values.kind == "tax" else "insurance_payable"
    line, revision, slip = JournalLine, JournalVersion, PayrollSlip
    account = revision.operation["accounts"][role]["account_id"].as_string()
    query = (
        select(line, revision.digest)
        .join(
            Journal,
            and_(
                Journal.company_id == line.company_id,
                Journal.id == line.journal_id,
                Journal.current_version == line.version,
                Journal.posted_at.is_not(None),
            ),
        )
        .join(
            revision,
            and_(
                revision.company_id == line.company_id,
                revision.journal_id == line.journal_id,
                revision.version == line.version,
            ),
        )
        .join(
            slip,
            and_(
                slip.company_id == Journal.company_id,
                slip.id == Journal.payroll_slip_id,
            ),
        )
        .where(
            slip.company_id == access.company_id,
            slip.fiscal_year == values.year,
            slip.fiscal_month == values.month,
            slip.branch_id.is_not_distinct_from(values.branch_id),
            revision.document_date <= values.paid_on,
            line.side == "credit",
            line.account_id == sql_uuid(account),
        )
        .order_by(line.account_id, line.detail1_id, line.detail2_id, line.journal_id)
    )
    available: dict[LedgerLeg, int] = defaultdict(int)
    evidence = {}
    for credit, approved_digest in session.execute(query):
        available[LedgerLeg.from_line(credit)] += int(credit.amount_irr)
        evidence[str(credit.journal_id)] = approved_digest
    for leg, amount in _releases(session, access, values, excluding).items():
        available[leg] -= amount
    return available, evidence


def sql_uuid(column):
    from sqlalchemy import Uuid, cast  # noqa: PLC0415

    return cast(column, Uuid)


def _plan(
    session: Session,
    access: CompanyAccess,
    values: RemittanceInput,
    excluding: uuid.UUID | None = None,
) -> tuple[DraftInput, dict[str, object]]:
    from didban.payroll import accruals, personnel  # noqa: PLC0415

    access.require("payroll_remittances", "view")
    access.require("treasury", "view")
    require_branch(session, access, values.branch_id)
    amount = int(personnel.rial(values.amount_irr, "amount_irr", positive=True))
    available, evidence = _capacity(session, access, values, excluding)
    if amount > sum(available.values()) or any(part < 0 for part in available.values()):
        raise InvalidInputError(
            "remittance exceeds the posted unpaid liability", field_name="amount_irr"
        )
    instrument = master_data.require_reference(
        session,
        access,
        record_id=values.instrument_id,
        kind=values.instrument_kind,
        branch_id=values.branch_id,
        field_name="instrument_id",
    )
    role = "cash" if values.instrument_kind == "cash_box" else "bank"
    account, mapping_version = accruals._mappings(session, access, {role})[role]
    if instrument.currency_code != "IRR" or values.instrument_kind not in (
        account.detail1_type,
        account.detail2_type,
    ):
        raise InvalidInputError(
            "select a mapped rial treasury instrument", field_name="instrument_id"
        )
    bank = LedgerLeg(
        account.id,
        instrument.id if account.detail1_type == values.instrument_kind else None,
        instrument.id if account.detail2_type == values.instrument_kind else None,
    )
    remaining = amount
    lines = []
    for leg, capacity in available.items():
        applied = min(remaining, capacity)
        lines.extend(leg.whole_rial_lines(applied, "debit"))
        remaining -= applied
    lines.extend(bank.whole_rial_lines(amount, "credit"))
    operation = {
        "workflow": WORKFLOW,
        "year": values.year,
        "month": values.month,
        "kind": values.kind,
        "amount_irr": money(amount),
        "instrument_id": str(instrument.id),
        "instrument_kind": values.instrument_kind,
        "instrument_mapping": mapping_version,
        "reference": required_text(values.reference, "reference", maximum=120),
        "evidence": required_text(values.evidence, "evidence", maximum=240),
        "accruals": evidence,
    }
    return DraftInput(
        values.paid_on, values.branch_id, "پرداخت بدهی بیمه یا مالیات حقوق", tuple(lines)
    ), operation


def create(
    session: Session,
    access: CompanyAccess,
    values: RemittanceInput,
    request_key: str,
) -> JournalRecord:
    from didban.ledger import journals  # noqa: PLC0415

    access = lock_current_membership(session, access)
    access.require("payroll_remittances", "create")
    access.require("treasury", "create")
    key = required_text(request_key, "idempotency_key", maximum=120)
    lock_month(session, access.company_id, values.year, values.month)
    identity = f"system:payroll-remittance:{digest((access.actor.user_id, key))}"
    saved = session.scalar(
        select(Journal.id).where(
            Journal.company_id == access.company_id,
            Journal.request_key == identity,
        )
    )
    if saved is not None:
        record = journals.journal_detail(session, access, saved)
        if record.revision.operation.get("input_digest") != digest(values):
            raise ConflictError(
                "remittance request identity is in use", field_name="idempotency_key"
            )
        return record
    draft, operation = _plan(session, access, values)
    operation["input_digest"] = digest(values)
    return journals.create_controlled_draft(
        session,
        access,
        request_key=identity,
        draft=draft,
        operation=operation,
        confidential=True,
    )


def lock_effect(session: Session, access: CompanyAccess, operation: dict | None) -> None:
    if not managed(operation):
        return
    access.require("payroll_remittances", "approve")
    access.require("payroll_remittances", "post")
    access.require("treasury", "approve")
    lock_month(session, access.company_id, operation["year"], operation["month"])


def validate_post(session: Session, access: CompanyAccess, record: JournalRecord) -> None:
    operation = record.revision.operation
    values = RemittanceInput(
        operation["year"],
        operation["month"],
        record.revision.branch_id,
        operation["kind"],
        record.revision.document_date,
        operation["instrument_kind"],
        uuid.UUID(operation["instrument_id"]),
        operation["amount_irr"],
        operation["reference"],
        operation["evidence"],
    )
    draft, checked = _plan(session, access, values, excluding=record.id)
    checked["input_digest"] = operation["input_digest"]
    ledger = [(row.side, LedgerLeg.from_line(row), row.amount_irr) for row in record.lines]
    planned = [
        (
            row.side,
            LedgerLeg(
                row.account_id,
                row.detail1_id,
                row.detail2_id,
                row.project_id,
                row.cost_center_id,
                row.sales_channel_id,
            ),
            Decimal(row.amount),
        )
        for row in draft.lines
    ]
    if checked != operation or planned != ledger:
        raise ConflictError("payroll remittance basis changed", field_name="version")


def record_post(session: Session, access: CompanyAccess, record: JournalRecord) -> None:
    if managed(record.revision.operation):
        validate_post(session, access, record)
        record_audit(
            session,
            access,
            event="payroll.remittance_posted",
            detail={"journal_id": str(record.id)},
        )

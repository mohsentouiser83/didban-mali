"""Migrate open invoices with evidence of a posted opening receivable or payable."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Literal
from unicodedata import normalize

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess, record_audit
from didban.company import currencies, master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.fx_rates import service as rates
from didban.ledger import journals
from didban.ledger.journal_inputs import LineInput, digest, line_amount, required_text
from didban.ledger.journal_references import branch_visible
from didban.persistence.currency_rate_models import CurrencyRate
from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.models import ChartAccountRole
from didban.persistence.settlement_models import OpeningInvoice
from didban.trade.orders import lock_current_membership

Direction = Literal["receipt", "payment"]
ROLES = {"receipt": "receivable_trade", "payment": "payable_trade"}


@dataclass(frozen=True)
class InvoiceInput:
    direction: Direction
    counterparty_id: uuid.UUID
    source_journal_id: uuid.UUID
    source_position: int
    invoice_date: date
    due_date: date | None
    reference: str
    amount_irr: str
    evidence: str
    foreign: ForeignBalance | None = None


@dataclass(frozen=True)
class ForeignBalance:
    currency_code: str
    original_amount: Decimal
    rate_effective_date: date
    rate_version: int


def _require_direction(access: CompanyAccess, direction: str) -> None:
    access.require("sales" if direction == "receipt" else "purchasing", "view")


def active(as_of: date | None = None):
    reversal = aliased(Journal)
    query = select(reversal.id).where(
        reversal.company_id == OpeningInvoice.company_id,
        reversal.reverses_id == OpeningInvoice.source_journal_id,
        reversal.posted_at.is_not(None),
    )
    if as_of is not None:
        query = query.join(JournalVersion, (
            (JournalVersion.company_id == reversal.company_id)
            & (JournalVersion.journal_id == reversal.id)
            & (JournalVersion.version == reversal.current_version)
        )).where(JournalVersion.document_date <= as_of)
    return ~query.exists()


def _foreign_evidence(
    session: Session, access: CompanyAccess, material: ForeignBalance, day: date, amount: Decimal,
) -> dict:
    access.require("treasury", "view")
    code = currencies.currency_code(material.currency_code)
    original = material.original_amount
    if code == "IRR" or not original.is_finite() or not 0 < original < Decimal("1e20"):
        raise InvalidInputError("select a positive foreign balance", field_name="original_amount")
    rate = session.get(CurrencyRate, (
        access.company_id, code, material.rate_effective_date, material.rate_version,
    ))
    if rate is None or rate.effective_date > day:
        raise InvalidInputError(
            "select a stored rate applicable at opening", field_name="rate_version",
        )
    confirmed = rates.rate_confirmation(session, rate, day, field_name="rate_version")
    if Fraction(material.original_amount) * Fraction(rate.rate_irr) != amount:
        raise InvalidInputError("the carrying rate must reproduce the opening rial amount",
                                field_name="amount_irr")
    return {
        "currency_code": code, "original_amount": material.original_amount,
        "carrying_rate_irr": rate.rate_irr, "rate_effective_date": rate.effective_date,
        "rate_version": rate.version, "rate_source": rate.source,
        "rate_confirmation_id": confirmed.id if confirmed is not None else None,
    }


def get(session: Session, access: CompanyAccess, invoice_id: uuid.UUID) -> OpeningInvoice:
    access.require("opening_invoices", "view")
    row = session.scalar(
        select(OpeningInvoice).where(
            OpeningInvoice.company_id == access.company_id,
            OpeningInvoice.id == invoice_id,
        )
    )
    if row is None or not branch_visible(access, row.branch_id):
        raise NotFoundError("opening invoice not found")
    _require_direction(access, row.direction)
    return row


def register(session: Session, access: CompanyAccess, values: InvoiceInput) -> OpeningInvoice:
    access = lock_current_membership(session, access)
    access.require("opening_invoices", "create")
    _require_direction(access, values.direction)
    source = journals.lock_opening_source(session, access, values.source_journal_id)
    branch_id = source.revision.branch_id
    recognized_on = source.revision.document_date
    master_data.require_reference(
        session,
        access,
        kind="counterparty",
        record_id=values.counterparty_id,
        field_name="counterparty_id",
        branch_id=branch_id,
    )
    line = next((entry for entry in source.lines if entry.position == values.source_position), None)
    role = session.get(ChartAccountRole, (access.company_id, ROLES[values.direction]))
    side = "debit" if values.direction == "receipt" else "credit"
    if (
        source.revision.currency_code is not None
        or line is None
        or role is None
        or line.account_id != role.account_id
        or line.side != side
        or values.counterparty_id not in (line.detail1_id, line.detail2_id)
    ):
        raise InvalidInputError(
            "select the posted rial opening line for this counterparty",
            field_name="source_position",
        )
    amount = line_amount(LineInput(line.account_id, side, values.amount_irr, "rial"), "amount_irr")
    foreign = (
        _foreign_evidence(session, access, values.foreign, recognized_on, amount)
        if values.foreign is not None else {}
    )
    claimed = session.scalar(
        select(func.coalesce(func.sum(OpeningInvoice.amount_irr), 0)).where(
            OpeningInvoice.company_id == access.company_id,
            OpeningInvoice.source_journal_id == source.id,
            OpeningInvoice.source_position == values.source_position,
        )
    )
    if claimed + amount > line.amount_irr:
        raise InvalidInputError(
            "the opening line cannot cover this invoice", field_name="amount_irr"
        )
    if values.invoice_date > recognized_on:
        raise InvalidInputError("invoice date follows opening", field_name="invoice_date")
    if values.due_date is not None and values.due_date < values.invoice_date:
        raise InvalidInputError("due date precedes the invoice", field_name="due_date")
    reference = required_text(values.reference, "reference", maximum=120)
    key = digest(normalize("NFKC", reference).casefold())
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.opening.invoice:{access.company_id}:{values.counterparty_id}:{key}"},
    )
    if (
        session.scalar(
            select(OpeningInvoice.id).where(
                OpeningInvoice.company_id == access.company_id,
                OpeningInvoice.direction == values.direction,
                OpeningInvoice.counterparty_id == values.counterparty_id,
                OpeningInvoice.reference_key == key,
                active(),
            )
        )
        is not None
    ):
        raise ConflictError(
            "the opening invoice reference is already registered", field_name="reference"
        )
    row = OpeningInvoice(
        id=uuid.uuid4(),
        company_id=access.company_id,
        direction=values.direction,
        counterparty_id=values.counterparty_id,
        branch_id=branch_id,
        source_journal_id=source.id,
        source_version=source.version,
        source_position=values.source_position,
        recognized_on=recognized_on,
        invoice_date=values.invoice_date,
        due_date=values.due_date,
        invoice_reference=reference,
        reference_key=key,
        amount_irr=amount,
        evidence=required_text(values.evidence, "evidence", maximum=240),
        created_by=access.actor.user_id,
        **foreign,
    )
    session.add(row)
    session.flush()
    record_audit(
        session,
        access,
        event="settlement.opening_invoice_registered",
        detail={"invoice_id": str(row.id), "journal_id": str(source.id)},
    )
    return row

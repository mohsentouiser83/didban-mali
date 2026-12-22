"""Posted instrument activity and dispatches still in transit on a selected date."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from typing import Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess
from didban.company import master_data
from didban.errors import NotFoundError
from didban.ledger import ledger_reports
from didban.ledger.journal_inputs import money
from didban.ledger.journal_references import require_branch
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.treasury_models import TreasuryPosting, TreasuryTransfer
from didban.treasury import documents

ReportInstrument = Literal["cash_box", "bank_account", "employee"]


@dataclass(frozen=True)
class InstrumentActivity:
    instrument_id: uuid.UUID
    instrument_kind: ReportInstrument
    currency_code: str | None
    basis: ledger_reports.Basis
    ledger_position: ledger_reports.TrialRow | None
    rows: list[ledger_reports.ActivityRow]


@dataclass(frozen=True)
class OutstandingTransfer:
    id: uuid.UUID
    branch_id: uuid.UUID | None
    source_id: uuid.UUID
    destination_id: uuid.UUID
    reference: str
    dispatch_date: date
    amount_irr: str


@dataclass(frozen=True)
class TransitReport:
    through_date: date
    branch_id: uuid.UUID | None
    total_irr: str
    transfers: tuple[OutstandingTransfer, ...]


def instrument_activity(
    session: Session,
    access: CompanyAccess,
    *,
    kind: ReportInstrument,
    instrument_id: uuid.UUID,
    filters: ledger_reports.Filters,
    offset: int,
    limit: int | None,
) -> InstrumentActivity:
    access.require("cash_activity", "view")
    branch = session.scalar(
        select(MasterDataRecord.branch_id).where(
            MasterDataRecord.company_id == access.company_id,
            MasterDataRecord.id == instrument_id,
            MasterDataRecord.kind == kind,
        )
    )
    if branch is not None and filters.branch_id is not None and filters.branch_id != branch:
        raise NotFoundError("instrument not found in this branch")
    record = master_data.require_reference(
        session,
        access,
        record_id=instrument_id,
        kind=kind,
        field_name="instrument_id",
        branch_id=branch,
        allow_inactive=True,
    )
    role = {"cash_box": "cash", "bank_account": "bank", "employee": "petty_cash"}[kind]
    account = documents._role(session, access, role)
    entries = ledger_reports.activity(
        session,
        access,
        filters,
        account_id=account.id,
        detail_id=instrument_id,
        offset=offset,
        limit=limit,
    )
    balance = ledger_reports.trial_balance(
        session, access, filters, account_id=account.id, detail_id=instrument_id
    )
    return InstrumentActivity(
        instrument_id,
        kind,
        record.currency_code or "IRR",
        entries.basis,
        balance.rows[0] if balance.rows else None,
        entries.rows,
    )


def instruments_activity(
    session: Session, access: CompanyAccess, *, kind: ReportInstrument,
    filters: ledger_reports.Filters,
) -> list[InstrumentActivity]:
    access.require("cash_activity", "view")
    records = master_data.list_records(session, access, kind=kind, branch_id=filters.branch_id)
    return [
        instrument_activity(session, access, kind=kind, instrument_id=record.id,
                            filters=filters, offset=0, limit=None)
        for record in records
    ]


def in_transit(
    session: Session,
    access: CompanyAccess,
    *,
    through_date: date,
    branch_id: uuid.UUID | None,
) -> TransitReport:
    access.require("cash_activity", "view")
    if branch_id is not None:
        require_branch(session, access, branch_id, allow_inactive=True)
    dispatch, receipt = aliased(TreasuryPosting), aliased(TreasuryPosting)
    query = (
        select(TreasuryTransfer, dispatch.posting_date)
        .join(
            dispatch,
            and_(
                dispatch.company_id == TreasuryTransfer.company_id,
                dispatch.transfer_id == TreasuryTransfer.id,
                dispatch.stage == "dispatch",
            ),
        )
        .outerjoin(
            receipt,
            and_(
                receipt.company_id == TreasuryTransfer.company_id,
                receipt.transfer_id == TreasuryTransfer.id,
                receipt.stage == "receipt",
            ),
        )
        .where(
            TreasuryTransfer.company_id == access.company_id,
            dispatch.posting_date <= through_date,
            or_(receipt.posting_date.is_(None), receipt.posting_date > through_date),
        )
        .order_by(dispatch.posting_date, TreasuryTransfer.id)
    )
    if branch_id is not None:
        query = query.where(TreasuryTransfer.branch_id == branch_id)
    if access.branch_scope != "all":
        query = query.where(
            or_(
                TreasuryTransfer.branch_id.is_(None),
                TreasuryTransfer.branch_id.in_(access.branch_ids),
            )
        )
    rows = session.execute(query).all()
    with localcontext() as context:
        context.prec = 65
        total = sum((transfer.amount_irr for transfer, _ in rows), Decimal(0))
    return TransitReport(
        through_date,
        branch_id,
        money(total),
        tuple(
            OutstandingTransfer(
                transfer.id,
                transfer.branch_id,
                transfer.source_id,
                transfer.destination_id,
                transfer.reference,
                dispatched,
                money(transfer.amount_irr),
            )
            for transfer, dispatched in rows
        ),
    )

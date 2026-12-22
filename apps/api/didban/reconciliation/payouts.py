"""Track the bank evidence for posted POS and gateway payouts."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import Numeric, String, and_, cast, func, or_, select, true
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess
from didban.ledger.journal_inputs import money
from didban.ledger.ledger_reports import posted_lines_query
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.reconciliation_models import BankStatementLine, ReconciliationMatch
from didban.persistence.treasury_models import TreasuryDocument, TreasuryPayoutAllocation
from didban.reconciliation.service import active_matches_query, bank_account_scope
from didban.treasury import channels

PayoutStatus = Literal["unmatched", "partial", "matched", "allocation_difference"]


@dataclass(frozen=True)
class PayoutReconciliation:
    payout_id: uuid.UUID
    journal_id: uuid.UUID
    bank_account_id: uuid.UUID
    payout_date: date
    reference: str
    receipt_ids: tuple[uuid.UUID, ...]
    statement_line_ids: tuple[uuid.UUID, ...]
    net_irr: str
    fee_irr: str
    gross_irr: str
    allocated_receipts_irr: str
    matched_irr: str
    unmatched_irr: str
    status: PayoutStatus


@dataclass(frozen=True)
class ChannelReconciliation:
    channel_id: uuid.UUID
    through_date: date
    payouts: tuple[PayoutReconciliation, ...]


def _payout_status(
    net: Decimal, matched: Decimal, allocated: Decimal, gross: Decimal
) -> PayoutStatus:
    if allocated != gross:
        return "allocation_difference"
    if matched == net:
        return "matched"
    return "partial" if matched else "unmatched"


def channel_payouts(
    session: Session,
    access: CompanyAccess,
    *,
    channel_id: uuid.UUID,
    through_date: date,
    offset: int = 0,
    limit: int = 100,
    payout_ids: set[uuid.UUID] | None = None,
) -> ChannelReconciliation:
    access.require("payout_reconciliation", "view")
    access.require("treasury", "view")
    access.require("bank_accounts", "view")
    channels.get(session, access, channel_id)

    payout, statement, matched = TreasuryDocument, BankStatementLine, ReconciliationMatch
    receipt = TreasuryPayoutAllocation
    allocations = (
        select(
            func.coalesce(func.sum(receipt.amount_irr), 0).label("allocated_irr"),
            func.array_agg(receipt.receipt_id).label("receipt_ids"),
        )
        .where(
            receipt.company_id == access.company_id,
            receipt.channel_id == channel_id,
            receipt.document_id == payout.id,
        )
        .correlate(payout)
        .lateral()
    )
    bank_matches = (
        active_matches_query(
            select(
                func.coalesce(func.sum(matched.matched_amount_irr), 0).label("matched_irr"),
                func.array_agg(matched.statement_line_id.distinct()).label("statement_ids"),
            ),
            matched.company_id == access.company_id,
            matched.journal_id == JournalLine.journal_id,
            matched.journal_version == JournalLine.version,
            matched.journal_position == JournalLine.position,
            statement.value_date <= through_date,
            statement.bank_account_id == MasterDataRecord.id,
        )
        .join(
            statement,
            and_(
                statement.company_id == matched.company_id,
                statement.id == matched.statement_line_id,
            ),
        )
        .correlate(JournalLine, MasterDataRecord)
        .lateral()
    )
    reverse, reverse_version = aliased(Journal), aliased(JournalVersion)
    reversed_by_cutoff = (
        select(1)
        .select_from(reverse)
        .join(
            reverse_version,
            and_(
                reverse_version.company_id == reverse.company_id,
                reverse_version.journal_id == reverse.id,
                reverse_version.version == reverse.current_version,
            ),
        )
        .where(
            reverse.company_id == access.company_id,
            reverse.reverses_id == Journal.id,
            reverse.posted_at.is_not(None),
            reverse_version.document_date <= through_date,
        )
        .exists()
    )
    fee = cast(payout.payload["fee_irr"].as_string(), Numeric)
    query = (
        posted_lines_query(
            select(
                payout.id.label("payout_id"),
                Journal.id.label("journal_id"),
                MasterDataRecord.id.label("bank_account_id"),
                payout.document_date,
                payout.reference,
                allocations.c.receipt_ids,
                bank_matches.c.statement_ids,
                JournalLine.amount_irr.label("net_irr"),
                fee.label("fee_irr"),
                (JournalLine.amount_irr + fee).label("gross_irr"),
                allocations.c.allocated_irr,
                bank_matches.c.matched_irr,
                (JournalLine.amount_irr - bank_matches.c.matched_irr).label("unmatched_irr"),
            ),
            access,
            through_date,
        )
        .join(
            payout,
            and_(
                payout.company_id == Journal.company_id, payout.id == Journal.treasury_document_id
            ),
        )
        .join(
            MasterDataRecord,
            and_(
                cast(MasterDataRecord.id, String) == payout.payload["instrument_id"].as_string(),
                or_(
                    JournalLine.detail1_id == MasterDataRecord.id,
                    JournalLine.detail2_id == MasterDataRecord.id,
                ),
            ),
        )
        .join(allocations, true())
        .join(bank_matches, true())
        .where(
            payout.kind == "channel_payout",
            payout.scope_id == channel_id,
            payout.document_date <= through_date,
            ~reversed_by_cutoff,
            JournalLine.position == 1,
            JournalLine.side == "debit",
            *bank_account_scope(access),
        )
        .order_by(payout.document_date, payout.id)
        .offset(offset)
        .limit(limit)
    )
    if payout_ids is not None:
        query = query.where(payout.id.in_(payout_ids))
    return ChannelReconciliation(
        channel_id,
        through_date,
        tuple(
            PayoutReconciliation(
                payout_id=row.payout_id,
                journal_id=row.journal_id,
                bank_account_id=row.bank_account_id,
                payout_date=row.document_date,
                reference=row.reference,
                receipt_ids=tuple(sorted(row.receipt_ids or ())),
                statement_line_ids=tuple(sorted(row.statement_ids or ())),
                net_irr=money(row.net_irr),
                fee_irr=money(row.fee_irr),
                gross_irr=money(row.gross_irr),
                allocated_receipts_irr=money(row.allocated_irr),
                matched_irr=money(row.matched_irr),
                unmatched_irr=money(row.unmatched_irr),
                status=_payout_status(
                    row.net_irr, row.matched_irr, row.allocated_irr, row.gross_irr
                ),
            )
            for row in session.execute(query)
        ),
    )

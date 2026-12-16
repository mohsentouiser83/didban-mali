"""Verify the foreign-currency subledgers before carrying functional balances forward."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import date

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError
from didban.fx_rates import instrument_revaluation, revaluation
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.settlement_models import OpeningInvoice


def review(
    session: Session, access: CompanyAccess, cutoff: date, branch_id: uuid.UUID | None,
) -> dict | None:
    company = access.company_id
    lines = (
        select(JournalLine)
        .join(Journal, and_(
            Journal.company_id == JournalLine.company_id, Journal.id == JournalLine.journal_id,
            Journal.current_version == JournalLine.version,
        ))
        .join(JournalVersion, and_(
            JournalVersion.company_id == Journal.company_id,
            JournalVersion.journal_id == Journal.id,
            JournalVersion.version == Journal.current_version,
        ))
        .where(
            JournalLine.company_id == company, JournalLine.is_replacement.is_(False),
            Journal.posted_at.is_not(None), JournalVersion.document_date <= cutoff,
            JournalVersion.branch_id.is_not_distinct_from(branch_id),
        )
    )
    instrument = MasterDataRecord
    instrument_position = select(instrument.id).where(
        instrument.company_id == company,
        instrument.foreign_currency_code.is_not(None),
        instrument.id.in_((JournalLine.detail1_id, JournalLine.detail2_id)),
    ).correlate(JournalLine).exists()
    opening = OpeningInvoice
    opening_position = select(opening.id).where(
        opening.company_id == company, opening.currency_code.is_not(None),
        opening.source_journal_id == func.coalesce(Journal.reverses_id, Journal.id),
        opening.source_position == JournalLine.position,
        opening.original_amount == JournalLine.amount_currency,
    ).correlate(JournalLine, Journal).exists()
    foreign_financial = lines.where(
        JournalLine.currency_code.is_not(None),
        func.left(JournalLine.account_code, 1).in_(("1", "2", "3", "4")),
    )
    unclassified = foreign_financial.where(~instrument_position, ~opening_position)
    if session.scalar(select(unclassified.exists())):
        raise InvalidInputError(
            "identify foreign monetary balances in their subledgers before closing",
            field_name="fiscal_year",
        )
    activity = lines.where(or_(
        instrument_position,
        JournalLine.currency_code.is_not(None),
        func.coalesce(JournalVersion.operation["source"]["currency_code"].astext, "IRR") != "IRR",
        opening_position,
    ))
    if not session.scalar(select(activity.exists())) and not session.scalar(
        select(select(opening.id).where(
            opening.company_id == company, opening.branch_id.is_not_distinct_from(branch_id),
            opening.currency_code.is_not(None), opening.recognized_on <= cutoff,
        ).exists())
    ):
        return None

    invoices = revaluation.preview(session, access, cutoff, branch_id)
    cash = instrument_revaluation.preview(session, access, cutoff, branch_id)
    if invoices.limitations or cash.limitations or invoices.lines or any(
        position.before_irr != position.after_irr for position in cash.positions
    ):
        raise ConflictError(
            "reconcile and complete the year-end foreign-currency revaluations before closing",
            field_name="fiscal_year",
        )
    return {
        "as_of": cutoff.isoformat(),
        "invoices": [asdict(row) for row in invoices.closing_positions],
        "instruments": [instrument_revaluation.position_evidence(row) for row in cash.positions],
    }

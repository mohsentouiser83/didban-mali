"""Resolve original posted ledger entries and exact pro-rata return amounts."""

from __future__ import annotations

import math
import uuid
from decimal import Decimal
from fractions import Fraction

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from didban.errors import ConflictError
from didban.ledger.journal_inputs import Side
from didban.ledger.journal_legs import LedgerLeg
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.models import ChartAccount


def posted_revision(
    session: Session, company_id: uuid.UUID, journal_id: uuid.UUID
) -> JournalVersion:
    revision = session.scalar(
        select(JournalVersion)
        .join(
            Journal,
            and_(
                Journal.company_id == JournalVersion.company_id,
                Journal.id == JournalVersion.journal_id,
                Journal.current_version == JournalVersion.version,
            ),
        )
        .where(
            Journal.company_id == company_id,
            Journal.id == journal_id,
            Journal.posted_at.is_not(None),
        )
    )
    if revision is None:
        raise ConflictError("original posted journal evidence is unavailable")
    return revision


def original_leg(
    session: Session,
    revision: JournalVersion,
    account_id: str | None,
    side: Side,
) -> LedgerLeg:
    if account_id is None:
        raise ConflictError("original account evidence is unavailable")
    lines = session.scalars(
        select(JournalLine).where(
            JournalLine.company_id == revision.company_id,
            JournalLine.journal_id == revision.journal_id,
            JournalLine.version == revision.version,
            JournalLine.is_replacement.is_(False),
            JournalLine.account_id == uuid.UUID(account_id),
            JournalLine.side == side,
        )
    )
    legs = {LedgerLeg.from_line(line) for line in lines}
    if len(legs) != 1:
        raise ConflictError("original account evidence is ambiguous")
    return legs.pop()


def rounded_share(total: Decimal, source: Decimal, prior: Decimal, quantity: Decimal) -> int:
    rate = Fraction(total) / Fraction(source)
    before = Fraction(prior) * rate
    return math.floor(before + Fraction(quantity) * rate + Fraction(1, 2)) - math.floor(
        before + Fraction(1, 2)
    )


def counterparty_leg(account: ChartAccount, counterparty_id: uuid.UUID) -> LedgerLeg:
    return LedgerLeg(
        account.id,
        counterparty_id if account.detail1_type == "counterparty" else None,
        counterparty_id if account.detail2_type == "counterparty" else None,
    )

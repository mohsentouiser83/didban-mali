"""Dated settlement adjustments whose journals are effective at the cutoff."""

from datetime import date
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import aliased

from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.stage2_models import SettlementAdjustment

WORKFLOW = "settlement_adjustment"


def managed(operation: dict | None) -> bool:
    return operation is not None and operation.get("workflow") == WORKFLOW


def effective(company_id: UUID, cutoff: date | None, *, excluding: UUID | None = None):
    reversal, reversal_version = aliased(Journal), aliased(JournalVersion)
    reversal_at_cutoff = (
        select(reversal.id)
        .join(
            reversal_version,
            and_(
                reversal_version.company_id == reversal.company_id,
                reversal_version.journal_id == reversal.id,
                reversal_version.version == reversal.current_version,
            ),
        )
        .where(
            reversal.company_id == company_id,
            reversal.reverses_id == Journal.id,
            reversal.posted_at.is_not(None),
        )
        .correlate(Journal)
    )
    if cutoff is not None:
        reversal_at_cutoff = reversal_at_cutoff.where(reversal_version.document_date <= cutoff)
    statement = (
        select(JournalVersion.operation)
        .join(
            Journal,
            and_(
                Journal.company_id == JournalVersion.company_id,
                Journal.id == JournalVersion.journal_id,
                Journal.current_version == JournalVersion.version,
            ),
        )
        .join(
            SettlementAdjustment,
            and_(
                SettlementAdjustment.company_id == Journal.company_id,
                SettlementAdjustment.journal_id == Journal.id,
                SettlementAdjustment.status == "posted",
            ),
        )
        .where(
            Journal.company_id == company_id,
            Journal.id != excluding if excluding else True,
            Journal.posted_at.is_not(None),
            ~reversal_at_cutoff.exists(),
            JournalVersion.operation["workflow"].as_string() == WORKFLOW,
        )
    )
    return statement if cutoff is None else statement.where(JournalVersion.document_date <= cutoff)

"""Link scheduled expense recognition to an exact posted prepayment debit."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal, localcontext

from sqlalchemy import Numeric, Select, func, select
from sqlalchemy.orm import Session, aliased

from didban.errors import ConflictError
from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.models import ChartAccountRole

KIND = "prepayment_recognition"
_ROLE = "prepaid_expense"


def recognition(operation: dict | None) -> dict | None:
    if (
        operation
        and operation.get("workflow") == "period_adjustment"
        and operation.get("kind") == KIND
    ):
        return operation
    return None


def _active_releases(company_id: uuid.UUID, source_id: uuid.UUID, day: date) -> Select:
    reversal, revision = aliased(Journal), aliased(JournalVersion)
    operation = JournalVersion.operation
    return (
        select(operation)
        .join(Journal, Journal.id == JournalVersion.journal_id)
        .where(
            JournalVersion.company_id == company_id,
            Journal.company_id == company_id,
            Journal.current_version == JournalVersion.version,
            Journal.posted_at.is_not(None),
            operation["workflow"].astext == "period_adjustment",
            operation["kind"].astext == KIND,
            operation["source_journal_id"].astext == str(source_id),
            ~select(reversal.id)
            .join(revision, revision.journal_id == reversal.id)
            .where(
                revision.company_id == company_id,
                revision.version == reversal.current_version,
                revision.document_date <= day,
                reversal.company_id == company_id,
                reversal.reverses_id == Journal.id,
                reversal.posted_at.is_not(None),
            )
            .exists(),
        )
    )


def has_active_releases(
    session: Session, company_id: uuid.UUID, source_id: uuid.UUID, day: date,
) -> bool:
    return bool(session.scalar(select(_active_releases(company_id, source_id, day).exists())))


def check_capacity(session: Session, source: Journal, operation: dict, day: date) -> None:
    """Check release capacity under the source journal row lock."""
    reversed_source = session.scalar(
        select(Journal.id).where(
            Journal.company_id == source.company_id,
            Journal.reverses_id == source.id,
            Journal.posted_at.is_not(None),
        )
    )
    if (
        source.posted_at is None
        or source.current_version != operation["source_version"]
        or reversed_source
    ):
        raise ConflictError(
            "the prepayment source is no longer effective", field_name="source_journal_id"
        )
    releases = (
        _active_releases(source.company_id, source.id, day)
        .where(
            JournalVersion.operation["source_position"].as_integer()
            == operation["source_position"],
        )
        .subquery()
    )
    material = releases.c.operation
    overlaps, recognized = session.execute(
        select(
            func.coalesce(
                func.bool_or(
                    (material["covered_from"].astext <= operation["covered_through"])
                    & (material["covered_through"].astext >= operation["covered_from"])
                ),
                False,
            ),
            func.coalesce(func.sum(material["recognized_irr"].astext.cast(Numeric)), 0),
        )
    ).one()
    if overlaps:
        raise ConflictError(
            "the prepayment coverage overlaps a posted release", field_name="covered_from"
        )
    with localcontext(prec=45):
        if recognized + Decimal(operation["recognized_irr"]) > Decimal(
            operation["source_amount_irr"]
        ):
            raise ConflictError("recognition exceeds the remaining prepayment", field_name="lines")


def check_mapping(session: Session, company_id: uuid.UUID, operation: dict) -> None:
    role = session.get(ChartAccountRole, (company_id, _ROLE), populate_existing=True)
    if role is None or (str(role.account_id), role.version) != (
        operation["account_id"],
        operation["account_role_version"],
    ):
        raise ConflictError("prepaid expense mapping changed", field_name="version")

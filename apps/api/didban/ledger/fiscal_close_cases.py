"""Track ownership and disposition of open fiscal-close differences."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger import fiscal_carryforward
from didban.ledger.journal_inputs import required_text
from didban.persistence.fiscal_close_models import FiscalCloseCase, FiscalCloseCaseEvent
from didban.persistence.models import Membership, User
from didban.trade.orders import lock_current_membership

Control = Literal[
    "inventory",
    "receivables",
    "payables",
    "bank",
    "cash",
    "checks",
    "notes_receivable",
    "notes_in_collection",
    "notes_payable",
    "payroll",
    "fixed_assets",
    "tax",
    "goods_received_not_invoiced",
    "unbilled_sales",
    "cash_in_transit",
    "pending_corrections",
]
Status = Literal["open", "resolved"]
CaseRecord = tuple[FiscalCloseCase, FiscalCloseCaseEvent]


def _require_access(access: CompanyAccess, action: str) -> None:
    fiscal_carryforward.require_access(access)
    access.require("fiscal_close_cases", action)


def _require_owner(session: Session, access: CompanyAccess, owner: uuid.UUID) -> None:
    member = session.scalar(
        select(Membership.id)
        .join(User, User.id == Membership.user_id)
        .where(
            Membership.company_id == access.company_id,
            Membership.id == owner,
            Membership.is_active.is_(True),
            User.is_active.is_(True),
        )
        .with_for_update(read=True, of=Membership)
    )
    if member is None:
        raise InvalidInputError("assign an active company member", field_name="owner_membership_id")


def _event(
    session: Session,
    access: CompanyAccess,
    case: FiscalCloseCase,
    *,
    version: int,
    owner: uuid.UUID,
    status: Status,
    note: str,
) -> FiscalCloseCaseEvent:
    result = FiscalCloseCaseEvent(
        company_id=access.company_id,
        case_id=case.id,
        version=version,
        owner_membership_id=owner,
        status=status,
        note=note,
        actor_id=access.actor.user_id,
    )
    session.add(result)
    record_audit(
        session,
        access,
        event="fiscal_close_case.reviewed",
        detail={
            "case_id": str(case.id),
            "version": version,
            "status": status,
            "owner_membership_id": str(owner),
        },
    )
    session.flush()
    return result


def create(
    session: Session,
    access: CompanyAccess,
    year: int,
    control: Control,
    *,
    evidence_key: str,
    description: str,
    owner: uuid.UUID,
) -> CaseRecord:
    access = lock_current_membership(session, access)
    _require_access(access, "edit")
    fiscal_carryforward.period_for_year(session, access.company_id, year, shared=True)
    evidence_key = required_text(evidence_key, "evidence_key", maximum=160)
    description = required_text(description, "description")
    key = f"fiscal-close-case:{access.company_id}:{year}:{control}:{evidence_key}"
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))
    row = FiscalCloseCase
    existing = session.scalar(
        select(row).where(
            row.company_id == access.company_id,
            row.fiscal_year == year,
            row.control == control,
            row.evidence_key == evidence_key,
        )
    )
    if existing is not None:
        first = session.get(FiscalCloseCaseEvent, (access.company_id, existing.id, 1))
        if existing.description != description or first.owner_membership_id != owner:
            raise ConflictError("a case already tracks this evidence", field_name="evidence_key")
        return existing, first
    _require_owner(session, access, owner)
    case = row(
        company_id=access.company_id,
        id=uuid.uuid4(),
        fiscal_year=year,
        control=control,
        evidence_key=evidence_key,
        description=description,
        created_by=access.actor.user_id,
    )
    session.add(case)
    session.flush()
    return case, _event(
        session, access, case, version=1, owner=owner, status="open", note=description
    )


def review(
    session: Session,
    access: CompanyAccess,
    case_id: uuid.UUID,
    *,
    version: int,
    owner: uuid.UUID,
    status: Status,
    note: str,
) -> CaseRecord:
    access = lock_current_membership(session, access)
    _require_access(access, "edit")
    case = session.get(FiscalCloseCase, (access.company_id, case_id))
    if case is None:
        raise NotFoundError("fiscal close case not found")
    fiscal_carryforward.period_for_year(session, access.company_id, case.fiscal_year, shared=True)
    # Case records are insert-only. Serialize reviews without a row update privilege.
    key = f"fiscal-close-case-review:{access.company_id}:{case_id}"
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))
    event = FiscalCloseCaseEvent
    latest = session.scalar(
        select(event)
        .where(
            event.company_id == access.company_id,
            event.case_id == case_id,
        )
        .order_by(event.version.desc())
        .limit(1)
    )
    note = required_text(note, "note")
    if version + 1 == latest.version and (owner, status, note) == (
        latest.owner_membership_id,
        latest.status,
        latest.note,
    ):
        return case, latest
    if version != latest.version:
        raise ConflictError("fiscal close case version changed", field_name="version")
    _require_owner(session, access, owner)
    return case, _event(
        session,
        access,
        case,
        version=version + 1,
        owner=owner,
        status=status,
        note=note,
    )


def cases(
    session: Session,
    access: CompanyAccess,
    year: int,
    *,
    offset: int,
    limit: int,
) -> list[CaseRecord]:
    _require_access(access, "view")
    fiscal_carryforward.period_for_year(session, access.company_id, year)
    query = (
        _case_query(access.company_id, year)
        .order_by(
            FiscalCloseCase.created_at.desc(),
            FiscalCloseCase.id,
        )
        .offset(offset)
        .limit(limit)
    )
    return list(session.execute(query).tuples())


def case_snapshot(
    session: Session, access: CompanyAccess, year: int, *, before: datetime | None = None
) -> list[CaseRecord]:
    _require_access(access, "view")
    return list(
        session.execute(
            _case_query(access.company_id, year, before=before).order_by(
                FiscalCloseCase.created_at, FiscalCloseCase.id
            )
        ).tuples()
    )


def _case_query(company_id: uuid.UUID, year: int, *, before: datetime | None = None):
    row, event = FiscalCloseCase, FiscalCloseCaseEvent
    latest = (
        select(event.version)
        .where(event.company_id == row.company_id, event.case_id == row.id)
    )
    if before is not None:
        latest = latest.where(event.created_at < before)
    latest = (
        latest
        .order_by(event.version.desc())
        .limit(1)
        .correlate(row)
        .scalar_subquery()
    )
    return (
        select(row, event)
        .join(event, (event.company_id == row.company_id) & (event.case_id == row.id))
        .where(row.company_id == company_id, row.fiscal_year == year, event.version == latest)
    )


def history(
    session: Session,
    access: CompanyAccess,
    case_id: uuid.UUID,
) -> list[FiscalCloseCaseEvent]:
    _require_access(access, "view")
    if session.get(FiscalCloseCase, (access.company_id, case_id)) is None:
        raise NotFoundError("fiscal close case not found")
    event = FiscalCloseCaseEvent
    return list(
        session.scalars(
            select(event)
            .where(
                event.company_id == access.company_id,
                event.case_id == case_id,
            )
            .order_by(event.version.desc())
        )
    )


def assigned_differences(
    session: Session,
    access: CompanyAccess,
    year: int,
    evidence_keys: set[tuple[Control, str]],
) -> dict[str, CaseRecord]:
    item, event = FiscalCloseCase, FiscalCloseCaseEvent
    latest = (
        select(event.version)
        .where(event.company_id == item.company_id, event.case_id == item.id)
        .order_by(event.version.desc())
        .limit(1)
        .correlate(item)
        .scalar_subquery()
    )
    rows = session.execute(
        select(item, event)
        .join(event, (event.company_id == item.company_id) & (event.case_id == item.id))
        .join(
            Membership,
            (Membership.company_id == item.company_id)
            & (Membership.id == event.owner_membership_id),
        )
        .join(User, User.id == Membership.user_id)
        .where(
            item.company_id == access.company_id,
            item.fiscal_year == year,
            tuple_(item.control, item.evidence_key).in_(evidence_keys),
            event.version == latest,
            event.status == "open",
            Membership.is_active.is_(True),
            User.is_active.is_(True),
        )
        .with_for_update(read=True, of=Membership)
    ).tuples()
    return {case.evidence_key: (case, event) for case, event in rows}

"""Assign follow-up work against server-verified financial sources."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, authorize_user
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger import fiscal_close_cases, journals
from didban.ledger.journal_inputs import digest
from didban.persistence.finance_work_models import FinanceWorkCase, FinanceWorkEvent
from didban.persistence.fiscal_close_models import FiscalCloseCase
from didban.persistence.models import Membership
from didban.reconciliation import inventory
from didban.reconciliation import service as bank
from didban.reporting import explanations
from didban.settlement import service as settlements
from didban.treasury import forecast

Kind = Literal[
    "cash_floor",
    "negative_cash",
    "inventory_difference",
    "bank_difference",
    "journal_draft",
    "close_blocker",
    "collection_due",
    "collection_followup",
    "payment_due",
]
Status = Literal["open", "in_progress", "resolved"]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Kind
    as_of: date | None = None
    source_id: uuid.UUID | None = None


class Evidence(BaseModel):
    source: Source
    expected_irr: str | None
    financial_basis: str
    source_version: str
    branch_scope: list[uuid.UUID] | None
    confidential_scope: bool
    source_path: str
    fiscal_year: int | None = None


@dataclass(frozen=True)
class Event:
    version: int
    owner_membership_id: uuid.UUID
    due_on: date
    status: str
    note: str
    observed_irr: str | None
    difference_irr: str | None
    actor_id: uuid.UUID
    created_at: datetime


@dataclass(frozen=True)
class Case:
    id: uuid.UUID
    evidence: Evidence
    current: Event


def _bank_line(
    session: Session, access: CompanyAccess, source: Source, *, lock: bool = False
) -> bank.LineRecord:
    if source.source_id is None:
        raise InvalidInputError("provide a statement line id", field_name="source_id")
    if lock:
        access.require("reconciliation", "view")
        bank.lock_statement_line(session, access, source.source_id)
    return bank.get(session, access, source.source_id)


_COLLECTION_KINDS = frozenset({"collection_due", "collection_followup"})
_INVOICE_KINDS = _COLLECTION_KINDS | {"payment_due"}


def invoice_balance(
    session: Session, access: CompanyAccess, source: Source, *, lock: bool = False
) -> settlements.InvoiceBalance:
    if source.source_id is None or source.as_of is None:
        raise InvalidInputError("provide a posted invoice id and financial cutoff")
    direction: settlements.Direction = "receipt" if source.kind in _COLLECTION_KINDS else "payment"
    return settlements.invoice_balance(
        session, access, direction, source.source_id, as_of=source.as_of, lock=lock
    )


def _access_source(session: Session, access: CompanyAccess, source: Source) -> None:
    if source.kind in {"cash_floor", "negative_cash"}:
        explanations.authorize(access, "cash")
    elif source.kind == "inventory_difference":
        access.require("reconciliation", "view")
        access.require("inventory", "view")
    elif source.kind == "bank_difference":
        _bank_line(session, access, source)
    elif source.kind in _INVOICE_KINDS:
        invoice_balance(session, access, source)
    elif source.kind == "close_blocker":
        if source.source_id is None:
            raise InvalidInputError("provide a close case id", field_name="source_id")
        fiscal_close_cases.history(session, access, source.source_id)
    elif source.kind == "journal_draft":
        if source.source_id is None:
            raise InvalidInputError("provide a journal id", field_name="source_id")
        journals.journal_detail(session, access, source.source_id)


def _due_evidence(session: Session, access: CompanyAccess, source: Source) -> Evidence:
    balance = invoice_balance(session, access, source, lock=True)
    if source.kind != "collection_followup" and (
        balance.due_date is None or source.as_of is None or balance.due_date > source.as_of
    ):
        raise ConflictError("the posted invoice has no reached due date")
    if Decimal(balance.open_irr) <= 0:
        raise ConflictError("the posted invoice has no remaining balance")
    direction = "receipt" if source.kind in _COLLECTION_KINDS else "payment"
    path = f"/api/companies/{access.company_id}/settlements/{direction}/open-items"
    return Evidence(
        source=source,
        expected_irr=balance.open_irr,
        financial_basis=f"{direction}_invoice_open_balance",
        source_version=digest((source.model_dump(mode="json"), asdict(balance))),
        branch_scope=[balance.branch_id] if balance.branch_id else None,
        confidential_scope=False,
        source_path=f"{path}?as_of={source.as_of}&counterparty_id={balance.counterparty_id}",
    )


def _bank_evidence(session: Session, access: CompanyAccess, source: Source) -> Evidence:
    line = _bank_line(session, access, source, lock=True)
    if source.as_of is not None and source.as_of != line.value_date:
        raise InvalidInputError("use the statement line value date", field_name="as_of")
    if line.status not in bank.OPEN_STATEMENT_STATUSES:
        raise ConflictError("the bank difference is no longer open")
    return Evidence(
        source=source.model_copy(update={"as_of": line.value_date}),
        expected_irr=line.remaining_irr,
        financial_basis="bank_statement_unmatched_amount",
        source_version=digest((line.id, line.status, line.amount_irr, line.matched_irr)),
        branch_scope=[line.branch_id] if line.branch_id else None,
        confidential_scope=False,
        source_path=f"/api/companies/{access.company_id}/reconciliation/bank-lines/{line.id}",
    )


def _evidence(session: Session, access: CompanyAccess, source: Source) -> Evidence:
    prefix = f"/api/companies/{access.company_id}"
    if source.kind in _INVOICE_KINDS:
        return _due_evidence(session, access, source)
    if source.kind == "bank_difference":
        return _bank_evidence(session, access, source)
    _access_source(session, access, source)
    confidential = access.can("payroll", "view")
    scope = None if access.branch_scope == "all" else sorted(access.branch_ids)
    as_of = source.as_of
    if source.kind in {"cash_floor", "negative_cash", "inventory_difference"} and as_of is None:
        raise InvalidInputError("provide a dated financial cutoff", field_name="as_of")
    if source.kind in {"cash_floor", "negative_cash"} and as_of is not None:
        result = forecast.forecast(session, access, as_of=as_of)
        alert = (
            result.baseline.first_floor_shortfall
            if source.kind == "cash_floor"
            else result.baseline.first_negative_cash
        )
        if alert is None:
            raise NotFoundError("verified cash alert not found")
        return Evidence(
            source=source,
            expected_irr=alert.amount_irr,
            financial_basis=source.kind,
            source_version=digest(
                (result.policy_version, alert.day, alert.amount_irr, result.floor.version)
            ),
            branch_scope=scope,
            confidential_scope=confidential,
            source_path=f"{prefix}/liquidity/forecast?as_of={as_of}",
        )
    if source.kind == "inventory_difference" and as_of is not None:
        result = inventory.inventory_reconciliation(session, access, through_date=as_of, limit=1)
        if not result.discrepancy_count:
            raise NotFoundError("inventory difference not found")
        return Evidence(
            source=source,
            expected_irr=result.difference_irr,
            financial_basis="stock_less_ledger",
            source_version=digest(
                (
                    result.policy_version,
                    result.stock_irr,
                    result.ledger_irr,
                    result.discrepancy_count,
                )
            ),
            branch_scope=scope,
            confidential_scope=confidential,
            source_path=f"{prefix}/reconciliation/inventory-ledger?through_date={as_of}",
        )
    if source.kind == "journal_draft" and source.source_id is not None:
        record = journals.journal_detail(session, access, source.source_id)
        if record.journal.posted_at is not None or record.journal.kind == "template":
            raise ConflictError("a posted journal or template is ineligible for draft follow-up")
        return Evidence(
            source=source,
            expected_irr=journals.totals(record.lines)[0],
            financial_basis="draft_debits",
            source_version=record.revision.digest,
            confidential_scope=record.revision.is_confidential,
            branch_scope=[record.revision.branch_id] if record.revision.branch_id else None,
            source_path=f"{prefix}/journals/{source.source_id}/versions/{record.revision.version}",
        )
    if source.source_id is None:
        raise InvalidInputError("provide an evidenced work source", field_name="source_id")
    history = fiscal_close_cases.history(session, access, source.source_id)
    if not history or history[0].status != "open":
        raise ConflictError("the close blocker must be open")
    close_case = session.get(FiscalCloseCase, (access.company_id, source.source_id))
    return Evidence(
        source=source,
        expected_irr=None,
        financial_basis="close_case",
        source_version=str(history[0].version),
        branch_scope=None,
        confidential_scope=True,
        source_path=f"{prefix}/periods/close-cases/{source.source_id}/history",
        fiscal_year=close_case.fiscal_year if close_case else None,
    )


def _authorize_evidence(session: Session, access: CompanyAccess, evidence: Evidence) -> None:
    access.require("finance_work_cases", "view")
    if access.branch_scope != "all" and (
        evidence.branch_scope is None or not access.branch_ids.issuperset(evidence.branch_scope)
    ):
        raise PermissionDeniedError("work evidence is outside your branch scope")
    if evidence.confidential_scope:
        access.require("payroll", "view")
    _access_source(session, access, evidence.source)


def _owner(
    session: Session,
    access: CompanyAccess,
    membership_id: uuid.UUID,
    evidence: Evidence,
) -> None:
    candidate = session.get(Membership, membership_id)
    if candidate is None or candidate.company_id != access.company_id or not candidate.is_active:
        raise InvalidInputError("assign an active company member", field_name="owner_membership_id")
    try:
        member = authorize_user(
            session,
            user_id=candidate.user_id,
            company_id=access.company_id,
            module="finance_work_cases",
            action="view",
        )
        _authorize_evidence(session, member, evidence)
    except (NotFoundError, PermissionDeniedError) as exc:
        raise InvalidInputError(
            "the owner requires access to the case evidence", field_name="owner_membership_id"
        ) from exc


def _event(row: FinanceWorkEvent, evidence: Evidence) -> Event:
    observed = str(int(row.observed_irr)) if row.observed_irr is not None else None
    expected = evidence.expected_irr
    difference = (
        str(int(observed) - int(expected))
        if observed is not None and expected is not None
        else None
    )
    return Event(
        row.version,
        row.owner_membership_id,
        row.due_on,
        row.status,
        row.note,
        observed,
        difference,
        row.actor_id,
        row.created_at,
    )


def _events(session: Session, row: FinanceWorkCase) -> list[FinanceWorkEvent]:
    return list(
        session.scalars(
            select(FinanceWorkEvent)
            .where(
                FinanceWorkEvent.company_id == row.company_id,
                FinanceWorkEvent.case_id == row.id,
            )
            .order_by(FinanceWorkEvent.version.desc())
        )
    )


def _find(
    session: Session, access: CompanyAccess, case_id: uuid.UUID
) -> tuple[FinanceWorkCase, Evidence]:
    row = session.get(FinanceWorkCase, (access.company_id, case_id))
    if row is None:
        raise NotFoundError("finance work case not found")
    evidence = Evidence.model_validate(row.evidence)
    _authorize_evidence(session, access, evidence)
    return row, evidence


def detail(session: Session, access: CompanyAccess, case_id: uuid.UUID) -> Case:
    row, evidence = _find(session, access, case_id)
    return Case(row.id, evidence, _event(_events(session, row)[0], evidence))


def history(session: Session, access: CompanyAccess, case_id: uuid.UUID) -> list[Event]:
    row, evidence = _find(session, access, case_id)
    return [_event(event, evidence) for event in _events(session, row)]


def list_cases(
    session: Session,
    access: CompanyAccess,
    *,
    limit: int,
    offset: int,
    pending_for_member: bool = False,
    status: Status | None = None,
    kind: Kind | None = None,
) -> list[Case]:
    access.require("finance_work_cases", "view")
    if pending_for_member and access.membership_id is None:
        return []
    query = (
        select(FinanceWorkCase)
        .where(FinanceWorkCase.company_id == access.company_id)
        .order_by(
            FinanceWorkCase.created_at.desc(),
            FinanceWorkCase.id,
        )
    )
    visible = []
    for row in session.scalars(query):
        evidence = Evidence.model_validate(row.evidence)
        try:
            _authorize_evidence(session, access, evidence)
        except (NotFoundError, PermissionDeniedError):
            continue
        event = _events(session, row)[0]
        if status is not None and event.status != status:
            continue
        if kind is not None and evidence.source.kind != kind:
            continue
        if pending_for_member and (
            event.owner_membership_id != access.membership_id or event.status == "resolved"
        ):
            continue
        visible.append(Case(row.id, evidence, _event(event, evidence)))
        if len(visible) >= offset + limit:
            break
    return visible[offset:]


def _lock(session: Session, key: str) -> None:
    session.execute(
        select(text("pg_advisory_xact_lock(hashtextextended(:key, 0))")).params(key=key)
    )


def preview(session: Session, access: CompanyAccess, source: Source) -> Evidence:
    access.require("finance_work_cases", "create")
    return _evidence(session, access, source)


def create(
    session: Session,
    access: CompanyAccess,
    *,
    request_key: str,
    source: Source,
    owner_membership_id: uuid.UUID,
    due_on: date,
    note: str,
    reviewed_source_version: str | None = None,
) -> Case:
    access.require("finance_work_cases", "create")
    _lock(session, f"finance-work:{access.company_id}:{access.actor.user_id}:{request_key}")
    values = (source.model_dump(mode="json"), owner_membership_id, due_on, note)
    token = digest(
        (*values, reviewed_source_version) if reviewed_source_version is not None else values
    )
    prior = session.scalar(
        select(FinanceWorkCase).where(
            FinanceWorkCase.company_id == access.company_id,
            FinanceWorkCase.created_by == access.actor.user_id,
            FinanceWorkCase.request_key == request_key,
        )
    )
    if prior:
        if prior.request_digest != token:
            raise ConflictError("work case request key is already in use", field_name="request_key")
        row, evidence = _find(session, access, prior.id)
        return Case(row.id, evidence, _event(_events(session, row)[0], evidence))
    evidence = _evidence(session, access, source)
    if reviewed_source_version is not None and evidence.source_version != reviewed_source_version:
        raise ConflictError(
            "review the current work evidence", field_name="reviewed_source_version"
        )
    _owner(session, access, owner_membership_id, evidence)
    row = FinanceWorkCase(
        company_id=access.company_id,
        id=uuid.uuid4(),
        request_key=request_key,
        request_digest=token,
        evidence=evidence.model_dump(mode="json"),
        created_by=access.actor.user_id,
    )
    session.add(row)
    session.flush()
    event = FinanceWorkEvent(
        company_id=access.company_id,
        case_id=row.id,
        version=1,
        status="open",
        owner_membership_id=owner_membership_id,
        due_on=due_on,
        note=note,
        actor_id=access.actor.user_id,
    )
    session.add(event)
    session.flush()
    return Case(row.id, evidence, _event(event, evidence))


def update(
    session: Session,
    access: CompanyAccess,
    case_id: uuid.UUID,
    *,
    version: int,
    owner_membership_id: uuid.UUID,
    due_on: date,
    status: Status,
    note: str,
    observed_irr: Decimal | None,
) -> Case:
    access.require("finance_work_cases", "edit")
    _lock(session, f"finance-work:{access.company_id}:{case_id}")
    row, evidence = _find(session, access, case_id)
    current = _events(session, row)[0]
    if current.version != version:
        raise ConflictError("review the current work case", field_name="version")
    if observed_irr is not None and (status != "resolved" or evidence.expected_irr is None):
        raise InvalidInputError(
            "an observed amount needs a resolved case and the same financial basis",
            field_name="observed_irr",
        )
    _owner(session, access, owner_membership_id, evidence)
    if evidence.source.kind == "bank_difference" and status == "resolved":
        line = _bank_line(session, access, evidence.source, lock=True)
        recorded = Decimal(line.remaining_irr)
        if observed_irr is not None and observed_irr != recorded:
            raise InvalidInputError(
                "observed amount differs from the bank statement balance",
                field_name="observed_irr",
            )
        observed_irr = recorded
    event = FinanceWorkEvent(
        company_id=access.company_id,
        case_id=row.id,
        version=version + 1,
        owner_membership_id=owner_membership_id,
        due_on=due_on,
        status=status,
        note=note,
        observed_irr=observed_irr,
        actor_id=access.actor.user_id,
    )
    session.add(event)
    session.flush()
    return Case(row.id, evidence, _event(event, evidence))

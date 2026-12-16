"""HTTP entry points for bank statement intake and ledger reconciliation."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Header, Path, Query, status
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.reconciliation import counterparties, inventory, payouts, reports, service

router = APIRouter(
    prefix="/api/companies/{company_id}/reconciliation", tags=["reconciliation"]
)

WholeRial = Annotated[str, Field(strict=True, pattern=r"^-?[0-9]{1,26}$")]
PositiveRial = Annotated[str, Field(strict=True, pattern=r"^[0-9]{1,26}$")]
ExternalId = Annotated[
    str,
    StringConstraints(
        strict=True, strip_whitespace=True, min_length=1, max_length=service.MAX_REFERENCE
    ),
]
Description = Annotated[
    str,
    StringConstraints(
        strict=True, strip_whitespace=True, min_length=1, max_length=service.MAX_DESCRIPTION
    ),
]
Note = Annotated[
    str,
    StringConstraints(
        strict=True, strip_whitespace=True, min_length=1, max_length=service.MAX_NOTE
    ),
]
RequestKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=service.MAX_REQUEST_KEY)
]


def _require_iso_date(value: object) -> date:
    if isinstance(value, str):
        parsed = date.fromisoformat(value)
        if value == parsed.isoformat():
            return parsed
    raise ValueError("use an ISO date in YYYY-MM-DD format")


ISODate = Annotated[date, BeforeValidator(_require_iso_date)]


class CreateStatementLineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bank_account_id: uuid.UUID
    value_date: ISODate
    amount_irr: WholeRial
    external_id: ExternalId
    description: Description

    def values(self) -> service.StatementInput:
        return service.StatementInput(
            bank_account_id=self.bank_account_id,
            value_date=self.value_date,
            amount_irr=self.amount_irr,
            external_id=self.external_id,
            description=self.description,
        )


class CreateMatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    journal_id: uuid.UUID
    journal_version: int = Field(strict=True, ge=1)
    journal_position: int = Field(strict=True, ge=1)
    amount_irr: PositiveRial
    note: Note | None = None

    def values(self) -> service.MatchInput:
        return service.MatchInput(
            journal_id=self.journal_id,
            journal_version=self.journal_version,
            journal_position=self.journal_position,
            amount_irr=self.amount_irr,
            note=self.note,
        )


class CreateExplanationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Note

    def values(self) -> service.ExplanationInput:
        return service.ExplanationInput(reason=self.reason)


class ReverseMatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Note


class MatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int
    journal_id: uuid.UUID
    journal_version: int
    journal_position: int
    matched_amount_irr: str
    note: str | None


class ReversedMatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    match: MatchOut
    reason: str
    reversed_by: uuid.UUID
    reversed_at: datetime


class StatementLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bank_account_id: uuid.UUID
    branch_id: uuid.UUID | None
    value_date: date
    amount_irr: str
    external_id: str
    description: str
    source_workbook_id: uuid.UUID | None
    source_workbook_version: int | None
    source_row: int | None
    status: service.Status
    matched_irr: str
    remaining_irr: str
    matches: list[MatchOut]
    reversed_matches: list[ReversedMatchOut]
    explanation: str | None
    explained_at: datetime | None
    created_at: datetime


@router.get("/bank-lines", response_model=list[StatementLineOut])
def list_bank_lines(
    company_id: uuid.UUID,
    actor: CurrentActor,
    bank_account_id: Annotated[uuid.UUID | None, Query()] = None,
    line_status: Annotated[service.Status | None, Query(alias="status")] = None,
    through_value_date: Annotated[ISODate | None, Query()] = None,
) -> list[StatementLineOut]:
    with company_scope(actor, company_id) as (session, access):
        records = service.list_lines(
            session,
            access,
            bank_account_id=bank_account_id,
            status=line_status,
            through_value_date=through_value_date,
        )
        return [StatementLineOut.model_validate(record) for record in records]


@router.post(
    "/bank-lines", response_model=StatementLineOut, status_code=status.HTTP_201_CREATED
)
def create_bank_line(
    company_id: uuid.UUID,
    body: CreateStatementLineRequest,
    request_key: RequestKey,
    actor: CurrentActor,
) -> StatementLineOut:
    with company_scope(actor, company_id) as (session, access):
        record = service.create(session, access, request_key=request_key, values=body.values())
        return StatementLineOut.model_validate(record)


# Declared before the line routes so the literal path is not read as an id.
@router.get("/open-items", response_model=list[StatementLineOut])
def list_open_items(
    company_id: uuid.UUID,
    actor: CurrentActor,
    bank_account_id: Annotated[uuid.UUID, Query()],
    through_value_date: Annotated[ISODate | None, Query()] = None,
) -> list[StatementLineOut]:
    with company_scope(actor, company_id) as (session, access):
        records = service.open_items(
            session, access, bank_account_id=bank_account_id, through_value_date=through_value_date
        )
        return [StatementLineOut.model_validate(record) for record in records]


@router.get("/bank-account-status", response_model=reports.BankAccountStatusReport)
def get_bank_account_status(
    company_id: uuid.UUID,
    actor: CurrentActor,
    through_value_date: Annotated[ISODate, Query()],
    bank_account_id: Annotated[uuid.UUID | None, Query()] = None,
) -> reports.BankAccountStatusReport:
    """Show current statement review for recorded lines through the selected bank value date."""
    with company_scope(actor, company_id) as (session, access):
        return reports.bank_account_status(
            session, access, through_value_date=through_value_date, bank_account_id=bank_account_id
        )


@router.get("/inventory-ledger", response_model=inventory.InventoryReconciliation)
def get_inventory_reconciliation(
    company_id: uuid.UUID,
    actor: CurrentActor,
    through_date: Annotated[ISODate, Query()],
    branch_id: Annotated[uuid.UUID | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> inventory.InventoryReconciliation:
    """Compare owned stock at cost with the inventory control accounts through a date."""
    with company_scope(actor, company_id) as (session, access):
        return inventory.inventory_reconciliation(
            session, access, through_date=through_date, branch_id=branch_id,
            offset=offset, limit=limit,
        )


@router.get(
    "/counterparty-ledger/{direction}", response_model=counterparties.CounterpartyReconciliation
)
def get_counterparty_reconciliation(
    company_id: uuid.UUID,
    direction: counterparties.Direction,
    actor: CurrentActor,
    through_date: Annotated[ISODate, Query()],
    branch_id: Annotated[uuid.UUID | None, Query()] = None,
    counterparty_id: Annotated[uuid.UUID | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> counterparties.CounterpartyReconciliation:
    """Compare invoice balances and their posted reductions with trade control accounts."""
    with company_scope(actor, company_id) as (session, access):
        return counterparties.counterparty_reconciliation(
            session, access, direction=direction, through_date=through_date, branch_id=branch_id,
            counterparty_id=counterparty_id, offset=offset, limit=limit,
        )


@router.get("/channels/{channel_id}/payouts", response_model=payouts.ChannelReconciliation)
def get_channel_payouts(
    company_id: uuid.UUID,
    channel_id: uuid.UUID,
    actor: CurrentActor,
    through_date: Annotated[ISODate, Query()],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> payouts.ChannelReconciliation:
    """Show payouts through a date with current matches to bank value dates through that date."""
    with company_scope(actor, company_id) as (session, access):
        return payouts.channel_payouts(
            session, access, channel_id=channel_id, through_date=through_date,
            offset=offset, limit=limit,
        )


@router.get("/bank-lines/{line_id}", response_model=StatementLineOut)
def get_bank_line(
    company_id: uuid.UUID, line_id: uuid.UUID, actor: CurrentActor
) -> StatementLineOut:
    with company_scope(actor, company_id) as (session, access):
        return StatementLineOut.model_validate(service.get(session, access, line_id))


@router.get("/bank-lines/{line_id}/suggestions", response_model=service.MatchSuggestions)
def suggest_matches(
    company_id: uuid.UUID,
    line_id: uuid.UUID,
    actor: CurrentActor,
    window_days: Annotated[int, Query(ge=0, le=service.MAX_SUGGESTION_WINDOW)] = (
        service.DEFAULT_SUGGESTION_WINDOW
    ),
) -> service.MatchSuggestions:
    with company_scope(actor, company_id) as (session, access):
        return service.suggest_matches(session, access, line_id, window_days=window_days)


@router.post("/bank-lines/{line_id}/matches", response_model=StatementLineOut)
def match_bank_line(
    company_id: uuid.UUID,
    line_id: uuid.UUID,
    body: CreateMatchRequest,
    actor: CurrentActor,
) -> StatementLineOut:
    with company_scope(actor, company_id) as (session, access):
        record = service.match(session, access, line_id=line_id, values=body.values())
        return StatementLineOut.model_validate(record)


@router.post(
    "/bank-lines/{line_id}/matches/{match_position}/reverse", response_model=StatementLineOut
)
def reverse_bank_match(
    company_id: uuid.UUID,
    line_id: uuid.UUID,
    match_position: Annotated[int, Path(ge=1)],
    body: ReverseMatchRequest,
    actor: CurrentActor,
) -> StatementLineOut:
    with company_scope(actor, company_id) as (session, access):
        record = service.reverse_match(
            session, access, line_id=line_id, match_position=match_position, reason=body.reason
        )
        return StatementLineOut.model_validate(record)


@router.post("/bank-lines/{line_id}/explanation", response_model=StatementLineOut)
def explain_bank_line(
    company_id: uuid.UUID,
    line_id: uuid.UUID,
    body: CreateExplanationRequest,
    actor: CurrentActor,
) -> StatementLineOut:
    with company_scope(actor, company_id) as (session, access):
        record = service.explain(session, access, line_id=line_id, values=body.values())
        return StatementLineOut.model_validate(record)


ROUTERS: tuple[APIRouter, ...] = (router,)

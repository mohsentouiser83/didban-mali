"""HTTP entry points for customer receipts, supplier payments, and open items."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, status
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from didban.errors import NotFoundError
from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest
from didban.http.security import CurrentActor
from didban.ledger.journal_inputs import Side
from didban.settlement import service

router = APIRouter(
    prefix="/api/companies/{company_id}/settlements/{direction}",
    tags=["settlements"],
)

Direction = Literal["receipt", "payment"]
WholeRial = Annotated[str, Field(strict=True, pattern=service.VALUE_PATTERN)]
Version = Annotated[int, Field(strict=True, ge=1)]
Reference = Annotated[
    str,
    StringConstraints(
        strict=True, strip_whitespace=True, min_length=1, max_length=service.MAX_REFERENCE
    ),
]
Evidence = Annotated[
    str,
    StringConstraints(
        strict=True,
        strip_whitespace=True,
        min_length=1,
        max_length=service.MAX_EVIDENCE_LENGTH,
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


class CreateSettlementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    settlement_date: ISODate
    branch_id: uuid.UUID | None = None
    counterparty_id: uuid.UUID
    instrument_kind: service.InstrumentKind
    instrument_id: uuid.UUID
    amount_irr: WholeRial
    reference: Reference

    def values(self, direction: Direction) -> service.SettlementInput:
        return service.SettlementInput(
            direction=direction,
            settlement_date=self.settlement_date,
            branch_id=self.branch_id,
            counterparty_id=self.counterparty_id,
            instrument_kind=self.instrument_kind,
            instrument_id=self.instrument_id,
            amount_irr=self.amount_irr,
            reference=self.reference,
        )


class AllocationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_id: uuid.UUID
    amount_irr: WholeRial


class PrepareSettlementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version | None
    evidence: Evidence
    allocations: list[AllocationRequest] = Field(max_length=service.MAX_ALLOCATIONS)

    def review(self) -> service.PreparationInput:
        return service.PreparationInput(
            version=self.version,
            evidence=self.evidence,
            allocations=tuple(
                service.AllocationInput(item.invoice_id, item.amount_irr)
                for item in self.allocations
            ),
        )


class PostSettlementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version
    digest: Digest


class AllocationOut(BaseModel):
    invoice_id: uuid.UUID
    invoice_reference: str
    invoice_date: date
    due_date: date | None
    invoice_irr: str
    open_before_irr: str
    amount_irr: str


class EntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    account_code: str
    account_title: str
    side: Side
    amount_irr: str


class SettlementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    direction: Direction
    settlement_date: date
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID
    counterparty_name: str
    instrument_kind: service.InstrumentKind
    instrument_id: uuid.UUID
    instrument_name: str
    amount_irr: str
    reference: str
    status: service.SettlementStatus
    journal_id: uuid.UUID | None
    journal_number: str | None
    version: int | None
    digest: str | None
    evidence: str | None
    allocated_irr: str | None
    advance_irr: str | None
    allocations: list[AllocationOut]
    entries: list[EntryOut]
    posted_at: datetime | None
    created_at: datetime


class OpenItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    invoice_id: uuid.UUID
    order_id: uuid.UUID
    counterparty_id: uuid.UUID
    counterparty_name: str
    invoice_reference: str
    invoice_date: date
    due_date: date | None
    amount_irr: str
    settled_irr: str
    open_irr: str
    days_overdue: int | None
    aging_bucket: str


def _matching(record: service.SettlementRecord, direction: Direction) -> SettlementOut:
    if record.direction != direction:
        raise NotFoundError("settlement not found")
    return SettlementOut.model_validate(record)


@router.get("", response_model=list[SettlementOut])
def list_settlements(
    company_id: uuid.UUID, direction: Direction, actor: CurrentActor
) -> list[SettlementOut]:
    with company_scope(actor, company_id) as (session, access):
        records = service.list_settlements(session, access, direction=direction)
        return [SettlementOut.model_validate(record) for record in records]


@router.post("", response_model=SettlementOut, status_code=status.HTTP_201_CREATED)
def create_settlement(
    company_id: uuid.UUID,
    direction: Direction,
    body: CreateSettlementRequest,
    request_key: RequestKey,
    actor: CurrentActor,
) -> SettlementOut:
    with company_scope(actor, company_id) as (session, access):
        record = service.create(
            session, access, request_key=request_key, values=body.values(direction)
        )
        return SettlementOut.model_validate(record)


# Declared before the settlement routes so the literal path is not read as an id.
@router.get("/open-items", response_model=list[OpenItemOut])
def list_open_items(
    company_id: uuid.UUID,
    direction: Direction,
    actor: CurrentActor,
    as_of: Annotated[date, Query()],
    counterparty_id: Annotated[uuid.UUID | None, Query()] = None,
) -> list[OpenItemOut]:
    with company_scope(actor, company_id) as (session, access):
        items = service.open_items(
            session, access, direction=direction, as_of=as_of, counterparty_id=counterparty_id
        )
        return [OpenItemOut.model_validate(item) for item in items]


@router.get("/{settlement_id}", response_model=SettlementOut)
def get_settlement(
    company_id: uuid.UUID, direction: Direction, settlement_id: uuid.UUID, actor: CurrentActor
) -> SettlementOut:
    with company_scope(actor, company_id) as (session, access):
        return _matching(service.get(session, access, settlement_id), direction)


@router.put("/{settlement_id}/posting", response_model=SettlementOut)
def prepare_settlement(
    company_id: uuid.UUID,
    direction: Direction,
    settlement_id: uuid.UUID,
    body: PrepareSettlementRequest,
    actor: CurrentActor,
) -> SettlementOut:
    with company_scope(actor, company_id) as (session, access):
        _matching(service.get(session, access, settlement_id), direction)
        record = service.prepare(
            session, access, settlement_id=settlement_id, review=body.review()
        )
        return SettlementOut.model_validate(record)


@router.post("/{settlement_id}/posting/post", response_model=SettlementOut)
def post_settlement(
    company_id: uuid.UUID,
    direction: Direction,
    settlement_id: uuid.UUID,
    body: PostSettlementRequest,
    actor: CurrentActor,
) -> SettlementOut:
    with company_scope(actor, company_id) as (session, access):
        _matching(service.get(session, access, settlement_id), direction)
        record = service.post(
            session,
            access,
            settlement_id=settlement_id,
            version=body.version,
            approved_digest=body.digest,
        )
        return SettlementOut.model_validate(record)


ROUTERS: tuple[APIRouter, ...] = (router,)

"""HTTP entry points for customer receipts, supplier payments, and open items."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, status
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from didban.errors import NotFoundError
from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest, JournalOut, journal_out
from didban.http.security import CurrentActor
from didban.ledger.journal_inputs import Side
from didban.settlement import advance_applications, service

router = APIRouter(
    prefix="/api/companies/{company_id}/settlements/{direction}",
    tags=["settlements"],
)
advance_router = APIRouter(
    prefix="/api/companies/{company_id}/settlements/{direction}/{settlement_id}/advance-applications",
    tags=["advance applications"],
)

Direction = Literal["receipt", "payment"]
WholeRial = Annotated[str, Field(strict=True, pattern=service.VALUE_PATTERN)]
FxAmount = Annotated[str, Field(strict=True, pattern=service.FX_VALUE_PATTERN)]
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
    purchase_order_id: uuid.UUID | None = None
    sales_order_id: uuid.UUID | None = None
    instrument_kind: service.InstrumentKind
    instrument_id: uuid.UUID
    amount_irr: WholeRial
    currency_code: Annotated[str | None, Field(default=None, pattern=r"^[A-Za-z]{3}$")]
    original_amount: FxAmount | None = None
    settlement_rate_effective_date: ISODate | None = None
    settlement_rate_version: Version | None = None
    settlement_rate_irr: FxAmount | None = None
    settlement_rate_source: str | None = Field(default=None, max_length=120)
    reference: Reference

    def values(self, direction: Direction) -> service.SettlementInput:
        return service.SettlementInput(
            direction=direction,
            settlement_date=self.settlement_date,
            branch_id=self.branch_id,
            counterparty_id=self.counterparty_id,
            purchase_order_id=self.purchase_order_id,
            sales_order_id=self.sales_order_id,
            instrument_kind=self.instrument_kind,
            instrument_id=self.instrument_id,
            amount_irr=self.amount_irr,
            reference=self.reference,
            currency_code=self.currency_code,
            original_amount=self.original_amount,
            settlement_rate_effective_date=self.settlement_rate_effective_date,
            settlement_rate_version=self.settlement_rate_version,
            settlement_rate_irr=self.settlement_rate_irr,
            settlement_rate_source=self.settlement_rate_source,
        )


class AllocationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_id: uuid.UUID
    amount_irr: WholeRial = Field(description="The invoice carrying amount to clear in IRR.")
    original_amount: FxAmount | None = Field(
        default=None, description="The allocated amount in the invoice's foreign currency."
    )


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
                service.AllocationInput(item.invoice_id, item.amount_irr, item.original_amount)
                for item in self.allocations
            ),
        )


class PostSettlementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version
    digest: Digest


class PrepareSettlementReversalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_date: ISODate
    reason: Evidence


class AllocationOut(BaseModel):
    invoice_id: uuid.UUID
    invoice_reference: str
    invoice_date: date
    due_date: date | None
    invoice_irr: str
    open_before_irr: str
    amount_irr: str
    original_amount: str | None = None
    carrying_rate_irr: str | None = None
    settlement_rate_irr: str | None = None
    exchange_difference_irr: str | None = Field(
        default=None, description="Positive for an exchange gain and negative for an exchange loss."
    )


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
    purchase_order_id: uuid.UUID | None
    sales_order_id: uuid.UUID | None
    instrument_kind: service.InstrumentKind
    instrument_id: uuid.UUID
    instrument_name: str
    amount_irr: str
    currency_code: str | None
    original_amount: str | None
    settlement_rate_effective_date: date | None
    settlement_rate_version: int | None
    settlement_rate_irr: str | None
    settlement_rate_source: str | None
    rate_confirmed_by: uuid.UUID | None
    rate_confirmed_at: datetime | None
    reference: str
    status: service.SettlementStatus
    journal_id: uuid.UUID | None
    journal_number: str | None
    reversal_id: uuid.UUID | None
    version: int | None
    digest: str | None
    evidence: str | None
    allocated_irr: str | None = Field(description="Total carrying amount cleared in IRR.")
    advance_irr: str | None
    remaining_advance_irr: str | None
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
    credited_irr: str
    open_irr: str
    currency_code: str | None
    original_amount: str | None
    open_original_amount: str | None
    carrying_rate_irr: str | None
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


@router.post("/{settlement_id}/reversals", status_code=status.HTTP_201_CREATED)
def prepare_settlement_reversal(
    company_id: uuid.UUID,
    direction: Direction,
    settlement_id: uuid.UUID,
    body: PrepareSettlementReversalRequest,
    request_key: RequestKey,
    actor: CurrentActor,
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(
            service.prepare_reversal(
                session,
                access,
                direction=direction,
                settlement_id=settlement_id,
                document_date=body.document_date,
                reason=body.reason,
                request_key=request_key,
            )
        )


@router.get("/{settlement_id}/reversals/{reversal_id}")
def get_settlement_reversal(
    company_id: uuid.UUID,
    direction: Direction,
    settlement_id: uuid.UUID,
    reversal_id: uuid.UUID,
    actor: CurrentActor,
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(
            service.get_reversal(
                session,
                access,
                direction=direction,
                settlement_id=settlement_id,
                reversal_id=reversal_id,
            )
        )


@router.post("/{settlement_id}/reversals/{reversal_id}/post")
def post_settlement_reversal(
    company_id: uuid.UUID,
    direction: Direction,
    settlement_id: uuid.UUID,
    reversal_id: uuid.UUID,
    body: PostSettlementRequest,
    actor: CurrentActor,
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(
            service.post_reversal(
                session,
                access,
                direction=direction,
                settlement_id=settlement_id,
                reversal_id=reversal_id,
                version=body.version,
                approved_digest=body.digest,
            )
        )


class CreateAdvanceApplicationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_id: uuid.UUID
    document_date: ISODate
    amount_irr: WholeRial
    evidence: Evidence


class AdvanceApplicationOut(BaseModel):
    id: uuid.UUID
    settlement_id: uuid.UUID
    invoice_id: uuid.UUID
    document_date: date
    amount_irr: str
    evidence: str
    journal: JournalOut

    @classmethod
    def from_record(cls, record: advance_applications.ApplicationRecord) -> AdvanceApplicationOut:
        row = record.source
        return cls(
            id=row.id,
            settlement_id=row.settlement_id,
            invoice_id=row.invoice_id,
            document_date=row.document_date,
            amount_irr=str(row.amount_irr),
            evidence=row.evidence,
            journal=journal_out(record.journal),
        )


@advance_router.post("", status_code=status.HTTP_201_CREATED)
def create_advance_application(
    company_id: uuid.UUID,
    direction: Direction,
    settlement_id: uuid.UUID,
    body: CreateAdvanceApplicationRequest,
    request_key: RequestKey,
    actor: CurrentActor,
) -> AdvanceApplicationOut:
    with company_scope(actor, company_id) as (session, access):
        record = advance_applications.create(
            session,
            access,
            direction=direction,
            settlement_id=settlement_id,
            request_key=request_key,
            value=advance_applications.ApplicationInput(**body.model_dump()),
        )
        return AdvanceApplicationOut.from_record(record)


@advance_router.get("")
def list_advance_applications(
    company_id: uuid.UUID,
    direction: Direction,
    settlement_id: uuid.UUID,
    actor: CurrentActor,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AdvanceApplicationOut]:
    with company_scope(actor, company_id) as (session, access):
        records = advance_applications.list_applications(
            session,
            access,
            direction=direction,
            settlement_id=settlement_id,
            limit=limit,
            offset=offset,
        )
        return [AdvanceApplicationOut.from_record(record) for record in records]


@advance_router.get("/{application_id}")
def get_advance_application(
    company_id: uuid.UUID,
    direction: Direction,
    settlement_id: uuid.UUID,
    application_id: uuid.UUID,
    actor: CurrentActor,
) -> AdvanceApplicationOut:
    with company_scope(actor, company_id) as (session, access):
        record = advance_applications.get(
            session,
            access,
            direction=direction,
            settlement_id=settlement_id,
            application_id=application_id,
        )
        return AdvanceApplicationOut.from_record(record)


@advance_router.post("/{application_id}/post")
def post_advance_application(
    company_id: uuid.UUID,
    direction: Direction,
    settlement_id: uuid.UUID,
    application_id: uuid.UUID,
    body: PostSettlementRequest,
    actor: CurrentActor,
) -> AdvanceApplicationOut:
    with company_scope(actor, company_id) as (session, access):
        record = advance_applications.post(
            session,
            access,
            direction=direction,
            settlement_id=settlement_id,
            application_id=application_id,
            version=body.version,
            approved_digest=body.digest,
        )
        return AdvanceApplicationOut.from_record(record)


ROUTERS: tuple[APIRouter, ...] = (router, advance_router)

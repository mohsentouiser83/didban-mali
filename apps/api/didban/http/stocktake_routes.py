"""HTTP entry points for the warehouse count and its exact-version confirmation."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest
from didban.http.security import CurrentActor
from didban.http.trade_order_routes import ISODate
from didban.inventory import stocktake_shortages, stocktakes
from didban.ledger import journals

router = APIRouter(
    prefix="/api/companies/{company_id}/stage2/stocktakes", tags=["inventory stocktake"]
)
RequestKey = Annotated[str | None, Header(alias="Idempotency-Key", min_length=1, max_length=120)]
Quantity = Annotated[Decimal, Field(ge=0, lt=stocktakes.MAX_QUANTITY, decimal_places=6)]


class CountLineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    counted_quantity: Quantity
    expected_quantity: Quantity | None = None
    lot_id: uuid.UUID | None = None
    stock_state: stocktakes.CountState = "available"
    reason: str | None = Field(default=None, max_length=500)


class CountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    count_date: ISODate
    reference: str = Field(min_length=1, max_length=120)
    lines: list[CountLineRequest] = Field(min_length=1, max_length=stocktakes.MAX_LINES)

    def count(self) -> stocktakes.CountInput:
        return stocktakes.CountInput(
            warehouse_id=self.warehouse_id,
            branch_id=self.branch_id,
            count_date=self.count_date,
            reference=self.reference,
            lines=tuple(stocktakes.CountLine(**line.model_dump()) for line in self.lines),
        )


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=1)


Version = Annotated[int, Field(strict=True, ge=1)]


class SurplusInputRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    position: int = Field(strict=True, ge=1)
    value_irr: Decimal = Field(gt=0, lt=10**24, decimal_places=0)
    evidence: str = Field(min_length=1, max_length=500)


class PrepareShortageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count_version: Version
    journal_version: Version | None
    expense_account_id: uuid.UUID | None = None
    expense_detail1_id: uuid.UUID | None = None
    expense_detail2_id: uuid.UUID | None = None
    income_account_id: uuid.UUID | None = None
    surpluses: list[SurplusInputRequest] = Field(
        default_factory=list, max_length=stocktakes.MAX_LINES
    )


class PostShortageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count_version: Version
    version: Version
    digest: Digest


class CountLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int
    item_id: uuid.UUID
    lot_id: uuid.UUID | None
    stock_state: stocktakes.CountState
    expected_quantity: Decimal
    counted_quantity: Decimal
    difference_quantity: Decimal
    cutoff_posting_sequence: int | None
    reason: str | None


class CountOut(BaseModel):
    number: str | None = None
    id: uuid.UUID
    company_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None
    count_date: date
    reference: str
    status: stocktakes.CountStatus
    version: int
    ledger_based: bool
    created_by: uuid.UUID
    created_at: datetime
    posted_by: uuid.UUID | None
    posted_at: datetime | None
    lines: list[CountLineOut]


class VarianceLayerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    layer_id: uuid.UUID
    quantity: Decimal
    value_irr: Decimal
    source_line_id: uuid.UUID
    journal_id: uuid.UUID | None


class VarianceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int
    difference_quantity: Decimal
    valuation_status: Literal["fifo", "needs_evidence", "unavailable"]
    value_irr: Decimal | None
    layers: list[VarianceLayerOut]
    limitation: str | None


class ShortageLineOut(BaseModel):
    line_id: uuid.UUID
    position: int
    quantity: Decimal
    value_irr: Decimal
    reason: str | None


class SurplusLineOut(ShortageLineOut):
    evidence: str
    inventory_account_id: uuid.UUID


class ShortagePostingOut(BaseModel):
    stocktake_id: uuid.UUID
    count_version: int
    journal_id: uuid.UUID
    journal_number: str | None
    version: int
    digest: str
    status: Literal["draft", "posted"]
    expense_account_id: uuid.UUID | None
    expense_detail1_id: uuid.UUID | None
    expense_detail2_id: uuid.UUID | None
    value_irr: Decimal
    shortages: list[ShortageLineOut]
    income_account_id: uuid.UUID | None = None
    surplus_value_irr: Decimal = Decimal(0)
    surpluses: list[SurplusLineOut] = Field(default_factory=list)


def _shortage_out(record: journals.JournalRecord) -> ShortagePostingOut:
    return ShortagePostingOut.model_validate(
        {
            **(record.revision.operation or {}),
            "journal_id": record.id,
            "journal_number": record.journal.number,
            "version": record.version,
            "digest": record.digest,
            "status": "posted" if record.journal.posted_at is not None else "draft",
        }
    )


def _count_out(record: stocktakes.CountRecord) -> CountOut:
    header = record.stocktake
    return CountOut(
        id=header.id,
        number=record.number,
        company_id=header.company_id,
        warehouse_id=header.warehouse_id,
        branch_id=header.branch_id,
        count_date=header.count_date,
        reference=header.reference,
        status=record.status,
        version=header.version,
        ledger_based=header.ledger_based,
        created_by=header.created_by,
        created_at=header.created_at,
        posted_by=header.posted_by,
        posted_at=header.posted_at,
        lines=[CountLineOut.model_validate(line) for line in record.lines],
    )


@router.get("", response_model=list[CountOut])
def list_stocktakes(
    company_id: uuid.UUID,
    actor: CurrentActor,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[CountOut]:
    with company_scope(actor, company_id) as (session, access):
        return [_count_out(row) for row in stocktakes.list_counts(session, access, limit, offset)]


@router.post("", response_model=CountOut)
def create_stocktake(
    company_id: uuid.UUID, body: CountRequest, actor: CurrentActor, request_key: RequestKey = None
) -> CountOut:
    with company_scope(actor, company_id) as (session, access):
        count = stocktakes.create(session, access, count=body.count(), request_key=request_key)
        return _count_out(count)


@router.get("/{stocktake_id}", response_model=CountOut)
def stocktake_detail(
    company_id: uuid.UUID, stocktake_id: uuid.UUID, actor: CurrentActor
) -> CountOut:
    with company_scope(actor, company_id) as (session, access):
        return _count_out(stocktakes.get(session, access, stocktake_id))


@router.get("/{stocktake_id}/variances", response_model=list[VarianceOut])
def stocktake_variances(
    company_id: uuid.UUID, stocktake_id: uuid.UUID, actor: CurrentActor
) -> list[VarianceOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            VarianceOut.model_validate(row)
            for row in stocktakes.preview_variances(session, access, stocktake_id)
        ]


@router.post("/{stocktake_id}/post", response_model=CountOut)
def confirm_stocktake(
    company_id: uuid.UUID, stocktake_id: uuid.UUID, body: ConfirmRequest, actor: CurrentActor
) -> CountOut:
    with company_scope(actor, company_id) as (session, access):
        return _count_out(
            stocktakes.confirm(session, access, stocktake_id=stocktake_id, version=body.version)
        )


@router.get("/{stocktake_id}/posting", response_model=ShortagePostingOut)
def shortage_posting_detail(
    company_id: uuid.UUID, stocktake_id: uuid.UUID, actor: CurrentActor
) -> ShortagePostingOut:
    with company_scope(actor, company_id) as (session, access):
        return _shortage_out(stocktake_shortages.detail(session, access, stocktake_id))


@router.put("/{stocktake_id}/posting", response_model=ShortagePostingOut)
def prepare_shortage(
    company_id: uuid.UUID,
    stocktake_id: uuid.UUID,
    body: PrepareShortageRequest,
    actor: CurrentActor,
) -> ShortagePostingOut:
    with company_scope(actor, company_id) as (session, access):
        return _shortage_out(
            stocktake_shortages.prepare(
                session,
                access,
                stocktake_id=stocktake_id,
                count_version=body.count_version,
                journal_version=body.journal_version,
                expense=stocktake_shortages.ExpenseInput(
                    body.expense_account_id, body.expense_detail1_id, body.expense_detail2_id
                ),
                income_account_id=body.income_account_id,
                surplus_inputs=tuple(
                    stocktake_shortages.SurplusInput(**row.model_dump()) for row in body.surpluses
                ),
            )
        )


@router.post("/{stocktake_id}/posting/post", response_model=ShortagePostingOut)
def post_shortage(
    company_id: uuid.UUID,
    stocktake_id: uuid.UUID,
    body: PostShortageRequest,
    actor: CurrentActor,
) -> ShortagePostingOut:
    with company_scope(actor, company_id) as (session, access):
        return _shortage_out(
            stocktake_shortages.post(
                session,
                access,
                stocktake_id=stocktake_id,
                count_version=body.count_version,
                version=body.version,
                approved_digest=body.digest,
            )
        )

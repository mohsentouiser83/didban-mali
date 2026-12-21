"""HTTP contracts for D38 purchase-cost documents."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest
from didban.http.security import CurrentActor
from didban.inventory import purchase_costs

router = APIRouter(
    prefix="/api/companies/{company_id}/inventory/purchase-costs",
    tags=["purchase costs"],
)

Basis = Literal["value", "quantity", "weight"]
WholeRial = Annotated[str, Field(strict=True, pattern=purchase_costs.VALUE_PATTERN)]
Reference = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=120)
]
Evidence = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=240)
]
RequestKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=120)]
Version = Annotated[int, Field(strict=True, ge=1)]


def _date(value: object) -> date:
    if isinstance(value, str):
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    raise ValueError("use an ISO date in YYYY-MM-DD format")


class CreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cost_date: date
    branch_id: uuid.UUID | None = None
    counterparty_id: uuid.UUID | None = None
    source_document_id: uuid.UUID | None = None
    basis: Basis = "value"
    amount_irr: WholeRial
    reference: Reference

    def values(self, request_key: str) -> purchase_costs.CostInput:
        return purchase_costs.CostInput(
            cost_date=self.cost_date,
            branch_id=self.branch_id,
            counterparty_id=self.counterparty_id,
            basis=self.basis,
            amount_irr=self.amount_irr,
            reference=self.reference,
            request_key=request_key,
            source_document_id=self.source_document_id,
        )


class LineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    receipt_line_id: uuid.UUID


class PrepareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version | None
    evidence: Evidence
    lines: list[LineRequest] = Field(min_length=1, max_length=100)

    def review(self) -> purchase_costs.PreparationInput:
        return purchase_costs.PreparationInput(
            version=self.version,
            evidence=self.evidence,
            lines=tuple(purchase_costs.CostLineInput(line.receipt_line_id) for line in self.lines),
        )


class PostRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version
    digest: Digest


class CostLineOut(BaseModel):
    receipt_line_id: uuid.UUID
    layer_id: uuid.UUID
    basis_amount: str
    allocated_irr: str
    remaining_share_irr: str
    consumed_share_irr: str


class CostOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cost_date: date
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID | None
    basis: Basis
    amount_irr: str
    reference: str
    status: Literal["unprepared", "draft", "posted"]
    journal_id: uuid.UUID | None
    journal_number: str | None
    version: int | None
    digest: str | None
    evidence: str | None
    lines: list[dict[str, str]]
    posted_at: datetime | None
    created_at: datetime
    source_document_id: uuid.UUID | None = None


@router.get("", response_model=list[CostOut])
def list_costs(
    company_id: uuid.UUID, actor: CurrentActor,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    source_document_id: uuid.UUID | None = None,
) -> list[CostOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = purchase_costs.list_costs(session, access, limit, offset, source_document_id)
        return [CostOut.model_validate(row) for row in rows]


@router.post("", response_model=CostOut, status_code=status.HTTP_201_CREATED)
def create_cost(
    company_id: uuid.UUID,
    body: CreateRequest,
    request_key: RequestKey,
    actor: CurrentActor,
) -> CostOut:
    with company_scope(actor, company_id) as (session, access):
        return CostOut.model_validate(
            purchase_costs.create(session, access, values=body.values(request_key))
        )


@router.get("/{cost_id}", response_model=CostOut)
def get_cost(company_id: uuid.UUID, cost_id: uuid.UUID, actor: CurrentActor) -> CostOut:
    with company_scope(actor, company_id) as (session, access):
        return CostOut.model_validate(purchase_costs.get(session, access, cost_id))


@router.put("/{cost_id}/posting", response_model=CostOut)
def prepare_cost(
    company_id: uuid.UUID,
    cost_id: uuid.UUID,
    body: PrepareRequest,
    actor: CurrentActor,
) -> CostOut:
    with company_scope(actor, company_id) as (session, access):
        return CostOut.model_validate(
            purchase_costs.prepare(session, access, cost_id=cost_id, review=body.review())
        )


@router.post("/{cost_id}/posting/post", response_model=CostOut)
def post_cost(
    company_id: uuid.UUID,
    cost_id: uuid.UUID,
    body: PostRequest,
    actor: CurrentActor,
) -> CostOut:
    with company_scope(actor, company_id) as (session, access):
        return CostOut.model_validate(
            purchase_costs.post(
                session,
                access,
                cost_id=cost_id,
                version=body.version,
                approved_digest=body.digest,
            )
        )


ROUTERS: tuple[APIRouter, ...] = (router,)

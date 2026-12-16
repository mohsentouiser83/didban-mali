"""HTTP routes for D20 effective-dated exchange rates."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Path
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from didban.fx_rates import service
from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor

router = APIRouter(prefix="/api/companies/{company_id}/fx-rates", tags=["foreign currency"])
CurrencyCode = Annotated[str, Path(pattern=r"^[a-zA-Z]{3}$")]
Text = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=500)
]


class RateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    effective_date: date
    rate_irr: Decimal = Field(gt=0, max_digits=30, decimal_places=10)
    source: Annotated[
        str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=120)
    ]
    source_evidence: Text
    reason: Text | None = None


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_date: date
    rate_effective_date: date | None = None
    rate_version: int | None = Field(default=None, ge=1)
    rate_irr: Decimal | None = Field(default=None, gt=0, max_digits=30, decimal_places=10)
    source: Annotated[
        str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=120)
    ]
    evidence: Text
    reason: Text


class RateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    currency_code: str
    effective_date: date
    version: int
    rate_irr: str
    source: str
    source_evidence: str
    is_manual: bool
    reason: str | None
    created_by: uuid.UUID
    created_at: datetime


class ProposalOut(BaseModel):
    currency_code: str
    target_date: date
    proposed_effective_date: date | None
    proposed_version: int | None
    proposed_rate_irr: str | None
    proposed_source: str | None
    needs_confirmation: bool


@router.get("/{currency_code}/proposal", response_model=ProposalOut)
def propose_rate(
    company_id: uuid.UUID, currency_code: CurrencyCode, target_date: date, actor: CurrentActor
) -> ProposalOut:
    with company_scope(actor, company_id) as (session, access):
        proposal = service.proposal(
            session, access, currency_code=currency_code, target_date=target_date
        )
        return ProposalOut.model_validate(proposal.__dict__)


@router.post("/{currency_code}/confirm", response_model=RateOut)
def confirm_rate(
    company_id: uuid.UUID, currency_code: CurrencyCode, body: ConfirmRequest, actor: CurrentActor
) -> RateOut:
    with company_scope(actor, company_id) as (session, access):
        row = service.confirm(session, access, currency_code=currency_code, **body.model_dump())
        return RateOut.model_validate(row)


@router.get("/{currency_code}", response_model=list[RateOut])
def list_rates(
    company_id: uuid.UUID, currency_code: CurrencyCode, actor: CurrentActor
) -> list[RateOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            RateOut.model_validate(row)
            for row in service.list_rates(session, access, currency_code=currency_code)
        ]


@router.post("/{currency_code}", response_model=RateOut, status_code=201)
def create_rate(
    company_id: uuid.UUID, currency_code: CurrencyCode, body: RateRequest, actor: CurrentActor
) -> RateOut:
    with company_scope(actor, company_id) as (session, access):
        row = service.create(
            session,
            access,
            currency_code=currency_code,
            values=service.RateInput(**body.model_dump()),
        )
        return RateOut.model_validate(row)


ROUTERS: tuple[APIRouter, ...] = (router,)

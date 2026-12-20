"""HTTP routes for D20 effective-dated exchange rates."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Path
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from didban.errors import NotFoundError
from didban.fx_rates import instrument_revaluation, revaluation, service
from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest, JournalOut, journal_out
from didban.http.security import CurrentActor
from didban.ledger import journals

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


class PrepareRevaluationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    as_of: date
    branch_id: uuid.UUID | None = None
    digest: Digest


class RevaluationDraftOut(BaseModel):
    journal: JournalOut
    basis_digest: str
    invoices: list[revaluation.RevaluationLine]


def _revaluation_out(record: journals.JournalRecord) -> RevaluationDraftOut:
    operation = record.revision.operation
    if not revaluation.managed(operation):
        raise NotFoundError("foreign invoice revaluation journal not found")
    return RevaluationDraftOut(
        journal=journal_out(record), basis_digest=operation["basis_digest"],
        invoices=operation["lines"],
    )


@router.get("/revaluation/invoices")
def preview_invoice_revaluation(
    company_id: uuid.UUID, as_of: date, actor: CurrentActor, branch_id: uuid.UUID | None = None,
) -> revaluation.Preview:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return revaluation.preview(session, access, as_of, branch_id)


@router.post("/revaluation/invoices", status_code=201)
def prepare_invoice_revaluation(
    company_id: uuid.UUID, body: PrepareRevaluationRequest, actor: CurrentActor,
) -> RevaluationDraftOut:
    with company_scope(actor, company_id) as (session, access):
        return _revaluation_out(revaluation.prepare(
            session, access, body.as_of, body.branch_id, body.digest,
        ))


@router.get("/revaluation/invoices/{journal_id}")
def get_invoice_revaluation(
    company_id: uuid.UUID, journal_id: uuid.UUID, actor: CurrentActor,
) -> RevaluationDraftOut:
    with company_scope(actor, company_id) as (session, access):
        access.require("treasury", "view")
        access.require("settlements", "view")
        return _revaluation_out(journals.journal_detail(session, access, journal_id))


class InstrumentRevaluationDraftOut(BaseModel):
    journal: JournalOut
    basis_digest: str
    positions: list[instrument_revaluation.Position]


@router.get("/revaluation/instruments")
def preview_instrument_revaluation(
    company_id: uuid.UUID, as_of: date, actor: CurrentActor, branch_id: uuid.UUID | None = None,
) -> instrument_revaluation.Preview:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return instrument_revaluation.preview(session, access, as_of, branch_id)


@router.post("/revaluation/instruments", status_code=201)
def prepare_instrument_revaluation(
    company_id: uuid.UUID, body: PrepareRevaluationRequest, actor: CurrentActor,
) -> InstrumentRevaluationDraftOut:
    with company_scope(actor, company_id) as (session, access):
        record = instrument_revaluation.prepare(
            session, access, body.as_of, body.branch_id, body.digest,
        )
        return InstrumentRevaluationDraftOut(
            journal=journal_out(record), basis_digest=record.revision.operation["basis_digest"],
            positions=record.revision.operation["positions"],
        )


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


@router.get("", response_model=list[RateOut])
def list_all_rates(company_id: uuid.UUID, actor: CurrentActor) -> list[RateOut]:
    with company_scope(actor, company_id) as (session, access):
        return [RateOut.model_validate(row) for row in service.list_rates(session, access)]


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

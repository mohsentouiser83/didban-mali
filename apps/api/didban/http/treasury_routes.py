"""HTTP entry points for transfers between own cash boxes and bank accounts (D39)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, status
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest
from didban.http.security import CurrentActor
from didban.ledger.journal_inputs import Side
from didban.treasury import service

router = APIRouter(
    prefix="/api/companies/{company_id}/treasury-transfers",
    tags=["treasury"],
)

Stage = Literal["dispatch", "receipt"]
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


class CreateTransferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transfer_date: ISODate
    branch_id: uuid.UUID | None = None
    source_kind: service.InstrumentKind
    source_id: uuid.UUID
    destination_kind: service.InstrumentKind
    destination_id: uuid.UUID
    amount_irr: WholeRial
    bank_fee_irr: WholeRial | None = None
    reference: Reference
    replaces_transfer_id: uuid.UUID | None = None

    def values(self) -> service.TransferInput:
        return service.TransferInput(
            transfer_date=self.transfer_date,
            branch_id=self.branch_id,
            source_kind=self.source_kind,
            source_id=self.source_id,
            destination_kind=self.destination_kind,
            destination_id=self.destination_id,
            amount_irr=self.amount_irr,
            bank_fee_irr=self.bank_fee_irr,
            reference=self.reference,
            replaces_transfer_id=self.replaces_transfer_id,
        )


class PrepareStageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version | None
    evidence: Evidence
    stage_date: ISODate | None = None

    def review(self) -> service.PreparationInput:
        return service.PreparationInput(
            version=self.version, evidence=self.evidence, stage_date=self.stage_date
        )


class PostStageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version
    digest: Digest


class PrepareReversalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_date: ISODate
    reason: Evidence


class PostReversalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dispatch: PostStageRequest
    receipt: PostStageRequest


class EntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    account_code: str
    account_title: str
    side: Side
    amount_irr: str


class StageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    stage: Stage
    status: Literal["draft", "posted"]
    stage_date: date
    journal_id: uuid.UUID
    journal_number: str | None
    version: int
    digest: str
    evidence: str
    entries: list[EntryOut]
    posted_at: datetime | None


class TransferOut(BaseModel):
    number: str | None = None
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    transfer_date: date
    branch_id: uuid.UUID | None
    source_kind: service.InstrumentKind
    source_id: uuid.UUID
    source_name: str
    destination_kind: service.InstrumentKind
    destination_id: uuid.UUID
    destination_name: str
    amount_irr: str
    bank_fee_irr: str | None
    bank_fee_document_id: uuid.UUID | None
    reference: str
    status: service.TransferStatus
    dispatch: StageOut | None
    receipt: StageOut | None
    replaces_transfer_id: uuid.UUID | None
    posted_reversal_id: uuid.UUID | None
    created_at: datetime


class ReversalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    transfer_id: uuid.UUID
    document_date: date
    reason: str
    dispatch_reversal: StageOut
    receipt_reversal: StageOut


@router.get("", response_model=list[TransferOut])
def list_transfers(company_id: uuid.UUID, actor: CurrentActor) -> list[TransferOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            TransferOut.model_validate(record) for record in service.list_transfers(session, access)
        ]


@router.post("", response_model=TransferOut, status_code=status.HTTP_201_CREATED)
def create_transfer(
    company_id: uuid.UUID,
    body: CreateTransferRequest,
    request_key: RequestKey,
    actor: CurrentActor,
) -> TransferOut:
    with company_scope(actor, company_id) as (session, access):
        record = service.create(session, access, request_key=request_key, values=body.values())
        return TransferOut.model_validate(record)


@router.get("/{transfer_id}", response_model=TransferOut)
def get_transfer(company_id: uuid.UUID, transfer_id: uuid.UUID, actor: CurrentActor) -> TransferOut:
    with company_scope(actor, company_id) as (session, access):
        return TransferOut.model_validate(service.get(session, access, transfer_id))


@router.put("/{transfer_id}/{stage}", response_model=TransferOut)
def prepare_stage(
    company_id: uuid.UUID,
    transfer_id: uuid.UUID,
    stage: Stage,
    body: PrepareStageRequest,
    actor: CurrentActor,
) -> TransferOut:
    with company_scope(actor, company_id) as (session, access):
        record = service.prepare(
            session, access, transfer_id=transfer_id, stage=stage, review=body.review()
        )
        return TransferOut.model_validate(record)


@router.post("/{transfer_id}/{stage}/post", response_model=TransferOut)
def post_stage(
    company_id: uuid.UUID,
    transfer_id: uuid.UUID,
    stage: Stage,
    body: PostStageRequest,
    actor: CurrentActor,
) -> TransferOut:
    with company_scope(actor, company_id) as (session, access):
        record = service.post(
            session,
            access,
            transfer_id=transfer_id,
            stage=stage,
            version=body.version,
            approved_digest=body.digest,
        )
        return TransferOut.model_validate(record)


@router.get("/{transfer_id}/reversals", response_model=list[ReversalOut])
def list_reversals(
    company_id: uuid.UUID, transfer_id: uuid.UUID, actor: CurrentActor
) -> list[ReversalOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            ReversalOut.model_validate(record)
            for record in service.list_reversals(session, access, transfer_id)
        ]


@router.post("/{transfer_id}/reversals", response_model=ReversalOut, status_code=201)
def prepare_reversal(
    company_id: uuid.UUID,
    transfer_id: uuid.UUID,
    body: PrepareReversalRequest,
    request_key: RequestKey,
    actor: CurrentActor,
) -> ReversalOut:
    with company_scope(actor, company_id) as (session, access):
        return ReversalOut.model_validate(
            service.prepare_reversal(
                session, access, transfer_id=transfer_id, request_key=request_key,
                document_date=body.document_date, reason=body.reason,
            )
        )


@router.get("/{transfer_id}/reversals/{reversal_id}", response_model=ReversalOut)
def get_reversal(
    company_id: uuid.UUID, transfer_id: uuid.UUID, reversal_id: uuid.UUID, actor: CurrentActor
) -> ReversalOut:
    with company_scope(actor, company_id) as (session, access):
        return ReversalOut.model_validate(
            service.get_reversal(session, access, transfer_id, reversal_id)
        )


@router.post("/{transfer_id}/reversals/{reversal_id}/post", response_model=ReversalOut)
def post_reversal(
    company_id: uuid.UUID,
    transfer_id: uuid.UUID,
    reversal_id: uuid.UUID,
    body: PostReversalRequest,
    actor: CurrentActor,
) -> ReversalOut:
    with company_scope(actor, company_id) as (session, access):
        return ReversalOut.model_validate(
            service.post_reversal(
                session,
                access,
                transfer_id=transfer_id,
                reversal_id=reversal_id,
                dispatch=service.ReversalApproval(body.dispatch.version, body.dispatch.digest),
                receipt=service.ReversalApproval(body.receipt.version, body.receipt.digest),
            )
        )


ROUTERS: tuple[APIRouter, ...] = (router,)

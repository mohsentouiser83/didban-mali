"""Specialized treasury documents and payment channel registrations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.http.treasury_routes import (
    Evidence,
    ISODate,
    PostStageRequest,
    PrepareReversalRequest,
    Reference,
    RequestKey,
    Version,
    WholeRial,
)
from didban.ledger.ledger_reports import Filters
from didban.treasury import channels, documents, reports, service

router = APIRouter(prefix="/api/companies/{company_id}/treasury", tags=["treasury"])


class DocumentFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_date: ISODate
    branch_id: uuid.UUID | None = None
    reference: Reference
    evidence: Evidence
    amount_irr: WholeRial


class CashCount(DocumentFields):
    kind: Literal["cash_count"]
    scope_id: uuid.UUID = Field(description="Cash box identifier")


class BankFee(DocumentFields):
    kind: Literal["bank_fee"]
    scope_id: uuid.UUID = Field(description="Bank account identifier")


class PettyMovement(DocumentFields):
    kind: Literal["petty_funding", "petty_return"]
    scope_id: uuid.UUID = Field(description="Petty cash custodian identifier")
    instrument_id: uuid.UUID
    instrument_kind: service.InstrumentKind


class PettyExpense(DocumentFields):
    kind: Literal["petty_expense"]
    scope_id: uuid.UUID = Field(description="Petty cash custodian identifier")
    counter_account_id: uuid.UUID


class ChannelPayout(DocumentFields):
    kind: Literal["channel_payout"]
    scope_id: uuid.UUID = Field(description="Payment channel identifier")
    instrument_id: uuid.UUID = Field(description="Bank account receiving the net payout")
    fee_irr: WholeRial
    allocations: dict[uuid.UUID, WholeRial] = Field(min_length=1, max_length=200)


class ChannelShortage(DocumentFields):
    kind: Literal["channel_shortage"]
    scope_id: uuid.UUID
    counter_account_id: uuid.UUID
    allocations: dict[uuid.UUID, WholeRial] = Field(min_length=1, max_length=200)


class ChannelOverage(DocumentFields):
    kind: Literal["channel_overage"]
    scope_id: uuid.UUID
    instrument_id: uuid.UUID
    counter_account_id: uuid.UUID


class CheckBankStage(DocumentFields):
    kind: Literal["check_presentment", "check_clearance"]
    scope_id: uuid.UUID = Field(description="Check identifier")
    instrument_id: uuid.UUID = Field(description="Bank account identifier")


class CommitmentStage(DocumentFields):
    kind: Literal["loan_draw", "guarantee_record", "guarantee_release"]
    scope_id: uuid.UUID = Field(description="Treasury commitment identifier")


class LoanPayment(DocumentFields):
    kind: Literal["loan_payment"]
    scope_id: uuid.UUID
    installment_position: Annotated[int, Field(strict=True, ge=1, le=240)]
    principal_irr: WholeRial
    interest_irr: WholeRial
    penalty_irr: WholeRial
    interest_account_id: uuid.UUID | None = None
    penalty_account_id: uuid.UUID | None = None


CreateDocument = Annotated[
    CashCount
    | BankFee
    | PettyMovement
    | PettyExpense
    | ChannelPayout
    | ChannelShortage
    | ChannelOverage
    | CheckBankStage
    | CommitmentStage
    | LoanPayment,
    Field(discriminator="kind"),
]


class PrepareDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version | None = None
    counter_account_id: uuid.UUID | None = None


class CreateChannel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: channels.ChannelKind
    code: Annotated[str, Field(strict=True, min_length=1, max_length=40)]
    name: Reference
    branch_id: uuid.UUID | None = None
    clearing_account_id: uuid.UUID


class ChannelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: channels.ChannelKind
    code: str
    name: str
    branch_id: uuid.UUID | None
    clearing_account_id: uuid.UUID
    created_at: datetime


class RegisterReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    journal_id: uuid.UUID
    journal_version: Version
    journal_position: Version
    reference: Reference


class VoidReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Evidence


@router.get("/documents", response_model=list[documents.DocumentRecord])
def list_documents(
    company_id: uuid.UUID, actor: CurrentActor, kind: documents.DocumentKind | None = None,
    scope_id: uuid.UUID | None = None,
) -> list[documents.DocumentRecord]:
    with company_scope(actor, company_id) as (session, access):
        return documents.list_documents(session, access, kind=kind, scope_id=scope_id)


@router.post("/documents", response_model=documents.DocumentRecord, status_code=201)
def create_document(
    company_id: uuid.UUID, body: CreateDocument, request_key: RequestKey, actor: CurrentActor
) -> documents.DocumentRecord:
    values = body.model_dump()
    if isinstance(body, (ChannelPayout, ChannelShortage)):
        values["allocations"] = {str(key): amount for key, amount in body.allocations.items()}
    with company_scope(actor, company_id) as (session, access):
        return documents.create(
            session, access, request_key=request_key, values=documents.DocumentInput(**values)
        )


@router.get("/documents/{document_id}", response_model=documents.DocumentRecord)
def get_document(
    company_id: uuid.UUID, document_id: uuid.UUID, actor: CurrentActor
) -> documents.DocumentRecord:
    with company_scope(actor, company_id) as (session, access):
        return documents.get(session, access, document_id)


@router.put("/documents/{document_id}/prepare", response_model=documents.DocumentRecord)
def prepare_document(
    company_id: uuid.UUID, document_id: uuid.UUID, body: PrepareDocument, actor: CurrentActor
) -> documents.DocumentRecord:
    with company_scope(actor, company_id) as (session, access):
        return documents.prepare(
            session,
            access,
            document_id,
            version=body.version,
            counter_account_id=body.counter_account_id,
        )


@router.post("/documents/{document_id}/post", response_model=documents.DocumentRecord)
def post_document(
    company_id: uuid.UUID, document_id: uuid.UUID, body: PostStageRequest, actor: CurrentActor
) -> documents.DocumentRecord:
    with company_scope(actor, company_id) as (session, access):
        return documents.post(
            session, access, document_id, version=body.version, approved_digest=body.digest
        )


@router.get("/documents/{document_id}/reversals", response_model=list[documents.DocumentReversal])
def list_document_reversals(
    company_id: uuid.UUID, document_id: uuid.UUID, actor: CurrentActor
) -> list[documents.DocumentReversal]:
    with company_scope(actor, company_id) as (session, access):
        return documents.list_reversals(session, access, document_id)


@router.post(
    "/documents/{document_id}/reversals", response_model=documents.DocumentReversal, status_code=201
)
def prepare_document_reversal(
    company_id: uuid.UUID,
    document_id: uuid.UUID,
    body: PrepareReversalRequest,
    request_key: RequestKey,
    actor: CurrentActor,
) -> documents.DocumentReversal:
    with company_scope(actor, company_id) as (session, access):
        return documents.prepare_reversal(
            session,
            access,
            document_id,
            request_key=request_key,
            document_date=body.document_date,
            reason=body.reason,
        )


@router.post(
    "/documents/{document_id}/reversals/{reversal_id}/post",
    response_model=documents.DocumentReversal,
)
def post_document_reversal(
    company_id: uuid.UUID,
    document_id: uuid.UUID,
    reversal_id: uuid.UUID,
    body: PostStageRequest,
    actor: CurrentActor,
) -> documents.DocumentReversal:
    with company_scope(actor, company_id) as (session, access):
        return documents.post_reversal(
            session,
            access,
            document_id,
            reversal_id,
            version=body.version,
            approved_digest=body.digest,
        )


@router.get("/channels", response_model=list[ChannelOut])
def list_channels(company_id: uuid.UUID, actor: CurrentActor) -> list[ChannelOut]:
    with company_scope(actor, company_id) as (session, access):
        return [ChannelOut.model_validate(row) for row in channels.list_channels(session, access)]


@router.post("/channels", response_model=ChannelOut, status_code=201)
def create_channel(company_id: uuid.UUID, body: CreateChannel, actor: CurrentActor) -> ChannelOut:
    with company_scope(actor, company_id) as (session, access):
        return ChannelOut.model_validate(channels.create(session, access, **body.model_dump()))


@router.get("/channels/{channel_id}/receipts", response_model=list[channels.ReceiptBalance])
def list_channel_receipts(
    company_id: uuid.UUID, channel_id: uuid.UUID, actor: CurrentActor
) -> list[channels.ReceiptBalance]:
    with company_scope(actor, company_id) as (session, access):
        return channels.receipts(session, access, channel_id)


@router.post(
    "/channels/{channel_id}/receipts", response_model=channels.ReceiptBalance, status_code=201
)
def register_channel_receipt(
    company_id: uuid.UUID, channel_id: uuid.UUID, body: RegisterReceipt, actor: CurrentActor
) -> channels.ReceiptBalance:
    with company_scope(actor, company_id) as (session, access):
        return channels.record_receipt(
            session, access, channel_id, channels.ReceiptInput(**body.model_dump())
        )


@router.post(
    "/channels/{channel_id}/receipts/{receipt_id}/void", response_model=channels.ReceiptBalance
)
def void_channel_receipt(
    company_id: uuid.UUID,
    channel_id: uuid.UUID,
    receipt_id: uuid.UUID,
    body: VoidReceipt,
    actor: CurrentActor,
) -> channels.ReceiptBalance:
    with company_scope(actor, company_id) as (session, access):
        return channels.void_receipt(session, access, channel_id, receipt_id, reason=body.reason)


@router.get("/activity/{kind}", response_model=list[reports.InstrumentActivity])
def instruments_activity(
    company_id: uuid.UUID,
    kind: reports.ReportInstrument,
    actor: CurrentActor,
    start_date: Annotated[ISODate, Query()],
    end_date: Annotated[ISODate, Query()],
) -> list[reports.InstrumentActivity]:
    with company_scope(actor, company_id) as (session, access):
        return reports.instruments_activity(
            session, access, kind=kind, filters=Filters(None, start_date, end_date, None),
        )


@router.get("/activity/{kind}/{instrument_id}", response_model=reports.InstrumentActivity)
def instrument_activity(
    company_id: uuid.UUID,
    kind: reports.ReportInstrument,
    instrument_id: uuid.UUID,
    actor: CurrentActor,
    start_date: Annotated[ISODate, Query()],
    end_date: Annotated[ISODate, Query()],
    branch_id: uuid.UUID | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> reports.InstrumentActivity:
    with company_scope(actor, company_id) as (session, access):
        return reports.instrument_activity(
            session,
            access,
            kind=kind,
            instrument_id=instrument_id,
            filters=Filters(None, start_date, end_date, branch_id),
            offset=offset,
            limit=limit,
        )


@router.get("/in-transit", response_model=reports.TransitReport)
def in_transit(
    company_id: uuid.UUID,
    actor: CurrentActor,
    through_date: Annotated[ISODate, Query()],
    branch_id: uuid.UUID | None = None,
) -> reports.TransitReport:
    with company_scope(actor, company_id) as (session, access):
        return reports.in_transit(session, access, through_date=through_date, branch_id=branch_id)

"""Confidential staff lending and approval of its ledger effects."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest, JournalOut, journal_out
from didban.http.payroll_routes import DraftVersion, Evidence, Reference, RequestKey, Rial
from didban.http.security import CurrentActor
from didban.http.treasury_routes import ISODate
from didban.ledger.journals import JournalRecord
from didban.payroll import loans, payments

router = APIRouter(
    prefix="/api/companies/{company_id}/payroll/employees/{employee_id}/loans",
    tags=["employee loans"],
)


class LoanInstallmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    due_on: ISODate
    principal_irr: Rial


class RegisterLoanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: loans.LoanKind
    agreed_on: ISODate
    principal_irr: Rial
    reference: Reference
    evidence: Evidence
    installments: list[LoanInstallmentRequest] = Field(
        min_length=1, max_length=loans.MAX_INSTALLMENTS
    )


class LoanInstallmentOut(BaseModel):
    position: int
    due_on: date
    principal_irr: str
    repaid_irr: str
    remaining_irr: str


class LoanOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    branch_id: uuid.UUID | None
    kind: loans.LoanKind
    agreed_on: date
    principal_irr: str
    reference: str
    evidence: str
    disbursed: bool
    outstanding_irr: str
    installments: list[LoanInstallmentOut]
    posted_journal_ids: list[uuid.UUID]


class LoanEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: loans.EventKind
    document_date: ISODate
    amount_irr: Rial
    evidence: Evidence
    installment_position: int | None = Field(
        default=None, strict=True, ge=1, le=loans.MAX_INSTALLMENTS
    )
    instrument_kind: payments.InstrumentKind | None = None
    instrument_id: uuid.UUID | None = None
    fiscal_year: int | None = Field(default=None, strict=True, ge=1, le=9999)
    fiscal_month: int | None = Field(default=None, strict=True, ge=1, le=12)


class LoanEventOut(BaseModel):
    kind: loans.EventKind
    document_date: date
    amount_irr: str
    evidence: str
    installment_position: int | None
    instrument_kind: payments.InstrumentKind | None = None
    instrument_id: uuid.UUID | None = None
    payroll_slip_id: uuid.UUID | None = None
    journal: JournalOut


class PostLoanEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: DraftVersion
    digest: Digest


def _event(record: JournalRecord) -> LoanEventOut:
    return LoanEventOut.model_validate(
        {
            **record.revision.operation,
            "journal": journal_out(record),
        }
    )


@router.post("", status_code=201)
def register_loan(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    body: RegisterLoanRequest,
    actor: CurrentActor,
    request_key: RequestKey,
) -> LoanOut:
    with company_scope(actor, company_id) as (session, access):
        loan = loans.register(
            session,
            access,
            employee_id,
            request_key,
            loans.LoanInput(
                **body.model_dump(exclude={"installments"}),
                installments=tuple(
                    loans.InstallmentInput(**installment.model_dump())
                    for installment in body.installments
                ),
            ),
        )
        return LoanOut.model_validate(loans.position(session, loan))


@router.get("")
def list_employee_loans(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    actor: CurrentActor,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[LoanOut]:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return [
            LoanOut.model_validate(row)
            for row in loans.list_loans(session, access, employee_id, limit=limit, offset=offset)
        ]


@router.get("/{loan_id}")
def get_employee_loan(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    loan_id: uuid.UUID,
    actor: CurrentActor,
) -> LoanOut:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return LoanOut.model_validate(loans.get(session, access, employee_id, loan_id))


@router.post("/{loan_id}/events", status_code=201)
def prepare_loan_event(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    loan_id: uuid.UUID,
    body: LoanEventRequest,
    actor: CurrentActor,
    request_key: RequestKey,
) -> LoanEventOut:
    with company_scope(actor, company_id) as (session, access):
        return _event(
            loans.prepare(
                session,
                access,
                employee_id,
                loan_id,
                request_key=request_key,
                values=loans.EventInput(**body.model_dump()),
            )
        )


@router.get("/{loan_id}/events/{journal_id}")
def get_loan_event(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    loan_id: uuid.UUID,
    journal_id: uuid.UUID,
    actor: CurrentActor,
) -> LoanEventOut:
    with company_scope(actor, company_id) as (session, access):
        return _event(loans.get_event(session, access, employee_id, loan_id, journal_id))


@router.post("/{loan_id}/events/{journal_id}/post")
def post_loan_event(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    loan_id: uuid.UUID,
    journal_id: uuid.UUID,
    body: PostLoanEventRequest,
    actor: CurrentActor,
) -> LoanEventOut:
    with company_scope(actor, company_id) as (session, access):
        return _event(
            loans.post(
                session,
                access,
                employee_id,
                loan_id,
                journal_id,
                version=body.version,
                approved_digest=body.digest,
            )
        )

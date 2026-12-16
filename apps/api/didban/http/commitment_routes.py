"""Loan schedules and memorandum guarantee registers."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.http.treasury_routes import Evidence, ISODate, Reference, RequestKey, WholeRial
from didban.treasury import commitments

router = APIRouter(prefix="/api/companies/{company_id}/treasury/commitments", tags=["commitments"])


class InstallmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    due_date: ISODate
    principal_irr: WholeRial
    interest_irr: WholeRial
    penalty_irr: WholeRial = "0"


class CommitmentFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    counterparty_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    document_date: ISODate
    maturity_date: ISODate
    amount_irr: WholeRial
    reference: Reference
    evidence: Evidence


class Loan(CommitmentFields):
    kind: Literal["loan"]
    bank_account_id: uuid.UUID
    loan_class: commitments.LoanClass
    installments: list[InstallmentInput] = Field(min_length=1, max_length=240)


class Guarantee(CommitmentFields):
    kind: Literal["guarantee_given", "guarantee_received"]


RegisterCommitment = Annotated[Loan | Guarantee, Field(discriminator="kind")]


@router.post("", response_model=commitments.CommitmentRecord, status_code=201)
def create_commitment(
    company_id: uuid.UUID,
    body: RegisterCommitment,
    request_key: RequestKey,
    actor: CurrentActor,
) -> commitments.CommitmentRecord:
    values = body.model_dump()
    if isinstance(body, Loan):
        values["installments"] = tuple(
            commitments.InstallmentInput(**entry.model_dump()) for entry in body.installments
        )
    with company_scope(actor, company_id) as (session, access):
        return commitments.create(
            session, access, values=commitments.CommitmentInput(**values), request_key=request_key
        )


@router.get("", response_model=list[commitments.CommitmentRecord])
def list_commitments(
    company_id: uuid.UUID,
    actor: CurrentActor,
    kind: commitments.Kind | None = None,
    due_through: Annotated[ISODate | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=250)] = 100,
) -> list[commitments.CommitmentRecord]:
    with company_scope(actor, company_id) as (session, access):
        return commitments.list_commitments(
            session, access, kind=kind, due_through=due_through, offset=offset, limit=limit
        )


@router.get("/{commitment_id}", response_model=commitments.CommitmentRecord)
def get_commitment(
    company_id: uuid.UUID,
    commitment_id: uuid.UUID,
    actor: CurrentActor,
) -> commitments.CommitmentRecord:
    with company_scope(actor, company_id) as (session, access):
        return commitments.get(session, access, commitment_id)

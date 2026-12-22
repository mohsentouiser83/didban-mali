"""Purchase budget versions, approvals, and variance API."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from didban.budgets import purchases
from didban.errors import InvalidInputError
from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest
from didban.http.security import CurrentActor

router = APIRouter(
    prefix="/api/companies/{company_id}/budgets/purchases", tags=["purchase budgets"]
)

Year = Annotated[int, Path(ge=1, le=9999)]
Scenario = Annotated[int, Query(ge=1)]
Evidence = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class RevisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    previous_version: int = Field(strict=True, ge=0)
    limit_irr: str = Field(strict=True, pattern=r"^[0-9]{1,24}$")
    overrun_policy: purchases.OverrunPolicy
    evidence: Evidence


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=1)
    digest: Digest


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    approved_by: uuid.UUID
    approved_at: datetime


class VersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    budget_id: uuid.UUID
    version: int
    limit_irr: Decimal
    overrun_policy: purchases.OverrunPolicy
    evidence: str
    digest: str
    created_by: uuid.UUID
    created_at: datetime
    approval: ApprovalOut | None = None

    @classmethod
    def from_record(cls, record: purchases.VersionRecord) -> VersionOut:
        row, approval = record
        return cls.model_validate(row).model_copy(
            update={
                "approval": ApprovalOut.model_validate(approval) if approval else None,
            }
        )


class RegisterEntry(BaseModel):
    scope: purchases.Scope
    versions: list[VersionOut]


class VarianceOut(BaseModel):
    fiscal_year: int
    branch_id: uuid.UUID | None
    project_id: uuid.UUID | None
    cost_center_id: uuid.UUID | None
    as_of: date | None = None
    basis: Literal["order_year_net_receipt_cost"] = "order_year_net_receipt_cost"
    original: VersionOut | None
    approved: VersionOut | None
    scenario: VersionOut | None
    receipts_irr: Decimal
    returns_irr: Decimal
    actual_irr: Decimal
    committed_irr: Decimal
    original_available_irr: Decimal | None
    approved_available_irr: Decimal | None
    scenario_available_irr: Decimal | None


@router.post("/{fiscal_year}/versions")
def revise_budget(
    company_id: uuid.UUID,
    fiscal_year: Year,
    body: RevisionRequest,
    actor: CurrentActor,
    branch_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    cost_center_id: uuid.UUID | None = None,
) -> VersionOut:
    with company_scope(actor, company_id) as (session, access):
        draft = purchases.RevisionInput(
            body.previous_version,
            Decimal(int(body.limit_irr)),
            body.overrun_policy,
            body.evidence,
        )
        return VersionOut.from_record(
            purchases.revise(
                session,
                access,
                purchases.Scope(fiscal_year, branch_id, project_id, cost_center_id),
                draft,
            )
        )


@router.get("/{fiscal_year}/versions")
def budget_versions(
    company_id: uuid.UUID,
    fiscal_year: Year,
    actor: CurrentActor,
    branch_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    cost_center_id: uuid.UUID | None = None,
    before_version: Scenario | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> list[VersionOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            VersionOut.from_record(record)
            for record in purchases.versions(
                session,
                access,
                purchases.Scope(fiscal_year, branch_id, project_id, cost_center_id),
                before=before_version,
                limit=limit,
            )
        ]


@router.get("/{fiscal_year}/register")
def budget_register(
    company_id: uuid.UUID, fiscal_year: Year, actor: CurrentActor,
) -> list[RegisterEntry]:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return [
            RegisterEntry(scope=scope, versions=[VersionOut.from_record(row) for row in records])
            for scope, records in purchases.register_versions(session, access, fiscal_year)
        ]


@router.post("/{fiscal_year}/approve")
def approve_budget(
    company_id: uuid.UUID,
    fiscal_year: Year,
    body: ApproveRequest,
    actor: CurrentActor,
    branch_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    cost_center_id: uuid.UUID | None = None,
) -> VersionOut:
    with company_scope(actor, company_id) as (session, access):
        return VersionOut.from_record(
            purchases.approve(
                session,
                access,
                purchases.Scope(fiscal_year, branch_id, project_id, cost_center_id),
                body.version,
                body.digest,
            )
        )


@router.get("/{fiscal_year}/variance")
def budget_variance(
    company_id: uuid.UUID,
    fiscal_year: Year,
    actor: CurrentActor,
    branch_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    cost_center_id: uuid.UUID | None = None,
    scenario_version: Scenario | None = None,
    as_of: date | None = None,
) -> VarianceOut:
    if as_of is not None and scenario_version is not None:
        raise InvalidInputError(
            "choose a historical cutoff or a budget scenario", field_name="as_of"
        )
    with company_scope(
        actor, company_id, consistent_snapshot=as_of is not None
    ) as (session, access):
        scope = purchases.Scope(fiscal_year, branch_id, project_id, cost_center_id)
        report = (
            purchases.variance_at(session, access, scope, purchases.BudgetCutoff.through(as_of))
            if as_of is not None
            else purchases.variance(session, access, scope, scenario_version=scenario_version)
        )
        original, approved, scenario = (
            VersionOut.from_record(record) if record is not None else None
            for record in (report.original, report.approved, report.scenario)
        )
        usage = report.usage
        return VarianceOut(
            fiscal_year=fiscal_year,
            branch_id=branch_id,
            project_id=project_id,
            cost_center_id=cost_center_id,
            as_of=as_of,
            original=original,
            approved=approved,
            scenario=scenario,
            receipts_irr=usage.receipts_irr,
            returns_irr=usage.returns_irr,
            actual_irr=usage.actual_irr,
            committed_irr=usage.committed_irr,
            original_available_irr=usage.available(original.limit_irr) if original else None,
            approved_available_irr=usage.available(approved.limit_irr) if approved else None,
            scenario_available_irr=usage.available(scenario.limit_irr) if scenario else None,
        )

"""Fixed fiscal-close versions, approvals and journal evidence."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Path, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from didban.access.service import Actor
from didban.fx_rates import instrument_revaluation, revaluation
from didban.http.access_routes import company_scope
from didban.http.journal_routes import (
    AdjustmentEvidenceOut,
    Digest,
    Key,
    LineOut,
    TrialRowOut,
    _line_out,
)
from didban.http.period_routes import CloseEvidenceOut as ReconciliationOut
from didban.http.period_routes import YearPath
from didban.http.security import CurrentActor
from didban.http.workbook_routes import XLSX_BODY, XLSX_RESPONSE, read_xlsx_payload, workbook_file
from didban.ledger import adjustment_evidence, fiscal_close_cases, period_close_packages
from didban.ledger.fiscal_carryforward import branch_at
from didban.workbooks import commercial_books, exports

router = APIRouter(
    prefix="/api/companies/{company_id}/periods/{year}/close-packages",
    tags=["period close packages"],
)
Version = Annotated[int, Path(ge=1)]
Offset = Annotated[int, Query(ge=0)]
Limit = Annotated[int, Query(ge=1, le=100)]


class CreateClosePackageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period_version: int = Field(strict=True, ge=1)
    request_key: Key


class ApproveClosePackageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    digest: Digest


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    approved_digest: str
    approved_by: uuid.UUID
    membership_id: uuid.UUID
    role: str | None
    permission_source: Literal["role_default", "member_override", "access_profile"]
    approved_at: datetime


class LockEvidenceOut(BaseModel):
    version: int
    reason: str
    actor_id: uuid.UUID
    recorded_at: datetime


class MonthLockEvidenceOut(LockEvidenceOut):
    month: int


class ClosingLocksOut(BaseModel):
    annual: LockEvidenceOut
    months: list[MonthLockEvidenceOut]


class JournalReferenceOut(BaseModel):
    journal_id: uuid.UUID
    version: int
    digest: str
    document_date: date
    number: str | None
    posted_at: datetime | None
    posted_by: uuid.UUID | None
    approval: dict | None


class BranchCurrencyBasisOut(BaseModel):
    branch_id: uuid.UUID | None
    as_of: date
    invoices: list[revaluation.RevaluationLine]
    instruments: list[instrument_revaluation.Position]


class FiscalCurrencyBasisOut(BaseModel):
    as_of: date
    invoices: list[revaluation.RevaluationLine] = Field(default_factory=list)
    instruments: list[instrument_revaluation.Position] = Field(default_factory=list)
    branches: list[BranchCurrencyBasisOut] = Field(default_factory=list)


class CloseEvidenceOut(BaseModel):
    closing: JournalReferenceOut
    reconciliation: ReconciliationOut
    source_basis_digest: str
    foreign_currency_basis: FiscalCurrencyBasisOut | None = None
    opening: JournalReferenceOut | None
    target_year: int


class DiscrepancyOut(BaseModel):
    case_id: uuid.UUID
    control: fiscal_close_cases.Control
    version: int
    evidence_key: str
    description: str
    owner_membership_id: uuid.UUID
    status: fiscal_close_cases.Status
    note: str
    actor_id: uuid.UUID
    recorded_at: datetime


class PositionOut(BaseModel):
    current_assets_irr: str
    noncurrent_assets_irr: str
    total_assets_irr: str
    current_liabilities_irr: str
    noncurrent_liabilities_irr: str
    total_liabilities_irr: str
    booked_equity_irr: str
    unclosed_result_irr: str
    total_equity_irr: str


class FinancialPositionOut(BaseModel):
    opening: PositionOut
    closing: PositionOut


class ProfitAccountOut(BaseModel):
    account_id: uuid.UUID
    account_code: str
    account_title: str
    contribution_to_profit_irr: str


class ProfitLossOut(BaseModel):
    revenue_irr: str
    cost_of_sales_irr: str
    gross_profit_irr: str
    net_expenses_irr: str
    profit_or_loss_irr: str
    accounts: list[ProfitAccountOut]


class EquityRollforwardOut(BaseModel):
    opening_irr: str
    closing_irr: str
    change_irr: str
    account_ids: list[uuid.UUID]


class CashMappingOut(BaseModel):
    role: Literal["cash", "bank"]
    account_id: uuid.UUID
    version: int


class CashRollforwardOut(BaseModel):
    opening_irr: str | None
    change_irr: str | None
    closing_irr: str | None
    mappings: list[CashMappingOut]
    coverage_limits: list[str]


class StatementsOut(BaseModel):
    basis: str
    unit: Literal["IRR"]
    settings_version: int
    trial_balance: list[TrialRowOut]
    financial_position: FinancialPositionOut
    profit_and_loss: ProfitLossOut
    equity_rollforward: EquityRollforwardOut
    cash_and_bank_rollforward: CashRollforwardOut


class ChartTemplateOut(BaseModel):
    code: str
    version: int


class ComparativeOut(BaseModel):
    fiscal_year: int
    version: int
    digest: str
    financial_position: PositionOut
    profit_or_loss_irr: str


class SnapshotOut(BaseModel):
    scope: Literal["company"]
    start_date: date
    end_date: date
    coverage_limits: list[str]
    chart_template: ChartTemplateOut | None
    closing_locks: ClosingLocksOut
    close_evidence: CloseEvidenceOut | None
    discrepancies: list[DiscrepancyOut]
    statements: StatementsOut
    comparative: ComparativeOut | None
    source_counts: dict[period_close_packages.Category, int]
    journal_manifest_digest: str


class PackageSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    fiscal_year: int
    version: int
    period_version: int
    digest: str
    created_by: uuid.UUID
    created_at: datetime
    approval: ApprovalOut | None = None

    @classmethod
    def from_record(cls, record: period_close_packages.PackageRecord) -> Self:
        package, approval = record
        return cls.model_validate(package).model_copy(
            update={
                "approval": ApprovalOut.model_validate(approval) if approval else None,
            }
        )


class PackageOut(PackageSummaryOut):
    snapshot: SnapshotOut


class JournalEvidenceOut(JournalReferenceOut):
    category: period_close_packages.Category
    kind: str
    branch_id: uuid.UUID | None
    description: str
    reverses_id: uuid.UUID | None
    replaces_id: uuid.UUID | None

    @classmethod
    def from_evidence(cls, value: period_close_packages.Evidence) -> JournalEvidenceOut:
        row, revision = value.journal, value.revision
        return cls(
            journal_id=row.id,
            version=revision.version,
            digest=revision.digest,
            document_date=revision.document_date,
            number=row.number,
            posted_at=row.posted_at,
            posted_by=row.posted_by,
            approval=row.approval,
            category=value.category,
            kind=row.kind,
            branch_id=revision.branch_id,
            description=revision.description,
            reverses_id=row.reverses_id,
            replaces_id=row.replaces_id,
        )


class JournalEvidenceDetailOut(JournalEvidenceOut):
    lines: list[LineOut]
    adjustment: AdjustmentEvidenceOut | None
    correction_reason: str | None


@router.post("", status_code=status.HTTP_201_CREATED)
def create_close_package(
    company_id: uuid.UUID,
    year: YearPath,
    body: CreateClosePackageRequest,
    actor: CurrentActor,
) -> PackageOut:
    with company_scope(actor, company_id) as (session, access):
        return PackageOut.from_record(
            period_close_packages.create(
                session,
                access,
                year,
                period_version=body.period_version,
                request_key=body.request_key,
            )
        )


@router.get("")
def list_close_packages(
    company_id: uuid.UUID,
    year: YearPath,
    actor: CurrentActor,
    offset: Offset = 0,
    limit: Limit = 50,
) -> list[PackageSummaryOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            PackageSummaryOut.from_record(record)
            for record in period_close_packages.packages(
                session, access, year, offset=offset, limit=limit
            )
        ]


@router.get("/{version}")
def get_close_package(
    company_id: uuid.UUID,
    year: YearPath,
    version: Version,
    actor: CurrentActor,
) -> PackageOut:
    with company_scope(actor, company_id) as (session, access):
        return PackageOut.from_record(period_close_packages.get(session, access, year, version))


@router.post("/{version}/approve")
def approve_close_package(
    company_id: uuid.UUID,
    year: YearPath,
    version: Version,
    body: ApproveClosePackageRequest,
    actor: CurrentActor,
) -> PackageOut:
    with company_scope(actor, company_id) as (session, access):
        return PackageOut.from_record(
            period_close_packages.approve(
                session,
                access,
                year,
                version,
                body.digest,
            )
        )


@router.get(
    "/{version}/commercial-books/accounting-workbook",
    response_class=Response, responses=XLSX_RESPONSE,
)
def export_commercial_books(
    company_id: uuid.UUID, year: YearPath, version: Version, actor: CurrentActor,
) -> Response:
    with company_scope(actor, company_id) as (session, access):
        table = commercial_books.accounting_basis(session, access, year, version)
        return workbook_file(f"commercial-books-{year}-v{version}.xlsx", exports.xlsx(table))


def _filing_workbook(
    actor: Actor, company_id: uuid.UUID, year: int, version: int,
    template: bytes, start: date | None, end: date | None,
) -> Response:
    with company_scope(actor, company_id) as (session, access):
        data = commercial_books.filing_workbook(
            session, access, year, version, template, start, end,
        )
        return workbook_file(f"commercial-books-filing-{year}-v{version}.xlsx", data)


@router.post(
    "/{version}/commercial-books/filing-workbook",
    response_class=Response, responses=XLSX_RESPONSE, openapi_extra=XLSX_BODY,
)
async def fill_commercial_books_template(
    request: Request,
    company_id: uuid.UUID,
    year: YearPath,
    version: Version,
    actor: CurrentActor,
    start_date: date | None = None,
    end_date: date | None = None,
) -> Response:
    template = await read_xlsx_payload(request)
    return await run_in_threadpool(
        _filing_workbook, actor, company_id, year, version, template, start_date, end_date,
    )


@router.get("/{version}/journals")
def list_close_package_journals(
    company_id: uuid.UUID,
    year: YearPath,
    version: Version,
    actor: CurrentActor,
    category: period_close_packages.Category | None = None,
    account_id: uuid.UUID | None = None,
    offset: Offset = 0,
    limit: Limit = 50,
) -> list[JournalEvidenceOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            JournalEvidenceOut.from_evidence(row)
            for row in period_close_packages.evidence_list(
                session,
                access,
                year,
                version,
                category=category,
                account_id=account_id,
                offset=offset,
                limit=limit,
            )
        ]


@router.get("/{version}/journals/{journal_id}")
def get_close_package_journal(
    company_id: uuid.UUID,
    year: YearPath,
    version: Version,
    journal_id: uuid.UUID,
    actor: CurrentActor,
) -> JournalEvidenceDetailOut:
    with company_scope(actor, company_id) as (session, access):
        evidence, lines = period_close_packages.evidence_detail(
            session, access, year, version, journal_id
        )
        adjustment = adjustment_evidence.from_operation(evidence.revision.operation)
        return JournalEvidenceDetailOut(
            **JournalEvidenceOut.from_evidence(evidence).model_dump(),
            lines=[_line_out(line, branch_at(evidence.revision, line.position)) for line in lines],
            adjustment=AdjustmentEvidenceOut.model_validate(adjustment) if adjustment else None,
            correction_reason=evidence.revision.correction_reason,
        )

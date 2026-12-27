"""Company-scoped journal, exact posting, and ledger report HTTP contracts."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.inventory import opening as opening_inventory
from didban.ledger import (
    adjustment_evidence,
    fiscal_carryforward,
    journals,
    ledger_reports,
    opening_inputs,
)
from didban.ledger.fiscal_carryforward import branch_at
from didban.ledger.journal_inputs import (
    AMOUNT_PATTERN,
    MAX_LINES,
    MAX_TEXT,
    MIN_LINES,
    DraftInput,
    InputUnit,
    JournalKind,
    LineInput,
    ManualDraftKind,
    ReplacementInput,
    Side,
    money,
)

JournalStatus = Literal["draft", "posted"]
DisplayUnit = Literal["IRR", "IRT"]
Year = Annotated[int | None, Query(ge=1300, le=1700)]
Version = Annotated[int, Field(ge=1)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Key = Annotated[str, Field(min_length=1, max_length=120)]
Description = Annotated[str, Field(max_length=MAX_TEXT)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LineRequest(_In):
    account_id: uuid.UUID
    side: Side
    amount: str = Field(pattern=AMOUNT_PATTERN)
    unit: InputUnit
    detail1_id: uuid.UUID | None = None
    detail2_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    cost_center_id: uuid.UUID | None = None
    sales_channel_id: uuid.UUID | None = None
    description: Description | None = None
    amount_currency: str | None = Field(default=None, pattern=r"^[0-9]{1,20}(\.[0-9]{1,10})?$")
    currency_code: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")


class ReplacementRequest(_In):
    description: Description = ""
    lines: list[LineRequest] = Field(min_length=MIN_LINES, max_length=MAX_LINES)

    def replacement(self) -> ReplacementInput:
        return ReplacementInput(
            self.description, tuple(LineInput(**line.model_dump()) for line in self.lines)
        )


class DraftRequest(ReplacementRequest):
    document_date: date | None = None
    branch_id: uuid.UUID | None = None
    currency_code: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    rate_effective_date: date | None = None
    rate_version: int | None = Field(default=None, ge=1)
    rate_irr: str | None = Field(default=None, pattern=r"^[0-9]{1,20}(\.[0-9]{1,10})?$")
    rate_source: str | None = Field(default=None, min_length=1, max_length=120)

    def draft(self) -> DraftInput:
        value = self.replacement()
        return DraftInput(
            self.document_date,
            self.branch_id,
            value.description,
            value.lines,
            self.currency_code,
            self.rate_effective_date,
            self.rate_version,
            Decimal(self.rate_irr) if self.rate_irr is not None else None,
            self.rate_source,
        )


class CreateJournalRequest(DraftRequest):
    request_key: Key
    kind: ManualDraftKind


class OpeningBalancesRequest(DraftRequest):
    request_key: Key
    lines: list[LineRequest] = Field(max_length=MAX_LINES)
    zero_balance_confirmed: bool = False
    opening_inputs_token: Digest | None = None
    opening_line_branches: list[uuid.UUID | None] | None = Field(default=None, max_length=MAX_LINES)


class CopyAsTemplateRequest(_In):
    request_key: Key
    document_date: date | None = None


class UpdateJournalRequest(DraftRequest):
    version: Version


class PostJournalRequest(_In):
    version: Version
    digest: Digest


class CorrectionRequest(_In):
    version: Version
    document_date: date | None = None
    reason: str = Field(min_length=1, max_length=MAX_TEXT)
    replacement: ReplacementRequest | None = None
    prior_year_treatment: journals.PriorYearTreatment | None = None
    treatment_reason: str | None = Field(default=None, max_length=MAX_TEXT)

    def replacement_value(self) -> ReplacementInput | None:
        return self.replacement.replacement() if self.replacement is not None else None


class CreateCorrectionRequest(CorrectionRequest):
    request_key: Key
    digest: Digest


class LineOut(_Out):
    account_id: uuid.UUID
    account_code: str
    account_title: str
    position: int
    branch_id: uuid.UUID | None
    side: Side
    unit: InputUnit
    amount: str
    amount_irr: str
    detail1_id: uuid.UUID | None
    detail2_id: uuid.UUID | None
    project_id: uuid.UUID | None
    cost_center_id: uuid.UUID | None
    sales_channel_id: uuid.UUID | None
    detail1_label: str | None
    detail2_label: str | None
    project_label: str | None
    cost_center_label: str | None
    sales_channel_label: str | None
    description: str | None
    amount_currency: str | None
    currency_code: str | None


class ReplacementOut(BaseModel):
    description: str
    lines: list[LineOut]
    total_debit_irr: str
    total_credit_irr: str


class AdjustmentEvidenceOut(BaseModel):
    kind: adjustment_evidence.AdjustmentKind
    source_reference: str
    basis: str
    reason: str
    covered_from: date
    covered_through: date
    source_journal_id: uuid.UUID | None
    source_version: int | None
    source_digest: str | None = None
    source_position: int | None = None
    source_amount_irr: str | None = None
    recognized_irr: str | None = None


class LinkedCostJournalEntryOut(BaseModel):
    account_code: str
    account_title: str
    side: Side
    amount_irr: str


class LinkedCostJournalOut(BaseModel):
    journal_id: uuid.UUID
    branch_id: uuid.UUID | None
    version: int
    digest: str
    entries: list[LinkedCostJournalEntryOut]


class JournalOut(ReplacementOut):
    id: uuid.UUID
    provisional_number: str
    number: str | None
    source_number: str | None = None
    version: int
    digest: str
    can_post: bool
    asset_posting: journals.AssetPosting | None
    status: JournalStatus
    kind: JournalKind
    document_date: date
    fiscal_year: int
    branch_id: uuid.UUID | None
    display_unit: DisplayUnit
    settings_version: int
    currency_code: str | None
    rate_effective_date: date | None
    rate_version: int | None
    rate_irr: str | None
    rate_source: str | None
    rate_confirmation_id: uuid.UUID | None
    rate_confirmed_by: uuid.UUID | None
    rate_confirmed_at: datetime | None
    original_currency_amount: str | None
    source_id: uuid.UUID | None
    source_kind: str | None
    adjustment: AdjustmentEvidenceOut | None = None
    opening_from_records: bool = False
    branch_inventory_transfer: bool = False
    promotional_inventory_issue: bool = False
    purchase_transit_arrival: bool = False
    linked_purchase_cost: bool = False
    purchase_cost_reclassification: bool = False
    purchase_receipt: bool
    purchase_invoice: bool
    sales_dispatch: bool
    sales_invoice: bool
    settlement: bool
    template_origin_id: uuid.UUID | None
    correction_reason: str | None
    prior_year_treatment: journals.PriorYearTreatment | None
    treatment_reason: str | None
    reverses_id: uuid.UUID | None
    replaces_id: uuid.UUID | None
    reversal_id: uuid.UUID | None
    replacement_id: uuid.UUID | None
    replacement: ReplacementOut | None
    posted_by: uuid.UUID | None
    posted_at: datetime | None
    posted_period_version: int | None
    posted_month_version: int | None


class TrialRowOut(_Out):
    account_id: uuid.UUID
    account_code: str
    account_title: str
    normal_balance: Literal["debit", "credit", "either"]
    is_memorandum: bool
    opening_debit_irr: str
    opening_credit_irr: str
    debit_irr: str
    credit_irr: str
    closing_debit_irr: str
    closing_credit_irr: str


class ActivityRowOut(_Out):
    journal_id: uuid.UUID
    number: str
    document_date: date
    kind: JournalKind
    branch_id: uuid.UUID | None
    position: int
    account_id: uuid.UUID
    account_code: str
    account_title: str
    side: Side
    amount_irr: str
    detail1_id: uuid.UUID | None
    detail2_id: uuid.UUID | None
    project_id: uuid.UUID | None
    cost_center_id: uuid.UUID | None
    sales_channel_id: uuid.UUID | None
    description: str
    source_id: uuid.UUID | None
    template_origin_id: uuid.UUID | None
    reverses_id: uuid.UUID | None
    replaces_id: uuid.UUID | None


class DimensionRowOut(_Out):
    dimension_id: uuid.UUID | None
    dimension_label: str | None
    debit_irr: str
    credit_irr: str


class LedgerOut[Row](BaseModel):
    fiscal_year: int | None
    start_date: date
    end_date: date
    display_unit: DisplayUnit
    settings_version: int
    calculated_at: datetime
    policy_version: str
    coverage_limited: bool
    coverage_reasons: tuple[ledger_reports.CoverageReason, ...]
    branch_id: uuid.UUID | None
    rows: list[Row]


def _line_out(line, branch_id: uuid.UUID | None) -> LineOut:
    return LineOut.model_validate(
        {
            **{
                field: getattr(line, field)
                for field in LineOut.model_fields
                if field not in {"branch_id", "amount_irr", "amount_currency"}
            },
            "amount_irr": money(line.amount_irr),
            "branch_id": branch_id,
            "amount_currency": (
                money(line.amount_currency) if line.amount_currency is not None else None
            ),
        }
    )


def journal_out(record: journals.JournalRecord) -> JournalOut:
    journal, revision, lines, replacement_lines, links = (
        record.journal,
        record.revision,
        record.lines,
        record.replacement_lines,
        record.links,
    )
    debit, credit = journals.totals(lines)
    replacement = None
    if replacement_lines:
        replacement_debit, replacement_credit = journals.totals(replacement_lines)
        replacement = ReplacementOut(
            description=revision.replacement_description or "",
            lines=[_line_out(line, revision.branch_id) for line in replacement_lines],
            total_debit_irr=replacement_debit,
            total_credit_irr=replacement_credit,
        )
    posted_revision = journal.posted_at is not None and revision.version == journal.current_version
    approval = (journal.approval or {}) if posted_revision else {}
    confirmation = approval.get("currency_confirmation", {})
    adjustment = adjustment_evidence.from_operation(revision.operation)
    return JournalOut(
        id=journal.id,
        provisional_number=f"D-{journal.id}",
        number=journal.number if posted_revision else None,
        source_number=approval.get("source_number"),
        version=revision.version,
        digest=revision.digest,
        can_post=record.can_post,
        asset_posting=record.asset_posting,
        status="posted" if posted_revision else "draft",
        kind=journal.kind,
        document_date=revision.document_date,
        fiscal_year=revision.fiscal_year,
        branch_id=revision.branch_id,
        description=revision.description,
        display_unit=revision.display_unit,
        settings_version=revision.settings_version,
        policy_version=revision.policy_version,
        template_version=revision.template.get("version", 0),
        currency_code=revision.currency_code,
        rate_effective_date=revision.rate_effective_date,
        rate_version=revision.rate_version,
        rate_irr=money(revision.rate_irr) if revision.rate_irr is not None else None,
        rate_source=revision.rate_source,
        rate_confirmation_id=confirmation.get("rate_confirmation_id"),
        rate_confirmed_by=confirmation.get("rate_confirmed_by"),
        rate_confirmed_at=confirmation.get("rate_confirmed_at"),
        original_currency_amount=(
            money(revision.original_currency_amount)
            if revision.original_currency_amount is not None
            else None
        ),
        source_id=journal.source_id,
        source_kind=record.source_kind,
        adjustment=AdjustmentEvidenceOut.model_validate(adjustment) if adjustment else None,
        opening_from_records=opening_inputs.SOURCE in (revision.operation or {}),
        branch_inventory_transfer=(
            (revision.operation or {}).get("workflow") == "inventory_branch_transfer"
        ),
        promotional_inventory_issue=(
            (revision.operation or {}).get("workflow") == "inventory_promotional_issue"
        ),
        purchase_transit_arrival=(revision.operation or {}).get("workflow")
        == "purchase_transit_arrival",
        linked_purchase_cost=(revision.operation or {}).get("workflow") == "linked_purchase_cost",
        purchase_cost_reclassification=(revision.operation or {}).get("workflow")
        == "purchase_cost_reclassification",
        purchase_receipt=journals.is_purchase_receipt_journal(journal),
        purchase_invoice=journal.purchase_invoice_id is not None,
        sales_dispatch=journal.sales_dispatch_id is not None,
        sales_invoice=journal.sales_invoice_id is not None,
        settlement=journal.settlement_id is not None,
        template_origin_id=journal.template_origin_id,
        correction_reason=revision.correction_reason,
        prior_year_treatment=revision.prior_year_treatment,
        treatment_reason=revision.treatment_reason,
        lines=[_line_out(line, branch_at(revision, line.position)) for line in lines],
        total_debit_irr=debit,
        total_credit_irr=credit,
        reverses_id=journal.reverses_id,
        replaces_id=journal.replaces_id,
        reversal_id=links.reversal_id,
        replacement_id=links.replacement_id,
        replacement=replacement,
        posted_by=journal.posted_by if posted_revision else None,
        posted_at=journal.posted_at if posted_revision else None,
        posted_period_version=journal.posted_period_version if posted_revision else None,
        posted_month_version=journal.posted_month_version if posted_revision else None,
    )


def _ledger_out[Row](basis: ledger_reports.Basis, rows: list[Row]) -> LedgerOut[Row]:
    return LedgerOut(
        fiscal_year=basis.fiscal_year,
        start_date=basis.start_date,
        end_date=basis.end_date,
        display_unit=basis.display_unit,
        settings_version=basis.settings_version,
        calculated_at=basis.calculated_at,
        policy_version=basis.policy_version,
        coverage_limited=basis.coverage_limited,
        coverage_reasons=basis.coverage_reasons,
        branch_id=basis.branch_id,
        rows=rows,
    )


router = APIRouter(prefix="/api/companies/{company_id}/journals", tags=["journals"])
reports = APIRouter(prefix="/api/companies/{company_id}/ledger", tags=["ledger"])


@router.get("/summaries")
def get_journal_summaries(
    company_id: uuid.UUID,
    actor: CurrentActor,
    fiscal_year: Year = None,
    status: JournalStatus | None = None,
    search: Annotated[str | None, Query(max_length=120)] = None,
    detail: Annotated[str | None, Query(max_length=240)] = None,
    detail_exact: bool = False,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[journals.JournalSummary]:
    with company_scope(actor, company_id) as (session, access):
        return journals.list_summaries(
            session, access, fiscal_year=fiscal_year, status=status, search=search,
            detail=detail, detail_exact=detail_exact,
            offset=offset, limit=limit,
        )


@router.get("", response_model=list[JournalOut])
def get_journals(
    company_id: uuid.UUID,
    actor: CurrentActor,
    fiscal_year: Year = None,
    status: JournalStatus | None = None,
    search: Annotated[str | None, Query(max_length=120)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[JournalOut]:
    with company_scope(actor, company_id) as (session, access):
        records = journals.list_journals(
            session,
            access,
            fiscal_year=fiscal_year,
            status=status,
            search=search,
            offset=offset,
            limit=limit,
        )
        return [journal_out(record) for record in records]


@router.post("", response_model=JournalOut, status_code=status.HTTP_201_CREATED)
def create_journal(
    company_id: uuid.UUID, body: CreateJournalRequest, actor: CurrentActor
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(
            journals.create_draft(
                session,
                access,
                request_key=body.request_key,
                kind=body.kind,
                draft=body.draft(),
            )
        )


class OpeningReviewRowOut(_Out):
    record_id: uuid.UUID
    kind: str
    code: str
    name: str
    branch_id: uuid.UUID | None
    branch_name: str | None
    field: Literal["receivable_irr", "payable_irr"]
    amount_irr: str
    side: Side
    reference: str
    account_code: str | None
    account_title: str | None
    issue: opening_inputs.Issue | None


class OpeningReviewOut(_Out):
    rows: list[OpeningReviewRowOut]
    token: str | None
    editable: bool
    limited: bool


@router.get("/opening-balances/{fiscal_year}/inputs")
def get_opening_inputs(
    company_id: uuid.UUID,
    fiscal_year: Annotated[int, Path(ge=1300, le=1700)],
    actor: CurrentActor,
) -> OpeningReviewOut:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        access.require("journals", "create")
        period = fiscal_carryforward.period_for_year(session, company_id, fiscal_year)
        rows, limited = opening_inputs.review(session, access, fiscal_year)
        can_prepare = access.branch_scope == "all" and access.can("chart_of_accounts", "view")
        return OpeningReviewOut(
            rows=[OpeningReviewRowOut.model_validate(row) for row in rows],
            editable=opening_inputs.availability(session, period),
            limited=limited or (bool(rows) and not can_prepare),
            token=opening_inputs.review_token(rows) if can_prepare and not limited else None,
        )


@router.post(
    "/opening-balances/{fiscal_year}", response_model=JournalOut,
    status_code=status.HTTP_201_CREATED,
)
def create_initial_opening(
    company_id: uuid.UUID,
    fiscal_year: Annotated[int, Path(ge=1300, le=1700)],
    body: OpeningBalancesRequest,
    actor: CurrentActor,
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(journals.create_initial_opening(
            session, access, fiscal_year=fiscal_year,
            request_key=body.request_key, balances=body.draft(),
            zero_balance_confirmed=body.zero_balance_confirmed,
            opening_inputs_token=body.opening_inputs_token,
            opening_line_branches=(
                tuple(body.opening_line_branches)
                if body.opening_line_branches is not None else None
            ),
        ))


@router.get("/{journal_id}", response_model=JournalOut)
def get_journal(company_id: uuid.UUID, journal_id: uuid.UUID, actor: CurrentActor) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(journals.journal_detail(session, access, journal_id))


@router.get(
    "/{journal_id}/opening-stock",
    response_model=list[opening_inventory.OpeningRow],
)
def get_opening_stock(
    company_id: uuid.UUID, journal_id: uuid.UUID, actor: CurrentActor,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> list[opening_inventory.OpeningRow]:
    with company_scope(actor, company_id) as (session, access):
        access.require("inventory", "view")
        record = journals.journal_detail(session, access, journal_id, version=version)
        if record.journal.reverses_id is not None:
            record = journals.journal_detail(session, access, record.journal.reverses_id)
        return opening_inventory.rows(record.revision.operation)


@router.put("/{journal_id}", response_model=JournalOut)
def update_journal(
    company_id: uuid.UUID,
    journal_id: uuid.UUID,
    body: UpdateJournalRequest,
    actor: CurrentActor,
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(
            journals.update_draft(
                session,
                access,
                journal_id=journal_id,
                version=body.version,
                draft=body.draft(),
            )
        )


@router.get("/{journal_id}/versions", response_model=list[int])
def get_journal_versions(
    company_id: uuid.UUID, journal_id: uuid.UUID, actor: CurrentActor
) -> list[int]:
    with company_scope(actor, company_id) as (session, access):
        return journals.journal_versions(session, access, journal_id)


@router.get("/{journal_id}/versions/{version}", response_model=JournalOut)
def get_journal_version(
    company_id: uuid.UUID,
    journal_id: uuid.UUID,
    version: Annotated[int, Path(ge=1)],
    actor: CurrentActor,
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(journals.journal_detail(session, access, journal_id, version=version))


@router.post(
    "/{journal_id}/copy-as-template", response_model=JournalOut, status_code=status.HTTP_201_CREATED
)
def copy_as_template(
    company_id: uuid.UUID,
    journal_id: uuid.UUID,
    body: CopyAsTemplateRequest,
    actor: CurrentActor,
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(
            journals.copy_as_template(
                session,
                access,
                journal_id=journal_id,
                request_key=body.request_key,
                document_date=body.document_date,
            )
        )


@router.post("/{journal_id}/post", response_model=JournalOut)
def post_journal(
    company_id: uuid.UUID,
    journal_id: uuid.UUID,
    body: PostJournalRequest,
    actor: CurrentActor,
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(
            journals.post(
                session,
                access,
                journal_id=journal_id,
                version=body.version,
                approved_digest=body.digest,
            )
        )


@router.post(
    "/{journal_id}/corrections", response_model=JournalOut, status_code=status.HTTP_201_CREATED
)
def create_correction(
    company_id: uuid.UUID,
    journal_id: uuid.UUID,
    body: CreateCorrectionRequest,
    actor: CurrentActor,
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(
            journals.create_correction(
                session,
                access,
                journal_id=journal_id,
                request_key=body.request_key,
                version=body.version,
                approved_digest=body.digest,
                document_date=body.document_date,
                reason=body.reason,
                replacement=body.replacement_value(),
                treatment=body.prior_year_treatment,
                treatment_reason=body.treatment_reason,
            )
        )


@router.put("/{journal_id}/correction", response_model=JournalOut)
def update_correction(
    company_id: uuid.UUID,
    journal_id: uuid.UUID,
    body: CorrectionRequest,
    actor: CurrentActor,
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(
            journals.update_correction(
                session,
                access,
                journal_id=journal_id,
                version=body.version,
                document_date=body.document_date,
                reason=body.reason,
                replacement=body.replacement_value(),
                treatment=body.prior_year_treatment,
                treatment_reason=body.treatment_reason,
            )
        )


@reports.get("/trial-balance", response_model=LedgerOut[TrialRowOut])
def get_trial_balance(
    company_id: uuid.UUID,
    actor: CurrentActor,
    fiscal_year: Year = None,
    start_date: date | None = None,
    end_date: date | None = None,
    branch_id: uuid.UUID | None = None,
) -> LedgerOut[TrialRowOut]:
    with company_scope(actor, company_id) as (session, access):
        result = ledger_reports.trial_balance(
            session,
            access,
            ledger_reports.Filters(fiscal_year, start_date, end_date, branch_id),
        )
        return _ledger_out(result.basis, [TrialRowOut.model_validate(row) for row in result.rows])


@reports.get("/activity", response_model=LedgerOut[ActivityRowOut])
def get_activity(
    company_id: uuid.UUID,
    actor: CurrentActor,
    fiscal_year: Year = None,
    start_date: date | None = None,
    end_date: date | None = None,
    branch_id: uuid.UUID | None = None,
    account_id: uuid.UUID | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> LedgerOut[ActivityRowOut]:
    with company_scope(actor, company_id) as (session, access):
        result = ledger_reports.activity(
            session,
            access,
            ledger_reports.Filters(fiscal_year, start_date, end_date, branch_id),
            account_id=account_id,
            offset=offset,
            limit=limit,
        )
        return _ledger_out(
            result.basis, [ActivityRowOut.model_validate(row) for row in result.rows]
        )


@reports.get("/dimension-balances", response_model=LedgerOut[DimensionRowOut])
def get_dimension_balances(
    company_id: uuid.UUID,
    actor: CurrentActor,
    dimension: ledger_reports.Dimension,
    fiscal_year: Year = None,
    start_date: date | None = None,
    end_date: date | None = None,
    branch_id: uuid.UUID | None = None,
) -> LedgerOut[DimensionRowOut]:
    with company_scope(actor, company_id) as (session, access):
        result = ledger_reports.dimension_balances(
            session,
            access,
            ledger_reports.Filters(fiscal_year, start_date, end_date, branch_id),
            dimension=dimension,
        )
        return _ledger_out(
            result.basis, [DimensionRowOut.model_validate(row) for row in result.rows]
        )


ROUTERS: tuple[APIRouter, ...] = (router, reports)

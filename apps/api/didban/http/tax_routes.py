"""VAT rule review, invoice previews, and fiscal evidence comparison."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, StringConstraints

from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest
from didban.http.security import CurrentActor
from didban.ledger.journal_inputs import money
from didban.tax import fiscal_comparisons, invoices, rates, vat_reconciliation
from didban.trade.orders import OrderKind

router = APIRouter(prefix="/api/companies/{company_id}/tax", tags=["tax"])
PositiveVersion = Annotated[int, Field(strict=True, ge=1, le=2147483647)]
FiscalId = Annotated[str, Field(strict=True, pattern=fiscal_comparisons.FISCAL_ID_PATTERN)]
Rial = Annotated[str, Field(strict=True, pattern=fiscal_comparisons.RIAL_PATTERN)]
IdentityCode = Annotated[str, Field(strict=True, pattern=fiscal_comparisons.ECONOMIC_CODE_PATTERN)]
SourceLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Offset = Annotated[int, Query(ge=0)]
Limit = Annotated[int, Query(ge=1, le=100)]


class RuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    previous_version: int = Field(strict=True, ge=0, lt=2147483647)
    effective_from: date
    effective_through: date
    treatment: rates.Treatment
    rate_percent: str = Field(strict=True, pattern=r"^[0-9]{1,3}(\.[0-9]{1,4})?$")
    source_authority: SourceLabel
    source_reference: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)
    ]
    source_issued_on: date
    scope_evidence: Reason


class ApproveRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    digest: Digest


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    approved_by: uuid.UUID
    approved_at: datetime


class RuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    item_id: uuid.UUID
    direction: OrderKind
    effective_from: date
    effective_through: date
    version: int
    treatment: rates.Treatment
    rate_percent: Annotated[Decimal, PlainSerializer(money, return_type=str)]
    source_authority: str
    source_reference: str
    source_issued_on: date
    scope_evidence: str
    digest: str
    created_by: uuid.UUID
    created_at: datetime
    approval: ApprovalOut | None = None

    @classmethod
    def from_record(cls, record: rates.RuleRecord) -> RuleOut:
        row, approved = record
        return cls.model_validate(row).model_copy(
            update={
                "approval": ApprovalOut.model_validate(approved) if approved else None,
            }
        )


class VatLineOut(BaseModel):
    line_id: uuid.UUID
    item_id: uuid.UUID
    basis_irr: str
    rule_id: uuid.UUID | None
    rule_version: int | None
    treatment: rates.Treatment | None
    rate_percent: str | None
    calculated_vat_irr: str | None


class VatPreviewOut(BaseModel):
    invoice_id: uuid.UUID
    document_date: date
    branch_id: uuid.UUID | None
    basis: Literal["invoice_prices", "prepared_invoice_lines", "posted_invoice_lines"]
    journal_id: uuid.UUID | None
    journal_version: int | None
    journal_digest: str | None
    basis_irr: str
    calculated_vat_irr: str | None
    covered_vat_irr: str
    fractional_rial: bool
    lines: list[VatLineOut]


class InvoiceLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: uuid.UUID
    invoice_id: uuid.UUID
    journal_version: PositiveVersion
    journal_digest: Digest


class ObservationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_version: SourceLabel
    document_date: date
    company_economic_code: IdentityCode | None = None
    counterparty_economic_code: IdentityCode | None = None
    net_irr: Rial
    vat_irr: Rial
    other_levies_irr: Rial
    gross_irr: Rial
    observed_status: fiscal_comparisons.ObservationStatus
    status_reference: SourceLabel | None = None
    reason: Reason | None = None

    def observation(self) -> fiscal_comparisons.Observation:
        amounts = ("net_irr", "vat_irr", "other_levies_irr", "gross_irr")
        data = self.model_dump()
        return fiscal_comparisons.Observation(
            **{
                **data,
                **{name: Decimal(data[name]) for name in amounts},
            }
        )


class CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    direction: OrderKind
    branch_id: uuid.UUID | None = None
    fiscal_id: FiscalId
    subject: fiscal_comparisons.Subject
    reference_fiscal_id: FiscalId | None = None
    source_sha256: Digest
    source_row: PositiveVersion
    observation: ObservationIn
    invoice: InvoiceLinkIn | None = None

    def comparison(self) -> fiscal_comparisons.ComparisonInput:
        return fiscal_comparisons.ComparisonInput(
            self.direction,
            self.branch_id,
            self.fiscal_id,
            self.subject,
            self.reference_fiscal_id,
            self.source_sha256,
            self.source_row,
            self.observation.observation(),
            fiscal_comparisons.InvoiceLink(**self.invoice.model_dump()) if self.invoice else None,
        )


class FiscalSnapshotOut(BaseModel):
    comparison_status: fiscal_comparisons.ComparisonStatus
    reference_found: bool | None
    differences: list[str]
    coverage_gaps: list[str]
    local: dict[str, str | None] | None = None
    order_id: uuid.UUID | None = None
    invoice_reference: str | None = None
    journal_digest: str | None = None
    journal_number: str | None = None
    journal_positions: list[int] | None = None
    company_settings_version: int | None = None


class ComparisonOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    direction: OrderKind
    branch_id: uuid.UUID | None
    fiscal_id: str
    subject: fiscal_comparisons.Subject
    reference_fiscal_id: str | None
    source_sha256: str
    source_row: int
    version: int
    supersedes_id: uuid.UUID | None
    observed: ObservationIn
    invoice_id: uuid.UUID | None
    journal_id: uuid.UUID | None
    journal_version: int | None
    snapshot: FiscalSnapshotOut
    created_by: uuid.UUID
    created_at: datetime


@router.post("/vat/items/{item_id}/{direction}/rules", status_code=status.HTTP_201_CREATED)
def create_vat_rule(
    company_id: uuid.UUID,
    item_id: uuid.UUID,
    direction: OrderKind,
    body: RuleRequest,
    actor: CurrentActor,
) -> RuleOut:
    value = rates.RuleInput(**{**body.model_dump(), "rate_percent": Decimal(body.rate_percent)})
    with company_scope(actor, company_id) as (session, access):
        return RuleOut.from_record(rates.revise(session, access, item_id, direction, value))


@router.get("/vat/items/{item_id}/{direction}/rules")
def list_vat_rules(
    company_id: uuid.UUID,
    item_id: uuid.UUID,
    direction: OrderKind,
    actor: CurrentActor,
    offset: Offset = 0,
    limit: Limit = 50,
) -> list[RuleOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            RuleOut.from_record(record)
            for record in rates.versions(
                session,
                access,
                item_id,
                direction,
                offset=offset,
                limit=limit,
            )
        ]


@router.get("/vat/rules")
def list_all_vat_rules(
    company_id: uuid.UUID, actor: CurrentActor, offset: Offset = 0, limit: Limit = 50,
) -> list[RuleOut]:
    with company_scope(actor, company_id) as (session, access):
        return [RuleOut.from_record(record) for record in
                rates.all_versions(session, access, offset=offset, limit=limit)]


@router.post("/vat/rules/{rule_id}/approve")
def approve_vat_rule(
    company_id: uuid.UUID,
    rule_id: uuid.UUID,
    body: ApproveRuleRequest,
    actor: CurrentActor,
) -> RuleOut:
    with company_scope(actor, company_id) as (session, access):
        return RuleOut.from_record(rates.approve(session, access, rule_id, body.digest))


@router.get("/vat/rules/{rule_id}")
def vat_rule_detail(company_id: uuid.UUID, rule_id: uuid.UUID, actor: CurrentActor) -> RuleOut:
    with company_scope(actor, company_id) as (session, access):
        return RuleOut.from_record(rates.get(session, access, rule_id))


@router.get("/vat/reconciliation")
def reconcile_vat(
    company_id: uuid.UUID, through_date: date, actor: CurrentActor,
    branch_id: uuid.UUID | None = None,
) -> vat_reconciliation.Reconciliation:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return vat_reconciliation.report(session, access, through_date, branch_id)


@router.get("/vat/invoices/{direction}/{order_id}/{invoice_id}/preview")
def preview_invoice_vat(
    company_id: uuid.UUID,
    direction: OrderKind,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    actor: CurrentActor,
) -> VatPreviewOut:
    with company_scope(actor, company_id) as (session, access):
        preview = invoices.preview(session, access, direction, order_id, invoice_id)
        invoice, journal = preview.source.invoice, preview.source.journal
        basis = "invoice_prices"
        if journal is not None:
            basis = "posted_invoice_lines" if preview.source.posted else "prepared_invoice_lines"
        lines = []
        for line in preview.lines:
            rule, vat = line.rule, line.calculated_vat_irr
            lines.append(
                VatLineOut(
                    line_id=line.line_id,
                    item_id=line.item_id,
                    basis_irr=money(line.basis_irr),
                    rule_id=rule.id if rule else None,
                    rule_version=rule.version if rule else None,
                    treatment=rule.treatment if rule else None,
                    rate_percent=money(rule.rate_percent) if rule else None,
                    calculated_vat_irr=money(vat) if vat is not None else None,
                )
            )
        return VatPreviewOut(
            invoice_id=invoice.id,
            document_date=invoice.document_date,
            branch_id=invoice.branch_id,
            basis=basis,
            journal_id=journal.id if journal else None,
            journal_version=journal.version if journal else None,
            journal_digest=journal.digest if journal else None,
            basis_irr=money(preview.basis_irr),
            calculated_vat_irr=money(preview.calculated_vat_irr)
            if preview.calculated_vat_irr is not None
            else None,
            covered_vat_irr=money(preview.covered_vat_irr),
            fractional_rial=preview.fractional_rial,
            lines=lines,
        )


@router.post("/fiscal-comparisons", status_code=status.HTTP_201_CREATED)
def compare_fiscal_invoice(
    company_id: uuid.UUID,
    body: CompareRequest,
    actor: CurrentActor,
) -> ComparisonOut:
    with company_scope(actor, company_id) as (session, access):
        return ComparisonOut.model_validate(
            fiscal_comparisons.compare(
                session,
                access,
                body.comparison(),
            )
        )


@router.get("/fiscal-comparisons")
def fiscal_comparison_history(
    company_id: uuid.UUID,
    direction: OrderKind,
    actor: CurrentActor,
    fiscal_id: FiscalId | None = None,
    comparison_status: fiscal_comparisons.ComparisonStatus | None = None,
    offset: Offset = 0,
    limit: Limit = 50,
) -> list[ComparisonOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            ComparisonOut.model_validate(row)
            for row in fiscal_comparisons.history(
                session,
                access,
                direction,
                fiscal_id=fiscal_id,
                comparison_status=comparison_status,
                offset=offset,
                limit=limit,
            )
        ]


@router.get("/fiscal-comparisons/{comparison_id}")
def fiscal_comparison_detail(
    company_id: uuid.UUID,
    comparison_id: uuid.UUID,
    actor: CurrentActor,
) -> ComparisonOut:
    with company_scope(actor, company_id) as (session, access):
        return ComparisonOut.model_validate(fiscal_comparisons.get(session, access, comparison_id))


@router.post(
    "/fiscal-comparisons/{comparison_id}/link-invoice", status_code=status.HTTP_201_CREATED
)
def link_fiscal_invoice(
    company_id: uuid.UUID,
    comparison_id: uuid.UUID,
    body: InvoiceLinkIn,
    actor: CurrentActor,
) -> ComparisonOut:
    with company_scope(actor, company_id) as (session, access):
        return ComparisonOut.model_validate(
            fiscal_comparisons.link_invoice(
                session,
                access,
                comparison_id,
                fiscal_comparisons.InvoiceLink(**body.model_dump()),
            )
        )


class UnmatchedInvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    invoice_id: uuid.UUID
    order_id: uuid.UUID
    branch_id: uuid.UUID | None
    document_date: date
    invoice_reference: str
    journal_id: uuid.UUID
    journal_version: int
    journal_digest: str
    recorded_gross_irr: Annotated[Decimal, PlainSerializer(money, return_type=str)]


@router.get("/fiscal-unmatched-invoices")
def fiscal_unmatched_invoices(
    company_id: uuid.UUID,
    direction: OrderKind,
    actor: CurrentActor,
    fiscal_year: Annotated[int, Query(ge=1, le=9999)],
    branch_id: uuid.UUID | None = None,
    offset: Offset = 0,
    limit: Limit = 50,
) -> list[UnmatchedInvoiceOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            UnmatchedInvoiceOut.model_validate(row)
            for row in fiscal_comparisons.unmatched_invoices(
                session,
                access,
                direction,
                fiscal_year,
                branch_id=branch_id,
                offset=offset,
                limit=limit,
            )
        ]

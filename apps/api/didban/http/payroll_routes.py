"""Confidential employment, attendance, and monthly payroll accrual API."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Path, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from didban.errors import NotFoundError
from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest, JournalOut, journal_out
from didban.http.security import CurrentActor
from didban.http.treasury_routes import ISODate
from didban.ledger import journals
from didban.ledger.journal_inputs import money
from didban.payroll import (
    accruals,
    calculation,
    entitlements,
    monthly,
    payments,
    personnel,
    remittances,
)
from didban.persistence.payroll_models import EmploymentAgreement

router = APIRouter(
    prefix="/api/companies/{company_id}/payroll/employees/{employee_id}",
    tags=["payroll"],
)
remittance_router = APIRouter(
    prefix="/api/companies/{company_id}/payroll/remittances", tags=["payroll remittances"],
)
rules_router = APIRouter(
    prefix="/api/companies/{company_id}/payroll/annual-rules", tags=["payroll"],
)

Version = Annotated[int, Field(ge=0, strict=True)]
DraftVersion = Annotated[int, Field(ge=1, strict=True)]
Rial = Annotated[str, Field(strict=True, pattern=personnel.RIAL_PATTERN)]
Minutes = Annotated[int, Field(ge=0, le=personnel.DAY_MINUTES, strict=True)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Terms = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Evidence = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
Reference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
FiscalYear = Annotated[int, Path(ge=1, le=9999)]
FiscalMonth = Annotated[int, Path(ge=1, le=12)]
RequestKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=160)]


class RemittanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year: Annotated[int, Field(strict=True, ge=1, le=9999)]
    month: Annotated[int, Field(strict=True, ge=1, le=12)]
    branch_id: uuid.UUID | None = None
    kind: remittances.Kind
    paid_on: ISODate
    instrument_kind: remittances.InstrumentKind
    instrument_id: uuid.UUID
    amount_irr: Rial
    reference: Reference
    evidence: Evidence


class RemittanceOut(BaseModel):
    journal: JournalOut
    year: int
    month: int
    kind: remittances.Kind
    amount_irr: str
    instrument_id: uuid.UUID
    reference: str
    evidence: str


def _remittance(record: journals.JournalRecord) -> RemittanceOut:
    operation = record.revision.operation
    if not remittances.managed(operation):
        raise NotFoundError("payroll remittance not found")
    return RemittanceOut(journal=journal_out(record), **{
        name: operation[name] for name in RemittanceOut.model_fields if name != "journal"
    })


@remittance_router.post("", status_code=201)
def create_remittance(
    company_id: uuid.UUID, body: RemittanceRequest, actor: CurrentActor, request_key: RequestKey,
) -> RemittanceOut:
    with company_scope(actor, company_id) as (session, access):
        return _remittance(remittances.create(
            session, access, remittances.RemittanceInput(**body.model_dump()), request_key,
        ))


@remittance_router.get("/{journal_id}")
def get_remittance(
    company_id: uuid.UUID, journal_id: uuid.UUID, actor: CurrentActor,
) -> RemittanceOut:
    with company_scope(actor, company_id) as (session, access):
        access.require("payroll", "view")
        return _remittance(journals.journal_detail(session, access, journal_id))


class AgreementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Version
    reference: Reference
    signed_on: ISODate
    effective_from: ISODate
    effective_through: ISODate | None = None
    job_title: Text
    workplace: Text
    wage_basis: personnel.WageBasis
    base_wage_irr: Rial
    fixed_benefits_irr: Rial | None = None
    wage_day_minutes: Annotated[int, Field(strict=True, ge=1, le=1440)] | None = None
    working_terms: Terms
    additional_terms: Terms | None = None
    evidence: Evidence


class AgreementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    employee_id: uuid.UUID
    branch_id: uuid.UUID | None
    version: int
    reference: str
    signed_on: date
    effective_from: date
    effective_through: date | None
    job_title: str
    workplace: str
    wage_basis: personnel.WageBasis
    base_wage_irr: str
    fixed_benefits_irr: str | None
    wage_day_minutes: int | None
    working_terms: str
    additional_terms: str | None
    evidence: str
    created_by: uuid.UUID
    created_at: datetime

    @classmethod
    def from_record(cls, row: EmploymentAgreement) -> AgreementOut:
        return cls(
            employee_id=row.employee_id,
            branch_id=row.branch_id,
            version=row.version,
            reference=row.reference,
            signed_on=row.signed_on,
            effective_from=row.effective_from,
            effective_through=row.effective_through,
            job_title=row.job_title,
            workplace=row.workplace,
            wage_basis=row.wage_basis,
            base_wage_irr=money(row.base_wage_irr),
            fixed_benefits_irr=(
                money(row.fixed_benefits_irr) if row.fixed_benefits_irr is not None else None
            ),
            wage_day_minutes=row.wage_day_minutes,
            working_terms=row.working_terms,
            additional_terms=row.additional_terms,
            evidence=row.evidence,
            created_by=row.created_by,
            created_at=row.created_at,
        )


class AttendanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Version
    regular_minutes: Minutes = 0
    overtime_minutes: Minutes = 0
    paid_leave_minutes: Minutes = 0
    unpaid_leave_minutes: Minutes = 0
    evidence: Evidence


class AttendanceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    employee_id: uuid.UUID
    work_date: date
    version: int
    agreement_version: int
    regular_minutes: int
    overtime_minutes: int
    paid_leave_minutes: int
    unpaid_leave_minutes: int
    evidence: str
    created_by: uuid.UUID
    created_at: datetime


Days = Annotated[int, Field(ge=0, le=31, strict=True)]
MonthMinutes = Annotated[int, Field(ge=0, le=31 * personnel.DAY_MINUTES, strict=True)]
Rate = Annotated[int, Field(ge=0, le=10_000, strict=True)]


class WorkSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agreement_version: DraftVersion
    absence_days: Days
    units: Annotated[int, Field(ge=0, le=10**12, strict=True)] = 0


class DirectSegment(WorkSegment):
    worked_days: Days
    paid_days: Days
    paid_rest_days: Days = 0
    regular_minutes: MonthMinutes
    overtime_minutes: MonthMinutes
    paid_leave_minutes: MonthMinutes
    unpaid_leave_minutes: MonthMinutes
    shortage_minutes: MonthMinutes


class DailySegment(WorkSegment):
    paid_rest_days: Days
    unpaid_days: Days


class WorkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Version
    source_digest: Digest
    evidence: Evidence


class DirectRequest(WorkRequest):
    method: Literal["direct"]
    segments: Annotated[list[DirectSegment], Field(min_length=1, max_length=31)]


class DailyRequest(WorkRequest):
    method: Literal["daily"]
    segments: Annotated[list[DailySegment], Field(min_length=1, max_length=31)]


class WorkState(BaseModel):
    source: dict
    source_digest: Digest
    segments: list[dict]
    version: Version
    saved: dict | None
    direct: dict | None
    stale: bool
    closed: bool
    journal_version: DraftVersion | None
    confirmed: bool


class TaxBandRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    upper_irr: Rial | None
    rate_bps: Rate


class RulesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    effective_from: ISODate
    effective_through: ISODate
    evidence: Evidence
    employee_bps: Rate
    employer_bps: Rate
    insurance_excluded_irr: Rial
    insurance_cap_irr: Rial | None
    tax_excluded_irr: Rial
    tax_bands: Annotated[list[TaxBandRequest], Field(min_length=1, max_length=20)]
    overtime_bps: Annotated[int, Field(ge=14_000, le=100_000, strict=True)]
    bonus_irr: Rial
    payment_due_date: ISODate | None

    def values(self) -> calculation.Rules:
        return calculation.Rules(
            **self.model_dump(exclude={"tax_bands"}),
            tax_bands=tuple(calculation.TaxBand(**row.model_dump()) for row in self.tax_bands),
        )


class AnnualRules(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Version
    minimum_daily_irr: Rial
    annual_leave_days: Annotated[int, Field(ge=0, le=366, strict=True)]
    severance_days: Annotated[int, Field(ge=1, le=366, strict=True)]
    overtime_bps: Annotated[int, Field(ge=14_000, le=100_000, strict=True)]
    include_fixed_benefits: Annotated[bool, Field(strict=True)]
    evidence: Evidence


class BenefitApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    digest: Digest


class CalculationMonth(BaseModel):
    month: int
    start: date
    end: date
    closed: bool
    status: Literal["missing", "stale", "outside", "terms", "rules", "posted", "calculated"]
    amount_irr: str | None
    approved_irr: str | None = None
    approved_digest: str | None = None
    work_version: int | None
    work: dict | None
    journal_id: uuid.UUID | None = None
    journal_version: int | None = None
    journal_digest: str | None = None


class EntitlementOut(BaseModel):
    company_id: uuid.UUID
    employee_id: uuid.UUID
    year: int
    month: int | None
    kind: entitlements.Kind
    policy: str
    rules: AnnualRules | None
    year_days: int
    rows: list[CalculationMonth]
    details: dict
    complete: bool
    total_irr: str | None
    approved_irr: str
    balance_irr: str | None
    locked: bool
    digest: Digest
    approved_at: datetime | None = None
    approved_by: uuid.UUID | None = None


@rules_router.get("/{year}")
def get_annual_rules(
    company_id: uuid.UUID, year: FiscalYear, actor: CurrentActor,
) -> AnnualRules | None:
    with company_scope(actor, company_id) as (session, access):
        rules = entitlements.rules_for_year(session, access, year)
        return AnnualRules(**rules) if rules else None


@rules_router.put("/{year}")
def save_annual_rules(
    company_id: uuid.UUID, year: FiscalYear, body: AnnualRules, actor: CurrentActor,
) -> AnnualRules:
    with company_scope(actor, company_id) as (session, access):
        return AnnualRules(**entitlements.save_rules(
            session, access, year, entitlements.Rules(**body.model_dump()),
        ))


@router.get("/calculations/{year}/{kind}")
def get_entitlement(
    company_id: uuid.UUID, employee_id: uuid.UUID, year: FiscalYear, kind: entitlements.Kind,
    actor: CurrentActor, month: Annotated[int | None, Query(ge=1, le=12)] = None,
) -> EntitlementOut:
    with company_scope(actor, company_id) as (session, access):
        return EntitlementOut(**entitlements.preview(
            session, access, employee_id, year, kind, month,
        ))


@router.post("/calculations/{year}/{kind}/approve")
def approve_entitlement(
    company_id: uuid.UUID, employee_id: uuid.UUID, year: FiscalYear,
    kind: Literal["holiday", "severance", "leave"], body: BenefitApproval,
    actor: CurrentActor, month: Annotated[int | None, Query(ge=1, le=12)] = None,
) -> EntitlementOut:
    with company_scope(actor, company_id) as (session, access):
        return EntitlementOut(**entitlements.approve(
            session, access, employee_id, year, kind, month, body.digest,
        ))


class CalculationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: DraftVersion
    rules: RulesRequest


class ConfirmRequest(CalculationRequest):
    digest: Digest


class CalculationOut(BaseModel):
    work_version: DraftVersion
    journal_version: DraftVersion | None
    work: dict
    policy: str
    rules: RulesRequest
    bases: dict[str, str]
    breakdown: list[dict[str, str]]
    amounts: dict[str, str]
    digest: Digest


class ComponentsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_wage_irr: Rial
    overtime_irr: Rial = "0"
    benefits_irr: Rial = "0"
    bonus_irr: Rial = "0"
    severance_irr: Rial = "0"
    employee_insurance_irr: Rial = "0"
    employer_insurance_irr: Rial = "0"
    payroll_tax_irr: Rial = "0"


class TerminationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agreement_version: DraftVersion
    last_work_day: ISODate
    evidence: Evidence
    provision_irr: Rial = "0"


class PrepareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: DraftVersion | None
    components: ComponentsRequest
    attendance_evidence: Evidence
    rates_evidence: Evidence
    payment_due_date: ISODate | None = None
    termination: TerminationRequest | None = None


class PostRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: DraftVersion
    digest: Digest


class PayslipOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    fiscal_year: int
    fiscal_month: int
    evidence: dict[str, object]
    journal: JournalOut


class PaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    payment_date: ISODate
    instrument_kind: payments.InstrumentKind
    instrument_id: uuid.UUID
    amount_irr: Rial
    reference: Reference
    evidence: Evidence


class PreparePaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: DraftVersion


class PaymentOut(BaseModel):
    id: uuid.UUID
    slip_id: uuid.UUID
    payment_date: date
    instrument_kind: payments.InstrumentKind
    instrument_id: uuid.UUID
    amount_irr: str
    reference: str
    evidence: str
    journal: JournalOut


def _payment(record: payments.PaymentRecord) -> PaymentOut:
    row = record.payment
    return PaymentOut(
        id=row.id,
        slip_id=row.slip_id,
        payment_date=row.payment_date,
        instrument_kind=row.instrument_kind,
        instrument_id=row.instrument_id,
        amount_irr=money(row.amount_irr),
        reference=row.reference,
        evidence=row.evidence,
        journal=journal_out(record.journal),
    )


def _payslip(record: accruals.PayslipRecord) -> PayslipOut:
    return PayslipOut(
        id=record.slip.id,
        employee_id=record.slip.employee_id,
        fiscal_year=record.slip.fiscal_year,
        fiscal_month=record.slip.fiscal_month,
        evidence=record.evidence,
        journal=journal_out(record.journal),
    )


@router.get("/agreements", response_model=list[AgreementOut])
def get_agreements(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    actor: CurrentActor,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[AgreementOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            AgreementOut.from_record(row)
            for row in personnel.agreements(
                session, access, employee_id, limit=limit, offset=offset
            )
        ]


@router.post("/agreements", response_model=AgreementOut, status_code=201)
def save_agreement(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    body: AgreementRequest,
    actor: CurrentActor,
) -> AgreementOut:
    with company_scope(actor, company_id) as (session, access):
        return AgreementOut.from_record(
            personnel.save_agreement(
                session, access, employee_id, personnel.AgreementInput(**body.model_dump())
            )
        )


@router.get("/attendance", response_model=list[AttendanceOut])
def get_attendance(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    actor: CurrentActor,
    start_date: Annotated[ISODate, Query()],
    end_date: Annotated[ISODate, Query()],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[AttendanceOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = personnel.attendance(
            session, access, employee_id, start_date, end_date, offset=offset, limit=limit
        )
        return [AttendanceOut.model_validate(row) for row in rows]


@router.put("/attendance/{work_date}", response_model=AttendanceOut)
def save_attendance(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    work_date: ISODate,
    body: AttendanceRequest,
    actor: CurrentActor,
) -> AttendanceOut:
    with company_scope(actor, company_id) as (session, access):
        return AttendanceOut.model_validate(
            personnel.save_attendance(
                session,
                access,
                employee_id,
                work_date,
                personnel.AttendanceInput(**body.model_dump()),
            )
        )


@router.get("/monthly-work/{year}/{month}")
def get_monthly_work(
    company_id: uuid.UUID, employee_id: uuid.UUID, year: FiscalYear, month: FiscalMonth,
    actor: CurrentActor,
) -> WorkState:
    with company_scope(actor, company_id) as (session, access):
        return WorkState(**monthly.state(session, access, employee_id, year, month))


@router.put("/monthly-work/{year}/{month}")
def save_monthly_work(
    company_id: uuid.UUID, employee_id: uuid.UUID, year: FiscalYear, month: FiscalMonth,
    actor: CurrentActor,
    body: Annotated[DirectRequest | DailyRequest, Field(discriminator="method")],
) -> WorkState:
    segment_type = monthly.Totals if isinstance(body, DirectRequest) else monthly.DailyCoverage
    entry = monthly.Entry(
        body.version, body.source_digest, body.evidence, body.method,
        [segment_type(**row.model_dump()) for row in body.segments],
    )
    with company_scope(actor, company_id) as (session, access):
        return WorkState(**monthly.save(session, access, employee_id, year, month, entry))


@router.post("/monthly-work/{year}/{month}/preview")
def preview_calculation(
    company_id: uuid.UUID, employee_id: uuid.UUID, year: FiscalYear, month: FiscalMonth,
    actor: CurrentActor, body: CalculationRequest,
) -> CalculationOut:
    with company_scope(actor, company_id) as (session, access):
        result = monthly.preview(
            session, access, employee_id, year, month, body.version, body.rules.values(),
        )
        return CalculationOut.model_validate(result)


@router.post("/monthly-work/{year}/{month}/confirm")
def confirm_monthly_work(
    company_id: uuid.UUID, employee_id: uuid.UUID, year: FiscalYear, month: FiscalMonth,
    actor: CurrentActor, body: ConfirmRequest,
) -> PayslipOut:
    with company_scope(actor, company_id) as (session, access):
        return _payslip(monthly.confirm(
            session, access, employee_id, year, month, body.version, body.rules.values(),
            body.digest,
        ))


@router.get("/payslips/{year}/{month}", response_model=PayslipOut)
def get_payslip(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    year: FiscalYear,
    month: FiscalMonth,
    actor: CurrentActor,
) -> PayslipOut:
    with company_scope(actor, company_id) as (session, access):
        return _payslip(accruals.get(session, access, employee_id, year, month))


@router.put("/payslips/{year}/{month}", response_model=PayslipOut)
def prepare_payslip(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    year: FiscalYear,
    month: FiscalMonth,
    body: PrepareRequest,
    actor: CurrentActor,
) -> PayslipOut:
    review = accruals.Preparation(
        body.version,
        accruals.Components(**body.components.model_dump()),
        body.attendance_evidence,
        body.rates_evidence,
        body.payment_due_date,
        accruals.Termination(**body.termination.model_dump())
        if body.termination is not None else None,
    )
    with company_scope(actor, company_id) as (session, access):
        return _payslip(accruals.prepare(session, access, employee_id, year, month, review))


@router.post("/payslips/{year}/{month}/post", response_model=PayslipOut)
def post_payslip(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    year: FiscalYear,
    month: FiscalMonth,
    body: PostRequest,
    actor: CurrentActor,
) -> PayslipOut:
    with company_scope(actor, company_id) as (session, access):
        return _payslip(
            accruals.post(
                session, access, employee_id, year, month, version=body.version, digest=body.digest
            )
        )


@router.get("/payslips/{year}/{month}/payments", response_model=list[PaymentOut])
def get_payments(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    year: FiscalYear,
    month: FiscalMonth,
    actor: CurrentActor,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> list[PaymentOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            _payment(row)
            for row in payments.list_payments(
                session,
                access,
                employee_id,
                year,
                month,
                offset=offset,
                limit=limit,
            )
        ]


@router.post("/payslips/{year}/{month}/payments", response_model=PaymentOut, status_code=201)
def create_payment(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    year: FiscalYear,
    month: FiscalMonth,
    body: PaymentRequest,
    request_key: RequestKey,
    actor: CurrentActor,
) -> PaymentOut:
    with company_scope(actor, company_id) as (session, access):
        return _payment(
            payments.create(
                session,
                access,
                employee_id,
                year,
                month,
                request_key=request_key,
                values=payments.PaymentInput(**body.model_dump()),
            )
        )


@router.put("/payslips/{year}/{month}/payments/{payment_id}", response_model=PaymentOut)
def prepare_payment(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    year: FiscalYear,
    month: FiscalMonth,
    payment_id: uuid.UUID,
    body: PreparePaymentRequest,
    actor: CurrentActor,
) -> PaymentOut:
    with company_scope(actor, company_id) as (session, access):
        return _payment(
            payments.prepare(
                session,
                access,
                employee_id,
                year,
                month,
                payment_id=payment_id,
                version=body.version,
            )
        )


@router.post("/payslips/{year}/{month}/payments/{payment_id}/post", response_model=PaymentOut)
def post_payment(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    year: FiscalYear,
    month: FiscalMonth,
    payment_id: uuid.UUID,
    body: PostRequest,
    actor: CurrentActor,
) -> PaymentOut:
    with company_scope(actor, company_id) as (session, access):
        return _payment(
            payments.post(
                session,
                access,
                employee_id,
                year,
                month,
                payment_id=payment_id,
                version=body.version,
                approved_digest=body.digest,
            )
        )

"""Fixed asset registration, commissioning and period depreciation API."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from didban.errors import NotFoundError
from didban.fixed_assets import (
    depreciation,
    impairment_basis,
    impairments,
    production,
    purchases,
    register,
    retirements,
)
from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest, JournalOut, journal_out
from didban.http.security import CurrentActor
from didban.http.trade_order_routes import RequestKey
from didban.http.treasury_routes import ISODate
from didban.ledger.journal_inputs import money
from didban.ledger.journals import JournalRecord
from didban.persistence.fixed_asset_models import FixedAsset

router = APIRouter(prefix="/api/companies/{company_id}/fixed-assets", tags=["fixed assets"])

Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ShortReference = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
Evidence = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
Rial = Annotated[str, Field(strict=True, pattern=register.RIAL_PATTERN)]
Position = Annotated[int, Field(strict=True, ge=1)]
Version = Annotated[int, Field(strict=True, ge=1)]
Year = Annotated[int, Path(ge=1, le=9999)]
Month = Annotated[int, Path(ge=1, le=12)]


UsefulDays = Annotated[int, Field(strict=True, ge=1, le=register.MAX_LIFE_DAYS)]


class CategoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code
    name: Name
    cost_account_id: uuid.UUID
    accumulated_account_id: uuid.UUID | None = None
    expense_account_id: uuid.UUID | None = None
    life_days: UsefulDays | None = None
    depreciation_method: register.DepreciationMethod | None = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    cost_account_id: uuid.UUID
    accumulated_account_id: uuid.UUID | None
    expense_account_id: uuid.UUID | None
    life_days: int | None
    depreciation_method: register.DepreciationMethod | None


class AssetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code
    name: Name
    category_id: uuid.UUID
    parent_asset_id: uuid.UUID | None = None
    serial_number: ShortReference | None = None
    location: Name
    custodian: Name | None = None
    acquired_on: ISODate
    basis: register.Basis
    source_journal_id: uuid.UUID
    cost_position: Position
    cost_irr: Rial
    accumulated_position: Position | None = None
    opening_accumulated_irr: Rial = "0"
    evidence: Evidence


class CommissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    in_service_on: ISODate
    method: register.Method
    life_days: UsefulDays | None = None
    expected_units: Rial | None = None
    residual_irr: Rial
    evidence: Evidence


class CommissionOut(BaseModel):
    id: uuid.UUID
    in_service_on: date
    method: register.Method
    life_days: int | None
    expected_units: str | None
    residual_irr: str
    evidence: str


class CustodyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Annotated[int, Field(strict=True, ge=0)]
    moved_on: ISODate
    location: Name
    custodian: Name | None = None
    evidence: Evidence


class CustodyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    version: int
    moved_on: date
    location: str
    custodian: str | None
    evidence: str | None


class AssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    category_id: uuid.UUID
    purchase_line_id: uuid.UUID | None
    purchase_unit: int | None
    parent_asset_id: uuid.UUID | None
    serial_number: str | None
    location: str
    custodian: str | None
    branch_id: uuid.UUID | None
    acquired_on: date
    recognized_on: date
    basis: register.Basis
    source_journal_id: uuid.UUID
    source_version: int
    cost_position: int
    accumulated_position: int | None
    cost_irr: str
    opening_accumulated_irr: str
    evidence: str

    @classmethod
    def from_record(cls, row: FixedAsset) -> AssetOut:
        return cls.model_validate(
            {
                **{
                    name: getattr(row, name)
                    for name in cls.model_fields
                    if not name.endswith("_irr")
                },
                "cost_irr": money(row.cost_irr),
                "opening_accumulated_irr": money(row.opening_accumulated_irr),
            }
        )


class PositionOut(BaseModel):
    asset: AssetOut
    purchase: purchases.InvoiceSource | None
    as_of: date | None
    commissioning: CommissionOut | None
    custody: CustodyOut
    retired_on: date | None
    accumulated_irr: str
    impairment_irr: str
    carrying_irr: str


class ProductionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Annotated[int, Field(strict=True, ge=0)]
    units: Rial
    evidence: Evidence


class ProductionOut(BaseModel):
    version: int
    units: str
    evidence: str

    @classmethod
    def from_record(cls, item: production.Output) -> ProductionOut:
        return cls(version=item.version, units=money(item.units), evidence=item.evidence)


class PrepareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Version | None


class PostRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Version
    digest: Digest


class DepreciationOut(BaseModel):
    depreciation_id: uuid.UUID
    quote: depreciation.Quote
    journal: JournalOut


class RetirementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Version | None
    retired_on: ISODate
    reason: Evidence
    evidence: Evidence
    proceeds_irr: Rial = "0"
    instrument_kind: retirements.InstrumentKind | None = None
    instrument_id: uuid.UUID | None = None


class RetirementOut(BaseModel):
    retirement_id: uuid.UUID
    retired_on: date
    reason: str
    evidence: str
    proceeds_irr: str
    gain_irr: str
    loss_irr: str
    instrument_id: uuid.UUID | None
    instrument_kind: retirements.InstrumentKind | None
    journal: JournalOut


class ImpairmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    effective_on: ISODate
    recoverable_irr: Rial
    residual_irr: Rial
    contra_account_id: uuid.UUID
    result_account_id: uuid.UUID
    evidence: Evidence
    reason: Evidence


class ImpairmentOut(ImpairmentRequest):
    asset_id: uuid.UUID
    carrying_before_irr: str
    carrying_irr: str
    change_irr: str
    impairment_irr: str
    current_depreciation_irr: str
    journal: JournalOut


def _impairment(record: JournalRecord) -> ImpairmentOut:
    return ImpairmentOut.model_validate({
        **{
            key: value for key, value in record.revision.operation.items()
            if key in ImpairmentOut.model_fields
        },
        "journal": journal_out(record),
    })


def _retirement(record: retirements.RetirementRecord) -> RetirementOut:
    return RetirementOut(
        retirement_id=record.item.id,
        retired_on=record.item.retired_on,
        reason=record.item.reason,
        evidence=record.item.evidence,
        proceeds_irr=money(record.item.proceeds_irr),
        gain_irr=record.journal.revision.operation.get("gain_irr", "0"),
        loss_irr=record.journal.revision.operation["loss_irr"],
        instrument_id=record.item.instrument_id,
        instrument_kind=record.item.instrument_kind,
        journal=journal_out(record.journal),
    )


def _depreciation(record: depreciation.DepreciationRecord) -> DepreciationOut:
    return DepreciationOut(
        depreciation_id=record.depreciation_id,
        quote=record.quote,
        journal=journal_out(record.journal),
    )


def _commissioning(row: register.FixedAssetService) -> CommissionOut:
    return CommissionOut(
        id=row.asset_id,
        method=row.method,
        life_days=row.life_days,
        expected_units=money(row.expected_units) if row.expected_units is not None else None,
        in_service_on=row.in_service_on,
        residual_irr=money(row.residual_irr),
        evidence=row.evidence,
    )


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(
    company_id: uuid.UUID,
    actor: CurrentActor,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[CategoryOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = register.categories(session, access, offset=offset, limit=limit)
        return [CategoryOut.model_validate(row) for row in rows]


@router.post("/categories", response_model=CategoryOut, status_code=201)
def create_category(
    company_id: uuid.UUID, body: CategoryRequest, actor: CurrentActor
) -> CategoryOut:
    with company_scope(actor, company_id) as (session, access):
        return CategoryOut.model_validate(
            register.create_category(session, access, register.CategoryInput(**body.model_dump()))
        )


@router.get("", response_model=list[AssetOut])
def list_assets(
    company_id: uuid.UUID,
    actor: CurrentActor,
    scope: Literal["all", "opening", "depreciation"] = "all",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[AssetOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            AssetOut.from_record(row)
            for row in register.assets(session, access, offset=offset, limit=limit, scope=scope)
        ]


@router.get("/sales")
def list_sales(
    company_id: uuid.UUID, actor: CurrentActor, available: bool = False,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[retirements.SaleRow]:
    with company_scope(actor, company_id) as (session, access):
        return retirements.list_sales(
            session, access, available=available, offset=offset, limit=limit
        )


@router.post("", response_model=AssetOut, status_code=201)
def register_asset(company_id: uuid.UUID, body: AssetRequest, actor: CurrentActor) -> AssetOut:
    with company_scope(actor, company_id) as (session, access):
        return AssetOut.from_record(
            register.register(session, access, register.AssetInput(**body.model_dump()))
        )


class PurchaseUnitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    unit_number: Position
    code: Code
    name: Name
    serial_number: ShortReference | None = None
    location: Name
    custodian: Name | None = None
    cost_irr: Rial


class PurchaseBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_journal_id: uuid.UUID
    source_version: Version
    digest: Digest
    units: list[PurchaseUnitRequest] = Field(min_length=1, max_length=1000)


_PURCHASE_UNITS = "/purchases/{order_id}/{invoice_id}/lines/{line_id}"


@router.get(_PURCHASE_UNITS)
def purchase_units(
    company_id: uuid.UUID, order_id: uuid.UUID, invoice_id: uuid.UUID,
    line_id: uuid.UUID, actor: CurrentActor,
) -> purchases.Batch:
    with company_scope(actor, company_id) as (session, access):
        return purchases.get_batch(session, access, order_id, invoice_id, line_id)


@router.post(_PURCHASE_UNITS)
def complete_purchase_units(
    company_id: uuid.UUID, order_id: uuid.UUID, invoice_id: uuid.UUID,
    line_id: uuid.UUID, body: PurchaseBatchRequest, actor: CurrentActor,
) -> purchases.Batch:
    with company_scope(actor, company_id) as (session, access):
        return purchases.complete(
            session, access, order_id, invoice_id, line_id,
            source_journal_id=body.source_journal_id, source_version=body.source_version,
            digest=body.digest,
            rows=[purchases.UnitInput(**row.model_dump()) for row in body.units],
        )


@router.get("/{asset_id}", response_model=PositionOut)
def asset_position(
    company_id: uuid.UUID,
    asset_id: uuid.UUID,
    actor: CurrentActor,
    as_of: Annotated[ISODate | None, Query()] = None,
) -> PositionOut:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        row = register.asset(session, access, asset_id)
        if as_of is not None and as_of < row.recognized_on:
            raise NotFoundError("the asset was not recognized at the selected date")
        service = register.commissioning(session, row)
        custody = register.current_custody(session, row, as_of)
        retirement = register.posted_retirement(session, row)
        retired = retirement is not None and (as_of is None or retirement <= as_of)
        amount = 0 if retired else depreciation.accumulated(session, row, through_date=as_of)
        assessment = None if retired else impairment_basis.latest(session, row, as_of)
        allowance = assessment.impairment_irr if assessment is not None else 0
        return PositionOut(
            asset=AssetOut.from_record(row),
            purchase=purchases.invoice_source(session, access, row),
            as_of=as_of,
            commissioning=_commissioning(service) if service is not None else None,
            custody=(
                CustodyOut.model_validate(custody)
                if custody is not None
                else CustodyOut(
                    version=0,
                    moved_on=row.recognized_on,
                    location=row.location,
                    custodian=row.custodian,
                    evidence=None,
                )
            ),
            retired_on=retirement if retired else None,
            accumulated_irr=money(amount),
            impairment_irr=money(allowance),
            carrying_irr="0" if retired else money(row.cost_irr - amount - allowance),
        )


@router.post("/{asset_id}/commission", response_model=CommissionOut, status_code=201)
def commission(
    company_id: uuid.UUID,
    asset_id: uuid.UUID,
    body: CommissionRequest,
    actor: CurrentActor,
) -> CommissionOut:
    with company_scope(actor, company_id) as (session, access):
        return _commissioning(
            register.commission(
                session, access, asset_id, register.CommissioningInput(**body.model_dump())
            )
        )


@router.get("/{asset_id}/custody", response_model=list[CustodyOut])
def custody_history(
    company_id: uuid.UUID,
    asset_id: uuid.UUID,
    actor: CurrentActor,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[CustodyOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            CustodyOut.model_validate(row)
            for row in register.custody_history(
                session, access, asset_id, offset=offset, limit=limit
            )
        ]


@router.post("/{asset_id}/custody", response_model=CustodyOut, status_code=201)
def move_custody(
    company_id: uuid.UUID,
    asset_id: uuid.UUID,
    body: CustodyRequest,
    actor: CurrentActor,
) -> CustodyOut:
    with company_scope(actor, company_id) as (session, access):
        return CustodyOut.model_validate(
            register.move_custody(
                session, access, asset_id, register.CustodyInput(**body.model_dump())
            )
        )


@router.get("/{asset_id}/depreciation/{year}/{month}/production")
def get_production(
    company_id: uuid.UUID, asset_id: uuid.UUID, year: Year, month: Month, actor: CurrentActor,
) -> ProductionOut | None:
    with company_scope(actor, company_id) as (session, access):
        access.require("asset_depreciation", "view")
        row = register.asset(session, access, asset_id)
        item = production.current(session, row, depreciation._period(session, access, year, month))
        return ProductionOut.from_record(item) if item else None


@router.put("/{asset_id}/depreciation/{year}/{month}/production")
def save_production(
    company_id: uuid.UUID, asset_id: uuid.UUID, year: Year, month: Month,
    body: ProductionRequest, actor: CurrentActor,
) -> ProductionOut:
    with company_scope(actor, company_id) as (session, access):
        period = depreciation._period(session, access, year, month)
        item = production.save(session, access, asset_id, period, **body.model_dump())
        return ProductionOut.from_record(item)


@router.get("/{asset_id}/depreciation/{year}/{month}/preview", response_model=depreciation.Quote)
def preview(
    company_id: uuid.UUID,
    asset_id: uuid.UUID,
    year: Year,
    month: Month,
    actor: CurrentActor,
) -> depreciation.Quote:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return depreciation.preview(session, access, asset_id, year, month)


@router.get("/{asset_id}/depreciation/{year}/{month}", response_model=DepreciationOut)
def get_depreciation(
    company_id: uuid.UUID,
    asset_id: uuid.UUID,
    year: Year,
    month: Month,
    actor: CurrentActor,
) -> DepreciationOut:
    with company_scope(actor, company_id) as (session, access):
        return _depreciation(depreciation.get(session, access, asset_id, year, month))


@router.put("/{asset_id}/depreciation/{year}/{month}", response_model=DepreciationOut)
def prepare(
    company_id: uuid.UUID,
    asset_id: uuid.UUID,
    year: Year,
    month: Month,
    body: PrepareRequest,
    actor: CurrentActor,
) -> DepreciationOut:
    with company_scope(actor, company_id) as (session, access):
        return _depreciation(
            depreciation.prepare(session, access, asset_id, year, month, version=body.version)
        )


@router.post("/{asset_id}/depreciation/{year}/{month}/post", response_model=DepreciationOut)
def post(
    company_id: uuid.UUID,
    asset_id: uuid.UUID,
    year: Year,
    month: Month,
    body: PostRequest,
    actor: CurrentActor,
) -> DepreciationOut:
    with company_scope(actor, company_id) as (session, access):
        return _depreciation(
            depreciation.post(
                session, access, asset_id, year, month, version=body.version, digest=body.digest
            )
        )


@router.get("/{asset_id}/retirement", response_model=RetirementOut)
def get_retirement(
    company_id: uuid.UUID, asset_id: uuid.UUID, actor: CurrentActor
) -> RetirementOut:
    with company_scope(actor, company_id) as (session, access):
        return _retirement(retirements.get(session, access, asset_id))


@router.put("/{asset_id}/retirement", response_model=RetirementOut)
def prepare_retirement(
    company_id: uuid.UUID,
    asset_id: uuid.UUID,
    body: RetirementRequest,
    actor: CurrentActor,
) -> RetirementOut:
    with company_scope(actor, company_id) as (session, access):
        return _retirement(
            retirements.prepare(
                session, access, asset_id, retirements.RetirementInput(**body.model_dump())
            )
        )


@router.post("/{asset_id}/retirement/post", response_model=RetirementOut)
def post_retirement(
    company_id: uuid.UUID,
    asset_id: uuid.UUID,
    body: PostRequest,
    actor: CurrentActor,
) -> RetirementOut:
    with company_scope(actor, company_id) as (session, access):
        return _retirement(
            retirements.post(session, access, asset_id, version=body.version, digest=body.digest)
        )


@router.post("/{asset_id}/impairments", status_code=201)
def prepare_impairment(
    company_id: uuid.UUID, asset_id: uuid.UUID, body: ImpairmentRequest,
    actor: CurrentActor, request_key: RequestKey,
) -> ImpairmentOut:
    with company_scope(actor, company_id) as (session, access):
        return _impairment(impairments.prepare(
            session, access, asset_id, request_key=request_key,
            values=impairments.AssessmentInput(**body.model_dump()),
        ))


@router.get("/{asset_id}/impairments")
def list_impairments(
    company_id: uuid.UUID, asset_id: uuid.UUID, actor: CurrentActor,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ImpairmentOut]:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        reviews = impairments.list_posted(session, access, asset_id, limit=limit, offset=offset)
        return [_impairment(record) for record in reviews]


@router.get("/{asset_id}/impairments/{journal_id}")
def get_impairment(
    company_id: uuid.UUID, asset_id: uuid.UUID, journal_id: uuid.UUID, actor: CurrentActor,
) -> ImpairmentOut:
    with company_scope(actor, company_id) as (session, access):
        return _impairment(impairments.get(session, access, asset_id, journal_id))


@router.post("/{asset_id}/impairments/{journal_id}/post")
def post_impairment(
    company_id: uuid.UUID, asset_id: uuid.UUID, journal_id: uuid.UUID,
    body: PostRequest, actor: CurrentActor,
) -> ImpairmentOut:
    with company_scope(actor, company_id) as (session, access):
        return _impairment(impairments.post(
            session, access, asset_id, journal_id,
            version=body.version, approved_digest=body.digest,
        ))

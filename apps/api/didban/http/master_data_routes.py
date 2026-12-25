"""Authorized company master data and currency configuration routes."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field

from didban.access.service import lock_current_membership
from didban.company import currencies, master_data, measurement_units
from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.inventory import profiles
from didban.persistence.inventory_ledger_models import InventoryItemProfile

router = APIRouter(prefix="/api/companies/{company_id}/master-data", tags=["master data"])
CurrencyCode = Annotated[str, Path(pattern=r"^[a-zA-Z]{3}$")]


class CurrencyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    name: str
    default_rate_source: str | None
    version: int


class CurrencyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    default_rate_source: str = Field(min_length=1, max_length=120)
    version: int = Field(strict=True, ge=0)


class RecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: master_data.RecordKind
    code: str
    name: str
    is_active: bool
    is_service: bool
    version: int
    branch_id: uuid.UUID | None
    parent_warehouse_id: uuid.UUID | None
    currency_code: str | None
    unit: str | None
    secondary_unit: str | None
    tax_item_id: str | None
    vat_percent: Decimal | None
    bank_account_number: str | None
    bank_iban: str | None
    bank_account_type: master_data.BankAccountType | None


class RecordListOut(RecordOut):
    counterparty_role: master_data.CounterpartyRole | None = None


class InventoryProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    item_id: uuid.UUID
    version: int
    base_unit: str
    quantity_scale: int
    valuation_method: str
    tracks_lots: bool
    tracks_serials: bool
    valuation_start_date: date
    weight_per_base_unit: str | None

    @classmethod
    def from_profile(cls, profile: InventoryItemProfile) -> InventoryProfileOut:
        return cls(
            item_id=profile.item_id,
            version=profile.version,
            base_unit=profile.base_unit,
            quantity_scale=profile.quantity_scale,
            valuation_method=profile.valuation_method,
            tracks_lots=profile.tracks_lots,
            tracks_serials=profile.tracks_serials,
            valuation_start_date=profile.valuation_start_date,
            weight_per_base_unit=(
                str(profile.weight_per_base_unit)
                if profile.weight_per_base_unit is not None else None
            ),
        )


class InventoryWeightRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=1)
    weight_per_base_unit: Decimal = Field(gt=0)


class CommercialContact(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(default="", max_length=80)
    email: str = Field(default="", max_length=180)


class CommercialAddress(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    label: str = Field(min_length=1, max_length=60)
    address: str = Field(min_length=1, max_length=500)
    postal_code: str | None = Field(default=None, pattern=r"^[0-9]{10}$")


class CounterpartyCommercialDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    contacts: list[CommercialContact] = Field(default_factory=list, max_length=20)
    addresses: list[CommercialAddress] = Field(default_factory=list, max_length=20)


class CounterpartyCommercialRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=0)
    role: master_data.CounterpartyRole
    details: CounterpartyCommercialDetails


class RecordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    branch_id: uuid.UUID | None = None
    parent_warehouse_id: uuid.UUID | None = None
    currency_code: str | None = Field(default=None, pattern=r"^[a-zA-Z]{3}$")
    unit: str | None = Field(default=None, min_length=1, max_length=40)
    secondary_unit: str | None = Field(default=None, min_length=1, max_length=40)
    tax_item_id: str | None = Field(default=None, pattern=r"^[0-9]{13}$")
    vat_percent: Decimal | None = Field(default=None, ge=0, le=100, decimal_places=4)
    bank_details: master_data.BankDetailsInput | None = None
    commercial_profile: CounterpartyCommercialRequest | None = None

    def values(self) -> master_data.RecordInput:
        item_keys = {"secondary_unit", "tax_item_id", "vat_percent"}
        return master_data.RecordInput(
            **self.model_dump(
                exclude={"version", "bank_details", "commercial_profile"}
                | item_keys
            ),
            item_fields=self.model_dump(include=item_keys, exclude_unset=True),
            bank_details=self.bank_details,
        )


class RecordCreateRequest(RecordRequest):
    is_service: bool = Field(default=False, strict=True)
    tracks_lots: bool = Field(default=False, strict=True)
    tracks_serials: bool = Field(default=False, strict=True)


class RecordEditRequest(RecordRequest):
    version: int = Field(strict=True, ge=1)


class ActivationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=1)
    is_active: bool = Field(strict=True)


class MeasurementUnitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    parent_id: uuid.UUID | None
    base_quantity: Decimal | None


class MeasurementUnitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=40)
    parent_id: uuid.UUID | None = None
    base_quantity: Decimal | None = Field(default=None, gt=0, lt=10**18, decimal_places=6)


class UnitFactorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_quantity: Decimal = Field(gt=0, lt=10**18, decimal_places=6)


@router.get("/units")
def list_measurement_units(company_id: uuid.UUID, actor: CurrentActor) -> list[MeasurementUnitOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            MeasurementUnitOut.model_validate(unit)
            for unit in measurement_units.list_units(session, access)
        ]


@router.post("/units", status_code=status.HTTP_201_CREATED)
def create_measurement_unit(
    company_id: uuid.UUID, body: MeasurementUnitRequest, actor: CurrentActor,
) -> MeasurementUnitOut:
    with company_scope(actor, company_id) as (session, access):
        unit = measurement_units.create_unit(
            session, access, name=body.name, parent_id=body.parent_id,
            base_quantity=body.base_quantity,
        )
        return MeasurementUnitOut.model_validate(unit)


@router.put("/units/{unit_id}/factor")
def set_unit_factor(
    company_id: uuid.UUID, unit_id: uuid.UUID, body: UnitFactorRequest, actor: CurrentActor,
) -> MeasurementUnitOut:
    with company_scope(actor, company_id) as (session, access):
        unit = measurement_units.set_missing_factor(session, access, unit_id, body.base_quantity)
        return MeasurementUnitOut.model_validate(unit)


@router.get("/currencies", response_model=list[CurrencyOut])
def list_currencies(company_id: uuid.UUID, actor: CurrentActor) -> list[CurrencyOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            CurrencyOut.model_validate(config)
            for config in currencies.list_currencies(session, access)
        ]


@router.put("/currencies/{code}", response_model=CurrencyOut)
def set_currency(
    company_id: uuid.UUID, code: CurrencyCode, body: CurrencyRequest, actor: CurrentActor
) -> CurrencyOut:
    with company_scope(actor, company_id) as (session, access):
        config = currencies.set_currency(session, access, code=code, **body.model_dump())
        return CurrencyOut.model_validate(config)


@router.get(
    "/counterparty/{record_id}/commercial-profile", response_model=CounterpartyCommercialRequest,
)
def get_commercial_profile(
    company_id: uuid.UUID, record_id: uuid.UUID, actor: CurrentActor,
) -> CounterpartyCommercialRequest:
    with company_scope(actor, company_id) as (session, access):
        profile = master_data.current_commercial_profile(session, access, record_id)
        return CounterpartyCommercialRequest(
            version=profile.version if profile else 0,
            role=profile.role if profile else "both",
            details=CounterpartyCommercialDetails.model_validate(
                master_data.commercial_profile_details(profile) if profile else {}
            ),
        )


@router.put(
    "/counterparty/{record_id}/commercial-profile", response_model=CounterpartyCommercialRequest,
)
def set_commercial_profile(
    company_id: uuid.UUID, record_id: uuid.UUID, body: CounterpartyCommercialRequest,
    actor: CurrentActor,
) -> CounterpartyCommercialRequest:
    with company_scope(actor, company_id) as (session, scoped_access):
        access = lock_current_membership(session, scoped_access)
        profile = master_data.set_commercial_profile(
            session, access, record_id, version=body.version, role=body.role,
            details=body.details.model_dump(exclude_none=True),
        )
        return CounterpartyCommercialRequest(
            version=profile.version,
            role=profile.role,
            details=CounterpartyCommercialDetails.model_validate(
                master_data.commercial_profile_details(profile)
            ),
        )


class UnitConversionRequest(BaseModel):
    unit: str = Field(min_length=1, max_length=40)
    base_quantity: Decimal = Field(gt=0, lt=10**18, decimal_places=6)


class UnitConversionOut(UnitConversionRequest):
    model_config = ConfigDict(from_attributes=True)


class BarcodeRequest(BaseModel):
    barcode: str = Field(min_length=1, max_length=64)
    unit: str | None = None


class BarcodeOut(BarcodeRequest):
    model_config = ConfigDict(from_attributes=True)


class BarcodeLookupOut(BarcodeOut):
    item_id: uuid.UUID


@router.get("/item-barcode-lookup", response_model=BarcodeLookupOut)
def lookup_barcode(
    company_id: uuid.UUID, actor: CurrentActor,
    barcode: Annotated[str, Query(min_length=1, max_length=64)],
) -> BarcodeLookupOut:
    with company_scope(actor, company_id) as (session, access):
        return BarcodeLookupOut.model_validate(profiles.lookup_barcode(session, access, barcode))


@router.get("/item/{record_id}/units")
def list_units(
    company_id: uuid.UUID, record_id: uuid.UUID, actor: CurrentActor,
) -> list[UnitConversionOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = profiles.list_units(session, access, record_id)
        return [UnitConversionOut.model_validate(row) for row in rows]


@router.post("/item/{record_id}/units")
def register_unit(
    company_id: uuid.UUID, record_id: uuid.UUID, body: UnitConversionRequest, actor: CurrentActor,
) -> UnitConversionOut:
    with company_scope(actor, company_id) as (session, access):
        row = profiles.register_unit(session, access, record_id, **body.model_dump())
        return UnitConversionOut.model_validate(row)


@router.get("/item/{record_id}/barcodes")
def list_barcodes(
    company_id: uuid.UUID, record_id: uuid.UUID, actor: CurrentActor,
) -> list[BarcodeOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = profiles.list_barcodes(session, access, record_id)
        return [BarcodeOut.model_validate(row) for row in rows]


@router.post("/item/{record_id}/barcodes")
def register_barcode(
    company_id: uuid.UUID, record_id: uuid.UUID, body: BarcodeRequest, actor: CurrentActor,
) -> BarcodeOut:
    with company_scope(actor, company_id) as (session, access):
        row = profiles.register_barcode(session, access, record_id, **body.model_dump())
        return BarcodeOut.model_validate(row)


@router.get("/item/{record_id}/inventory-profile")
def get_inventory_profile(
    company_id: uuid.UUID, record_id: uuid.UUID, actor: CurrentActor,
) -> InventoryProfileOut:
    with company_scope(actor, company_id) as (session, access):
        return InventoryProfileOut.from_profile(profiles.get(session, access, record_id))


@router.put("/item/{record_id}/inventory-profile/weight", response_model=InventoryProfileOut)
def set_inventory_weight(
    company_id: uuid.UUID,
    record_id: uuid.UUID,
    body: InventoryWeightRequest,
    actor: CurrentActor,
) -> InventoryProfileOut:
    with company_scope(actor, company_id) as (session, access):
        profile = profiles.set_weight(
            session,
            access,
            item_id=record_id,
            version=body.version,
            weight_per_base_unit=body.weight_per_base_unit,
        )
        return InventoryProfileOut.from_profile(profile)


class ReferenceOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    unit: str | None


@router.get("/options/{kind}", response_model=list[ReferenceOption])
def reference_options(
    company_id: uuid.UUID, kind: Literal["counterparty", "item", "service"], actor: CurrentActor,
    search: Annotated[str, Query(max_length=200)] = "",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 51,
    record_id: uuid.UUID | None = None,
) -> list[ReferenceOption]:
    with company_scope(actor, company_id) as (session, access):
        records = master_data.reference_options(
            session, access, kind=kind, search=search, offset=offset, limit=limit,
            record_id=record_id,
        )
        return [ReferenceOption.model_validate(record) for record in records]


@router.get("/{kind}", response_model=list[RecordListOut])
def list_records(
    company_id: uuid.UUID,
    kind: master_data.RecordKind,
    actor: CurrentActor,
    branch_id: uuid.UUID | None = None,
) -> list[RecordListOut]:
    with company_scope(actor, company_id) as (session, access):
        records = master_data.list_records(session, access, kind=kind, branch_id=branch_id)
        return [RecordListOut.model_validate(record) for record in records]


@router.post("/{kind}", response_model=RecordOut, status_code=status.HTTP_201_CREATED)
def create_record(
    company_id: uuid.UUID,
    kind: master_data.RecordKind,
    body: RecordCreateRequest,
    actor: CurrentActor,
) -> RecordOut:
    with company_scope(actor, company_id) as (session, scoped_access):
        access = lock_current_membership(session, scoped_access)
        record = master_data.create_record(
            session, access, kind=kind, values=body.values()
        )
        if body.commercial_profile is not None:
            profile = body.commercial_profile
            master_data.set_commercial_profile(
                session, access, record.id, version=profile.version, role=profile.role,
                details=profile.details.model_dump(exclude_none=True), creating=True,
            )
        return RecordOut.model_validate(record)


@router.put("/{kind}/{record_id}", response_model=RecordOut)
def update_record(
    company_id: uuid.UUID,
    kind: master_data.RecordKind,
    record_id: uuid.UUID,
    body: RecordEditRequest,
    actor: CurrentActor,
) -> RecordOut:
    with company_scope(actor, company_id) as (session, scoped_access):
        access = lock_current_membership(session, scoped_access)
        record = master_data.update_record(
            session,
            access,
            kind=kind,
            record_id=record_id,
            version=body.version,
            values=body.values(),
        )
        if body.commercial_profile is not None:
            profile = body.commercial_profile
            master_data.set_commercial_profile(
                session, access, record.id, version=profile.version, role=profile.role,
                details=profile.details.model_dump(exclude_none=True),
            )
        return RecordOut.model_validate(record)


@router.put("/{kind}/{record_id}/activation", response_model=RecordOut)
def set_record_activity(
    company_id: uuid.UUID,
    kind: master_data.RecordKind,
    record_id: uuid.UUID,
    body: ActivationRequest,
    actor: CurrentActor,
) -> RecordOut:
    with company_scope(actor, company_id) as (session, access):
        record = master_data.set_record_activity(
            session, access, kind=kind, record_id=record_id, **body.model_dump()
        )
        return RecordOut.model_validate(record)


ROUTERS: tuple[APIRouter, ...] = (router,)

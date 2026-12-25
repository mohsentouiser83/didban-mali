"""Company settings, branch tax units, number series, and PDF letterhead settings (D24).

Routes validate input, open one transaction, call the company services, and
shape responses. Every route rechecks current membership and permissions.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from didban.company import service
from didban.company.fiscal import fiscal_year_of
from didban.errors import InvalidInputError
from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.http.tax_unit_schema import TaxUnitRequest

COMPANY_TIMEZONE = ZoneInfo("Asia/Tehran")


def today() -> date:
    """Today's financial date in the default company timezone."""
    return datetime.now(COMPANY_TIMEZONE).date()


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Schemas ------------------------------------------------------------------


class FiscalYearOut(BaseModel):
    name: int
    start: date
    end: date


class SettingsOut(_Out):
    entity_type: Literal["legal", "natural"]
    legal_name: str
    national_id: str | None
    registration_number: str | None
    owner_national_code: str | None
    economic_code: str | None
    postal_code: str | None
    address: str | None
    phone: str | None
    display_unit: Literal["IRR", "IRT"]
    fiscal_year_start_month: int
    fiscal_calendar_locked: bool
    letterhead_footer: str | None
    separate_posting_approval: bool
    has_logo: bool
    version: int
    updated_at: datetime
    current_fiscal_year: FiscalYearOut


class SettingsRequest(BaseModel):
    version: int = Field(ge=1)
    entity_type: Literal["legal", "natural"]
    legal_name: str = Field(max_length=200)
    national_id: str | None = Field(default=None, max_length=40)
    registration_number: str | None = Field(default=None, max_length=40)
    owner_national_code: str | None = Field(default=None, max_length=40)
    economic_code: str | None = Field(default=None, max_length=40)
    postal_code: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=30)
    display_unit: Literal["IRR", "IRT"]
    fiscal_year_start_month: int = Field(ge=1, le=12)
    letterhead_footer: str | None = Field(default=None, max_length=500)
    separate_posting_approval: bool


class SettingsVersionOut(BaseModel):
    version: int
    snapshot: dict[str, Any]


class TaxUnitOut(_Out):
    branch_id: uuid.UUID
    branch_code: str
    branch_name: str
    tax_branch_code: str
    postal_code: str | None
    address: str | None
    version: int


class SeriesOut(BaseModel):
    document_type: str
    label: str
    fiscal_year: int
    prefix: str
    digits: int
    last_number: int
    version: int
    locked: bool
    configured: bool
    example: str


class SeriesRequest(BaseModel):
    version: int = Field(ge=0)
    prefix: str = Field(max_length=10)
    digits: int = Field(ge=3, le=10)


class LetterheadFooterRequest(BaseModel):
    version: int = Field(ge=1)
    footer: str | None = Field(max_length=500)


_DERIVED_SETTINGS_FIELDS = frozenset({"has_logo", "current_fiscal_year"})


def _settings_out(settings: Any) -> SettingsOut:
    year = fiscal_year_of(today(), settings.fiscal_year_start_month)
    stored = {
        name: getattr(settings, name)
        for name in SettingsOut.model_fields
        if name not in _DERIVED_SETTINGS_FIELDS
    }
    return SettingsOut.model_validate(
        {
            **stored,
            "has_logo": settings.logo_storage_key is not None,
            "current_fiscal_year": FiscalYearOut(name=year.name, start=year.start, end=year.end),
        }
    )


def _series_out(view: service.SeriesView) -> SeriesOut:
    return SeriesOut(
        document_type=view.document_type,
        label=view.label,
        fiscal_year=view.fiscal_year,
        prefix=view.prefix,
        digits=view.digits,
        last_number=view.last_number,
        version=view.version,
        locked=view.locked,
        configured=view.configured,
        example=view.example,
    )


# --- Routes -------------------------------------------------------------------

router = APIRouter(prefix="/api/companies/{company_id}", tags=["company settings"])


@router.get("/company-settings", response_model=SettingsOut)
def get_settings(company_id: uuid.UUID, actor: CurrentActor) -> SettingsOut:
    with company_scope(actor, company_id) as (session, access):
        return _settings_out(service.current_settings(session, access))


@router.put("/company-settings", response_model=SettingsOut)
def put_settings(company_id: uuid.UUID, body: SettingsRequest, actor: CurrentActor) -> SettingsOut:
    data = service.SettingsInput(**body.model_dump(exclude={"version"}))
    with company_scope(actor, company_id) as (session, access):
        settings = service.update_settings(session, access, version=body.version, data=data)
        return _settings_out(settings)


@router.put("/company-settings/letterhead-footer", response_model=SettingsOut)
def put_letterhead_footer(
    company_id: uuid.UUID, body: LetterheadFooterRequest, actor: CurrentActor
) -> SettingsOut:
    with company_scope(actor, company_id) as (session, access):
        settings = service.update_letterhead_footer(
            session, access, version=body.version, footer=body.footer
        )
        return _settings_out(settings)


@router.get("/company-settings/versions/{version}", response_model=SettingsVersionOut)
def get_settings_version(
    company_id: uuid.UUID, version: int, actor: CurrentActor
) -> SettingsVersionOut:
    with company_scope(actor, company_id) as (session, access):
        return SettingsVersionOut(
            version=version, snapshot=service.settings_version(session, access, version)
        )


async def _read_logo_body(request: Request) -> bytes:
    """Read the raw upload, refusing it as soon as it exceeds the logo limit."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > service.LOGO_MAX_BYTES:
        raise InvalidInputError("logo exceeds 1 MB", field_name="logo")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > service.LOGO_MAX_BYTES:
            raise InvalidInputError("logo exceeds 1 MB", field_name="logo")
        chunks.append(chunk)
    return b"".join(chunks)


@router.put(
    "/company-settings/logo",
    response_model=SettingsOut,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "image/png": {"schema": {"type": "string", "format": "binary"}},
                "image/jpeg": {"schema": {"type": "string", "format": "binary"}},
            },
        }
    },
)
async def put_logo(
    company_id: uuid.UUID, request: Request, actor: CurrentActor, version: int = Query(ge=0)
) -> SettingsOut:
    content = await _read_logo_body(request)

    def apply() -> SettingsOut:
        with company_scope(actor, company_id) as (session, access):
            settings = service.set_logo(session, access, version=version, content=content)
            return _settings_out(settings)

    return await run_in_threadpool(apply)


@router.delete("/company-settings/logo", response_model=SettingsOut)
def delete_logo(
    company_id: uuid.UUID, actor: CurrentActor, version: int = Query(ge=0)
) -> SettingsOut:
    with company_scope(actor, company_id) as (session, access):
        return _settings_out(service.remove_logo(session, access, version=version))


@router.get(
    "/company-settings/logo",
    response_class=Response,
    responses={200: {"content": {"image/png": {}, "image/jpeg": {}}}},
)
def get_logo(company_id: uuid.UUID, request: Request, actor: CurrentActor) -> Response:
    with company_scope(actor, company_id) as (session, access):
        content, content_type, sha256 = service.logo(session, access)
    etag = f'"{sha256}"'
    headers = {
        "ETag": etag,
        "Cache-Control": "private, no-cache",
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": "inline",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=content, media_type=content_type, headers=headers)


def _tax_unit_out(unit: Any, branch: Any) -> TaxUnitOut:
    return TaxUnitOut(
        branch_id=unit.branch_id,
        branch_code=branch.code,
        branch_name=branch.name,
        tax_branch_code=unit.tax_branch_code,
        postal_code=unit.postal_code,
        address=unit.address,
        version=unit.version,
    )


class InsuranceUnitOut(BaseModel):
    branch_id: uuid.UUID
    branch_code: str
    branch_name: str
    insurance_code: str
    version: int


class InsuranceUnitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=0)
    insurance_code: str = Field(min_length=1, max_length=40)


def _insurance_unit_out(unit: Any, branch: Any) -> InsuranceUnitOut:
    return InsuranceUnitOut(
        branch_id=unit.branch_id, branch_code=branch.code, branch_name=branch.name,
        insurance_code=unit.insurance_code, version=unit.version,
    )


@router.get("/insurance-units")
def list_insurance_units(company_id: uuid.UUID, actor: CurrentActor) -> list[InsuranceUnitOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            _insurance_unit_out(unit, branch)
            for unit, branch in service.list_insurance_units(session, access)
        ]


@router.put("/insurance-units/{branch_id}")
def put_insurance_unit(
    company_id: uuid.UUID, branch_id: uuid.UUID, body: InsuranceUnitRequest, actor: CurrentActor,
) -> InsuranceUnitOut:
    with company_scope(actor, company_id) as (session, access):
        return _insurance_unit_out(*service.set_insurance_unit(
            session, access, branch_id, version=body.version, insurance_code=body.insurance_code,
        ))


@router.get("/tax-units", response_model=list[TaxUnitOut])
def list_tax_units(company_id: uuid.UUID, actor: CurrentActor) -> list[TaxUnitOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = service.list_tax_units_with_branches(session, access)
        return [_tax_unit_out(unit, branch) for unit, branch in rows]


@router.get("/tax-units/{branch_id}")
def get_tax_unit(
    company_id: uuid.UUID, branch_id: uuid.UUID, actor: CurrentActor
) -> TaxUnitOut | None:
    with company_scope(actor, company_id) as (session, access):
        unit, branch = service.get_tax_unit(session, access, branch_id)
        return _tax_unit_out(unit, branch) if unit is not None else None


@router.put("/tax-units/{branch_id}", response_model=TaxUnitOut)
def put_tax_unit(
    company_id: uuid.UUID, branch_id: uuid.UUID, body: TaxUnitRequest, actor: CurrentActor
) -> TaxUnitOut:
    with company_scope(actor, company_id) as (session, access):
        unit = service.set_tax_unit(
            session, access, branch_id, version=body.version, data=body.to_input()
        )
        return _tax_unit_out(unit, service.tax_unit_branch(session, access, branch_id))


@router.get("/number-series", response_model=list[SeriesOut])
def list_series(
    company_id: uuid.UUID,
    actor: CurrentActor,
    fiscal_year: int | None = Query(default=None, ge=1300, le=1700),
) -> list[SeriesOut]:
    with company_scope(actor, company_id) as (session, access):
        if fiscal_year is None:
            access.require("document_numbering", "view")
            settings = service.ensure_settings(session, access)
            fiscal_year = fiscal_year_of(today(), settings.fiscal_year_start_month).name
        return [_series_out(v) for v in service.list_series(session, access, fiscal_year)]


@router.put("/number-series/{document_type}/{fiscal_year}", response_model=SeriesOut)
def put_series(
    company_id: uuid.UUID,
    document_type: str,
    fiscal_year: int,
    body: SeriesRequest,
    actor: CurrentActor,
) -> SeriesOut:
    with company_scope(actor, company_id) as (session, access):
        view = service.update_series(
            session,
            access,
            document_type,
            fiscal_year,
            version=body.version,
            prefix=body.prefix,
            digits=body.digits,
        )
        return _series_out(view)


ROUTERS = (router,)

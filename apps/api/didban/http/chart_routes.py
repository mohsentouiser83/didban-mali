"""Chart of accounts routes (D25).

Routes validate input, open one transaction, call the ledger chart service,
and shape responses. Every route rechecks current membership and permissions.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Path, status
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.ledger import chart

Level = Literal["group", "general", "subsidiary"]
Balance = Literal["debit", "credit", "either"]
DetailType = Literal["counterparty", "bank_account", "cash_box", "employee"]
RolePath = Path(pattern=r"^[a-z][a-z0-9_]{1,39}$")


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Schemas ------------------------------------------------------------------


class ChartOriginOut(_Out):
    template_code: str
    template_version: int
    created_at: datetime


class ChartStatusOut(BaseModel):
    chart: ChartOriginOut | None


class ChartCreateRequest(BaseModel):
    template_code: Literal["commercial"]


class DetailPositionOut(BaseModel):
    type: DetailType
    required: bool


class AccountOut(BaseModel):
    id: uuid.UUID
    level: Level
    code: str
    parent_id: uuid.UUID | None
    title: str
    normal_balance: Balance | None
    detail1: DetailPositionOut | None
    detail2: DetailPositionOut | None
    is_active: bool
    has_postings: bool
    version: int


class RoleOut(_Out):
    role: str
    account_id: uuid.UUID
    version: int
    updated_at: datetime


class RoleRequest(BaseModel):
    account_id: uuid.UUID
    version: int = Field(strict=True, ge=0)


class DetailPositionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: DetailType
    required: bool = Field(strict=True)


class AccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: Level
    code: str = Field(min_length=1, max_length=5)
    parent_id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=chart.MAX_ACCOUNT_TITLE_LENGTH)
    normal_balance: Balance | None = None
    detail1: DetailPositionRequest | None = None
    detail2: DetailPositionRequest | None = None

    def to_spec(self) -> chart.AccountSpec:
        return chart.AccountSpec(
            level=self.level,
            code=self.code,
            parent_id=self.parent_id,
            title=self.title,
            normal_balance=self.normal_balance,
            detail1=chart.DetailPosition(**self.detail1.model_dump()) if self.detail1 else None,
            detail2=chart.DetailPosition(**self.detail2.model_dump()) if self.detail2 else None,
        )


class AccountEditRequest(AccountRequest):
    version: int = Field(strict=True, ge=1)


class AccountActivationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=1)
    is_active: bool = Field(strict=True)


# --- Helpers ------------------------------------------------------------------


def _detail(kind: str | None, required: bool) -> DetailPositionOut | None:
    if kind is None:
        return None
    return DetailPositionOut(type=kind, required=required)  # type: ignore[arg-type]


def _account_out(account: chart.ChartAccount) -> AccountOut:
    return AccountOut(
        id=account.id,
        level=account.level,  # type: ignore[arg-type]
        code=account.code,
        parent_id=account.parent_id,
        title=account.title,
        normal_balance=account.normal_balance,  # type: ignore[arg-type]
        detail1=_detail(account.detail1_type, account.detail1_required),
        detail2=_detail(account.detail2_type, account.detail2_required),
        is_active=account.is_active,
        has_postings=account.has_postings,
        version=account.version,
    )


# --- Routes -------------------------------------------------------------------

router = APIRouter(prefix="/api/companies/{company_id}", tags=["chart of accounts"])


@router.get("/chart-of-accounts", response_model=ChartStatusOut)
def get_chart(company_id: uuid.UUID, actor: CurrentActor) -> ChartStatusOut:
    with company_scope(actor, company_id) as (session, access):
        origin = chart.company_chart(session, access)
        return ChartStatusOut(
            chart=ChartOriginOut.model_validate(origin) if origin is not None else None
        )


@router.post(
    "/chart-of-accounts", response_model=ChartOriginOut, status_code=status.HTTP_201_CREATED
)
def post_chart(
    company_id: uuid.UUID, body: ChartCreateRequest, actor: CurrentActor
) -> ChartOriginOut:
    with company_scope(actor, company_id) as (session, access):
        origin = chart.create_chart_from_template(session, access, template_code=body.template_code)
        return ChartOriginOut.model_validate(origin)


@router.get("/chart-of-accounts/accounts", response_model=list[AccountOut])
def get_accounts(company_id: uuid.UUID, actor: CurrentActor) -> list[AccountOut]:
    with company_scope(actor, company_id) as (session, access):
        return [_account_out(a) for a in chart.list_accounts(session, access)]


@router.post(
    "/chart-of-accounts/accounts", response_model=AccountOut, status_code=status.HTTP_201_CREATED
)
def post_account(company_id: uuid.UUID, body: AccountRequest, actor: CurrentActor) -> AccountOut:
    with company_scope(actor, company_id) as (session, access):
        return _account_out(chart.create_account(session, access, spec=body.to_spec()))


@router.put("/chart-of-accounts/accounts/{account_id}", response_model=AccountOut)
def put_account(
    company_id: uuid.UUID, account_id: uuid.UUID, body: AccountEditRequest, actor: CurrentActor
) -> AccountOut:
    with company_scope(actor, company_id) as (session, access):
        return _account_out(
            chart.update_account(
                session, access, account_id=account_id, version=body.version, spec=body.to_spec()
            )
        )


@router.put("/chart-of-accounts/accounts/{account_id}/activation", response_model=AccountOut)
def put_account_activity(
    company_id: uuid.UUID,
    account_id: uuid.UUID,
    body: AccountActivationRequest,
    actor: CurrentActor,
) -> AccountOut:
    with company_scope(actor, company_id) as (session, access):
        return _account_out(
            chart.set_account_activity(session, access, account_id=account_id, **body.model_dump())
        )


@router.get("/chart-of-accounts/role-catalog", response_model=list[str])
def get_role_catalog(company_id: uuid.UUID, actor: CurrentActor) -> list[str]:
    with company_scope(actor, company_id) as (_, access):
        access.require("chart_of_accounts", "view")
        return list(chart.operating_roles())


@router.get("/chart-of-accounts/roles", response_model=list[RoleOut])
def get_roles(company_id: uuid.UUID, actor: CurrentActor) -> list[RoleOut]:
    with company_scope(actor, company_id) as (session, access):
        return [RoleOut.model_validate(r) for r in chart.list_roles(session, access)]


@router.put("/chart-of-accounts/roles/{role}", response_model=RoleOut)
def put_role(
    company_id: uuid.UUID,
    body: RoleRequest,
    actor: CurrentActor,
    role: str = RolePath,
) -> RoleOut:
    with company_scope(actor, company_id) as (session, access):
        mapping = chart.set_role_account(
            session, access, role=role, account_id=body.account_id, version=body.version
        )
        return RoleOut.model_validate(mapping)


ROUTERS: tuple[APIRouter, ...] = (router,)

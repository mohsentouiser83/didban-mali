from datetime import date
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import Field

from .. import journal_template_service as service
from ..accounting_schemas import StrictInput
from ..http import C, access, mutate

router = APIRouter()
P = C + "/accounting/journal-templates"


class JournalTemplateLineInput(StrictInput):
    account_id: str = Field(min_length=1, max_length=36)
    side: Literal["debit", "credit"]
    amount_mode: Literal["base", "percent_of_base", "balance", "fixed"] = "base"
    rate_pct: str = Field(default="0", max_length=20)
    fixed_amount: str = Field(default="0", max_length=40)
    description: str = Field(default="", max_length=500)


class JournalTemplateCreateInput(StrictInput):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    active: bool = True
    lines: list[JournalTemplateLineInput] = Field(min_length=2, max_length=20)


class JournalTemplateUpdateInput(StrictInput):
    expected_version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    active: bool | None = None
    lines: list[JournalTemplateLineInput] | None = Field(default=None, min_length=2, max_length=20)


class JournalTemplateDraftInput(StrictInput):
    period_id: str = Field(min_length=1, max_length=36)
    date: date
    description: str = Field(default="", max_length=500)
    unit: Literal["IRR", "TOMAN"] = "IRR"
    party_id: str = Field(default="", max_length=100)
    base_amount: str = Field(min_length=1, max_length=40)


@router.get(P)
def listing(company_id: str, request: Request, active_only: bool = False):
    with access(request, company_id) as (db, _u, _m):
        return service.list_templates(db, company_id, active_only=active_only)


@router.post(P, status_code=201)
def create(company_id: str, data: JournalTemplateCreateInput, request: Request):
    return mutate(
        request,
        company_id,
        data.model_dump(),
        "create",
        lambda db, user: service.create_template(db, company_id, user, data.model_dump()),
    )


@router.patch(P + "/{template_id}")
def update(company_id: str, template_id: str, data: JournalTemplateUpdateInput, request: Request):
    return mutate(
        request,
        company_id,
        data.model_dump(),
        "edit",
        lambda db, user: service.update_template(db, company_id, user, template_id, data.model_dump()),
    )


@router.delete(P + "/{template_id}")
def delete(company_id: str, template_id: str, request: Request):
    return mutate(
        request,
        company_id,
        {"id": template_id},
        "delete",
        lambda db, user: service.delete_template(db, company_id, user, template_id),
    )


@router.post(P + "/{template_id}/drafts", status_code=201)
def create_draft(company_id: str, template_id: str, data: JournalTemplateDraftInput, request: Request):
    return mutate(
        request,
        company_id,
        data.model_dump(),
        "create",
        lambda db, user: service.create_draft_from_template(db, company_id, user, template_id, data.model_dump()),
    )

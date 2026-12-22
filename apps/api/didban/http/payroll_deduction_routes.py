"""Confidential monthly payroll deductions, review and accounting export."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict

from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest
from didban.http.payroll_routes import FiscalMonth, FiscalYear
from didban.http.security import CurrentActor
from didban.http.workbook_routes import XLSX_RESPONSE, workbook_file
from didban.payroll import deduction_lists, remittances
from didban.persistence.payroll_models import PayrollDeductionList, PayrollDeductionListApproval
from didban.workbooks.exports import ExportTable, xlsx

router = APIRouter(
    prefix="/api/companies/{company_id}/payroll/deduction-lists", tags=["payroll deduction lists"],
)


class DigestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    digest: Digest


class ListOut(BaseModel):
    id: uuid.UUID
    digest: Digest
    snapshot: dict
    created_by: uuid.UUID
    created_at: datetime
    approved_by: uuid.UUID | None
    approved_at: datetime | None

    @classmethod
    def from_record(
        cls, record: tuple[PayrollDeductionList, PayrollDeductionListApproval | None],
    ) -> ListOut:
        row, approved = record
        return cls(
            id=row.id, digest=row.digest, snapshot=row.snapshot, created_by=row.created_by,
            created_at=row.created_at, approved_by=approved.approved_by if approved else None,
            approved_at=approved.approved_at if approved else None,
        )


@router.get("/{fiscal_year}/{kind}/summaries")
def list_summaries(
    company_id: uuid.UUID, fiscal_year: FiscalYear, kind: remittances.Kind, actor: CurrentActor,
) -> list[deduction_lists.ListSummary]:
    with company_scope(actor, company_id) as (session, access):
        return deduction_lists.list_summaries(session, access, fiscal_year, kind)


@router.get("/{fiscal_year}/{fiscal_month}/{kind}/preview")
def preview_list(
    company_id: uuid.UUID, fiscal_year: FiscalYear, fiscal_month: FiscalMonth,
    kind: remittances.Kind, actor: CurrentActor, branch_id: uuid.UUID | None = None,
) -> deduction_lists.Review:
    scope = deduction_lists.Scope(fiscal_year, fiscal_month, branch_id, kind)
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return deduction_lists.preview(session, access, scope)


@router.get("/{fiscal_year}/{fiscal_month}/{kind}")
def list_history(
    company_id: uuid.UUID, fiscal_year: FiscalYear, fiscal_month: FiscalMonth,
    kind: remittances.Kind, actor: CurrentActor, branch_id: uuid.UUID | None = None,
    offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[ListOut]:
    scope = deduction_lists.Scope(fiscal_year, fiscal_month, branch_id, kind)
    with company_scope(actor, company_id) as (session, access):
        return [ListOut.from_record(record) for record in deduction_lists.history(
            session, access, scope, offset=offset, limit=limit,
        )]


@router.post("/{fiscal_year}/{fiscal_month}/{kind}", status_code=201)
def save_list(
    company_id: uuid.UUID, fiscal_year: FiscalYear, fiscal_month: FiscalMonth,
    kind: remittances.Kind, body: DigestRequest, actor: CurrentActor,
    branch_id: uuid.UUID | None = None,
) -> ListOut:
    scope = deduction_lists.Scope(fiscal_year, fiscal_month, branch_id, kind)
    with company_scope(actor, company_id) as (session, access):
        return ListOut.from_record(deduction_lists.save(session, access, scope, body.digest))


@router.get("/{list_id}")
def get_list(company_id: uuid.UUID, list_id: uuid.UUID, actor: CurrentActor) -> ListOut:
    with company_scope(actor, company_id) as (session, access):
        return ListOut.from_record(deduction_lists.get(session, access, list_id))


@router.post("/{list_id}/approve")
def approve_list(
    company_id: uuid.UUID, list_id: uuid.UUID, body: DigestRequest, actor: CurrentActor,
) -> ListOut:
    with company_scope(actor, company_id) as (session, access):
        return ListOut.from_record(deduction_lists.approve(session, access, list_id, body.digest))


_COLUMN_LABEL = {
    "employee_code": "کد پرسنلی", "employee_name": "نام",
    "journal_id": "شناسه سند", "journal_version": "نسخه سند",
    "gross_irr": "حقوق و مزایای ناخالص به ریال",
    "employee_insurance_irr": "بیمه سهم کارکنان به ریال",
    "employer_insurance_irr": "بیمه سهم کارفرما به ریال",
    "payroll_tax_irr": "مالیات حقوق به ریال",
    "liability_irr": "بدهی ثبت‌شده به ریال",
}


@router.get(
    "/{list_id}/accounting-workbook", response_class=Response, responses=XLSX_RESPONSE,
)
def export_list(company_id: uuid.UUID, list_id: uuid.UUID, actor: CurrentActor) -> Response:
    with company_scope(actor, company_id) as (session, access):
        row, amounts = deduction_lists.export_rows(session, access, list_id)
        keys = ("employee_code", "employee_name", "journal_id", "journal_version",
                *amounts, "liability_irr")
        table = ExportTable(
            tuple(_COLUMN_LABEL[key] for key in keys),
            (tuple(item[key] for key in keys) for item in row.snapshot["rows"]),
            (
                ("کاربرد", "مبنای حسابداری فهرست کسورات حقوق"),
                ("دوره", f"{row.fiscal_year}/{row.fiscal_month:02d}"),
                ("شناسه فهرست", str(row.id)),
                ("اثر انگشت نسخه", row.digest),
            ),
        )
        return workbook_file(f"payroll-{row.kind}-accounting.xlsx", xlsx(table))

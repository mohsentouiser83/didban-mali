"""Validate the exact chart, scope and dimensions used by a journal revision."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import cast

from sqlalchemy import select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import master_data
from didban.errors import InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger.chart import DETAIL_TYPES
from didban.ledger.journal_inputs import (
    MAX_LINES,
    MIN_LINES,
    InputUnit,
    LineInput,
    Side,
    line_amount,
    line_totals,
    optional_text,
)
from didban.persistence.journal_models import JournalLine
from didban.persistence.models import Branch, ChartAccount, MasterDataRecord


@dataclass(frozen=True)
class ResolvedLine:
    value: LineInput
    position: int
    amount_irr: Decimal
    account_code: str
    account_title: str
    normal_balance: str
    detail1_label: str | None = None
    detail2_label: str | None = None
    project_label: str | None = None
    cost_center_label: str | None = None
    sales_channel_label: str | None = None
    amount_currency: Decimal | None = None
    currency_code: str | None = None


def branch_visible(access: CompanyAccess, branch_id: uuid.UUID | None) -> bool:
    return access.branch_scope == "all" or branch_id in access.branch_ids


def require_branch(
    session: Session,
    access: CompanyAccess,
    branch_id: uuid.UUID | None,
    *,
    allow_inactive: bool = False,
    lock: bool = False,
) -> None:
    if not branch_visible(access, branch_id):
        raise PermissionDeniedError("journal is outside your branch scope", field_name="branch_id")
    if branch_id is None:
        return
    branch = session.get(
        Branch, branch_id, with_for_update={"read": True} if lock else None, populate_existing=lock
    )
    if branch is None or branch.company_id != access.company_id:
        raise NotFoundError("branch not found", field_name="branch_id")
    if not branch.is_active and not allow_inactive:
        raise InvalidInputError("branch is inactive", field_name="branch_id")


def get_accounts(
    session: Session, access: CompanyAccess, ids: set[uuid.UUID], *, lock: bool = False
) -> dict[uuid.UUID, ChartAccount]:
    query = (
        select(ChartAccount)
        .where(ChartAccount.company_id == access.company_id, ChartAccount.id.in_(ids))
        .order_by(ChartAccount.id)
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return {account.id: account for account in session.scalars(query)}


def _reference_label(
    session: Session,
    access: CompanyAccess,
    *,
    record_id: uuid.UUID | None,
    kind: str | None,
    required: bool,
    field_name: str,
    branch_id: uuid.UUID | None,
) -> str | None:
    if record_id is None:
        if required:
            raise InvalidInputError("floating detail is required", field_name=field_name)
        return None
    if kind is None:
        raise InvalidInputError(
            "account does not accept this floating detail", field_name=field_name
        )
    reference = master_data.require_reference(
        session,
        access,
        record_id=record_id,
        kind=kind,
        field_name=field_name,
        branch_id=branch_id,
    )
    return f"{reference.code} {reference.name}"


def resolve_lines(
    session: Session,
    access: CompanyAccess,
    values: tuple[LineInput, ...],
    branch_id: uuid.UUID | None,
    *,
    prefix: str = "lines",
    lock: bool = False,
) -> tuple[tuple[ResolvedLine, ...], bool]:
    if not MIN_LINES <= len(values) <= MAX_LINES:
        raise InvalidInputError("journal needs at least two lines", field_name=prefix)
    accounts = get_accounts(session, access, {line.account_id for line in values}, lock=lock)
    is_confidential = False
    lines = []
    for position, line in enumerate(values, 1):
        field = f"{prefix}.{position - 1}"
        account = accounts.get(line.account_id)
        if account is None or account.level != "subsidiary" or not account.is_active:
            raise InvalidInputError(
                "select an active subsidiary account", field_name=f"{field}.account_id"
            )
        first_kind = account.detail1_type
        if first_kind == "any" and line.detail1_id is not None:
            first_kind = session.scalar(
                select(MasterDataRecord.kind).where(
                    MasterDataRecord.company_id == access.company_id,
                    MasterDataRecord.id == line.detail1_id,
                    MasterDataRecord.kind.in_(DETAIL_TYPES),
                )
            )
        if (line.detail1_id is not None and first_kind == "employee") or (
            line.detail2_id is not None and account.detail2_type == "employee"
        ):
            is_confidential = True
        labels = {}
        for name, kind, required in (
            ("detail1", first_kind, account.detail1_required),
            ("detail2", account.detail2_type, account.detail2_required),
            ("project", "project", False),
            ("cost_center", "cost_center", False),
            ("sales_channel", "sales_channel", False),
        ):
            labels[f"{name}_label"] = _reference_label(
                session,
                access,
                record_id=getattr(line, f"{name}_id"),
                kind=kind,
                required=required,
                field_name=f"{field}.{name}_id",
                branch_id=branch_id,
            )
        clean_description = optional_text(line.description, f"{field}.description") or None
        lines.append(
            ResolvedLine(
                value=replace(line, description=clean_description),
                position=position,
                amount_irr=line_amount(line, f"{field}.amount"),
                account_code=account.code,
                account_title=account.title,
                normal_balance=account.normal_balance or "either",
                **labels,
            )
        )
    debit, credit = line_totals((line.value.side, line.amount_irr) for line in lines)
    if debit != credit:
        raise InvalidInputError("journal debit and credit totals must match", field_name=prefix)
    if len({line.account_code.startswith("9") for line in lines}) != 1:
        raise InvalidInputError("memorandum accounts require a separate journal", field_name=prefix)
    return tuple(lines), is_confidential


def input_from_line(line: JournalLine, *, reverse: bool = False) -> LineInput:
    side = "credit" if line.side == "debit" else "debit"
    return LineInput(
        account_id=line.account_id,
        side=cast(Side, side if reverse else line.side),
        amount=line.amount,
        unit=cast(InputUnit, line.unit),
        detail1_id=line.detail1_id,
        detail2_id=line.detail2_id,
        project_id=line.project_id,
        cost_center_id=line.cost_center_id,
        sales_channel_id=line.sales_channel_id,
        description=line.description,
    )


def resolve_branch_lines(
    session: Session,
    access: CompanyAccess,
    values: tuple[LineInput, ...],
    branches: tuple[uuid.UUID | None, ...],
    *,
    lock: bool = False,
) -> tuple[tuple[ResolvedLine, ...], bool]:
    if len(values) != len(branches) or not MIN_LINES <= len(values) <= MAX_LINES:
        raise InvalidInputError("invalid year-end journal line allocation", field_name="lines")
    grouped = {}
    for position, (branch, line) in enumerate(zip(branches, values, strict=True), start=1):
        grouped.setdefault(branch, []).append((position, line))
    lines, confidential = [], False
    for branch, inputs in grouped.items():
        require_branch(session, access, branch, allow_inactive=True, lock=lock)
        resolved, sensitive = resolve_lines(
            session, access, tuple(value for _, value in inputs), branch, lock=lock,
        )
        confidential |= sensitive
        lines.extend(
            replace(line, position=position)
            for (position, _), line in zip(inputs, resolved, strict=True)
        )
    return tuple(sorted(lines, key=lambda line: line.position)), confidential


def resolved_from_line(line: JournalLine, *, reverse: bool = False) -> ResolvedLine:
    return ResolvedLine(
        value=input_from_line(line, reverse=reverse),
        position=line.position,
        amount_irr=line.amount_irr,
        account_code=line.account_code,
        account_title=line.account_title,
        normal_balance=line.normal_balance,
        detail1_label=line.detail1_label,
        detail2_label=line.detail2_label,
        project_label=line.project_label,
        cost_center_label=line.cost_center_label,
        sales_channel_label=line.sales_channel_label,
    )

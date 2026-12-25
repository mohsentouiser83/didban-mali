"""Review previously recorded opening amounts and verify opening journals."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company.master_data import MODULE_BY_KIND
from didban.errors import ConflictError, InvalidInputError, PermissionDeniedError
from didban.ledger import fiscal_carryforward
from didban.ledger.journal_inputs import LineInput, Side, digest, line_amount
from didban.persistence.master_data_models import MasterDataRecord, OpeningBalanceInput
from didban.persistence.models import Branch, ChartAccount, ChartAccountRole, FiscalPeriod

# Previously recorded party amounts remain part of journal review and draft verification.
ROLES = {
    "receivable_irr": "receivable_trade",
    "payable_irr": "payable_trade",
}
SOURCE = "opening_inputs"
REVERSAL = "opening_inputs_reversal"
FIELDS = ("receivable_irr", "payable_irr")
Issue = Literal["inactive", "mapping"]


@dataclass(frozen=True)
class ReviewRow:
    record_id: uuid.UUID
    kind: str
    code: str
    name: str
    branch_id: uuid.UUID | None
    branch_name: str | None
    field: str
    amount_irr: str
    side: Side
    reference: str
    account_code: str | None
    account_title: str | None
    issue: Issue | None
    line: LineInput | None


def availability(session: Session, period: FiscalPeriod) -> bool:
    # Drafts can be prepared while the fiscal period is locked (D30).
    return (
        not fiscal_carryforward.has_effective_opening(
            session, period.company_id, period.fiscal_year
        )
        and fiscal_carryforward.active_close(session, period.company_id, period.fiscal_year - 1)
        is None
    )


def lock_available(session: Session, access: CompanyAccess, year: int) -> FiscalPeriod:
    period = fiscal_carryforward.period_for_year(session, access.company_id, year, shared=True)
    fiscal_carryforward.opening_slot(session, access.company_id, year)
    if not availability(session, period):
        raise ConflictError(
            "opening inputs are closed for this fiscal year", field_name="opening_inputs"
        )
    return period


def _records(
    session: Session,
    company_id: uuid.UUID,
    year: int,
) -> Iterable[tuple[OpeningBalanceInput, MasterDataRecord]]:
    query = (
        select(OpeningBalanceInput, MasterDataRecord)
        .join(
            MasterDataRecord,
            (
                (MasterDataRecord.company_id == OpeningBalanceInput.company_id)
                & (MasterDataRecord.id == OpeningBalanceInput.record_id)
            ),
        )
        .where(
            OpeningBalanceInput.company_id == company_id,
            OpeningBalanceInput.fiscal_year == year,
            MasterDataRecord.kind == "counterparty",
        )
        .order_by(MasterDataRecord.kind, MasterDataRecord.code, MasterDataRecord.id)
    )
    return session.execute(query).tuples()


def _accounts(session: Session, company_id: uuid.UUID) -> dict[str, ChartAccount]:
    query = (
        select(ChartAccountRole.role, ChartAccount)
        .join(
            ChartAccount,
            (ChartAccount.id == ChartAccountRole.account_id)
            & (ChartAccount.company_id == ChartAccountRole.company_id),
        )
        .where(
            ChartAccountRole.company_id == company_id,
            ChartAccountRole.role.in_(ROLES.values()),
        )
    )
    return {role: account for role, account in session.execute(query).tuples()}


def _review_row(
    row: OpeningBalanceInput,
    record: MasterDataRecord,
    field: str,
    amount: Decimal,
    account: ChartAccount | None,
    branch_name: str | None,
) -> ReviewRow:
    side: Side = "credit" if field == "payable_irr" or amount < 0 else "debit"
    issue: Issue | None = None
    line = None
    if amount:
        if not record.is_active:
            issue = "inactive"
        elif (
            account is None
            or account.level != "subsidiary"
            or not account.is_active
            or (
                account.detail1_type != "any"
                and record.kind not in (account.detail1_type, account.detail2_type)
            )
            or (account.detail1_required and account.detail1_type != record.kind)
            or (account.detail2_required and account.detail2_type != record.kind)
        ):
            issue = "mapping"
        else:
            field_label = {"receivable_irr": "طلب", "payable_irr": "بدهی"}[field]
            description = f"{field_label} اول دوره · {record.name}"
            if row.reference:
                description += f" · {row.reference}"
            line = LineInput(
                account.id,
                side,
                str(abs(amount)),
                "rial",
                detail1_id=record.id if account.detail1_type in ("any", record.kind) else None,
                detail2_id=record.id if account.detail2_type == record.kind else None,
                description=description,
            )
    return ReviewRow(
        record.id,
        record.kind,
        record.code,
        record.name,
        record.branch_id,
        branch_name,
        field,
        str(amount),
        side,
        row.reference,
        account.code if account else None,
        account.title if account else None,
        issue,
        line,
    )


def review(
    session: Session,
    access: CompanyAccess,
    year: int,
    *,
    for_posting: bool = False,
) -> tuple[list[ReviewRow], bool]:
    accounts = (
        _accounts(session, access.company_id)
        if for_posting or access.can("chart_of_accounts", "view")
        else {}
    )
    branches = {
        branch.id: branch.name for branch in session.scalars(
            select(Branch).where(Branch.company_id == access.company_id),
        )
    }
    rows = []
    limited = False
    for row, record in _records(session, access.company_id, year):
        amounts = [
            (field, amount) for field in FIELDS if (amount := getattr(row, field)) is not None
        ]
        if not amounts:
            continue
        if not for_posting and (
            (access.branch_scope != "all" and record.branch_id not in access.branch_ids)
            or not access.can(MODULE_BY_KIND[record.kind], "view")
        ):
            limited = True
            continue
        for field, amount in amounts:
            rows.append(
                _review_row(
                    row,
                    record,
                    field,
                    amount,
                    accounts.get(ROLES[field]),
                    branches.get(record.branch_id) if record.branch_id is not None else None,
                )
            )
    return rows, limited


def review_token(rows: list[ReviewRow]) -> str:
    return digest([asdict(row) for row in rows])


def require_review(
    session: Session,
    access: CompanyAccess,
    year: int,
    token: str,
) -> list[ReviewRow]:
    if access.branch_scope != "all":
        raise PermissionDeniedError("opening from records requires all-branch scope")
    access.require("chart_of_accounts", "view")
    rows, limited = review(session, access, year)
    if limited:
        raise PermissionDeniedError("opening inputs require access to their source registers")
    if review_token(rows) != token:
        raise ConflictError(
            "opening inputs changed; reload them before creating the draft", field_name=SOURCE
        )
    if not any(row.line for row in rows) or any(row.issue for row in rows):
        raise InvalidInputError(
            "resolve the opening input rows before creating the draft", field_name=SOURCE
        )
    return rows


def has_nonzero(session: Session, company_id: uuid.UUID, year: int) -> bool:
    return any(
        any(getattr(row, field) for field in FIELDS)
        for row, _ in _records(session, company_id, year)
    )


def require_balanced_branches(
    lines: tuple[LineInput, ...], branches: tuple[uuid.UUID | None, ...],
) -> None:
    differences: dict[uuid.UUID | None, Decimal] = defaultdict(Decimal)
    for position, (line, branch) in enumerate(zip(lines, branches, strict=True)):
        amount = line_amount(line, f"lines.{position}.amount")
        differences[branch] += amount if line.side == "debit" else -amount
    if any(differences.values()):
        raise InvalidInputError("each branch opening must balance", field_name="lines")

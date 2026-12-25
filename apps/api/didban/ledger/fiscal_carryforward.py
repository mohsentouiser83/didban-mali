"""Compute and protect the fiscal-year close and its carried balances (D31)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import Uuid, and_, case, cast, func, select
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger.journal_inputs import LineInput, digest
from didban.ledger.journal_legs import LedgerLeg
from didban.persistence.fiscal_close_models import FiscalCarryforward
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.models import ChartAccount, ChartAccountRole, FiscalPeriod

CLOSE = "fiscal_year_close"
OPENING = "fiscal_carryforward"
CLOSE_REVERSAL = "fiscal_year_close_reversal"
OPENING_REVERSAL = "fiscal_carryforward_reversal"
MANAGED = {CLOSE, OPENING, CLOSE_REVERSAL, OPENING_REVERSAL}
PROFIT_LOSS_GROUPS = ("6", "7", "8")
LINE_BRANCHES = "branch_ids_by_position"


@dataclass(frozen=True, slots=True)
class Plan:
    branch_id: uuid.UUID | None
    closing_lines: tuple[LineInput, ...]
    opening_lines: tuple[LineInput, ...]
    checksum: str
    confidential: bool
    foreign_currency_basis: dict | None = None
    closing_branches: tuple[uuid.UUID | None, ...] = ()
    opening_branches: tuple[uuid.UUID | None, ...] = ()


def line_branch(line=JournalLine, revision=JournalVersion):
    return func.coalesce(
        cast(revision.operation[LINE_BRANCHES].op("->>")(line.position - 1), Uuid),
        revision.branch_id,
    )


def branch_at(revision: JournalVersion, position: int) -> uuid.UUID | None:
    scopes = (revision.operation or {}).get(LINE_BRANCHES)
    if scopes is None:
        return revision.branch_id
    saved = scopes[position - 1]
    return uuid.UUID(saved) if saved is not None else None


def branch_evidence(scopes: tuple[uuid.UUID | None, ...]) -> dict:
    return {LINE_BRANCHES: [str(branch) if branch else None for branch in scopes]} if scopes else {}


def require_access(access: CompanyAccess) -> None:
    access.require("periods", "view")
    access.require("payroll", "view")
    if access.branch_scope != "all":
        raise PermissionDeniedError("year-end journals require access to all branches")


def workflow(revision: JournalVersion) -> str | None:
    return (revision.operation or {}).get("workflow")


def is_carried_opening():
    return func.coalesce(JournalVersion.operation["workflow"].astext, "").in_(
        (OPENING, OPENING_REVERSAL),
    )


def period_for_year(
    session: Session,
    company_id: uuid.UUID,
    year: int,
    *,
    shared: bool = False,
) -> FiscalPeriod:
    period = session.get(
        FiscalPeriod,
        (company_id, year),
        with_for_update={"read": True} if shared else None,
        populate_existing=shared,
    )
    if period is None:
        raise NotFoundError(
            "configure this fiscal period before preparing the carryforward",
            field_name="fiscal_year",
        )
    return period


def next_period(session: Session, period: FiscalPeriod) -> FiscalPeriod:
    following = period_for_year(session, period.company_id, period.fiscal_year + 1)
    if following.start_date != period.end_date + timedelta(days=1):
        raise ConflictError("the next fiscal period must begin immediately after this one")
    return following


def opening_slot(session: Session, company_id: uuid.UUID, year: int) -> None:
    key = f"didban.opening:{company_id}:{year}"
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))


def _posted_revisions(company_id: uuid.UUID, year: int):
    revision = JournalVersion
    return (
        select(revision)
        .join(
            Journal,
            and_(
                Journal.company_id == revision.company_id,
                Journal.id == revision.journal_id,
                Journal.current_version == revision.version,
            ),
        )
        .where(
            revision.company_id == company_id,
            revision.fiscal_year == year,
            Journal.posted_at.is_not(None),
        )
    )


def _read_balances(session: Session, period: FiscalPeriod):
    line = JournalLine
    revisions = _posted_revisions(period.company_id, period.fiscal_year).cte("close_posted")
    dimensions = (
        line.account_id,
        line.detail1_id,
        line.detail2_id,
        line.project_id,
        line.cost_center_id,
        line.sales_channel_id,
    )
    amount = func.sum(case((line.side == "debit", line.amount_irr), else_=-line.amount_irr))
    keys = (line_branch(line, revisions.c).label("branch_id"), line.account_code, *dimensions)
    balances = session.execute(
        select(*keys, amount)
        .select_from(line)
        .join(
            revisions,
            and_(
                revisions.c.company_id == line.company_id,
                revisions.c.journal_id == line.journal_id,
                revisions.c.version == line.version,
            ),
        )
        .where(line.is_replacement.is_(False))
        .group_by(*keys)
        .having(amount != 0)
        .order_by(*keys)
    ).all()
    return balances


def _lines(items: dict[LedgerLeg, int]) -> tuple[LineInput, ...]:
    return tuple(
        line
        for leg, amount in items.items()
        if amount
        for line in leg.whole_rial_lines(abs(amount), "debit" if amount > 0 else "credit")
    )


def _branch_lines(
    balances: dict[uuid.UUID | None, dict[LedgerLeg, int]],
    branches: tuple[uuid.UUID | None, ...],
) -> tuple[tuple[LineInput, ...], tuple[uuid.UUID | None, ...]]:
    lines, scopes = [], []
    for branch in branches:
        branch_lines = _lines(balances[branch])
        lines.extend(branch_lines)
        scopes.extend([branch] * len(branch_lines))
    return tuple(lines), tuple(scopes) if len(branches) > 1 else ()


def _retained_earnings(session: Session, company: uuid.UUID) -> ChartAccountRole:
    mapping = session.get(ChartAccountRole, (company, "retained_earnings"), populate_existing=True)
    retained = session.get(ChartAccount, mapping.account_id) if mapping else None
    if retained is None or not retained.code.startswith("5"):
        raise InvalidInputError(
            "configure the retained earnings account", field_name="account_mapping",
        )
    return mapping


def _currency_basis(
    session: Session, access: CompanyAccess, day: date, branches: tuple[uuid.UUID | None, ...],
) -> dict | None:
    from didban.ledger import fiscal_currency  # noqa: PLC0415

    books = tuple(
        (branch, fiscal_currency.review(session, access, day, branch)) for branch in branches
    )
    if len(books) == 1:
        return books[0][1]
    verified = [
        {"branch_id": str(branch) if branch is not None else None, **basis}
        for branch, basis in books if basis is not None
    ]
    return {"as_of": day.isoformat(), "branches": verified} if verified else None


def plan(session: Session, access: CompanyAccess, period: FiscalPeriod) -> Plan:
    company, year = period.company_id, period.fiscal_year
    saved = _posted_revisions(company, year).order_by(JournalVersion.journal_id)
    revisions = tuple(session.scalars(saved))
    balances = _read_balances(session, period)
    branches = tuple(sorted({row[0] for row in balances}, key=lambda value: str(value or "")))
    closing: dict[uuid.UUID | None, dict[LedgerLeg, int]] = defaultdict(dict)
    opening: dict[uuid.UUID | None, dict[LedgerLeg, int]] = defaultdict(dict)
    for branch, code, *columns, amount in balances:
        if code.startswith("9"):
            raise InvalidInputError(
                "memorandum balances require a separate close", field_name="fiscal_year"
            )
        leg = LedgerLeg(*columns)
        if code.startswith(PROFIT_LOSS_GROUPS):
            closing[branch][leg] = -int(amount)
        else:
            opening[branch][leg] = int(amount)
    if not closing:
        raise InvalidInputError(
            "no open income or expense balances to close", field_name="fiscal_year"
        )

    net = {branch: -sum(closing[branch].values()) for branch in branches}
    mapping = _retained_earnings(session, company) if any(net.values()) else None
    if mapping is not None:
        leg = LedgerLeg(mapping.account_id, None, None)
        for branch, amount in net.items():
            closing[branch][leg] = amount
            opening[branch][leg] = opening[branch].get(leg, 0) + amount
    if any(sum(lines.values()) for lines in opening.values()):
        raise ConflictError("year-end balances do not balance within each branch")
    closing_lines, closing_branches = _branch_lines(closing, branches)
    opening_lines, opening_branches = _branch_lines(opening, branches)
    foreign_basis = _currency_basis(session, access, period.end_date, branches)
    checksum = digest(
        (
            company,
            year,
            period.start_date,
            period.end_date,
            [(row.journal_id, row.version, row.digest) for row in revisions],
            [tuple(row) for row in balances],
            (mapping.account_id, mapping.version) if mapping else None,
        ) + ((foreign_basis,) if foreign_basis is not None else ())
    )
    return Plan(
        branches[0] if len(branches) == 1 else None,
        closing_lines,
        opening_lines,
        checksum,
        any(revision.is_confidential for revision in revisions),
        foreign_basis,
        closing_branches,
        opening_branches,
    )


def _not_reversed(journal: type[Journal]):
    reversal = aliased(Journal)
    return (
        ~select(reversal.id)
        .where(
            reversal.company_id == journal.company_id,
            reversal.reverses_id == journal.id,
            reversal.posted_at.is_not(None),
        )
        .exists()
    )


def active_close(session: Session, company_id: uuid.UUID, year: int) -> FiscalCarryforward | None:
    row = FiscalCarryforward
    return session.scalar(
        select(row)
        .join(
            Journal,
            and_(
                Journal.company_id == row.company_id,
                Journal.id == row.closing_journal_id,
            ),
        )
        .where(
            row.company_id == company_id,
            row.source_year == year,
            Journal.posted_at.is_not(None),
            _not_reversed(Journal),
        )
    )


def has_effective_opening(session: Session, company_id: uuid.UUID, year: int) -> bool:
    effective = (
        _posted_revisions(company_id, year)
        .where(
            Journal.kind.in_(("opening", "replacement")),
            JournalVersion.is_opening.is_(True),
            _not_reversed(Journal),
        )
        .limit(1)
    )
    return session.scalar(effective) is not None


def opening_available(session: Session, company_id: uuid.UUID, year: int) -> None:
    if has_effective_opening(session, company_id, year):
        raise ConflictError("the fiscal year already has an effective opening journal")


def require_opening_source(
    session: Session,
    company_id: uuid.UUID,
    journal_id: uuid.UUID,
    operation: dict,
) -> None:
    year = operation["source_year"]
    period_for_year(session, company_id, year, shared=True)
    carry = active_close(session, company_id, year)
    if carry is None or carry.opening_journal_id != journal_id:
        raise ConflictError("the opening draft no longer has an effective source closing journal")


def require_unused_opening(session: Session, row: FiscalCarryforward) -> None:
    if (
        row.opening_journal_id is not None
        and session.scalar(
            select(Journal.id).where(
                Journal.company_id == row.company_id,
                Journal.id == row.opening_journal_id,
                Journal.posted_at.is_not(None),
                _not_reversed(Journal),
            )
        )
        is not None
    ):
        raise ConflictError("reverse the next year's opening before reversing this close")


def require_unreserved_opening(
    session: Session,
    company_id: uuid.UUID,
    year: int,
    journal_id: uuid.UUID | None = None,
) -> None:
    prior = active_close(session, company_id, year - 1)
    if prior and (journal_id is None or prior.opening_journal_id != journal_id):
        raise ConflictError("this fiscal year's opening is reserved for its approved carryforward")


def history(session: Session, access: CompanyAccess, year: int) -> list[FiscalCarryforward]:
    require_access(access)
    access.require("journals", "view")
    period_for_year(session, access.company_id, year)
    row = FiscalCarryforward
    return list(
        session.scalars(
            select(row)
            .where(
                row.company_id == access.company_id,
                row.source_year == year,
            )
            .order_by(row.created_at.desc(), row.closing_journal_id)
        )
    )


def reverse_operation(operation: dict | None, day: date, original_date: date) -> dict | None:
    kind = (operation or {}).get("workflow")
    if kind not in (CLOSE, OPENING):
        return None
    if day != original_date:
        raise InvalidInputError(
            "reverse the year-end journal on its original date", field_name="document_date"
        )
    return {
        "workflow": CLOSE_REVERSAL if kind == CLOSE else OPENING_REVERSAL,
        "source_year": operation["source_year"],
        **({LINE_BRANCHES: operation[LINE_BRANCHES]} if LINE_BRANCHES in operation else {}),
    }

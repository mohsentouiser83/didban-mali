"""Bank statement intake and explicit reconciliation against the general ledger.

D14 keeps exact reconciliation controls available independently of AI. A
statement line records one bank value date and a signed amount, where a positive
amount is a deposit and a negative amount is a withdrawal. Matching links a
statement line to one exact posted journal line version. An explanation records
why a line without any match has no ledger counterpart. Neither posts an
accounting entry: reconciliation compares evidence, it does not create it.

Branch scope follows the bank account. A member limited to selected branches
sees and reconciles only lines of company-wide accounts or accounts of those
branches, and matches only journals of those branches. The database guards
enforce the same amount and status limits as this service.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Final, Literal, cast

from sqlalchemy import ColumnElement, Select, and_, func, literal, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess, authorize_user, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger import fiscal_carryforward
from didban.ledger.journal_inputs import money
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.reconciliation_models import (
    BankStatementLine,
    ReconciliationExplanation,
    ReconciliationMatch,
    ReconciliationMatchReversal,
)

Status = Literal["unmatched", "partial", "matched", "explained"]
OPEN_STATEMENT_STATUSES: Final[tuple[Status, ...]] = ("unmatched", "partial")
MAX_REFERENCE: Final = 200
MAX_DESCRIPTION: Final = 500
MAX_NOTE: Final = 500
MAX_REQUEST_KEY: Final = 200
DEFAULT_SUGGESTION_WINDOW: Final = 7
MAX_SUGGESTION_WINDOW: Final = 31
_SUGGESTION_LIMIT: Final = 25
_WHOLE_RIAL = re.compile(r"^-?[0-9]{1,26}$")
_ORIGINAL_MATCH = and_(
    ReconciliationMatchReversal.company_id == ReconciliationMatch.company_id,
    ReconciliationMatchReversal.statement_line_id == ReconciliationMatch.statement_line_id,
    ReconciliationMatchReversal.position == ReconciliationMatch.position,
)


@dataclass(frozen=True)
class StatementInput:
    bank_account_id: uuid.UUID
    value_date: date
    amount_irr: str
    external_id: str
    description: str


@dataclass(frozen=True)
class WorkbookSource:
    workbook_id: uuid.UUID
    version: int
    row: int


@dataclass(frozen=True)
class MatchInput:
    journal_id: uuid.UUID
    journal_version: int
    journal_position: int
    amount_irr: str
    note: str | None


@dataclass(frozen=True)
class ExplanationInput:
    reason: str


@dataclass(frozen=True)
class MatchRecord:
    position: int
    journal_id: uuid.UUID
    journal_version: int
    journal_position: int
    matched_amount_irr: str
    note: str | None


@dataclass(frozen=True)
class ReversedMatchRecord:
    match: MatchRecord
    reason: str
    reversed_by: uuid.UUID
    reversed_at: datetime


@dataclass(frozen=True)
class LineRecord:
    id: uuid.UUID
    bank_account_id: uuid.UUID
    branch_id: uuid.UUID | None
    value_date: date
    amount_irr: str
    external_id: str
    description: str
    source_workbook_id: uuid.UUID | None
    source_workbook_version: int | None
    source_row: int | None
    status: Status
    matched_irr: str
    remaining_irr: str
    matches: tuple[MatchRecord, ...]
    reversed_matches: tuple[ReversedMatchRecord, ...]
    explanation: str | None
    explained_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class MatchSuggestion:
    journal_id: uuid.UUID
    journal_version: int
    journal_position: int
    journal_number: str | None
    journal_date: date
    date_distance_days: int
    journal_remaining_irr: str
    suggested_amount_irr: str
    exact_amount: bool
    reference_match: bool


@dataclass(frozen=True)
class MatchSuggestions:
    window_days: int
    truncated: bool
    candidates: tuple[MatchSuggestion, ...]


def _text(value: str, field_name: str, maximum: int) -> str:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > maximum or "\x00" in cleaned:
        raise InvalidInputError(
            f"{field_name} must be 1 to {maximum} characters", field_name=field_name
        )
    return cleaned


def _amount(value: str, field_name: str, *, positive: bool = False) -> Decimal:
    if not isinstance(value, str) or not _WHOLE_RIAL.fullmatch(value):
        raise InvalidInputError("enter a whole rial amount", field_name=field_name)
    amount = Decimal(value)
    if amount == 0 or (positive and amount < 0):
        raise InvalidInputError("enter a non-zero amount", field_name=field_name)
    return amount


def _lock(session: Session, key: str) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key}
    )


def lock_statement_line(session: Session, access: CompanyAccess, line_id: uuid.UUID) -> None:
    _lock(session, f"didban.reconciliation.statement:{access.company_id}:{line_id}")


def _lock_journal_line(
    session: Session,
    company_id: uuid.UUID,
    journal_id: uuid.UUID,
    version: int,
    position: int,
) -> None:
    _lock(session, f"didban.reconciliation.line:{company_id}:{journal_id}:{version}:{position}")


def _limited(access: CompanyAccess) -> bool:
    return not access.actor.is_installation_admin and access.branch_scope != "all"


def bank_account_scope(access: CompanyAccess) -> list[ColumnElement[bool]]:
    scope: list[ColumnElement[bool]] = [
        MasterDataRecord.company_id == access.company_id,
        MasterDataRecord.kind == "bank_account",
    ]
    if _limited(access):
        scope.append(
            or_(
                MasterDataRecord.branch_id.is_(None),
                MasterDataRecord.branch_id.in_(access.branch_ids),
            )
        )
    return scope


def _scoped_query(access: CompanyAccess) -> Select[tuple[BankStatementLine, uuid.UUID | None]]:
    """Statement lines with their account branch, limited to the caller's branch scope."""
    return select(BankStatementLine, MasterDataRecord.branch_id).join(
        MasterDataRecord,
        and_(
            MasterDataRecord.company_id == BankStatementLine.company_id,
            MasterDataRecord.id == BankStatementLine.bank_account_id,
        ),
    ).where(*bank_account_scope(access))


def _scoped_line(
    session: Session, access: CompanyAccess, line_id: uuid.UUID
) -> tuple[BankStatementLine, uuid.UUID | None]:
    row = session.execute(
        _scoped_query(access)
        .where(BankStatementLine.id == line_id)
        .execution_options(populate_existing=True)
    ).first()
    if row is None:
        raise NotFoundError("bank statement line not found")
    return row[0], row[1]


def active_matches_query(query: Select, *filters: ColumnElement[bool]) -> Select:
    return (
        query.select_from(ReconciliationMatch)
        .outerjoin(ReconciliationMatchReversal, _ORIGINAL_MATCH)
        .where(ReconciliationMatchReversal.position.is_(None), *filters)
    )


def active_match_total(*filters: ColumnElement[bool]) -> Select[tuple[Decimal]]:
    total = func.coalesce(func.sum(ReconciliationMatch.matched_amount_irr), 0)
    return active_matches_query(select(total.label("matched_irr")), *filters)


def _matched_amount(session: Session, company_id: uuid.UUID, line_id: uuid.UUID) -> Decimal:
    return session.execute(
        active_match_total(
            ReconciliationMatch.company_id == company_id,
            ReconciliationMatch.statement_line_id == line_id,
        )
    ).scalar_one()


def _journal_scope(access: CompanyAccess) -> list[ColumnElement[bool]]:
    scope: list[ColumnElement[bool]] = []
    if not access.can("payroll", "view"):
        scope.append(JournalVersion.is_confidential.is_(False))
    if _limited(access):
        scope.append(
            or_(JournalVersion.branch_id.is_(None), JournalVersion.branch_id.in_(access.branch_ids))
        )
    return scope


def _visible_matches(
    access: CompanyAccess, line_id: uuid.UUID
) -> Select[tuple[ReconciliationMatch]]:
    return (
        select(ReconciliationMatch)
        .join(
            JournalVersion,
            and_(
                JournalVersion.company_id == ReconciliationMatch.company_id,
                JournalVersion.journal_id == ReconciliationMatch.journal_id,
                JournalVersion.version == ReconciliationMatch.journal_version,
            ),
        )
        .where(
            ReconciliationMatch.company_id == access.company_id,
            ReconciliationMatch.statement_line_id == line_id,
            *_journal_scope(access),
        )
    )


def _match_history(
    session: Session, access: CompanyAccess, line_id: uuid.UUID
) -> tuple[tuple[MatchRecord, ...], tuple[ReversedMatchRecord, ...]]:
    rows = session.execute(
        _visible_matches(access, line_id)
        .add_columns(ReconciliationMatchReversal)
        .outerjoin(ReconciliationMatchReversal, _ORIGINAL_MATCH)
        .order_by(ReconciliationMatch.position)
    )
    matches: list[MatchRecord] = []
    reversals: list[ReversedMatchRecord] = []
    for row, reversal in rows:
        record = MatchRecord(
            position=row.position,
            journal_id=row.journal_id,
            journal_version=row.journal_version,
            journal_position=row.journal_position,
            matched_amount_irr=money(row.matched_amount_irr),
            note=row.note,
        )
        if reversal is None:
            matches.append(record)
        else:
            reversals.append(
                ReversedMatchRecord(
                    match=record,
                    reason=reversal.reason,
                    reversed_by=reversal.reversed_by,
                    reversed_at=reversal.reversed_at,
                )
            )
    return tuple(matches), tuple(reversals)


def _explanation(
    session: Session, company_id: uuid.UUID, line_id: uuid.UUID
) -> ReconciliationExplanation | None:
    return session.get(ReconciliationExplanation, (company_id, line_id))


def _record(
    session: Session,
    access: CompanyAccess,
    line: BankStatementLine,
    branch_id: uuid.UUID | None,
) -> LineRecord:
    matched = _matched_amount(session, access.company_id, line.id)
    matches, reversals = _match_history(session, access, line.id)
    explanation = _explanation(session, access.company_id, line.id)
    return LineRecord(
        id=line.id,
        bank_account_id=line.bank_account_id,
        branch_id=branch_id,
        value_date=line.value_date,
        amount_irr=money(line.amount_irr),
        external_id=line.external_id,
        description=line.description,
        source_workbook_id=line.source_workbook_id,
        source_workbook_version=line.source_workbook_version,
        source_row=line.source_row,
        status=cast(Status, line.status),
        matched_irr=money(matched),
        remaining_irr=money(abs(line.amount_irr) - matched),
        matches=matches,
        reversed_matches=reversals,
        explanation=explanation.reason if explanation is not None else None,
        explained_at=explanation.explained_at if explanation is not None else None,
        created_at=line.created_at,
    )


def _bank_account(
    session: Session, access: CompanyAccess, bank_account_id: uuid.UUID
) -> MasterDataRecord:
    """An active bank account visible in the caller's branch scope."""
    branch_id = session.scalar(
        select(MasterDataRecord.branch_id).where(
            MasterDataRecord.company_id == access.company_id,
            MasterDataRecord.id == bank_account_id,
            MasterDataRecord.kind == "bank_account",
        )
    )
    return master_data.require_reference(
        session,
        access,
        record_id=bank_account_id,
        kind="bank_account",
        field_name="bank_account_id",
        branch_id=branch_id,
    )


def create(
    session: Session,
    access: CompanyAccess,
    *,
    request_key: str,
    values: StatementInput,
    source: WorkbookSource | None = None,
) -> LineRecord:
    """Record one bank statement line. A repeated identical request returns the same line."""
    access.require("reconciliation", "import" if source else "create")
    key = _text(request_key, "idempotency_key", MAX_REQUEST_KEY)
    amount = _amount(values.amount_irr, "amount_irr")
    external_id = _text(values.external_id, "external_id", MAX_REFERENCE)
    description = _text(values.description, "description", MAX_DESCRIPTION)
    account = _bank_account(session, access, values.bank_account_id)
    if account.currency_code != "IRR":
        # Foreign-currency statements follow D20 and are delivered with that package.
        raise InvalidInputError(
            "foreign-currency accounts require the D20 workflow", field_name="bank_account_id"
        )
    _lock(session, f"didban.reconciliation.request:{access.company_id}:{key}")
    saved = session.scalar(
        select(BankStatementLine).where(
            BankStatementLine.company_id == access.company_id,
            BankStatementLine.request_key == key,
        )
    )
    if saved is not None:
        if (
            saved.created_by != access.actor.user_id
            or saved.bank_account_id != values.bank_account_id
            or saved.value_date != values.value_date
            or saved.amount_irr != amount
            or saved.external_id != external_id
            or saved.description != description
            or saved.source_workbook_id != (source.workbook_id if source else None)
            or saved.source_workbook_version != (source.version if source else None)
            or saved.source_row != (source.row if source else None)
        ):
            raise ConflictError(
                "statement request is already in use", field_name="idempotency_key"
            )
        return _record(session, access, saved, account.branch_id)
    line = session.scalar(
        insert(BankStatementLine)
        .values(
            id=uuid.uuid4(),
            company_id=access.company_id,
            bank_account_id=account.id,
            value_date=values.value_date,
            amount_irr=amount,
            external_id=external_id,
            description=description,
            status="unmatched",
            request_key=key,
            created_by=access.actor.user_id,
            source_workbook_id=source.workbook_id if source else None,
            source_workbook_version=source.version if source else None,
            source_row=source.row if source else None,
        )
        .on_conflict_do_nothing(index_elements=["company_id", "bank_account_id", "external_id"])
        .returning(BankStatementLine)
    )
    if line is None:
        raise ConflictError("this statement line is already recorded", field_name="external_id")
    record_audit(
        session,
        access,
        event="reconciliation.statement_recorded",
        detail={
            "statement_line_id": str(line.id),
            "bank_account_id": str(line.bank_account_id),
            "amount_irr": money(amount),
        },
    )
    return _record(session, access, line, account.branch_id)


def require_workbook_access(
    session: Session, access: CompanyAccess, workbook_id: uuid.UUID
) -> None:
    """The source file is visible only if every linked account is in scope."""
    branches = session.scalars(
        select(MasterDataRecord.branch_id)
        .join(
            BankStatementLine,
            and_(
                BankStatementLine.company_id == MasterDataRecord.company_id,
                BankStatementLine.bank_account_id == MasterDataRecord.id,
            ),
        )
        .where(
            BankStatementLine.company_id == access.company_id,
            BankStatementLine.source_workbook_id == workbook_id,
        )
        .distinct()
    )
    if any(branch is not None and not access.can_see_branch(branch) for branch in branches):
        raise NotFoundError("workbook import not found")


def _posted_bank_line(
    session: Session,
    access: CompanyAccess,
    line: BankStatementLine,
    *,
    journal_id: uuid.UUID,
    version: int,
    position: int,
) -> JournalLine:
    journal = session.scalar(
        select(Journal).where(
            Journal.company_id == access.company_id, Journal.id == journal_id
        )
    )
    revision = session.get(JournalVersion, (access.company_id, journal_id, version))
    if (
        journal is None
        or revision is None
        or journal.posted_at is None
        or journal.current_version != version
        or fiscal_carryforward.workflow(revision) in fiscal_carryforward.MANAGED
        or (revision.branch_id is not None and not access.can_see_branch(revision.branch_id))
        or (revision.is_confidential and not access.can("payroll", "view"))
    ):
        raise InvalidInputError("match a posted journal", field_name="journal_id")
    target = session.scalar(
        select(JournalLine).where(
            JournalLine.company_id == access.company_id,
            JournalLine.journal_id == journal_id,
            JournalLine.version == version,
            JournalLine.is_replacement.is_(False),
            JournalLine.position == position,
        )
    )
    expected_side = "debit" if line.amount_irr > 0 else "credit"
    if (
        target is None
        or target.side != expected_side
        or line.bank_account_id not in (target.detail1_id, target.detail2_id)
    ):
        raise InvalidInputError(
            "select a posted journal line of this bank account and direction",
            field_name="journal_position",
        )
    return target


def match(
    session: Session, access: CompanyAccess, *, line_id: uuid.UUID, values: MatchInput
) -> LineRecord:
    """Link part or all of one statement line to one posted journal line."""
    access.require("reconciliation", "edit")
    amount = _amount(values.amount_irr, "amount_irr", positive=True)
    note = (
        _text(values.note, "note", MAX_NOTE)
        if values.note is not None and values.note.strip()
        else None
    )
    # Lock before reading the status so a concurrent explanation cannot interleave.
    lock_statement_line(session, access, line_id)
    line, branch_id = _scoped_line(session, access, line_id)
    if line.status == "explained":
        raise ConflictError("an explained line cannot be matched", field_name="status")
    _lock_journal_line(
        session,
        access.company_id,
        values.journal_id,
        values.journal_version,
        values.journal_position,
    )
    target = _posted_bank_line(
        session,
        access,
        line,
        journal_id=values.journal_id,
        version=values.journal_version,
        position=values.journal_position,
    )
    source = session.get(Journal, values.journal_id)
    if source is not None and (
        source.treasury_dispatch_id or source.treasury_receipt_id or source.treasury_document_id
    ) and session.scalar(
        select(Journal.id).where(
            Journal.company_id == access.company_id, Journal.reverses_id == source.id,
            Journal.posted_at.is_not(None),
        ).limit(1)
    ) is not None:
        raise ConflictError("match the effective treasury journal")
    matched_on_line = _matched_amount(session, access.company_id, line.id)
    if matched_on_line + amount > abs(line.amount_irr):
        raise InvalidInputError("matches exceed the statement amount", field_name="amount_irr")
    matched_on_journal = session.execute(
        active_match_total(
            ReconciliationMatch.company_id == access.company_id,
            ReconciliationMatch.journal_id == values.journal_id,
            ReconciliationMatch.journal_version == values.journal_version,
            ReconciliationMatch.journal_position == values.journal_position,
        )
    ).scalar_one()
    if matched_on_journal + amount > target.amount_irr:
        raise InvalidInputError(
            "matches exceed the journal line amount", field_name="amount_irr"
        )
    position = (
        session.scalar(
            select(func.coalesce(func.max(ReconciliationMatch.position), 0)).where(
                ReconciliationMatch.company_id == access.company_id,
                ReconciliationMatch.statement_line_id == line.id,
            )
        )
        or 0
    ) + 1
    session.add(
        ReconciliationMatch(
            company_id=access.company_id,
            statement_line_id=line.id,
            position=position,
            journal_id=values.journal_id,
            journal_version=values.journal_version,
            journal_position=values.journal_position,
            matched_amount_irr=amount,
            note=note,
            matched_by=access.actor.user_id,
        )
    )
    total = matched_on_line + amount
    line.status = "matched" if total == abs(line.amount_irr) else "partial"
    session.flush()
    record_audit(
        session,
        access,
        event="reconciliation.line_matched",
        detail={
            "statement_line_id": str(line.id),
            "journal_id": str(values.journal_id),
            "journal_version": values.journal_version,
            "journal_position": values.journal_position,
            "matched_amount_irr": money(amount),
            "status": line.status,
        },
    )
    return _record(session, access, line, branch_id)


def reverse_match(
    session: Session,
    access: CompanyAccess,
    *,
    line_id: uuid.UUID,
    match_position: int,
    reason: str,
) -> LineRecord:
    """Reverse one immutable match and restore both amounts in the same transaction."""
    access.require("reconciliation", "edit")
    reason = _text(reason, "reason", MAX_NOTE)
    lock_statement_line(session, access, line_id)
    _scoped_line(session, access, line_id)
    match = session.scalar(
        _visible_matches(access, line_id).where(ReconciliationMatch.position == match_position)
    )
    if match is None:
        raise NotFoundError("reconciliation match not found")
    _lock_journal_line(
        session, access.company_id, match.journal_id, match.journal_version, match.journal_position
    )
    access = authorize_user(
        session,
        user_id=access.actor.user_id,
        company_id=access.company_id,
        module="reconciliation",
        action="edit",
    )
    line, branch_id = _scoped_line(session, access, line_id)
    _posted_bank_line(
        session,
        access,
        line,
        journal_id=match.journal_id,
        version=match.journal_version,
        position=match.journal_position,
    )
    saved = session.get(ReconciliationMatchReversal, (access.company_id, line_id, match_position))
    if saved is not None:
        if saved.reason != reason:
            raise ConflictError("this match has already been reversed", field_name="reason")
        return _record(session, access, line, branch_id)

    still_matched = _matched_amount(session, access.company_id, line_id) - match.matched_amount_irr
    session.add(
        ReconciliationMatchReversal(
            company_id=access.company_id,
            statement_line_id=line_id,
            position=match_position,
            reason=reason,
            reversed_by=access.actor.user_id,
        )
    )
    line.status = "partial" if still_matched else "unmatched"
    session.flush()
    record_audit(
        session,
        access,
        event="reconciliation.match_reversed",
        detail={"statement_line_id": str(line_id), "match_position": match_position},
    )
    return _record(session, access, line, branch_id)


def explain(
    session: Session, access: CompanyAccess, *, line_id: uuid.UUID, values: ExplanationInput
) -> LineRecord:
    """Record why a line without any match has no ledger counterpart.

    The explanation is fixed evidence. Repeating the same reason returns the
    same result; a different reason for an explained line is a conflict.
    """
    access.require("reconciliation", "edit")
    reason = _text(values.reason, "reason", MAX_NOTE)
    lock_statement_line(session, access, line_id)
    line, branch_id = _scoped_line(session, access, line_id)
    saved = _explanation(session, access.company_id, line.id)
    if saved is not None:
        if saved.reason != reason:
            raise ConflictError("this line is already explained", field_name="reason")
        return _record(session, access, line, branch_id)
    if line.status != "unmatched" or _matched_amount(session, access.company_id, line.id):
        raise ConflictError(
            "only a line without matches can be explained", field_name="status"
        )
    session.add(
        ReconciliationExplanation(
            company_id=access.company_id,
            statement_line_id=line.id,
            reason=reason,
            explained_by=access.actor.user_id,
        )
    )
    line.status = "explained"
    session.flush()
    record_audit(
        session,
        access,
        event="reconciliation.line_explained",
        detail={"statement_line_id": str(line.id), "amount_irr": money(line.amount_irr)},
    )
    return _record(session, access, line, branch_id)


def get(session: Session, access: CompanyAccess, line_id: uuid.UUID) -> LineRecord:
    access.require("reconciliation", "view")
    line, branch_id = _scoped_line(session, access, line_id)
    return _record(session, access, line, branch_id)


def suggest_matches(
    session: Session, access: CompanyAccess, line_id: uuid.UUID, *, window_days: int
) -> MatchSuggestions:
    """Find candidates for explicit review using the current ledger and remaining capacity."""
    access.require("reconciliation", "view")
    access.require("journals", "view")
    line, _ = _scoped_line(session, access, line_id)
    if line.status not in OPEN_STATEMENT_STATUSES:
        return MatchSuggestions(window_days, False, ())
    remaining = abs(line.amount_irr) - _matched_amount(session, access.company_id, line.id)
    if remaining <= 0:
        return MatchSuggestions(window_days, False, ())
    journal_remaining = JournalLine.amount_irr - (
        active_match_total(
            ReconciliationMatch.company_id == JournalLine.company_id,
            ReconciliationMatch.journal_id == JournalLine.journal_id,
            ReconciliationMatch.journal_version == JournalLine.version,
            ReconciliationMatch.journal_position == JournalLine.position,
        )
        .correlate(JournalLine)
        .scalar_subquery()
    )
    exact_amount = journal_remaining == remaining
    reference = func.lower(literal(line.external_id))
    reference_match = func.coalesce(
        or_(
            func.lower(Journal.number) == reference,
            func.lower(func.btrim(JournalLine.description)) == reference,
            func.lower(func.btrim(JournalVersion.description)) == reference,
        ),
        False,
    )
    statement_date = literal(line.value_date)
    distance = func.abs(JournalVersion.document_date - statement_date)
    reversal = aliased(Journal)
    query = (
        select(
            Journal.id,
            JournalVersion.version,
            JournalLine.position,
            Journal.number,
            JournalVersion.document_date,
            distance,
            journal_remaining,
            exact_amount,
            reference_match,
        )
        .select_from(JournalLine)
        .join(
            Journal,
            and_(
                Journal.company_id == JournalLine.company_id,
                Journal.id == JournalLine.journal_id,
            ),
        )
        .join(
            JournalVersion,
            and_(
                JournalVersion.company_id == JournalLine.company_id,
                JournalVersion.journal_id == JournalLine.journal_id,
                JournalVersion.version == JournalLine.version,
            ),
        )
        .where(
            Journal.company_id == access.company_id,
            Journal.posted_at.is_not(None),
            Journal.current_version == JournalLine.version,
            ~fiscal_carryforward.is_carried_opening(),
            JournalLine.is_replacement.is_(False),
            JournalLine.side == ("debit" if line.amount_irr > 0 else "credit"),
            or_(
                JournalLine.detail1_id == line.bank_account_id,
                JournalLine.detail2_id == line.bank_account_id,
            ),
            ~select(reversal.id)
            .where(
                reversal.company_id == Journal.company_id,
                reversal.reverses_id == Journal.id,
                reversal.posted_at.is_not(None),
            )
            .exists(),
            JournalVersion.document_date.between(
                statement_date - window_days, statement_date + window_days
            ),
            journal_remaining > 0,
            or_(exact_amount, reference_match),
            *_journal_scope(access),
        )
        .order_by(
            reference_match.desc(),
            exact_amount.desc(),
            distance,
            JournalVersion.document_date,
            Journal.id,
            JournalLine.position,
        )
        .limit(_SUGGESTION_LIMIT + 1)
    )
    rows = session.execute(query).all()
    candidates = tuple(
        MatchSuggestion(
            journal_id=journal_id,
            journal_version=version,
            journal_position=position,
            journal_number=number,
            journal_date=journal_date,
            date_distance_days=days,
            journal_remaining_irr=money(capacity),
            suggested_amount_irr=money(min(remaining, capacity)),
            exact_amount=same_amount,
            reference_match=same_reference,
        )
        for (
            journal_id, version, position, number, journal_date, days, capacity, same_amount,
            same_reference,
        ) in rows[:_SUGGESTION_LIMIT]
    )
    return MatchSuggestions(window_days, len(rows) > _SUGGESTION_LIMIT, candidates)


def list_lines(
    session: Session,
    access: CompanyAccess,
    *,
    bank_account_id: uuid.UUID | None = None,
    status: Status | None = None,
    through_value_date: date | None = None,
) -> list[LineRecord]:
    access.require("reconciliation", "view")
    query = _scoped_query(access)
    if bank_account_id is not None:
        query = query.where(BankStatementLine.bank_account_id == bank_account_id)
    if status is not None:
        query = query.where(BankStatementLine.status == status)
    if through_value_date is not None:
        query = query.where(BankStatementLine.value_date <= through_value_date)
    rows = session.execute(
        query.order_by(BankStatementLine.value_date.desc(), BankStatementLine.id.desc())
    )
    return [_record(session, access, line, branch_id) for line, branch_id in rows]


def open_items(
    session: Session,
    access: CompanyAccess,
    *,
    bank_account_id: uuid.UUID,
    through_value_date: date | None = None,
) -> list[LineRecord]:
    """Statement lines that still need a ledger match or an explanation."""
    access.require("reconciliation", "view")
    query = _scoped_query(access).where(
        BankStatementLine.bank_account_id == bank_account_id,
        BankStatementLine.status.in_(OPEN_STATEMENT_STATUSES),
    )
    if through_value_date is not None:
        query = query.where(BankStatementLine.value_date <= through_value_date)
    rows = session.execute(query.order_by(BankStatementLine.value_date, BankStatementLine.id))
    return [_record(session, access, line, branch_id) for line, branch_id in rows]


__all__ = [
    "OPEN_STATEMENT_STATUSES",
    "ExplanationInput",
    "LineRecord",
    "MatchInput",
    "MatchRecord",
    "StatementInput",
    "Status",
    "active_match_total",
    "bank_account_scope",
    "create",
    "explain",
    "get",
    "list_lines",
    "match",
    "open_items",
    "reverse_match",
    "suggest_matches",
]

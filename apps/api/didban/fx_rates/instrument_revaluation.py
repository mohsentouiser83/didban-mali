"""Revalue bank and cashbox balances from posted original-currency evidence."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from datetime import date
from decimal import Decimal, localcontext
from typing import TYPE_CHECKING

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError
from didban.fx_rates.revaluation import closing_rate
from didban.ledger.fiscal_carryforward import is_carried_opening
from didban.ledger.journal_inputs import DraftInput, digest, money
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import require_branch
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import ChartAccountRole
from didban.persistence.settlement_models import Settlement
from didban.trade.orders import lock_current_membership

if TYPE_CHECKING:
    from didban.ledger.journals import JournalRecord

WORKFLOW = "fx_instrument_revaluation"
_INSTRUMENT_MODULES = {"bank_account": "bank_accounts", "cash_box": "cashboxes"}


@dataclass(frozen=True)
class Position:
    instrument_id: uuid.UUID
    currency_code: str
    leg: LedgerLeg
    original_balance: str
    before_irr: str
    after_irr: str
    rate_irr: str
    rate_version: int
    rate_source: str


@dataclass(frozen=True)
class Preview:
    as_of: date
    branch_id: uuid.UUID | None
    digest: str
    positions: tuple[Position, ...]
    limitations: tuple[str, ...]


def managed(operation: dict | None) -> bool:
    return bool(operation and operation.get("workflow") == WORKFLOW)


def _require_view(access: CompanyAccess) -> None:
    for module in ("treasury", "journals", *_INSTRUMENT_MODULES.values()):
        access.require(module, "view")


def _lock(session: Session, company_id: uuid.UUID, branch_id: uuid.UUID | None) -> None:
    key = f"didban.fx.instruments:{company_id}:{branch_id}"
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))


def _foreign_instruments(company_id: uuid.UUID):
    return select(MasterDataRecord).where(
        MasterDataRecord.company_id == company_id,
        MasterDataRecord.kind.in_(_INSTRUMENT_MODULES),
        MasterDataRecord.foreign_currency_code.is_not(None),
    )


def _active_closings(
    session: Session, company_id: uuid.UUID, branch_id: uuid.UUID | None,
) -> list[tuple[uuid.UUID, date, dict]]:
    reversal = aliased(Journal)
    return list(session.execute(
        select(Journal.id, JournalVersion.document_date, JournalVersion.operation)
        .join(JournalVersion, _current_revision(Journal, JournalVersion))
        .where(
            Journal.company_id == company_id,
            Journal.posted_at.is_not(None),
            JournalVersion.branch_id.is_not_distinct_from(branch_id),
            JournalVersion.operation["workflow"].astext == WORKFLOW,
            ~select(reversal.id).where(
                reversal.company_id == company_id,
                reversal.reverses_id == Journal.id,
                reversal.posted_at.is_not(None),
            ).exists(),
        )
    ).tuples())


def _current_revision(journal, revision):
    return and_(
        revision.company_id == journal.company_id,
        revision.journal_id == journal.id,
        revision.version == journal.current_version,
    )


def _money_movements(
    session: Session, access: CompanyAccess, day: date, branch_id: uuid.UUID | None,
    instruments: dict[uuid.UUID, str],
) -> tuple[dict[tuple[uuid.UUID, LedgerLeg], tuple[Decimal, Decimal]], set[str]]:
    line, revision = JournalLine, JournalVersion
    original, source, source_line = aliased(Journal), aliased(JournalVersion), aliased(JournalLine)
    query = (
        select(line, revision, source.operation, source_line, Settlement)
        .join(Journal, and_(
            Journal.company_id == line.company_id, Journal.id == line.journal_id,
            Journal.current_version == line.version,
        ))
        .join(revision, _current_revision(Journal, revision))
        .outerjoin(original, and_(
            original.company_id == Journal.company_id, original.id == Journal.reverses_id,
        ))
        .outerjoin(source, _current_revision(original, source))
        .outerjoin(source_line, and_(
            source_line.company_id == original.company_id, source_line.journal_id == original.id,
            source_line.version == original.current_version,
            source_line.position == line.position, source_line.is_replacement.is_(False),
        ))
        .outerjoin(Settlement, and_(
            Settlement.company_id == Journal.company_id,
            Settlement.id == func.coalesce(Journal.settlement_id, original.settlement_id),
        ))
        .where(
            Journal.company_id == access.company_id, Journal.posted_at.is_not(None),
            revision.branch_id.is_not_distinct_from(branch_id), revision.document_date <= day,
            line.is_replacement.is_(False),
            ~is_carried_opening(),
            or_(line.detail1_id.in_(instruments), line.detail2_id.in_(instruments)),
        )
        .order_by(line.journal_id, line.position)
    )
    totals: dict[tuple[uuid.UUID, LedgerLeg], tuple[Decimal, Decimal]] = defaultdict(
        lambda: (Decimal(0), Decimal(0))
    )
    problems = set()
    with localcontext(prec=65):
        for movement, version, origin, original_line, settlement in session.execute(query):
            identifiers = set(instruments).intersection((movement.detail1_id, movement.detail2_id))
            if len(identifiers) != 1 or version.is_confidential:
                problems.add("original_currency_balance_unverified")
                continue
            instrument_id = identifiers.pop()
            currency = instruments[instrument_id]
            evidence = original_line or movement
            operation = origin or version.operation or {}
            refund = operation.get("foreign_credit") if operation.get("kind") == "refund" else None
            if evidence.amount_currency is not None and evidence.currency_code == currency:
                original_amount = evidence.amount_currency
            elif (
                settlement is not None and settlement.instrument_id == instrument_id
                and settlement.currency_code == currency
                and settlement.amount_irr == movement.amount_irr
                and settlement.original_amount is not None
            ):
                original_amount = settlement.original_amount
            elif (
                refund and refund["currency_code"] == currency
                and operation["review"]["instrument_id"] == str(instrument_id)
                and Decimal(operation["amount_irr"]) == movement.amount_irr
            ):
                original_amount = Decimal(refund["original_amount"])
            elif managed(version.operation) or managed(origin):
                original_amount = Decimal(0)
            else:
                problems.add("original_currency_balance_unverified")
                continue
            key = (instrument_id, LedgerLeg.from_line(movement))
            original_amount_before, amount_before = totals[key]
            sign = 1 if movement.side == "debit" else -1
            totals[key] = (
                original_amount_before + sign * original_amount,
                amount_before + sign * movement.amount_irr,
            )
    return totals, problems


def _plan(
    session: Session, access: CompanyAccess, day: date, branch_id: uuid.UUID | None, *, lock: bool,
) -> tuple[Preview, DraftInput | None]:
    _require_view(access)
    require_branch(session, access, branch_id, allow_inactive=True)
    if lock:
        _lock(session, access.company_id, branch_id)
    instruments = {
        row.id: row.foreign_currency_code
        for row in session.scalars(_foreign_instruments(access.company_id).where(
            or_(MasterDataRecord.branch_id.is_(None), MasterDataRecord.branch_id == branch_id),
        ))
    }
    totals, problems = _money_movements(session, access, day, branch_id, instruments)
    closings = _active_closings(session, access.company_id, branch_id)
    if any(closed_on > day for _, closed_on, _ in closings):
        problems.add("later_instrument_revaluation")
    already_closed = {
        uuid.UUID(row["instrument_id"])
        for _, closed_on, operation in closings if closed_on == day
        for row in operation["positions"]
    }
    rates = {
        currency: closing_rate(session, access.company_id, currency, day, lock=lock)
        for currency in sorted({
            instruments[key[0]] for key, balance in totals.items() if any(balance)
        })
    }
    positions = []
    legs: dict[LedgerLeg, int] = defaultdict(int)
    for (instrument_id, leg), (original, carried) in totals.items():
        if original == carried == 0:
            continue
        currency = instruments[instrument_id]
        rate = rates[currency]
        if rate is None:
            problems.add(f"missing_closing_rate:{currency}")
            continue
        with localcontext(prec=65):
            target = original * rate.rate_irr
            delta = target - carried
        if target != target.to_integral_value():
            problems.add("fractional_rial_conversion")
            continue
        positions.append(Position(
            instrument_id, currency, leg, money(original), money(carried), money(target),
            money(rate.rate_irr), rate.version, rate.source,
        ))
        if delta:
            if instrument_id in already_closed:
                problems.add("closing_date_already_revalued")
                continue
            role = "fx_gain" if delta > 0 else "fx_loss"
            mapped = session.get(
                ChartAccountRole, (access.company_id, role), populate_existing=True,
            )
            if mapped is None or mapped.account_id == leg.account_id:
                problems.add(f"missing_account_mapping:{role}")
                continue
            legs[leg] += int(delta)
            legs[LedgerLeg(mapped.account_id, None, None)] -= int(delta)

    result = Preview(
        day, branch_id, digest((day, branch_id, [position_evidence(row) for row in positions])),
        tuple(positions), tuple(sorted(problems)),
    )
    if not legs or problems:
        return result, None
    draft = DraftInput(day, branch_id, "تسعیر مانده صندوق و حساب بانکی ارزی", tuple(
        line for leg, amount in legs.items()
        for line in leg.whole_rial_lines(abs(amount), "debit" if amount > 0 else "credit")
    ))
    return replace(result, digest=digest((result.digest, asdict(draft)))), draft


def preview(
    session: Session, access: CompanyAccess, day: date, branch_id: uuid.UUID | None,
) -> Preview:
    return _plan(session, access, day, branch_id, lock=False)[0]


def prepare(
    session: Session, access: CompanyAccess, day: date, branch_id: uuid.UUID | None,
    basis_digest: str,
) -> JournalRecord:
    from didban.ledger import journals  # noqa: PLC0415

    access = lock_current_membership(session, access)
    access.require("instrument_revaluation", "create")
    result, draft = _plan(session, access, day, branch_id, lock=True)
    if draft is None or result.digest != basis_digest:
        raise ConflictError("review the current instrument revaluation basis", field_name="digest")
    return journals.create_controlled_draft(
        session, access, request_key=f"system:fx-instrument-revaluation:{result.digest}",
        draft=draft, operation={
            "workflow": WORKFLOW, "basis_digest": result.digest,
            "positions": [position_evidence(position) for position in result.positions],
        },
    )


def position_evidence(position: Position) -> dict:
    return {
        **asdict(position),
        "instrument_id": str(position.instrument_id),
        "leg": {
            field: str(value) if value is not None else None
            for field, value in asdict(position.leg).items()
        },
    }


def lock_posting(
    session: Session, access: CompanyAccess, record: JournalRecord, original: JournalRecord | None,
) -> None:
    revision = record.revision
    revaluation = managed(revision.operation)
    reversal = original is not None and managed(original.revision.operation)
    if revaluation or reversal:
        _require_view(access)
        access.require("instrument_revaluation", "approve")
    identifiers = {
        value for line in record.lines + record.replacement_lines
        for value in (line.detail1_id, line.detail2_id) if value is not None
    }
    if not identifiers:
        return
    foreign = set(session.scalars(_foreign_instruments(access.company_id).with_only_columns(
        MasterDataRecord.id,
    ).where(MasterDataRecord.id.in_(identifiers))))
    if not foreign:
        return
    _lock(session, access.company_id, revision.branch_id)
    if revaluation:
        result, draft = _plan(
            session, access, revision.document_date, revision.branch_id, lock=True,
        )
        if draft is None or result.digest != revision.operation["basis_digest"]:
            raise ConflictError("instrument revaluation evidence changed", field_name="version")
        return
    closings = _active_closings(session, access.company_id, revision.branch_id)
    for closing_id, day, operation in closings:
        if revision.document_date > day or (reversal and closing_id == original.id):
            continue
        affected = {uuid.UUID(row["instrument_id"]) for row in operation["positions"]}
        if foreign & affected:
            raise ConflictError(
                "reverse the later instrument revaluation before posting this journal"
            )


def verify_revaluation(session: Session, access: CompanyAccess, record: JournalRecord) -> None:
    revision = record.revision
    if not managed(revision.operation):
        return
    result, draft = _plan(
        session, access, revision.document_date, revision.branch_id, lock=False,
    )
    if draft is None or result.digest != revision.operation["basis_digest"]:
        raise ConflictError("instrument revaluation evidence changed", field_name="version")
    record_audit(
        session, access, event="treasury.fx_instruments_revalued",
        detail={"journal_id": str(record.id), "positions": len(result.positions)},
    )

"""Documented refunds, offsets and doubtful-debt actions approved with their journals."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, cast

from sqlalchemy import Date, or_, select
from sqlalchemy import cast as sql_cast
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger.journal_inputs import DraftInput, LineInput, digest, money, required_text
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import branch_visible
from didban.persistence.journal_models import JournalVersion
from didban.persistence.models import ChartAccount, ChartAccountRole
from didban.persistence.purchase_invoice_models import PurchaseReturnPosting
from didban.persistence.sales_invoice_models import SalesReturnPosting
from didban.persistence.stage2_models import SettlementAdjustment, TradeReturn
from didban.settlement.adjustment_evidence import WORKFLOW, effective, managed
from didban.settlement.invoice_balances import has_later_settlement_effect
from didban.trade import orders
from didban.trade.return_evidence import counterparty_leg, original_leg, posted_revision

if TYPE_CHECKING:
    from didban.ledger.journals import JournalRecord
    from didban.settlement.service import Direction, InvoiceBalance

_MIN_DISTINCT_ACCOUNTS = 2


@dataclass(frozen=True)
class Review:
    document_date: date
    evidence: str
    source_return_id: uuid.UUID | None
    target_invoice_id: uuid.UUID | None
    instrument_id: uuid.UUID | None
    instrument_kind: str | None


def _invoice(
    session: Session,
    access: CompanyAccess,
    invoice_id: uuid.UUID | None,
    party_id: uuid.UUID,
    cutoff: date,
    *,
    direction: Direction | None = None,
) -> tuple[Direction, InvoiceBalance]:
    from didban.settlement import service  # noqa: PLC0415

    if invoice_id is not None:
        candidates = (direction,) if direction else ("receipt", "payment")
        for candidate in candidates:
            candidate = cast(service.Direction, candidate)
            if not access.can("sales" if candidate == "receipt" else "purchasing", "view"):
                continue
            try:
                invoice = service.invoice_balance(
                    session, access, candidate, invoice_id, as_of=cutoff
                )
            except NotFoundError:
                continue
            if invoice.counterparty_id == party_id and invoice.currency_code in (None, "IRR"):
                return candidate, invoice
    raise InvalidInputError(
        "select a posted rial invoice for this counterparty", field_name="source_invoice_id"
    )


def create(
    session: Session,
    access: CompanyAccess,
    *,
    direction: str,
    counterparty_id: uuid.UUID,
    amount_irr: Decimal,
    reference: str,
    source_invoice_id: uuid.UUID | None = None,
) -> SettlementAdjustment:
    access = orders.lock_current_membership(session, access)
    access.require("settlements", "create")
    if direction not in {"refund", "offset", "write_off", "allowance", "release"}:
        raise InvalidInputError("unsupported settlement adjustment", field_name="direction")
    if not 0 < amount_irr < Decimal("1e24") or amount_irr != amount_irr.to_integral_value():
        raise InvalidInputError("enter a positive whole-rial amount", field_name="amount_irr")
    _, invoice = _invoice(session, access, source_invoice_id, counterparty_id, date.max)
    row = SettlementAdjustment(
        id=uuid.uuid4(),
        company_id=access.company_id,
        direction=direction,
        counterparty_id=counterparty_id,
        source_invoice_id=source_invoice_id,
        amount_irr=Decimal(int(amount_irr)),
        reference=required_text(reference, "reference", maximum=120),
        status="draft",
        version=1,
        created_by=access.actor.user_id,
        branch_id=invoice.branch_id,
    )
    session.add(row)
    session.flush()
    return row


def get(
    session: Session,
    access: CompanyAccess,
    action_id: uuid.UUID,
    *,
    lock: bool = False,
) -> SettlementAdjustment:
    access.require("settlements", "view")
    statement = select(SettlementAdjustment).where(
        SettlementAdjustment.company_id == access.company_id,
        SettlementAdjustment.id == action_id,
    )
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    row = session.scalar(statement)
    if row is None or not branch_visible(access, row.branch_id):
        raise NotFoundError("settlement adjustment not found")
    return row


def _role(session: Session, company_id: uuid.UUID, role: str) -> ChartAccount:
    mapping = session.get(ChartAccountRole, (company_id, role), populate_existing=True)
    account = (
        session.get(ChartAccount, mapping.account_id, populate_existing=True) if mapping else None
    )
    if account is None or not account.is_active:
        raise InvalidInputError("configure the adjustment accounts", field_name="account_mapping")
    return account


def _claim(
    session: Session,
    access: CompanyAccess,
    action: SettlementAdjustment,
    review: Review,
    direction: Direction,
    history: list[dict],
) -> tuple[LedgerLeg, str]:
    receipt = direction == "receipt"
    model = SalesReturnPosting if receipt else PurchaseReturnPosting
    posting = session.execute(
        select(model, TradeReturn)
        .join_from(
            model,
            TradeReturn,
            (model.company_id == TradeReturn.company_id) & (model.return_id == TradeReturn.id),
        )
        .where(
            model.company_id == access.company_id,
            model.return_id == review.source_return_id,
            model.invoice_id == action.source_invoice_id,
            TradeReturn.status == "posted",
            TradeReturn.document_date <= review.document_date,
        )
    ).one_or_none()
    if posting is None:
        raise InvalidInputError(
            "select the posted return for this invoice", field_name="source_return_id"
        )
    row, returned = posting
    credit = row.customer_credit_irr if receipt else row.supplier_claim_irr
    used = sum(
        int(item["amount_irr"]) for item in history if item["source_return_id"] == str(returned.id)
    )
    if row.company_id != access.company_id or credit - used < action.amount_irr:
        raise InvalidInputError(
            "adjustment exceeds the remaining return credit", field_name="amount_irr"
        )
    revision = posted_revision(session, access.company_id, row.journal_id)
    name = "customer_credit_account_id" if receipt else "supplier_claim_account_id"
    return original_leg(
        session,
        revision,
        revision.operation.get(name),
        "credit" if receipt else "debit",
    ), str(returned.id)


def _cash_leg(
    session: Session,
    access: CompanyAccess,
    action: SettlementAdjustment,
    review: Review,
) -> LedgerLeg:
    if review.instrument_id is None or review.instrument_kind not in {"cash_box", "bank_account"}:
        raise InvalidInputError("select the cash or bank instrument", field_name="instrument_id")
    instrument = master_data.require_reference(
        session,
        access,
        kind=review.instrument_kind,
        field_name="instrument_id",
        record_id=review.instrument_id,
        branch_id=action.branch_id,
    )
    if instrument.currency_code != "IRR":
        raise InvalidInputError("select a rial instrument", field_name="instrument_id")
    role = "cash" if review.instrument_kind == "cash_box" else "bank"
    account = _role(session, access.company_id, role)
    if review.instrument_kind not in (account.detail1_type, account.detail2_type):
        raise InvalidInputError(
            "map a cash or bank detail for this role", field_name="instrument_id"
        )
    return LedgerLeg(
        account.id,
        instrument.id if account.detail1_type == review.instrument_kind else None,
        instrument.id if account.detail2_type == review.instrument_kind else None,
    )


def _credit_legs(
    session: Session,
    access: CompanyAccess,
    action: SettlementAdjustment,
    review: Review,
    direction: Direction,
    history: list[dict],
) -> tuple[list[LineInput], str, uuid.UUID | None]:
    source, returned = _claim(session, access, action, review, direction, history)
    target_id = None
    if action.direction == "refund":
        target = _cash_leg(session, access, action, review)
    else:
        target_id = review.target_invoice_id
        if target_id is None or target_id == action.source_invoice_id:
            raise InvalidInputError(
                "select a different open invoice", field_name="target_invoice_id"
            )
        _, target_invoice = _invoice(
            session,
            access,
            target_id,
            action.counterparty_id,
            review.document_date,
            direction=direction,
        )
        if target_invoice.branch_id != action.branch_id or (
            Decimal(target_invoice.open_irr) < action.amount_irr
        ):
            raise InvalidInputError(
                "offset exceeds the eligible open item", field_name="amount_irr"
            )
        account = _role(
            session,
            access.company_id,
            "receivable_trade" if direction == "receipt" else "payable_trade",
        )
        target = counterparty_leg(account, action.counterparty_id)
    debit, credit = (source, target) if direction == "receipt" else (target, source)
    value = int(action.amount_irr)
    return (
        debit.whole_rial_lines(value, "debit") + credit.whole_rial_lines(value, "credit"),
        returned,
        target_id,
    )


def _debt_legs(
    session: Session,
    access: CompanyAccess,
    action: SettlementAdjustment,
    invoice: InvoiceBalance,
    history: list[dict],
) -> tuple[list[LineInput], int]:
    available = sum(
        int(item["allowance_delta_irr"])
        for item in history
        if (item["source_invoice_id"] == str(action.source_invoice_id))
    )
    value = int(action.amount_irr)
    if action.direction == "release":
        if value > available:
            raise InvalidInputError(
                "release exceeds the recorded allowance", field_name="amount_irr"
            )
    elif value + (available if action.direction == "allowance" else 0) > Decimal(invoice.open_irr):
        raise InvalidInputError("adjustment exceeds the open receivable", field_name="amount_irr")
    allowance = counterparty_leg(
        _role(session, access.company_id, "receivable_allowance"), action.counterparty_id
    )
    expense = counterparty_leg(
        _role(session, access.company_id, "bad_debt_expense"), action.counterparty_id
    )
    if action.direction == "allowance":
        return expense.whole_rial_lines(value, "debit") + allowance.whole_rial_lines(
            value, "credit"
        ), value
    if action.direction == "release":
        return allowance.whole_rial_lines(value, "debit") + expense.whole_rial_lines(
            value, "credit"
        ), -value
    covered = min(value, available)
    receivable = counterparty_leg(
        _role(session, access.company_id, "receivable_trade"), action.counterparty_id
    )
    return (
        allowance.whole_rial_lines(covered, "debit")
        + expense.whole_rial_lines(value - covered, "debit")
        + receivable.whole_rial_lines(value, "credit")
    ), -covered


def _material(
    session: Session,
    access: CompanyAccess,
    action: SettlementAdjustment,
    review: Review,
    *,
    excluding: uuid.UUID | None = None,
) -> tuple[DraftInput, dict[str, object]]:
    direction, invoice = _invoice(
        session,
        access,
        action.source_invoice_id,
        action.counterparty_id,
        review.document_date,
    )
    if invoice.branch_id != action.branch_id:
        raise ConflictError("settlement adjustment branch changed")
    history = list(
        session.scalars(
            effective(access.company_id, review.document_date, excluding=excluding).where(
                or_(
                    _source_key() == str(action.source_invoice_id),
                    _return_key() == str(review.source_return_id),
                )
            )
        )
    )
    target_id, returned, allowance_delta = None, None, 0
    if action.direction in {"refund", "offset"}:
        lines, returned, target_id = _credit_legs(
            session, access, action, review, direction, history
        )
    else:
        if direction != "receipt":
            raise InvalidInputError(
                "doubtful debt requires a receivable", field_name="source_invoice_id"
            )
        lines, allowance_delta = _debt_legs(session, access, action, invoice, history)
        target_id = action.source_invoice_id if action.direction == "write_off" else None
    if len({line.account_id for line in lines}) < _MIN_DISTINCT_ACCOUNTS:
        raise InvalidInputError("use distinct adjustment accounts", field_name="account_mapping")
    if target_id is not None and has_later_settlement_effect(
        session,
        access.company_id,
        target_id,
        review.document_date,
    ):
        raise ConflictError(
            "adjustment date precedes a later settlement", field_name="document_date"
        )
    operation = {
        "workflow": WORKFLOW,
        "action_id": str(action.id),
        "action_version": action.version,
        "direction": direction,
        "kind": action.direction,
        "amount_irr": money(action.amount_irr),
        "allowance_delta_irr": str(allowance_delta),
        "source_invoice_id": str(action.source_invoice_id),
        "target_invoice_id": str(target_id) if target_id else None,
        "source_return_id": returned,
        "review": _review_material(review),
    }
    return DraftInput(
        review.document_date, action.branch_id, action.reference, tuple(lines)
    ), operation


def _source_key():
    return JournalVersion.operation["source_invoice_id"].as_string()


def _return_key():
    return JournalVersion.operation["source_return_id"].as_string()


def _review_material(review: Review) -> dict[str, str | None]:
    return {
        name: str(value) if value is not None else None for name, value in asdict(review).items()
    }


def prepare(
    session: Session,
    access: CompanyAccess,
    action_id: uuid.UUID,
    version: int,
    review: Review,
) -> JournalRecord:
    from didban.ledger import journals  # noqa: PLC0415

    access = orders.lock_current_membership(session, access)
    access.require("settlements", "create")
    action = get(session, access, action_id, lock=True)
    if action.status != "draft" or action.version != version:
        raise ConflictError("settlement adjustment changed", field_name="version")
    required_text(review.evidence, "evidence", maximum=500)
    draft, operation = _material(session, access, action, review)
    if action.journal_id is not None:
        existing = journals.journal_detail(session, access, action.journal_id)
        if existing.revision.operation == operation:
            return existing
    prepared = journals.create_controlled_draft(
        session,
        access,
        request_key=f"system:settlement-adjustment:{digest(operation)}",
        draft=draft,
        operation=operation,
    )
    action.journal_id = prepared.id
    session.flush()
    return prepared


def lock_effect(session: Session, access: CompanyAccess, operation: dict) -> None:
    from didban.settlement.service import lock_invoice  # noqa: PLC0415

    for invoice in sorted(
        {operation["source_invoice_id"], operation["target_invoice_id"]} - {None}
    ):
        lock_invoice(session, access.company_id, uuid.UUID(invoice))


def before_post(
    session: Session,
    access: CompanyAccess,
    record: JournalRecord,
) -> SettlementAdjustment | None:
    operation = record.revision.operation
    if not managed(operation):
        return None
    access.require("settlements", "approve")
    action = get(session, access, uuid.UUID(operation["action_id"]), lock=True)
    if action.journal_id != record.id or action.status != "draft":
        raise ConflictError("prepare the current settlement adjustment before posting")
    lock_effect(session, access, operation)
    return action


def apply_post(
    session: Session,
    access: CompanyAccess,
    record: JournalRecord,
    action: SettlementAdjustment | None,
) -> None:
    if action is None:
        return
    operation = record.revision.operation
    review = operation["review"]
    draft, material = _material(
        session,
        access,
        action,
        Review(
            date.fromisoformat(review["document_date"]),
            review["evidence"],
            uuid.UUID(review["source_return_id"]) if review["source_return_id"] else None,
            uuid.UUID(review["target_invoice_id"]) if review["target_invoice_id"] else None,
            uuid.UUID(review["instrument_id"]) if review["instrument_id"] else None,
            review["instrument_kind"],
        ),
        excluding=record.id,
    )
    if (
        operation != material
        or draft.branch_id != record.revision.branch_id
        or [
            (line.account_id, line.side, Decimal(line.amount), line.detail1_id, line.detail2_id)
            for line in draft.lines
        ]
        != [
            (line.account_id, line.side, line.amount_irr, line.detail1_id, line.detail2_id)
            for line in record.lines
        ]
    ):
        raise ConflictError("settlement adjustment basis changed", field_name="version")
    action.version += 1
    action.status = "posted"
    session.flush()
    record_audit(
        session,
        access,
        event="settlement.adjustment_posted",
        detail={"id": str(action.id), "journal_id": str(record.id)},
    )


def require_reversible(
    session: Session,
    access: CompanyAccess,
    record: JournalRecord,
    day: date,
) -> None:
    operation = record.revision.operation
    if not managed(operation):
        return
    access.require("settlements", "approve")
    lock_effect(session, access, operation)
    later = effective(access.company_id, None, excluding=record.id).where(
        _source_key() == operation["source_invoice_id"],
        sql_cast(_source_day(), Date) >= record.revision.document_date,
    )
    if session.scalar(later.limit(1)) is not None or day < record.revision.document_date:
        raise ConflictError("reverse later adjustments before reversing this adjustment")


def _source_day():
    return JournalVersion.operation["review"]["document_date"].as_string()

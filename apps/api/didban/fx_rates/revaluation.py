"""Revalue open trade invoices using one effective company closing rate per currency."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, replace
from datetime import date
from decimal import Decimal, localcontext
from typing import TYPE_CHECKING, Literal, cast

from sqlalchemy import and_, select, text
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError
from didban.fx_rates import carrying
from didban.ledger.journal_inputs import DraftInput, digest, money
from didban.ledger.journal_references import require_branch
from didban.persistence.currency_rate_models import CurrencyRate, FxInvoiceRevaluation
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.master_data_models import CompanyCurrency
from didban.persistence.models import ChartAccountRole
from didban.persistence.purchase_invoice_models import PurchaseInvoicePayable, PurchaseReturnPosting
from didban.persistence.sales_invoice_models import SalesInvoiceReceivable, SalesReturnPosting
from didban.persistence.settlement_models import OpeningInvoice
from didban.persistence.stage2_models import TradeReturn
from didban.persistence.trade_document_models import TradeDocument
from didban.settlement import foreign_credits, opening_invoices
from didban.settlement.invoice_balances import has_later_settlement_effect
from didban.trade import orders
from didban.trade.return_evidence import LedgerLeg, original_leg, posted_revision

if TYPE_CHECKING:
    from didban.ledger.journals import JournalRecord

WORKFLOW = "fx_invoice_revaluation"
Direction = Literal["receipt", "payment"]
Scope = Literal[
    "trade_invoices",
    "trade_and_opening_invoices",
    "invoices_and_customer_credits",
    "invoices_and_return_credits",
]


@dataclass(frozen=True)
class InvoiceSource:
    invoice_id: uuid.UUID
    journal_id: uuid.UUID
    currency_code: str
    counterparty_id: uuid.UUID
    direction: Direction
    opening_position: int | None = None
    customer_credit: bool = False
    supplier_credit: bool = False


@dataclass(frozen=True)
class RevaluationLine:
    invoice_id: str
    invoice_journal_id: str
    direction: Direction
    currency_code: str
    rate_irr: str
    rate_source: str
    rate_version: int
    original_open: str
    before_irr: str
    after_irr: str
    delta_irr: str
    opening_position: int | None = None
    customer_credit: bool = False
    supplier_credit: bool = False


@dataclass(frozen=True)
class Preview:
    as_of: date
    branch_id: uuid.UUID | None
    digest: str
    lines: tuple[RevaluationLine, ...]
    limitations: tuple[str, ...]
    scope: Scope = "trade_invoices"
    closing_positions: tuple[RevaluationLine, ...] = ()


def _material(line: RevaluationLine) -> dict:
    result = asdict(line)
    if line.opening_position is None:
        del result["opening_position"]
    if not line.customer_credit:
        del result["customer_credit"]
    if not line.supplier_credit:
        del result["supplier_credit"]
    return result


def managed(operation: dict | None) -> bool:
    return operation is not None and operation.get("workflow") == WORKFLOW


def _require_view(access: CompanyAccess) -> None:
    for module in ("treasury", "settlements", "journals", "purchasing", "sales"):
        access.require(module, "view")


def _sources(
    session: Session,
    access: CompanyAccess,
    day: date,
    branch_id: uuid.UUID | None,
) -> list[InvoiceSource]:
    sources = []
    for model, party, direction in (
        (SalesInvoiceReceivable, SalesInvoiceReceivable.customer_id, "receipt"),
        (PurchaseInvoicePayable, PurchaseInvoicePayable.supplier_id, "payment"),
    ):
        query = (
            select(model.invoice_id, model.journal_id, model.currency_code, party)
            .join(
                TradeDocument,
                and_(
                    TradeDocument.company_id == model.company_id,
                    TradeDocument.id == model.invoice_id,
                ),
            )
            .where(
                model.company_id == access.company_id,
                model.currency_code.is_not(None),
                model.currency_code != "IRR",
                TradeDocument.document_date <= day,
                TradeDocument.branch_id.is_not_distinct_from(branch_id),
            )
        )
        sources.extend(InvoiceSource(*entry, direction) for entry in session.execute(query))
    opening = select(OpeningInvoice).where(
        OpeningInvoice.company_id == access.company_id,
        OpeningInvoice.currency_code.is_not(None),
        OpeningInvoice.recognized_on <= day,
        OpeningInvoice.branch_id.is_not_distinct_from(branch_id),
        opening_invoices.active(),
    )
    sources.extend(
        InvoiceSource(
            row.id,
            row.source_journal_id,
            row.currency_code,
            row.counterparty_id,
            cast(Direction, row.direction),
            row.source_position,
        )
        for row in session.scalars(opening)
    )
    for credit, direction in ((SalesReturnPosting, "payment"), (PurchaseReturnPosting, "receipt")):
        credit_query = (
            select(
                credit.return_id,
                credit.journal_id,
                credit.credit_currency_code,
                TradeReturn.counterparty_id,
            )
            .join(
                TradeReturn,
                and_(
                    TradeReturn.company_id == credit.company_id,
                    TradeReturn.id == credit.return_id,
                ),
            )
            .where(
                credit.company_id == access.company_id,
                credit.credit_original_amount.is_not(None),
                TradeReturn.document_date <= day,
                TradeReturn.branch_id.is_not_distinct_from(branch_id),
                TradeReturn.status == "posted",
            )
        )
        sources.extend(
            InvoiceSource(
                *entry,
                direction,
                customer_credit=direction == "payment",
                supplier_credit=direction == "receipt",
            )
            for entry in session.execute(credit_query)
        )
    return sorted(sources, key=lambda source: source.invoice_id)


def closing_rate(
    session: Session,
    company_id: uuid.UUID,
    currency: str,
    day: date,
    *,
    lock: bool,
) -> CurrencyRate | None:
    if lock:
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"didban.fx.rate:{company_id}:{currency}:{day}"},
        )
    config = session.get(
        CompanyCurrency,
        (company_id, currency),
        with_for_update={"read": True} if lock else None,
        populate_existing=True,
    )
    if config is None:
        return None
    pinned = _posted_rate_versions(session, company_id, currency, day)
    if len(pinned) > 1:
        raise ConflictError("active revaluations use different rates for the same closing date")
    query = (
        select(CurrencyRate)
        .where(
            CurrencyRate.company_id == company_id,
            CurrencyRate.currency_code == currency,
            CurrencyRate.effective_date == day,
            CurrencyRate.source == config.default_rate_source,
            CurrencyRate.is_manual.is_(False),
        )
        .order_by(CurrencyRate.version.desc())
        .limit(1)
    )
    if pinned:
        query = query.where(CurrencyRate.version == next(iter(pinned)))
    return session.scalar(query)


def _posted_rate_versions(
    session: Session,
    company_id: uuid.UUID,
    currency: str,
    day: date,
) -> set[int]:
    from didban.fx_rates import instrument_revaluation  # noqa: PLC0415

    reversal = aliased(Journal)
    query = (
        select(JournalVersion.operation)
        .join(
            Journal,
            and_(
                Journal.company_id == JournalVersion.company_id,
                Journal.id == JournalVersion.journal_id,
                Journal.current_version == JournalVersion.version,
            ),
        )
        .where(
            Journal.company_id == company_id,
            Journal.posted_at.is_not(None),
            JournalVersion.document_date == day,
            JournalVersion.operation["workflow"].astext.in_(
                (WORKFLOW, instrument_revaluation.WORKFLOW)
            ),
            ~select(reversal.id)
            .where(
                reversal.company_id == company_id,
                reversal.reverses_id == Journal.id,
                reversal.posted_at.is_not(None),
            )
            .exists(),
        )
    )
    return {
        row["rate_version"]
        for operation in session.scalars(query)
        for row in operation.get("positions", operation.get("lines", ()))
        if row["currency_code"] == currency
    }


def _capture_balance(
    session: Session,
    access: CompanyAccess,
    source: InvoiceSource,
    day: date,
) -> tuple[str | None, str, bool]:
    from didban.settlement.service import invoice_balance  # noqa: PLC0415

    if source.customer_credit or source.supplier_credit:
        posting = session.get(
            SalesReturnPosting if source.customer_credit else PurchaseReturnPosting,
            (access.company_id, source.invoice_id),
        )
        balance = foreign_credits.balance(session, posting, day)
        later = foreign_credits.has_later_activity(
            session,
            access.company_id,
            source.invoice_id,
            day,
        )
    else:
        balance = invoice_balance(session, access, source.direction, source.invoice_id, as_of=day)
        later = has_later_settlement_effect(session, access.company_id, source.invoice_id, day)
    return balance.open_original_amount, balance.open_irr, later


def _scope(sources: list[InvoiceSource]) -> Scope:
    if any(source.supplier_credit for source in sources):
        return "invoices_and_return_credits"
    if any(source.customer_credit for source in sources):
        return "invoices_and_customer_credits"
    if any(source.opening_position for source in sources):
        return "trade_and_opening_invoices"
    return "trade_invoices"


def _plan(
    session: Session,
    access: CompanyAccess,
    day: date,
    branch_id: uuid.UUID | None,
    *,
    lock: bool,
) -> tuple[Preview, DraftInput | None]:
    from didban.settlement.service import lock_invoice  # noqa: PLC0415

    _require_view(access)
    require_branch(session, access, branch_id)
    if lock:
        carrying.lock_invoices_book(session, access.company_id)
    sources = _sources(session, access, day, branch_id)
    if lock:
        for source in sources:
            lock_invoice(session, access.company_id, source.invoice_id)
    latest = carrying.changes(
        session, access.company_id, {source.invoice_id for source in sources}, None
    )
    rates = {
        currency: closing_rate(session, access.company_id, currency, day, lock=lock)
        for currency in sorted({source.currency_code for source in sources})
    }
    lines, positions, problems = [], [], set()
    for source in sources:
        original_open, open_irr, later = _capture_balance(session, access, source, day)
        prior_change = latest.get(source.invoice_id)
        if (prior_change is not None and prior_change.day > day) or later:
            problems.add("later_fx_activity")
            continue
        if not int(open_irr):
            continue
        rate = rates[source.currency_code]
        if rate is None:
            problems.add(f"missing_closing_rate:{source.currency_code}")
            continue
        if original_open is None:
            problems.add("original_currency_balance_unverified")
            continue
        with localcontext(prec=65):
            remaining = Decimal(original_open)
            new = remaining * rate.rate_irr
            delta = new - Decimal(open_irr)
        if new != new.to_integral_value():
            problems.add("fractional_rial_conversion")
            continue
        line = RevaluationLine(
            str(source.invoice_id),
            str(source.journal_id),
            source.direction,
            source.currency_code,
            money(rate.rate_irr),
            rate.source,
            rate.version,
            money(remaining),
            open_irr,
            money(new),
            money(delta),
            source.opening_position,
            source.customer_credit,
            source.supplier_credit,
        )
        positions.append(line)
        if delta:
            if prior_change is not None and prior_change.day == day:
                problems.add("closing_date_already_revalued")
                continue
            lines.append(line)
    prepared = Preview(
        day,
        branch_id,
        digest((day, branch_id, [_material(line) for line in lines])),
        tuple(lines),
        tuple(sorted(problems)),
        scope=_scope(sources),
        closing_positions=tuple(positions),
    )
    if not lines or problems:
        return prepared, None
    draft = _journal(session, access.company_id, prepared)
    return replace(prepared, digest=digest((prepared.digest, asdict(draft)))), draft


def _journal(session: Session, company_id: uuid.UUID, preview: Preview) -> DraftInput:
    legs: dict[LedgerLeg, int] = {}
    for line in preview.lines:
        debit_balance = line.direction == "receipt"
        leg = _original_leg(session, company_id, line)
        signed = int(line.delta_irr) * (1 if debit_balance else -1)
        legs[leg] = legs.get(leg, 0) + signed
        role = "fx_gain" if signed > 0 else "fx_loss"
        mapped = session.get(ChartAccountRole, (company_id, role), populate_existing=True)
        if mapped is None or mapped.account_id == leg.account_id:
            raise InvalidInputError(
                "map separate FX gains and losses", field_name="account_mapping"
            )
        exchange = LedgerLeg(mapped.account_id, None, None)
        legs[exchange] = legs.get(exchange, 0) - signed
    return DraftInput(
        preview.as_of,
        preview.branch_id,
        "تسعیر ماندهٔ فاکتور‌های ارزی",
        tuple(
            line
            for leg, amount in legs.items()
            for line in leg.whole_rial_lines(abs(amount), "debit" if amount > 0 else "credit")
        ),
    )


def _original_leg(session: Session, company_id: uuid.UUID, line: RevaluationLine) -> LedgerLeg:
    origin = posted_revision(session, company_id, uuid.UUID(line.invoice_journal_id))
    debit = line.direction == "receipt"
    if line.supplier_credit:
        return original_leg(
            session, origin, origin.operation.get("supplier_claim_account_id"), "debit"
        )
    if line.customer_credit:
        return original_leg(
            session,
            origin,
            origin.operation.get("customer_credit_account_id"),
            "credit",
        )
    if line.opening_position is not None:
        source = session.get(
            JournalLine,
            (
                company_id,
                origin.journal_id,
                origin.version,
                False,
                line.opening_position,
            ),
        )
        if source is None or source.side != ("debit" if debit else "credit"):
            raise ConflictError("the opening invoice source line is unavailable")
        return LedgerLeg.from_line(source)
    account_role = "receivable" if debit else "payable"
    return original_leg(
        session,
        origin,
        origin.operation.get("account_mappings", {}).get(account_role, {}).get("account_id"),
        "debit" if debit else "credit",
    )


def preview(
    session: Session,
    access: CompanyAccess,
    day: date,
    branch_id: uuid.UUID | None,
) -> Preview:
    result, _ = _plan(session, access, day, branch_id, lock=False)
    return result


def prepare(
    session: Session,
    access: CompanyAccess,
    day: date,
    branch_id: uuid.UUID | None,
    basis_digest: str,
) -> JournalRecord:
    from didban.ledger import journals  # noqa: PLC0415

    access = orders.lock_current_membership(session, access)
    access.require("invoice_revaluation", "create")
    result, draft = _plan(session, access, day, branch_id, lock=True)
    if draft is None or result.digest != basis_digest:
        raise ConflictError(
            "review the current closing rates and open invoice evidence", field_name="digest"
        )
    operation = {
        "workflow": WORKFLOW,
        "basis_digest": result.digest,
        "lines": [_material(line) for line in result.lines],
    }
    return journals.create_controlled_draft(
        session,
        access,
        request_key=f"system:fx-invoice-revaluation:{result.digest}",
        draft=draft,
        operation=operation,
    )


def verify_posting(
    session: Session,
    access: CompanyAccess,
    record: JournalRecord,
) -> tuple[RevaluationLine, ...]:
    if not managed(record.revision.operation):
        return ()
    access.require("invoice_revaluation", "approve")
    access.require("settlements", "approve")
    result, draft = _plan(
        session,
        access,
        record.revision.document_date,
        record.revision.branch_id,
        lock=True,
    )
    if (
        draft is None
        or record.revision.operation["basis_digest"] != result.digest
        or [
            (line.account_id, line.side, Decimal(line.amount), line.detail1_id, line.detail2_id)
            for line in draft.lines
        ]
        != [
            (line.account_id, line.side, line.amount_irr, line.detail1_id, line.detail2_id)
            for line in record.lines
        ]
    ):
        raise ConflictError("revaluation evidence changed since preparation", field_name="version")
    return result.lines


def apply_post(
    session: Session,
    access: CompanyAccess,
    record: JournalRecord,
    lines: tuple[RevaluationLine, ...],
) -> None:
    if not lines:
        return
    verify_posting(session, access, record)
    day = record.revision.document_date
    for line in lines:
        invoice_id = uuid.UUID(line.invoice_id)
        opening = line.opening_position is not None
        trade = not opening and not line.customer_credit and not line.supplier_credit
        session.add(
            FxInvoiceRevaluation(
                company_id=access.company_id,
                journal_id=record.id,
                invoice_id=invoice_id,
                sales_invoice_id=(invoice_id if trade and line.direction == "receipt" else None),
                purchase_invoice_id=(invoice_id if trade and line.direction == "payment" else None),
                opening_invoice_id=invoice_id if opening else None,
                customer_return_id=invoice_id if line.customer_credit else None,
                supplier_return_id=invoice_id if line.supplier_credit else None,
                revalued_on=day,
                currency_code=line.currency_code,
                rate_effective_date=day,
                rate_version=line.rate_version,
                rate_irr=Decimal(line.rate_irr),
                original_open=Decimal(line.original_open),
                before_irr=Decimal(line.before_irr),
                after_irr=Decimal(line.after_irr),
            )
        )
    session.flush()
    record_audit(
        session,
        access,
        event="treasury.fx_invoices_revalued",
        detail={"journal_id": str(record.id), "invoice_count": len(lines)},
    )


def require_reversible(
    session: Session,
    access: CompanyAccess,
    record: JournalRecord,
    day: date,
) -> None:
    from didban.settlement.service import lock_invoice  # noqa: PLC0415

    if not managed(record.revision.operation):
        return
    access.require("invoice_revaluation", "approve")
    access.require("settlements", "approve")
    carrying.lock_invoices_book(session, access.company_id)
    invoice_ids = sorted(uuid.UUID(row["invoice_id"]) for row in record.revision.operation["lines"])
    cutoff = record.revision.document_date
    for invoice in invoice_ids:
        lock_invoice(session, access.company_id, invoice)
        if has_later_settlement_effect(
            session,
            access.company_id,
            invoice,
            cutoff,
        ) or foreign_credits.has_later_activity(session, access.company_id, invoice, cutoff):
            raise ConflictError("reverse later settlement effects before reversing the revaluation")
    if (
        session.scalar(
            select(carrying.timeline.invoice_id)
            .where(
                carrying.timeline.company_id == access.company_id,
                carrying.timeline.invoice_id.in_(invoice_ids),
                carrying.timeline.revalued_on > cutoff,
                carrying.timeline.reversal_date.is_(None),
            )
            .limit(1)
        )
        is not None
        or day < cutoff
    ):
        raise ConflictError("reverse the later revaluation first")

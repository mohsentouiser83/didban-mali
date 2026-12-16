"""Resolve sales dispatch quantities against approved pre-delivery invoice obligations."""

from __future__ import annotations

import math
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from sqlalchemy import and_, func, select, tuple_
from sqlalchemy.orm import Session

from didban.errors import ConflictError, InvalidInputError
from didban.ledger.journal_legs import LedgerLeg
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.sales_dispatch_models import SalesDispatchLine
from didban.persistence.sales_invoice_models import (
    SalesInvoiceDeliveryAllocation,
    SalesInvoiceDeliveryObligation,
    SalesInvoiceReceivable,
)
from didban.persistence.trade_document_models import (
    TradeDocument,
    TradeDocumentLine,
    TradeDocumentMatch,
)
from didban.persistence.trade_models import TradeOrder, TradeOrderLine
from didban.trade.delivery_obligations import open_quantities

type _MatchRow = tuple[
    TradeDocumentMatch,
    SalesInvoiceDeliveryObligation,
    SalesInvoiceReceivable,
    TradeDocument,
    JournalVersion,
]


@dataclass(frozen=True, slots=True)
class _Credit:
    leg: LedgerLeg
    positions: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class InvoiceFulfillment:
    invoice_id: uuid.UUID
    invoice_line_id: uuid.UUID
    quantity: Decimal
    relieved_irr: int
    journal_id: uuid.UUID
    journal_version: int
    credit: LedgerLeg
    credit_positions: tuple[int, ...]
    discount_irr: int = 0


def _match_rows(
    session: Session, dispatch: TradeDocument, line_ids: set[uuid.UUID]
) -> list[_MatchRow]:
    query = (
        select(
            TradeDocumentMatch,
            SalesInvoiceDeliveryObligation,
            SalesInvoiceReceivable,
            TradeDocument,
            JournalVersion,
        )
        .join(
            SalesInvoiceDeliveryObligation,
            and_(
                SalesInvoiceDeliveryObligation.company_id == TradeDocumentMatch.company_id,
                SalesInvoiceDeliveryObligation.invoice_line_id
                == TradeDocumentMatch.invoice_line_id,
            ),
        )
        .join(
            SalesInvoiceReceivable,
            and_(
                SalesInvoiceReceivable.company_id == SalesInvoiceDeliveryObligation.company_id,
                SalesInvoiceReceivable.invoice_id == SalesInvoiceDeliveryObligation.invoice_id,
            ),
        )
        .join(
            TradeDocument,
            and_(
                TradeDocument.company_id == SalesInvoiceReceivable.company_id,
                TradeDocument.id == SalesInvoiceReceivable.invoice_id,
            ),
        )
        .join(
            Journal,
            and_(
                Journal.company_id == SalesInvoiceReceivable.company_id,
                Journal.id == SalesInvoiceReceivable.journal_id,
                Journal.sales_invoice_id == SalesInvoiceReceivable.invoice_id,
                Journal.posted_at.is_not(None),
            ),
        )
        .join(
            JournalVersion,
            and_(
                JournalVersion.company_id == Journal.company_id,
                JournalVersion.journal_id == Journal.id,
                JournalVersion.version == Journal.current_version,
            ),
        )
        .where(
            TradeDocumentMatch.company_id == dispatch.company_id,
            TradeDocumentMatch.movement_line_id.in_(line_ids),
        )
        .order_by(TradeDocumentMatch.movement_line_id, TradeDocumentMatch.invoice_line_id)
    )
    return list(session.execute(query).tuples())


def _historical_credits(
    session: Session, order: TradeOrder, rows: Sequence[_MatchRow]
) -> dict[uuid.UUID, _Credit]:
    sources = {}
    for _, obligation, receivable, _, revision in rows:
        operation = revision.operation or {}
        mapping = operation.get("account_mappings", {}).get("delivery_obligation", {})
        if (
            receivable.customer_id == order.counterparty_id
            and operation.get("billing_timing") == "before_delivery"
            and (operation.get("no_vat_confirmed") is True or operation.get("vat") is not None)
            and mapping.get("account_id") == str(obligation.account_id)
        ):
            vat = int((operation.get("vat") or {}).get("total_irr", 0))
            sources[(revision.journal_id, revision.version, obligation.account_id)] = (
                receivable, receivable.amount_irr - vat,
            )
    query = (
        select(JournalLine)
        .where(
            JournalLine.company_id == order.company_id,
            tuple_(JournalLine.journal_id, JournalLine.version, JournalLine.account_id).in_(
                sources
            ),
            JournalLine.side == "credit",
            JournalLine.is_replacement.is_(False),
        )
        .order_by(JournalLine.position)
    )
    credits = defaultdict(list)
    for line in session.scalars(query):
        credits[line.journal_id, line.version, line.account_id].append(line)
    result = {}
    for key, (receivable, net) in sources.items():
        lines = credits[key]
        legs = {LedgerLeg.from_line(line) for line in lines}
        if len(legs) != 1 or sum(int(line.amount_irr) for line in lines) != net:
            continue
        leg = legs.pop()
        details = (leg.detail1_id, leg.detail2_id)
        if order.counterparty_id in details and all(
            detail in (None, order.counterparty_id) for detail in details
        ):
            result[receivable.invoice_id] = _Credit(leg, tuple(line.position for line in lines))
    return result


def _prior_relief(
    session: Session, company_id: uuid.UUID, invoice_line_ids: set[uuid.UUID]
) -> dict[uuid.UUID, tuple[Fraction, int]]:
    query = (
        select(
            SalesInvoiceDeliveryAllocation.invoice_line_id,
            func.sum(SalesInvoiceDeliveryAllocation.quantity),
            func.sum(SalesInvoiceDeliveryAllocation.relieved_irr),
        )
        .where(
            SalesInvoiceDeliveryAllocation.company_id == company_id,
            SalesInvoiceDeliveryAllocation.invoice_line_id.in_(invoice_line_ids),
        )
        .group_by(SalesInvoiceDeliveryAllocation.invoice_line_id)
    )
    return {
        identity: (Fraction(quantity), int(amount))
        for identity, quantity, amount in session.execute(query)
    }


def _unbilled_capacity(
    session: Session,
    order: TradeOrder,
    source_lines: Sequence[tuple[TradeDocumentLine, TradeOrderLine]],
) -> dict[uuid.UUID, Fraction]:
    delivered = dict(
        session.execute(
            select(SalesDispatchLine.order_line_id, func.sum(SalesDispatchLine.quantity))
            .where(
                SalesDispatchLine.company_id == order.company_id,
                SalesDispatchLine.order_id == order.id,
                SalesDispatchLine.order_line_id.in_(
                    {order_line.id for _, order_line in source_lines}
                ),
            )
            .group_by(SalesDispatchLine.order_line_id)
        )
        .tuples()
        .all()
    )
    open_billed = open_quantities(session, order.company_id, order.id)
    return {
        order_line.id: Fraction(order_line.quantity)
        - Fraction(delivered.get(order_line.id, 0))
        - Fraction(open_billed.get(order_line.id, 0))
        for _, order_line in source_lines
    }


def _match_fulfillment(
    dispatch: TradeDocument,
    order_line: TradeOrderLine,
    row: _MatchRow,
    credit: _Credit | None,
    prior: dict[uuid.UUID, tuple[Fraction, int]],
    field: str,
) -> InvoiceFulfillment:
    match, obligation, receivable, invoice, revision = row
    if (
        invoice.order_id != dispatch.order_id
        or obligation.order_id != dispatch.order_id
        or obligation.order_line_id != order_line.id
        or receivable.order_id != dispatch.order_id
        or receivable.billing_timing != "before_delivery"
        or invoice.document_type != "invoice"
        or invoice.warehouse_id != dispatch.warehouse_id
        or invoice.branch_id != dispatch.branch_id
        or revision.branch_id != invoice.branch_id
        or revision.document_date != invoice.document_date
    ):
        raise InvalidInputError(
            "match a posted invoice before delivery in the same warehouse and branch",
            field_name=f"{field}.document_line_id",
        )
    if invoice.document_date > dispatch.document_date:
        raise InvalidInputError(
            "delivery date precedes a matched invoice", field_name="document_date"
        )
    if credit is None or credit.leg.account_id != obligation.account_id:
        raise InvalidInputError(
            "posted invoice delivery obligation evidence is unavailable",
            field_name=f"{field}.document_line_id",
        )
    quantity = Fraction(match.quantity)
    amount = quantity * Fraction(order_line.unit_price_irr)
    if (
        quantity <= 0
        or amount <= 0
        or amount.denominator != 1
        or amount != (
            quantity * Fraction(obligation.amount_irr + obligation.discount_irr)
            / Fraction(obligation.quantity)
        )
    ):
        raise InvalidInputError(
            "delivery obligation relief requires exact whole-rial consideration",
            field_name=f"{field}.quantity",
        )
    prior_qty, prior_amount = prior.get(obligation.invoice_line_id, (Fraction(0), 0))
    total_quantity = prior_qty + quantity
    expected = math.floor(
        Fraction(obligation.amount_irr) * total_quantity / Fraction(obligation.quantity)
        + Fraction(1, 2)
    )
    expected_prior = math.floor(
        Fraction(obligation.amount_irr) * prior_qty / Fraction(obligation.quantity)
        + Fraction(1, 2)
    )
    if prior_amount != expected_prior:
        raise ConflictError("prior delivery relief does not match the invoice allocation")
    relief = expected - prior_amount
    total_amount = expected
    if total_quantity > obligation.quantity or total_amount > obligation.amount_irr:
        raise InvalidInputError(
            "delivery exceeds the remaining invoiced obligation", field_name=f"{field}.quantity"
        )
    prior[obligation.invoice_line_id] = (total_quantity, total_amount)
    return InvoiceFulfillment(
        invoice.id,
        obligation.invoice_line_id,
        match.quantity,
        relief,
        revision.journal_id,
        revision.version,
        credit.leg,
        credit.positions,
        amount.numerator - relief,
    )


def plan_invoice_fulfillment(
    session: Session,
    order: TradeOrder,
    dispatch: TradeDocument,
    source_lines: Sequence[tuple[TradeDocumentLine, TradeOrderLine]],
) -> dict[uuid.UUID, tuple[InvoiceFulfillment, ...]]:
    """Plan discharges and protect the entitlement reserved by other posted invoices."""
    rows = _match_rows(session, dispatch, {line.id for line, _ in source_lines})
    credits = _historical_credits(session, order, rows)
    prior = _prior_relief(session, order.company_id, {row[1].invoice_line_id for row in rows})
    remaining = _unbilled_capacity(session, order, source_lines)
    by_line = defaultdict(list)
    for row in rows:
        by_line[row[0].movement_line_id].append(row)
    result = {}
    for index, (line, order_line) in enumerate(source_lines):
        matches = tuple(
            _match_fulfillment(
                dispatch,
                order_line,
                row,
                credits.get(row[2].invoice_id),
                prior,
                f"lines.{index}.matches.{match_index}",
            )
            for match_index, row in enumerate(by_line[line.id])
        )
        unmatched = Fraction(line.quantity) - sum(Fraction(match.quantity) for match in matches)
        if unmatched < 0 or unmatched > remaining[order_line.id]:
            raise InvalidInputError(
                "delivery must match remaining invoiced obligations on this order line",
                field_name=f"lines.{index}.quantity",
            )
        remaining[order_line.id] -= unmatched
        result[line.id] = matches
    return result

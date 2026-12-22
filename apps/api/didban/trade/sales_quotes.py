"""Approve a dated customer quote and create the matching sales order."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import Select, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.company import service as numbering
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger.journal_inputs import digest, money, required_text
from didban.ledger.journal_references import require_branch
from didban.persistence.trade_models import QuoteLine, SalesQuote, SalesQuoteConversion
from didban.trade import orders, pricing


@dataclass(frozen=True, slots=True)
class QuoteInput:
    quoted_on: date
    valid_until: date
    branch_id: uuid.UUID | None
    customer_id: uuid.UUID
    lines: tuple[orders.OrderLineInput, ...]


@dataclass(frozen=True, slots=True)
class QuoteRecord:
    quote: SalesQuote
    conversion: SalesQuoteConversion | None
    number: str | None = None


def _scope(access: CompanyAccess) -> Select[tuple[SalesQuote]]:
    quote = SalesQuote
    query = select(quote).where(quote.company_id == access.company_id)
    if access.branch_scope != "all":
        query = query.where(quote.branch_id.in_(access.branch_ids))
    return query


def _record(session: Session, quote: SalesQuote) -> QuoteRecord:
    return QuoteRecord(quote, session.get(SalesQuoteConversion, (quote.company_id, quote.id)),
        numbering.document_number(session, quote.company_id, "sales_quote", quote.id))


def get(session: Session, access: CompanyAccess, quote_id: uuid.UUID) -> QuoteRecord:
    access.require("sales_quotes", "view")
    quote = session.scalar(_scope(access).where(SalesQuote.id == quote_id))
    if quote is None:
        raise NotFoundError("sales quote not found")
    return _record(session, quote)


def list_quotes(
    session: Session,
    access: CompanyAccess,
    *,
    limit: int,
    offset: int,
) -> tuple[QuoteRecord, ...]:
    access.require("sales_quotes", "view")
    quotes = session.scalars(
        _scope(access)
        .order_by(SalesQuote.quoted_on.desc(), SalesQuote.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return tuple(_record(session, quote) for quote in quotes)


def _validate_references(
    session: Session,
    access: CompanyAccess,
    value: QuoteInput,
    lines: list[QuoteLine],
) -> None:
    require_branch(session, access, value.branch_id, lock=True)
    master_data.require_reference(
        session,
        access,
        record_id=value.customer_id,
        kind="counterparty",
        field_name="customer_id",
        branch_id=value.branch_id,
    )
    master_data.require_counterparty_role(session, access, value.customer_id, "customer")
    for index, (line, normalized) in enumerate(zip(value.lines, lines, strict=True)):
        field = f"lines.{index}"
        master_data.require_reference(
            session,
            access,
            record_id=line.item_id,
            kind="item",
            field_name=f"{field}.item_id",
        )
        if line.price_rule_id is not None:
            pricing.require_rule(
                session,
                access.company_id,
                rule_id=line.price_rule_id,
                item_id=line.item_id,
                order_date=value.quoted_on,
                quantity=Decimal(normalized["quantity"]),
                unit_price_irr=Decimal(normalized["unit_price_irr"]),
                field_name=f"{field}.price_rule_id", branch_id=value.branch_id,
            )


def create(
    session: Session,
    access: CompanyAccess,
    *,
    value: QuoteInput,
    request_key: str,
) -> QuoteRecord:
    access = orders.lock_current_membership(session, access)
    access.require("sales_quotes", "view")
    access.require("sales_quotes", "create")
    if value.valid_until < value.quoted_on:
        raise InvalidInputError("quote expiry precedes its date", field_name="valid_until")
    if not 1 <= len(value.lines) <= orders.MAX_LINES:
        raise InvalidInputError("select the quoted items", field_name="lines")
    lines: list[QuoteLine] = []
    for index, line in enumerate(value.lines):
        field = f"lines.{index}"
        quantity = orders.parse_decimal(line.quantity, f"{field}.quantity", positive=True)
        amount = orders.parse_decimal(line.unit_price_irr, f"{field}.unit_price_irr")
        lines.append(
            {
                "item_id": str(line.item_id),
                "quantity": money(quantity),
                "unit_price_irr": money(amount),
                "price_rule_id": str(line.price_rule_id)
                if line.price_rule_id is not None
                else None,
            }
        )
    key = required_text(request_key, "idempotency_key", maximum=orders.MAX_REQUEST_KEY)
    identity = digest(
        (value.quoted_on, value.valid_until, value.branch_id, value.customer_id, lines)
    )
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {
            "key": f"didban.sales_quotes.request:{access.company_id}:{key}",
        },
    )
    previous = session.scalar(
        select(SalesQuote).where(
            SalesQuote.company_id == access.company_id,
            SalesQuote.request_key == key,
        )
    )
    if previous is not None:
        if previous.digest != identity or previous.created_by != access.actor.user_id:
            raise ConflictError(
                "sales quote request is already in use", field_name="idempotency_key"
            )
        return get(session, access, previous.id)
    _validate_references(session, access, value, lines)
    quote = SalesQuote(
        id=uuid.uuid4(),
        company_id=access.company_id,
        branch_id=value.branch_id,
        customer_id=value.customer_id,
        quoted_on=value.quoted_on,
        valid_until=value.valid_until,
        lines=lines,
        digest=identity,
        request_key=key,
        created_by=access.actor.user_id,
    )
    session.add(quote)
    numbering.issue_document_number(session, access, "sales_quote", quote.id, quote.quoted_on)
    record_audit(session, access, event="sales_quote.created", detail={"id": str(quote.id)})
    session.flush()
    return _record(session, quote)


def convert(
    session: Session,
    access: CompanyAccess,
    *,
    quote_id: uuid.UUID,
    approved_digest: str,
    order_date: date,
    acceptance_evidence: str,
    sales_channel_id: uuid.UUID | None = None,
) -> QuoteRecord:
    access = orders.lock_current_membership(session, access)
    access.require("sales_quotes", "approve")
    access.require("sales_quotes", "create")
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {
            "key": f"didban.sales_quotes.conversion:{access.company_id}:{quote_id}",
        },
    )
    record = get(session, access, quote_id)
    quote, previous = record.quote, record.conversion
    if quote.digest != approved_digest:
        raise ConflictError("sales quote review changed", field_name="digest")
    evidence = required_text(acceptance_evidence, "acceptance_evidence", maximum=500)
    if sales_channel_id is not None:
        access.require("dimensions", "view")
    if previous is not None:
        if (previous.approved_by, previous.order_date, previous.acceptance_evidence) == (
            access.actor.user_id,
            order_date,
            evidence,
        ):
            order = orders.get_order(session, access, kind="sale", order_id=previous.order_id)
            if order.sales_channel_id == sales_channel_id:
                return record
        raise ConflictError("sales quote was already converted", field_name="digest")
    if not quote.quoted_on <= order_date <= quote.valid_until:
        raise InvalidInputError("choose a date within the quote validity", field_name="order_date")
    draft = orders.OrderDraftInput(
        order_date,
        quote.branch_id,
        quote.customer_id,
        tuple(
            orders.OrderLineInput(
                uuid.UUID(line["item_id"]),
                line["quantity"],
                line["unit_price_irr"],
                uuid.UUID(line["price_rule_id"]) if line["price_rule_id"] is not None else None,
            )
            for line in quote.lines
        ),
        sales_channel_id=sales_channel_id,
    )
    order = orders.create_draft(
        session,
        access,
        kind="sale",
        draft=draft,
        request_key=f"sales-quote:{uuid.uuid4()}",
    )
    conversion = SalesQuoteConversion(
        company_id=access.company_id,
        quote_id=quote.id,
        order_id=order.summary.id,
        quote_digest=quote.digest,
        order_date=order_date,
        acceptance_evidence=evidence,
        approved_by=access.actor.user_id,
    )
    session.add(conversion)
    record_audit(
        session,
        access,
        event="sales_quote.converted",
        detail={"id": str(quote.id), "order_id": str(order.summary.id)},
    )
    session.flush()
    return _record(session, quote)

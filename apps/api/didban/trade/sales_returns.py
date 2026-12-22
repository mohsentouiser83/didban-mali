"""Approve a merchandise return against a posted sale, its stock issue and its receivable."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction
from typing import Literal, cast

from sqlalchemy import and_, exists, func, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.fx_rates import carrying
from didban.fx_rates.service import default_rate_on
from didban.inventory.costing import PURCHASE_COST_SOURCES
from didban.inventory.ledger import (
    StockPosition,
    StockSource,
    lock_stock_items,
    post_inbound,
    reject_later_issue,
)
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, LineInput, digest, money, required_text
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import get_accounts, require_branch
from didban.ledger.receipt_evidence import layer_inventory_debits
from didban.persistence.currency_rate_models import CurrencyRate
from didban.persistence.inventory_ledger_models import (
    InventoryAdjustmentConsumption,
    InventoryCostLayer,
    InventoryLandedCostConsumption,
    InventoryLayerAdjustment,
    InventoryLayerConsumption,
    InventoryMovement,
)
from didban.persistence.journal_models import JournalVersion
from didban.persistence.models import ChartAccount, ChartAccountRole
from didban.persistence.sales_dispatch_models import SalesDispatchLine, SalesDispatchPosted
from didban.persistence.sales_invoice_models import SalesInvoiceReceivable, SalesReturnPosting
from didban.persistence.stage2_models import TradeReturn, TradeReturnLine
from didban.persistence.trade_document_models import TradeDocument, TradeDocumentLine
from didban.settlement import foreign_credits
from didban.settlement.invoice_balances import has_later_settlement_effect, outstanding
from didban.settlement.service import invoice_balance, lock_invoice
from didban.tax import invoice_vat
from didban.trade import documents, orders
from didban.trade.delivery_obligations import billed_deliveries
from didban.trade.return_evidence import (
    counterparty_leg,
    original_leg,
    posted_revision,
    rounded_share,
)

ReturnStockState = Literal["available", "quarantined"]


@dataclass(frozen=True, slots=True)
class ReturnInput:
    invoice_id: uuid.UUID
    invoice_line_id: uuid.UUID
    dispatch_line_id: uuid.UUID
    document_date: date
    quantity: str
    reference: str
    stock_state: ReturnStockState
    inspection_evidence: str


@dataclass(frozen=True, slots=True)
class ReturnRecord:
    source: TradeReturn
    line: TradeReturnLine
    journal: journals.JournalRecord | None


@dataclass(frozen=True, slots=True)
class _Plan:
    posting: SalesReturnPosting
    position: StockPosition
    operation: dict[str, object]
    entries: tuple[LineInput, ...]


def _require_view(access: CompanyAccess) -> None:
    access.require("sales_returns", "view")
    access.require("inventory", "view")
    access.require("journals", "view")


def _invoice(
    session: Session, access: CompanyAccess, invoice_id: uuid.UUID
) -> tuple[SalesInvoiceReceivable, TradeDocument]:
    receivable = session.get(SalesInvoiceReceivable, (access.company_id, invoice_id))
    if receivable is None:
        raise NotFoundError("posted sales invoice not found")
    _, invoice = documents.get_document(
        session,
        access,
        kind="sale",
        order_id=receivable.order_id,
        document_type="invoice",
        document_id=invoice_id,
    )
    return receivable, invoice


@dataclass(frozen=True)
class _BilledDelivery:
    invoice_line_id: uuid.UUID
    dispatch_line_id: uuid.UUID
    quantity: Decimal
    net_irr: Decimal


def _allocation(
    session: Session,
    invoice: TradeDocument,
    invoice_line_id: uuid.UUID,
    dispatch_line_id: uuid.UUID,
) -> tuple[_BilledDelivery, SalesDispatchLine, SalesDispatchPosted]:
    billed, line, delivery = billed_deliveries, SalesDispatchLine, SalesDispatchPosted
    match = session.execute(
        select(billed.invoice_line_id, billed.dispatch_line_id, billed.quantity, billed.net_irr,
               line, delivery)
        .join(
            line,
            and_(
                line.company_id == billed.company_id,
                line.dispatch_line_id == billed.dispatch_line_id,
            ),
        )
        .join(
            delivery,
            and_(delivery.company_id == line.company_id, delivery.dispatch_id == line.dispatch_id),
        )
        .where(
            billed.company_id == invoice.company_id,
            billed.invoice_id == invoice.id,
            billed.invoice_line_id == invoice_line_id,
            billed.dispatch_line_id == dispatch_line_id,
            delivery.warehouse_id == invoice.warehouse_id,
            delivery.order_id == invoice.order_id,
        )
    ).one_or_none()
    if match is None:
        raise InvalidInputError(
            "select a delivery matched to the invoice line", field_name="dispatch_line_id"
        )
    return _BilledDelivery(*match[:4]), match[4], match[5]


def _scoped(
    session: Session, access: CompanyAccess, return_id: uuid.UUID
) -> tuple[TradeReturn, TradeReturnLine]:
    row = session.scalar(
        select(TradeReturn).where(
            TradeReturn.company_id == access.company_id,
            TradeReturn.id == return_id,
            TradeReturn.source_invoice_id.is_not(None),
            TradeReturn.direction == "sale",
        )
    )
    if row is None:
        raise NotFoundError("sales return not found")
    _invoice(session, access, row.source_invoice_id)
    line = session.get(TradeReturnLine, (access.company_id, row.id, 1))
    if line is None:
        raise ConflictError("sales return is missing its source line")
    return row, line


def get(session: Session, access: CompanyAccess, return_id: uuid.UUID) -> ReturnRecord:
    _require_view(access)
    row, line = _scoped(session, access, return_id)
    return ReturnRecord(row, line, journals.sales_return_detail(session, access, row.id))


def foreign_credit_balance(
    session: Session, access: CompanyAccess, return_id: uuid.UUID, day: date,
) -> foreign_credits.CreditBalance:
    _require_view(access)
    access.require("settlements", "view")
    row, _ = _scoped(session, access, return_id)
    posting = session.get(SalesReturnPosting, (access.company_id, row.id))
    if posting is None or posting.credit_original_amount is None or row.document_date > day:
        raise NotFoundError("foreign customer credit not found for this date")
    return foreign_credits.balance(session, posting, day)


def list_for_invoice(
    session: Session, access: CompanyAccess, invoice_id: uuid.UUID,
) -> list[ReturnRecord]:
    _require_view(access)
    _invoice(session, access, invoice_id)
    ids = session.scalars(
        select(TradeReturn.id).where(
            TradeReturn.company_id == access.company_id,
            TradeReturn.source_invoice_id == invoice_id,
            TradeReturn.direction == "sale",
        ).order_by(TradeReturn.created_at, TradeReturn.id)
    )
    return [get(session, access, return_id) for return_id in ids]


def create(
    session: Session,
    access: CompanyAccess,
    *,
    value: ReturnInput,
    request_key: str,
) -> ReturnRecord:
    access = orders.lock_current_membership(session, access)
    _require_view(access)
    access.require("sales_returns", "create")
    access.require("inventory", "create")
    receivable, invoice = _invoice(session, access, value.invoice_id)
    require_branch(session, access, invoice.branch_id, lock=True)
    quantity = orders.parse_decimal(value.quantity, "quantity", positive=True)
    reference = required_text(value.reference, "reference", maximum=120)
    inspection = required_text(value.inspection_evidence, "inspection_evidence", maximum=500)
    key = required_text(request_key, "idempotency_key", maximum=orders.MAX_REQUEST_KEY)
    request_digest = digest(
        (
            value.invoice_id,
            value.invoice_line_id,
            value.dispatch_line_id,
            value.document_date,
            money(quantity),
            reference,
            value.stock_state,
            inspection,
        )
    )
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {
            "key": f"didban.trade.sales-return:{access.company_id}:{key}",
        },
    )
    previous = session.scalar(
        select(TradeReturn).where(
            TradeReturn.company_id == access.company_id,
            TradeReturn.request_key == key,
        )
    )
    if previous is not None:
        if (
            previous.request_digest != request_digest
            or previous.created_by != access.actor.user_id
        ):
            raise ConflictError(
                "sales return request is already in use", field_name="idempotency_key"
            )
        return get(session, access, previous.id)
    billed, delivered_line, delivery = _allocation(
        session,
        invoice,
        value.invoice_line_id,
        value.dispatch_line_id,
    )
    if value.document_date < max(invoice.document_date, delivery.document_date):
        raise InvalidInputError(
            "return cannot precede its sale or invoice", field_name="document_date"
        )
    if quantity > billed.quantity:
        raise InvalidInputError("return exceeds the invoiced quantity", field_name="quantity")
    invoice_line = session.get(TradeDocumentLine, billed.invoice_line_id)
    if invoice_line is None or invoice_line.unit_price_irr is None:
        raise ConflictError("original invoice price evidence is unavailable")
    row = TradeReturn(
        id=uuid.uuid4(),
        company_id=access.company_id,
        direction="sale",
        document_date=value.document_date,
        warehouse_id=invoice.warehouse_id,
        branch_id=invoice.branch_id,
        counterparty_id=receivable.customer_id,
        source_invoice_id=invoice.id,
        reference=reference,
        request_key=key,
        request_digest=request_digest,
        status="draft",
        version=1,
        created_by=access.actor.user_id,
    )
    session.add(row)
    session.flush()
    line = TradeReturnLine(
        company_id=access.company_id,
        return_id=row.id,
        position=1,
        item_id=delivered_line.item_id,
        source_line_id=value.invoice_line_id,
        dispatch_line_id=value.dispatch_line_id,
        stock_state=value.stock_state,
        inspection_evidence=inspection,
        quantity=quantity,
        unit_price_irr=invoice_line.unit_price_irr,
    )
    session.add(line)
    record_audit(session, access, event="sales_return.created", detail={"id": str(row.id)})
    session.flush()
    return ReturnRecord(row, line, None)


def _issue(
    session: Session,
    company_id: uuid.UUID,
    line: SalesDispatchLine,
    delivery: SalesDispatchPosted,
) -> tuple[InventoryMovement, InventoryLayerConsumption, LedgerLeg]:
    move, used = InventoryMovement, InventoryLayerConsumption
    rows = session.execute(
        select(move, used)
        .join(
            used,
            and_(
                used.company_id == move.company_id,
                used.movement_id == move.id,
            ),
        )
        .where(
            move.company_id == company_id,
            move.source_kind == "sales_dispatch",
            move.source_line_id == line.dispatch_line_id,
            move.journal_id == delivery.journal_id,
        )
    ).all()
    if len(rows) != 1:
        raise InvalidInputError(
            "this workflow requires a single original FIFO layer", field_name="dispatch_line_id"
        )
    issue, allocation = rows[0]
    if allocation.quantity != line.quantity or allocation.value_irr != line.cost_irr:
        raise ConflictError("original FIFO issue does not reconcile to the delivery")
    if session.scalar(select(exists().where(
        InventoryLandedCostConsumption.company_id == company_id,
        InventoryLandedCostConsumption.movement_id == issue.id,
    ))):
        raise InvalidInputError(
            "the original issue has landed-cost effects", field_name="dispatch_line_id"
        )
    layer = session.get(InventoryCostLayer, allocation.layer_id)
    root = (
        session.get(InventoryCostLayer, layer.fifo_root_layer_id)
        if layer and layer.fifo_root_layer_id
        else layer
    )
    source = session.get(InventoryMovement, root.movement_id) if root else None
    if (
        source is None
        or source.company_id != company_id
        or source.source_kind not in {"purchase_receipt", "opening_inventory", "stocktake_surplus"}
    ):
        raise ConflictError("original stock layer evidence is unavailable")
    debit = layer_inventory_debits(
        session, company_id, {allocation.layer_id: source.source_line_id},
    ).get(allocation.layer_id)
    if debit is None:
        raise ConflictError("original inventory debit evidence is unavailable")
    return issue, allocation, LedgerLeg.from_line(debit)


def _quantity_returned(session: Session, company_id: uuid.UUID, *conditions) -> Decimal:
    return session.scalar(
        select(func.coalesce(func.sum(SalesReturnPosting.quantity), 0)).where(
            SalesReturnPosting.company_id == company_id,
            *conditions,
        )
    )


def _reject_later_invoice_effect(
    session: Session, row: TradeReturn, invoice_id: uuid.UUID
) -> None:
    later_return = (
        select(SalesReturnPosting.return_id)
        .join(
            TradeReturn,
            and_(
                TradeReturn.company_id == SalesReturnPosting.company_id,
                TradeReturn.id == SalesReturnPosting.return_id,
            ),
        )
        .where(
            SalesReturnPosting.company_id == row.company_id,
            SalesReturnPosting.invoice_id == invoice_id,
            TradeReturn.document_date > row.document_date,
        )
    )
    if has_later_settlement_effect(session, row.company_id, invoice_id, row.document_date) or (
        session.scalar(select(later_return.exists()))
    ):
        raise ConflictError(
            "the invoice has a later posted settlement or return", field_name="document_date"
        )


def _entries(
    session: Session,
    access: CompanyAccess,
    row: TradeReturn,
    posting: SalesReturnPosting,
    invoices: JournalVersion,
    delivery: JournalVersion,
    stock_leg: LedgerLeg,
    customer_credit_account_id: uuid.UUID | None,
) -> tuple[tuple[LineInput, ...], dict[str, object]]:
    chart.lock_chart(session, access.company_id, for_posting=True)
    debit_role = session.get(
        ChartAccountRole,
        (access.company_id, "sales_returns"),
        with_for_update={"read": True},
        populate_existing=True,
    )
    if debit_role is None:
        raise InvalidInputError(
            "configure the sales returns account", field_name="account_mapping"
        )
    outstanding_leg = original_leg(
        session,
        invoices,
        (invoices.operation or {})
        .get("account_mappings", {})
        .get("receivable", {})
        .get("account_id"),
        "debit",
    )
    cogs_leg = (
        original_leg(
            session,
            delivery,
            (delivery.operation or {})
            .get("account_mappings", {})
            .get("sales", {})
            .get("cogs", {})
            .get("account_id"),
            "debit",
        )
        if posting.restored_cost_irr
        else None
    )
    ids = {debit_role.account_id, outstanding_leg.account_id, stock_leg.account_id}
    if cogs_leg is not None:
        ids.add(cogs_leg.account_id)
    if posting.customer_credit_irr and customer_credit_account_id is None:
        raise InvalidInputError(
            "select the customer credit liability account", field_name="customer_credit_account_id"
        )
    if posting.customer_credit_irr:
        ids.add(customer_credit_account_id)
    accounts = get_accounts(session, access, ids)
    if accounts.keys() != ids or not all(account.is_active for account in accounts.values()):
        raise InvalidInputError(
            "a sales return account is unavailable", field_name="account_mapping"
        )
    debit = accounts[debit_role.account_id]
    if (
        debit.level != "subsidiary"
        or debit.normal_balance != "debit"
        or debit.id
        in (
            outstanding_leg.account_id,
            stock_leg.account_id,
            cogs_leg.account_id if cogs_leg else None,
        )
    ):
        raise InvalidInputError(
            "configure a separate debit account for sales returns", field_name="account_mapping"
        )
    credit_total = posting.receivable_reduction_irr + posting.customer_credit_irr
    sale_value = posting.original_sale_value_irr
    entries = counterparty_leg(debit, row.counterparty_id).whole_rial_lines(
        int(posting.sale_value_irr), "debit"
    )
    entries.extend(
        outstanding_leg.whole_rial_lines(int(posting.receivable_reduction_irr), "credit")
    )
    if posting.customer_credit_irr:
        credit = accounts[customer_credit_account_id]
        if (
            credit.level != "subsidiary"
            or credit.normal_balance != "credit"
            or not credit.code.startswith("3")
            or "counterparty" not in (credit.detail1_type, credit.detail2_type)
        ):
            raise InvalidInputError(
                "select a liability account with a customer detail",
                field_name="customer_credit_account_id",
            )
        entries.extend(
            counterparty_leg(credit, row.counterparty_id).whole_rial_lines(
                int(posting.customer_credit_irr),
                "credit",
            )
        )
    if cogs_leg is not None:
        entries.extend(stock_leg.whole_rial_lines(int(posting.restored_cost_irr), "debit"))
        entries.extend(cogs_leg.whole_rial_lines(int(posting.restored_cost_irr), "credit"))
    entries.extend(invoice_vat.reversal_lines(
        session, invoices, posting.vat_irr, purchase=False, other_accounts=ids,
    ))
    exchange_evidence = {}
    if sale_value is not None and credit_total != sale_value:
        lines, exchange, exchange_role_version = _exchange_entries(
            session, access, int(credit_total) - int(sale_value), ids,
        )
        entries.extend(lines)
        accounts[exchange.id] = exchange
        exchange_evidence = {
            "exchange_role_version": exchange_role_version, "exchange_account_id": str(exchange.id),
        }
    if not entries:
        raise InvalidInputError("the return has no financial value to post", field_name="quantity")
    return tuple(entries), {
        "role_version": debit_role.version,
        "account_versions": {str(k): v.version for k, v in accounts.items()},
        **exchange_evidence,
    }


def _exchange_entries(
    session: Session, access: CompanyAccess, difference: int, used_accounts: set[uuid.UUID],
) -> tuple[list[LineInput], ChartAccount, int]:
    side = "debit" if difference > 0 else "credit"
    role = session.get(ChartAccountRole, (
        access.company_id, "fx_loss" if difference > 0 else "fx_gain",
    ), populate_existing=True)
    if role is None or role.account_id in used_accounts:
        raise InvalidInputError("map a separate exchange account", field_name="account_mapping")
    exchange = get_accounts(session, access, {role.account_id})[role.account_id]
    if not exchange.is_active or exchange.normal_balance != side or exchange.code.startswith("9"):
        raise InvalidInputError("select an active exchange account", field_name="account_mapping")
    lines = LedgerLeg(exchange.id, None, None).whole_rial_lines(abs(difference), side)
    return lines, exchange, role.version


def _foreign_credit(
    session: Session, access: CompanyAccess, receivable: SalesInvoiceReceivable,
    document_date: date, historical_amount: int,
) -> tuple[Decimal, Decimal, Decimal, CurrencyRate | None, dict[str, str]]:
    invoice_id = receivable.invoice_id
    latest = carrying.changes(session, access.company_id, {invoice_id}, None).get(invoice_id)
    if latest is not None and latest.day >= document_date:
        raise ConflictError(
            "the return must follow the latest revaluation", field_name="document_date",
        )
    balance = invoice_balance(session, access, "receipt", invoice_id, as_of=document_date)
    invoice_rate = receivable.carrying_rate_irr
    carrying_rate = latest.rate_irr if latest else invoice_rate
    scaled = Fraction(historical_amount * 10**10) / Fraction(invoice_rate)
    if scaled.denominator != 1 or scaled.numerator <= 0 or scaled.numerator >= 10**30:
        raise InvalidInputError(
            "return does not convert exactly to invoice currency", field_name="quantity",
        )
    with localcontext(prec=65):
        original = Decimal(scaled.numerator).scaleb(-10)
        if balance.open_original_amount is None:
            raise InvalidInputError(
                "the return requires a verified original-currency balance", field_name="quantity",
            )
        applied_original = min(original, Decimal(balance.open_original_amount))
        excess = original - applied_original
        reduction = applied_original * carrying_rate
    rate = None
    if excess:
        rate = default_rate_on(session, access, receivable.currency_code, document_date)
    with localcontext(prec=65):
        credit = excess * rate.rate_irr if rate is not None else Decimal(0)
    if reduction != reduction.to_integral_value() or credit != credit.to_integral_value():
        raise InvalidInputError(
            "return must convert the invoice reduction and credit to whole rials",
            field_name="quantity",
        )
    return Decimal(int(reduction)), Decimal(int(credit)), original, rate, {
        "currency_code": receivable.currency_code,
        "original_amount": money(original),
        "original_sale_value_irr": str(historical_amount),
        "carrying_rate_irr": money(carrying_rate),
        **({
            "credit_original_amount": money(excess),
            "credit_rate_irr": money(rate.rate_irr),
            "credit_rate_source": rate.source,
            "credit_rate_version": rate.version,
        } if rate is not None else {}),
    }


def _plan(
    session: Session,
    access: CompanyAccess,
    row: TradeReturn,
    line: TradeReturnLine,
    customer_credit_account_id: uuid.UUID | None,
) -> _Plan:
    receivable, invoice = _invoice(session, access, row.source_invoice_id)
    documents.lock_order_documents(session, access.company_id, receivable.order_id)
    session.refresh(row)
    if row.status != "draft":
        raise ConflictError("sales return is already posted")
    if receivable.currency_code is not None:
        carrying.lock_invoices_book(session, access.company_id)
    lock_invoice(session, access.company_id, receivable.invoice_id)
    warehouse = documents.get_active_warehouse(session, access, row.warehouse_id)
    if warehouse.branch_id is not None and warehouse.branch_id != row.branch_id:
        raise ConflictError("the return warehouse branch changed", field_name="warehouse_id")
    require_branch(session, access, row.branch_id, lock=True)
    lock_stock_items(session, access.company_id, row.warehouse_id, (line.item_id,))
    _reject_later_invoice_effect(session, row, invoice.id)
    billed, delivered_line, delivery = _allocation(
        session, invoice, line.source_line_id, line.dispatch_line_id
    )
    issue, allocation, stock_leg = _issue(session, access.company_id, delivered_line, delivery)
    position = StockPosition(
        line.item_id,
        row.warehouse_id,
        row.branch_id,
        issue.lot_id,
        cast(ReturnStockState, line.stock_state),
    )
    reject_later_issue(session, access.company_id, position, row.document_date)
    posted = SalesReturnPosting
    billed_prior = _quantity_returned(
        session,
        access.company_id,
        posted.invoice_line_id == billed.invoice_line_id,
        posted.dispatch_line_id == billed.dispatch_line_id,
    )
    issue_prior = _quantity_returned(
        session, access.company_id, posted.original_movement_id == issue.id
    )
    if (
        billed_prior + line.quantity > billed.quantity
        or issue_prior + line.quantity > allocation.quantity
    ):
        raise InvalidInputError(
            "return exceeds the remaining returnable quantity", field_name="quantity"
        )
    amount = rounded_share(billed.net_irr, billed.quantity, billed_prior, line.quantity)
    adjustment = InventoryLayerAdjustment
    consumed_cost = InventoryAdjustmentConsumption
    corrections = session.execute(
        select(adjustment, consumed_cost.value_irr)
        .join_from(adjustment, consumed_cost, and_(
            consumed_cost.company_id == adjustment.company_id,
            consumed_cost.adjustment_id == adjustment.id,
        ))
        .where(
            adjustment.company_id == access.company_id, consumed_cost.movement_id == issue.id,
            adjustment.layer_id == allocation.layer_id,
        )
        .order_by(adjustment.document_date, adjustment.id)
    ).all()
    if any(entry.source_kind not in PURCHASE_COST_SOURCES for entry, _ in corrections):
        raise InvalidInputError(
            "the original issue has landed-cost effects", field_name="dispatch_line_id"
        )
    if any(entry.document_date > row.document_date for entry, _ in corrections):
        raise ConflictError("return precedes a later purchase cost", field_name="document_date")
    cost = int(session.scalar(select(func.didban_sales_return_cost(
        access.company_id, issue.id, allocation.layer_id, allocation.quantity,
        allocation.value_irr, issue_prior, line.quantity,
    ))))
    invoice_version = posted_revision(session, access.company_id, receivable.journal_id)
    tax = invoice_vat.returned_amount(
        session, invoice_version, billed.invoice_line_id, line.quantity, purchase=False,
    )
    original_amount, original_sale_value, currency_evidence, credit_rate = None, None, {}, None
    if receivable.currency_code is not None:
        applied, customer_credit, original_amount, credit_rate, currency_evidence = _foreign_credit(
            session, access, receivable, row.document_date, amount,
        )
        original_sale_value = Decimal(amount)
    else:
        applied = min(Decimal(amount + tax), max(Decimal(0), outstanding(session, receivable)))
        customer_credit = Decimal(amount + tax) - applied
    posting = SalesReturnPosting(
        company_id=access.company_id,
        return_id=row.id,
        invoice_id=invoice.id,
        invoice_line_id=billed.invoice_line_id,
        dispatch_line_id=billed.dispatch_line_id,
        original_movement_id=issue.id,
        original_layer_id=allocation.layer_id,
        quantity=line.quantity,
        receivable_reduction_irr=applied,
        customer_credit_irr=customer_credit,
        restored_cost_irr=Decimal(cost),
        original_amount=original_amount,
        original_sale_value_irr=original_sale_value,
        credit_original_amount=Decimal(currency_evidence["credit_original_amount"])
        if credit_rate is not None else None,
        credit_currency_code=credit_rate.currency_code if credit_rate is not None else None,
        credit_rate_irr=credit_rate.rate_irr if credit_rate is not None else None,
        credit_rate_date=credit_rate.effective_date if credit_rate is not None else None,
        credit_rate_version=credit_rate.version if credit_rate is not None else None,
        vat_irr=Decimal(tax),
    )
    dispatch_version = posted_revision(session, access.company_id, delivery.journal_id)
    entries, accounts = _entries(
        session,
        access,
        row,
        posting,
        invoice_version,
        dispatch_version,
        stock_leg,
        customer_credit_account_id,
    )
    operation = {
        "return_id": str(row.id),
        "return_version": row.version,
        "invoice_id": str(invoice.id),
        "invoice_line_id": str(billed.invoice_line_id),
        "dispatch_line_id": str(billed.dispatch_line_id),
        "original_movement_id": str(issue.id),
        "original_layer_id": str(allocation.layer_id),
        "invoice_digest": invoice_version.digest,
        "dispatch_digest": dispatch_version.digest,
        "quantity": money(line.quantity),
        "stock_state": line.stock_state,
        "inspection_evidence": line.inspection_evidence,
        "receivable_reduction_irr": money(applied),
        "customer_credit_irr": money(posting.customer_credit_irr),
        "restored_cost_irr": str(cost),
        **({"purchase_cost_adjustments": [
            {"adjustment_id": str(entry.id), "amount_irr": money(share)}
            for entry, share in corrections
        ]} if corrections else {}),
        **({
            "vat_irr": str(tax), "vat_account_id": invoice_version.operation["vat"]["account_id"],
        } if tax else {}),
        "customer_credit_account_id": str(customer_credit_account_id)
        if customer_credit_account_id
        else None,
        "accounts": accounts,
        **currency_evidence,
    }
    return _Plan(posting, position, operation, entries)


def prepare(
    session: Session,
    access: CompanyAccess,
    *,
    return_id: uuid.UUID,
    version: int | None,
    customer_credit_account_id: uuid.UUID | None,
) -> ReturnRecord:
    access = orders.lock_current_membership(session, access)
    _require_view(access)
    access.require("sales_returns", "create")
    access.require("inventory", "create")
    row, line = _scoped(session, access, return_id)
    plan = _plan(session, access, row, line, customer_credit_account_id)
    journal = journals.prepare_sales_return(
        session,
        access,
        return_id=return_id,
        expected_version=version,
        draft=DraftInput(
            row.document_date, row.branch_id, f"برگشت از فروش {row.reference}", plan.entries
        ),
        operation=plan.operation,
    )
    return ReturnRecord(row, line, journal)


def post(
    session: Session,
    access: CompanyAccess,
    *,
    return_id: uuid.UUID,
    version: int,
    approved_digest: str,
) -> ReturnRecord:
    access = orders.lock_current_membership(session, access)
    _require_view(access)
    access.require("sales_returns", "approve")
    access.require("inventory", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    row, line = _scoped(session, access, return_id)
    receivable, _ = _invoice(session, access, row.source_invoice_id)
    documents.lock_order_documents(session, access.company_id, receivable.order_id)
    session.refresh(row)
    draft = journals.sales_return_detail(session, access, return_id)
    if draft is None:
        raise NotFoundError("sales return journal draft not found")
    if draft.version != version or draft.digest != approved_digest:
        raise ConflictError("journal version changed", field_name="version")
    if draft.journal.posted_at is not None:
        return ReturnRecord(row, line, draft)
    approved = draft.revision.operation or {}
    credit_account = approved.get("customer_credit_account_id")
    try:
        plan = _plan(
            session, access, row, line, uuid.UUID(credit_account) if credit_account else None
        )
    except InvalidInputError as exc:
        raise ConflictError("sales return review evidence changed", field_name="version") from exc
    if approved != plan.operation:
        raise ConflictError("sales return review evidence changed", field_name="version")
    journal = journals.post(
        session,
        access,
        journal_id=draft.id,
        version=version,
        approved_digest=approved_digest,
        sales_return_id=row.id,
    )
    plan.posting.journal_id = journal.id
    session.add(plan.posting)
    session.flush()
    post_inbound(
        session,
        company_id=access.company_id,
        kind="sales_return",
        position=plan.position,
        source=StockSource(
            "sales_return", row.id, row.id, row.document_date, journal.id, access.actor.user_id
        ),
        quantity=line.quantity,
        value_irr=plan.posting.restored_cost_irr,
        returned_layer_id=plan.posting.original_layer_id,
    )
    row.status = "posted"
    row.version += 1
    row.posted_at = journal.journal.posted_at
    row.posted_by = access.actor.user_id
    session.flush()
    return ReturnRecord(row, line, journal)

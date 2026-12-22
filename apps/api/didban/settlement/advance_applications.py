"""Apply a reviewed order-linked advance against its posted invoice."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction
from typing import cast

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.fx_rates import carrying
from didban.inventory import advance_costs, purchase_cost_reclassification, receipt_costs
from didban.inventory.costing import PURCHASE_ADVANCE_SOURCE
from didban.ledger import journals
from didban.ledger.journal_inputs import DraftInput, digest, money, required_text
from didban.persistence.journal_models import Journal
from didban.persistence.purchase_invoice_models import PurchaseInvoicePayable
from didban.persistence.sales_dispatch_models import SalesDispatchLine, SalesDispatchPosted
from didban.persistence.sales_invoice_models import SalesInvoiceReceivable
from didban.persistence.settlement_models import (
    AdvanceApplication,
    Settlement,
    SettlementPosting,
)
from didban.persistence.stage2_models import TradeReturn
from didban.persistence.trade_document_models import TradeDocument
from didban.settlement import service
from didban.settlement.invoice_balances import (
    applied_advance,
    has_later_settlement_effect,
    outstanding,
)
from didban.trade import documents, orders
from didban.trade.delivery_obligations import billed_deliveries
from didban.trade.return_evidence import original_leg, posted_revision


@dataclass(frozen=True, slots=True)
class ApplicationInput:
    invoice_id: uuid.UUID
    document_date: date
    amount_irr: str
    evidence: str


@dataclass(frozen=True, slots=True)
class ApplicationRecord:
    source: AdvanceApplication
    journal: journals.JournalRecord


def _settlement(
    session: Session,
    access: CompanyAccess,
    settlement_id: uuid.UUID,
    direction: service.Direction,
) -> Settlement:
    access.require("advance_applications", "view")
    access.require("journals", "view")
    source = service.scoped_settlement(session, access, settlement_id)
    if source.direction != direction or source.linked_order_id is None:
        raise NotFoundError("order-linked settlement not found")
    return source


def _invoice(
    session: Session,
    access: CompanyAccess,
    source: Settlement,
    invoice_id: uuid.UUID,
) -> tuple[PurchaseInvoicePayable | SalesInvoiceReceivable, TradeDocument]:
    buying = source.direction == "payment"
    model = PurchaseInvoicePayable if buying else SalesInvoiceReceivable
    balance = session.get(model, (access.company_id, invoice_id))
    if (
        balance is None
        or balance.order_id != source.linked_order_id
        or (balance.currency_code or "IRR") != (source.currency_code or "IRR")
    ):
        raise InvalidInputError(
            "select an invoice in the advance currency of the linked order", field_name="invoice_id"
        )
    party = (
        balance.supplier_id if isinstance(balance, PurchaseInvoicePayable) else balance.customer_id
    )
    _, invoice = documents.get_document(
        session,
        access,
        kind="purchase" if buying else "sale",
        order_id=balance.order_id,
        document_type="invoice",
        document_id=invoice_id,
    )
    if invoice.branch_id != source.branch_id or party != source.counterparty_id:
        raise InvalidInputError(
            "select a matching counterparty invoice in the settlement branch",
            field_name="invoice_id",
        )
    return balance, invoice


def _require_capacity(
    session: Session,
    access: CompanyAccess,
    source: Settlement,
    row: AdvanceApplication,
    *,
    preparing: bool = False,
) -> tuple[
    SettlementPosting, PurchaseInvoicePayable | SalesInvoiceReceivable,
    tuple[receipt_costs.LayerCost, ...],
]:
    if source.currency_code is not None:
        documents.lock_order_documents(session, access.company_id, source.linked_order_id)
        carrying.lock_invoices_book(session, access.company_id)
    service.lock_invoice(session, access.company_id, row.invoice_id)
    posted = session.get(SettlementPosting, (access.company_id, source.id))
    if (
        posted is None
        or session.scalar(
            select(Journal.id).where(
                Journal.company_id == access.company_id,
                Journal.reverses_id == posted.journal_id,
                Journal.posted_at.is_not(None),
            )
        )
        is not None
    ):
        raise ConflictError("the original settlement must be posted and active")
    payable, invoice = _invoice(session, access, source, row.invoice_id)
    if row.document_date < max(source.settlement_date, invoice.document_date):
        raise InvalidInputError(
            "application date precedes the source or invoice", field_name="document_date"
        )
    if has_later_settlement_effect(
        session, access.company_id, row.invoice_id, row.document_date
    ) or (
        session.scalar(
            select(TradeReturn.id)
            .where(
                TradeReturn.company_id == access.company_id,
                or_(
                    TradeReturn.source_purchase_invoice_id == row.invoice_id,
                    TradeReturn.source_invoice_id == row.invoice_id,
                ),
                TradeReturn.status == "posted",
                TradeReturn.document_date > row.document_date,
            )
            .limit(1)
        )
        is not None
    ):
        raise ConflictError(
            "the invoice has a later settlement or return", field_name="document_date"
        )
    advance = posted.advance_irr - applied_advance(session, access.company_id, source.id)
    if source.currency_code is not None:
        reduction, delivery = _foreign_application_basis(
            session, access, source, payable, invoice, row,
        )
        if preparing:
            row.invoice_reduction_irr, row.delivery_journal_id = reduction, delivery
        elif (row.invoice_reduction_irr, row.delivery_journal_id) != (reduction, delivery):
            raise ConflictError("the advance application basis changed", field_name="version")
    if row.amount_irr > advance or (
        row.invoice_reduction_irr or row.amount_irr
    ) > outstanding(session, payable):
        raise InvalidInputError(
            "application exceeds the available advance or invoice balance", field_name="amount_irr"
        )
    costs = ()
    if isinstance(payable, PurchaseInvoicePayable) and row.invoice_reduction_irr is not None:
        access.require("inventory", "view")
        access.require("inventory", "create" if preparing else "approve")
        difference = int(row.amount_irr - row.invoice_reduction_irr)
        costs = advance_costs.plan(
            session, access, payable, row.document_date, source.settlement_date,
            source.branch_id, difference,
        )
    return posted, payable, costs


def _foreign_application_basis(
    session: Session, access: CompanyAccess, source: Settlement,
    invoice: PurchaseInvoicePayable | SalesInvoiceReceivable, document: TradeDocument,
    row: AdvanceApplication,
) -> tuple[Decimal | None, uuid.UUID | None]:
    if carrying.changes(
        session, access.company_id, {invoice.invoice_id}, None,
    ):
        raise ConflictError(
            "apply the advance before revaluing the invoice", field_name="invoice_id",
        )
    delivery_journal = None
    if isinstance(invoice, SalesInvoiceReceivable):
        billed, line, delivery = billed_deliveries, SalesDispatchLine, SalesDispatchPosted
        deliveries = session.execute(
            select(
                delivery.document_date, delivery.journal_id, func.sum(billed.net_irr), func.count(),
            )
            .join(line, and_(
                line.company_id == billed.company_id,
                line.dispatch_line_id == billed.dispatch_line_id,
            ))
            .join(delivery, and_(
                delivery.company_id == line.company_id, delivery.dispatch_id == line.dispatch_id,
            ))
            .where(
                billed.company_id == access.company_id, billed.invoice_id == invoice.invoice_id,
                delivery.document_date <= row.document_date,
            )
            .group_by(delivery.document_date, delivery.journal_id)
        ).all()
        if sum((value for _, _, value, _ in deliveries), Decimal(0)) != invoice.amount_irr:
            raise InvalidInputError("apply the advance after delivery", field_name="document_date")
        if (
            len(deliveries) == 1 and deliveries[0][3] == 1
            and deliveries[0][0] == document.document_date == row.document_date
        ):
            delivery_journal = deliveries[0][1]
    balance = service.invoice_balance(
        session, access, cast(service.Direction, source.direction), invoice.invoice_id,
        as_of=row.document_date,
    )
    if (
        row.original_amount is None or balance.open_original_amount is None
        or row.original_amount > Decimal(balance.open_original_amount)
    ):
        raise InvalidInputError(
            "application exceeds the verified original-currency balance", field_name="amount_irr",
        )
    if source.settlement_rate_irr == invoice.carrying_rate_irr:
        return None, None
    if isinstance(invoice, SalesInvoiceReceivable) and delivery_journal is None:
        raise InvalidInputError(
            "different rates require billing and a single sales delivery on the application date",
            field_name="invoice_id",
        )
    with localcontext(prec=65):
        reduction = row.original_amount * invoice.carrying_rate_irr
    if reduction != reduction.to_integral_value():
        raise InvalidInputError(
            "application must reduce a whole rial invoice balance", field_name="amount_irr",
        )
    return Decimal(int(reduction)), delivery_journal


def _draft(
    session: Session,
    access: CompanyAccess,
    source: Settlement,
    row: AdvanceApplication,
    posted: SettlementPosting,
    payable: PurchaseInvoicePayable | SalesInvoiceReceivable,
    costs: tuple[receipt_costs.LayerCost, ...],
) -> journals.JournalRecord:
    payment_version = posted_revision(session, access.company_id, posted.journal_id)
    invoice_version = posted_revision(session, access.company_id, payable.journal_id)
    buying = isinstance(payable, PurchaseInvoicePayable)
    advance_side, invoice_side = ("debit", "credit") if buying else ("credit", "debit")
    advance_account = (
        (payment_version.operation or {})
        .get("account_mappings", {})
        .get("supplier_advance" if buying else "customer_advance", {})
        .get("account_id")
    )
    payable_account = (
        (invoice_version.operation or {})
        .get("account_mappings", {})
        .get("payable" if buying else "receivable", {})
        .get("account_id")
    )
    advance = original_leg(session, payment_version, advance_account, advance_side)
    supplier_payable = original_leg(session, invoice_version, payable_account, invoice_side)
    amount = int(row.amount_irr)
    reduction = int(row.invoice_reduction_irr or amount)
    lines = supplier_payable.whole_rial_lines(reduction, advance_side)
    lines.extend(advance.whole_rial_lines(amount, invoice_side))
    lines.extend(receipt_costs.journal_lines(costs))
    delivery_evidence = {}
    if row.delivery_journal_id is not None:
        access.require("sales", "create")
        delivery = posted_revision(session, access.company_id, row.delivery_journal_id)
        sales_account = (
            (delivery.operation or {})
            .get("account_mappings", {})
            .get("sales", {})
            .get("sales_revenue", {})
            .get("account_id")
        )
        revenue = original_leg(session, delivery, sales_account, "credit")
        difference = amount - reduction
        side = "credit" if difference > 0 else "debit"
        lines.extend(revenue.whole_rial_lines(abs(difference), side))
        delivery_evidence = {
            "delivery_journal_id": str(delivery.journal_id),
            "delivery_digest": delivery.digest,
            "invoice_reduction_irr": str(reduction),
            "revenue_change_irr": str(difference),
        }
    reclassifications = purchase_cost_reclassification.drafts(
        session, access, costs, source.branch_id, row.document_date
    )
    linked = purchase_cost_reclassification.prepare(
        session, access, "advance_application", row.id, reclassifications
    )
    return journals.prepare_advance_application(
        session,
        access,
        application_id=row.id,
        draft=DraftInput(
            row.document_date,
            source.branch_id,
            f"اعمال پیش‌پرداخت {source.reference}"
            if buying
            else f"اعمال پیش‌دریافت {source.reference}",
            tuple(lines),
        ),
        operation={
            "settlement_id": str(source.id),
            "order_id": str(source.linked_order_id),
            "invoice_id": str(payable.invoice_id),
            "payment_journal_digest": payment_version.digest,
            "invoice_journal_digest": invoice_version.digest,
            "amount_irr": money(row.amount_irr),
            "evidence": row.evidence,
            **delivery_evidence,
            **({"linked_cost_journals": linked} if linked else {}),
            **(
                {
                    "invoice_reduction_irr": str(reduction),
                    "purchase_costs": [cost.evidence() for cost in costs],
                }
                if costs
                else {}
            ),
            **(
                {
                    "currency_code": source.currency_code,
                    "original_amount": money(row.original_amount),
                    "advance_rate_irr": money(source.settlement_rate_irr),
                }
                if row.original_amount is not None
                else {}
            ),
        },
    )


def _record(
    session: Session,
    access: CompanyAccess,
    source: Settlement,
    row: AdvanceApplication,
) -> ApplicationRecord:
    _invoice(session, access, source, row.invoice_id)
    if row.purchase_invoice_id is not None and row.invoice_reduction_irr is not None:
        access.require("inventory", "view")
    journal = journals.advance_application_detail(session, access, row.id)
    if journal is None:
        raise NotFoundError("advance application journal not found")
    return ApplicationRecord(row, journal)


def get(
    session: Session,
    access: CompanyAccess,
    *,
    settlement_id: uuid.UUID,
    direction: service.Direction,
    application_id: uuid.UUID,
) -> ApplicationRecord:
    source = _settlement(session, access, settlement_id, direction)
    return _get(session, access, source, application_id)


def list_applications(
    session: Session,
    access: CompanyAccess,
    *,
    settlement_id: uuid.UUID,
    direction: service.Direction,
    limit: int,
    offset: int,
) -> tuple[ApplicationRecord, ...]:
    source = _settlement(session, access, settlement_id, direction)
    application = AdvanceApplication
    rows = session.scalars(
        select(application)
        .where(application.company_id == access.company_id, application.settlement_id == source.id)
        .order_by(application.document_date.desc(), application.created_at.desc(), application.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return tuple(_record(session, access, source, row) for row in rows)


def _get(
    session: Session,
    access: CompanyAccess,
    source: Settlement,
    application_id: uuid.UUID,
) -> ApplicationRecord:
    row = session.get(AdvanceApplication, application_id)
    if row is None or row.company_id != access.company_id or row.settlement_id != source.id:
        raise NotFoundError("advance application not found")
    return _record(session, access, source, row)


def create(
    session: Session,
    access: CompanyAccess,
    *,
    settlement_id: uuid.UUID,
    direction: service.Direction,
    value: ApplicationInput,
    request_key: str,
) -> ApplicationRecord:
    access = orders.lock_current_membership(session, access)
    access.require("advance_applications", "create")
    access.require("journals", "create")
    service.lock_settlement(session, access.company_id, settlement_id)
    source = _settlement(session, access, settlement_id, direction)
    amount = service._whole_rial(value.amount_irr, "amount_irr")
    key = required_text(request_key, "idempotency_key", maximum=service.MAX_REQUEST_KEY)
    evidence = required_text(value.evidence, "evidence", maximum=service.MAX_EVIDENCE_LENGTH)
    identity = digest((value.invoice_id, value.document_date, money(amount), evidence))
    application = AdvanceApplication
    saved = session.scalar(
        select(application).where(
            application.company_id == access.company_id,
            application.settlement_id == source.id,
            application.request_key == key,
        )
    )
    if saved is not None:
        if saved.request_digest != identity or saved.created_by != access.actor.user_id:
            raise ConflictError(
                "advance application request is already in use", field_name="idempotency_key"
            )
        return _record(session, access, source, saved)
    original_amount = None
    if source.currency_code is not None:
        scaled = Fraction(amount) * 10**10 / Fraction(source.settlement_rate_irr)
        if scaled.denominator != 1 or scaled.numerator >= 10**30:
            raise InvalidInputError(
                "application does not convert exactly at the advance rate", field_name="amount_irr",
            )
        original_amount = Decimal(f"{scaled.numerator}e-10")
    row = AdvanceApplication(
        id=uuid.uuid4(),
        company_id=access.company_id,
        settlement_id=source.id,
        purchase_invoice_id=value.invoice_id if direction == "payment" else None,
        sales_invoice_id=value.invoice_id if direction == "receipt" else None,
        document_date=value.document_date,
        amount_irr=amount,
        original_amount=original_amount,
        evidence=evidence,
        request_key=key,
        request_digest=identity,
        created_by=access.actor.user_id,
    )
    posted, payable, costs = _require_capacity(session, access, source, row, preparing=True)
    session.add(row)
    session.flush()
    journal = _draft(session, access, source, row, posted, payable, costs)
    record_audit(session, access, event="advance_application.prepared", detail={"id": str(row.id)})
    return ApplicationRecord(row, journal)


def post(
    session: Session,
    access: CompanyAccess,
    *,
    settlement_id: uuid.UUID,
    direction: service.Direction,
    application_id: uuid.UUID,
    version: int,
    approved_digest: str,
) -> ApplicationRecord:
    access = orders.lock_current_membership(session, access)
    access.require("advance_applications", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    service.lock_settlement(session, access.company_id, settlement_id)
    source = _settlement(session, access, settlement_id, direction)
    record = _get(session, access, source, application_id)
    row, draft = record.source, record.journal
    if row.delivery_journal_id is not None:
        access.require("sales", "approve")
    if row.purchase_invoice_id is not None and row.invoice_reduction_irr is not None:
        access.require("inventory", "approve")
    if draft.version != version or draft.digest != approved_digest:
        raise ConflictError("journal version changed", field_name="version")
    if draft.journal.posted_at is not None:
        return record
    _, _, costs = _require_capacity(session, access, source, row)
    if costs and (draft.revision.operation or {}).get("purchase_costs") != [
        cost.evidence() for cost in costs
    ]:
        raise ConflictError("the reviewed purchase cost has changed", field_name="version")
    related = purchase_cost_reclassification.verify(
        session,
        access,
        "advance_application",
        row.id,
        draft.revision.operation or {},
        purchase_cost_reclassification.drafts(
            session, access, costs, source.branch_id, row.document_date
        ),
    )
    journal = journals.post(
        session,
        access,
        journal_id=draft.id,
        version=version,
        approved_digest=approved_digest,
        advance_application_id=row.id,
    )
    purchase_cost_reclassification.post(session, access, row.id, related)
    if costs:
        receipt_costs.apply(
            session, access, PURCHASE_ADVANCE_SOURCE, row.id, journal.journal,
            row.document_date, costs,
        )
    record_audit(session, access, event="advance_application.posted", detail={"id": str(row.id)})
    return ApplicationRecord(row, journal)

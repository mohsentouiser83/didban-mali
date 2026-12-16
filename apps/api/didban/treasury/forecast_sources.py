"""Posted cash forecast inputs whose effects are active at the selected cutoff."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, timedelta
from typing import NamedTuple

from sqlalchemy import Date, Numeric, and_, cast, func, or_, select
from sqlalchemy.orm import Session, aliased
from sqlalchemy.sql.selectable import CTE

from didban.access.service import CompanyAccess
from didban.ledger.journals import allowed_revisions, current_revision_join
from didban.persistence.check_models import TreasuryCheck
from didban.persistence.commitment_models import LoanInstallment, TreasuryCommitment
from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.payroll_models import EmployeeLoanEvent, PayrollPayment
from didban.persistence.sales_invoice_models import SalesInvoiceReceivable
from didban.persistence.settlement_models import Settlement, SettlementAllocation
from didban.persistence.trade_document_models import TradeDocument, TradeDocumentLine
from didban.persistence.trade_models import PurchaseOrderApproval, TradeOrder, TradeOrderLine
from didban.persistence.treasury_models import (
    TreasuryChannelReceipt,
    TreasuryChannelReceiptVoid,
    TreasuryDocument,
    TreasuryPayoutAllocation,
    TreasuryPosting,
    TreasuryTransfer,
)
from didban.treasury.commitments import COMPONENTS, paid

_HISTORY_DAYS = 180
_MIN_RECEIPTS = 3


class ReceiptLag(NamedTuple):
    days: int
    receipt_count: int


def effective_journals(access: CompanyAccess, as_of: date) -> CTE:
    reversal, revision = aliased(Journal), aliased(JournalVersion)
    return (
        select(
            Journal.id,
            Journal.settlement_id,
            Journal.treasury_document_id,
            Journal.purchase_invoice_id,
            Journal.payroll_slip_id,
            Journal.payroll_payment_id,
            JournalVersion.operation,
        )
        .join(JournalVersion, current_revision_join())
        .where(
            Journal.company_id == access.company_id,
            Journal.posted_at.is_not(None),
            JournalVersion.document_date <= as_of,
            *allowed_revisions(access),
            ~select(1)
            .select_from(reversal)
            .join(
                revision,
                and_(
                    revision.company_id == reversal.company_id,
                    revision.journal_id == reversal.id,
                    revision.version == reversal.current_version,
                ),
            )
            .where(
                reversal.company_id == Journal.company_id,
                reversal.reverses_id == Journal.id,
                reversal.posted_at.is_not(None),
                revision.document_date <= as_of,
            )
            .exists(),
        )
        .cte("forecast_effective_journals")
    )


class WagePayment(NamedTuple):
    slip_id: uuid.UUID
    due_date: date | None
    remaining_irr: int


def wage_payments(session: Session, access: CompanyAccess, posted: CTE) -> list[WagePayment]:
    if not access.can("payroll", "view"):
        return []
    payment = PayrollPayment
    settled = (
        select(payment.slip_id, func.sum(payment.amount_irr).label("paid_irr"))
        .join(posted, posted.c.payroll_payment_id == payment.id)
        .where(payment.company_id == access.company_id)
        .group_by(payment.slip_id)
        .subquery()
    )
    event = EmployeeLoanEvent
    withheld = (
        select(event.payroll_slip_id, func.sum(event.amount_irr).label("amount"))
        .join(posted, posted.c.id == event.journal_id)
        .where(event.company_id == access.company_id, event.payroll_slip_id.is_not(None))
        .group_by(event.payroll_slip_id)
        .subquery()
    )
    remaining = (
        cast(posted.c.operation["amounts"]["net_irr"].as_string(), Numeric)
        - func.coalesce(settled.c.paid_irr, 0)
        - func.coalesce(withheld.c.amount, 0)
    )
    due_date = cast(posted.c.operation["payment_due_date"].as_string(), Date)
    query = (
        select(posted.c.payroll_slip_id, due_date, remaining)
        .outerjoin(settled, settled.c.slip_id == posted.c.payroll_slip_id)
        .outerjoin(withheld, withheld.c.payroll_slip_id == posted.c.payroll_slip_id)
        .where(posted.c.payroll_slip_id.is_not(None), remaining > 0)
        .order_by(due_date, posted.c.payroll_slip_id)
    )
    return [WagePayment(slip_id, due, int(net)) for slip_id, due, net in session.execute(query)]


def customer_lags(
    session: Session, access: CompanyAccess, as_of: date, posted: CTE, customer_ids: set[uuid.UUID]
) -> dict[uuid.UUID, ReceiptLag]:
    if not customer_ids:
        return {}
    s, allocation, invoice = Settlement, SettlementAllocation, SalesInvoiceReceivable
    query = (
        select(s.counterparty_id, s.id, s.settlement_date, invoice.due_date, allocation.amount_irr)
        .join(
            allocation,
            and_(allocation.company_id == s.company_id, allocation.settlement_id == s.id),
        )
        .join(
            invoice,
            and_(
                invoice.company_id == s.company_id,
                invoice.invoice_id == allocation.sales_invoice_id,
            ),
        )
        .join(
            TradeDocument,
            and_(TradeDocument.company_id == s.company_id, TradeDocument.id == invoice.invoice_id),
        )
        .join(posted, posted.c.settlement_id == s.id)
        .where(
            s.company_id == access.company_id,
            s.counterparty_id.in_(customer_ids),
            s.direction == "receipt",
            s.instrument_kind.in_(("cash_box", "bank_account")),
            s.currency_code.is_(None),
            invoice.due_date.is_not(None),
            s.settlement_date.between(as_of - timedelta(days=_HISTORY_DAYS - 1), as_of),
        )
    )
    if access.branch_scope != "all":
        query = query.where(TradeDocument.branch_id.in_(access.branch_ids))
    receipt_ids: defaultdict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    weights: defaultdict[uuid.UUID, dict[int, int]] = defaultdict(dict)
    for party, receipt, settled_on, due, value in session.execute(query):
        lag = (settled_on - due).days
        receipt_ids[party].add(receipt)
        weights[party][lag] = weights[party].get(lag, 0) + int(value)

    result = {}
    for party, distribution in weights.items():
        count = len(receipt_ids[party])
        if count < _MIN_RECEIPTS:
            continue
        halfway = sum(distribution.values())
        cumulative = 0
        for lag, weight in sorted(distribution.items()):
            cumulative += weight
            if 2 * cumulative >= halfway:
                result[party] = ReceiptLag(lag, count)
                break
    return result


def uncleared_checks(session: Session, access: CompanyAccess, posted: CTE) -> list[TreasuryCheck]:
    check, obligation, event = TreasuryCheck, Settlement, TreasuryDocument
    clearance = (
        select(1)
        .select_from(event)
        .join(posted, posted.c.treasury_document_id == event.id)
        .where(
            event.company_id == access.company_id,
            event.scope_id == check.id,
            event.kind == "check_clearance",
        )
        .correlate(check)
        .exists()
    )
    settlement = select(1).select_from(obligation).join(
        posted, posted.c.settlement_id == obligation.id
    ).where(
        obligation.company_id == check.company_id, obligation.treasury_check_id == check.id,
    ).correlate(check).exists()
    opening = select(1).select_from(posted).where(
        posted.c.id == check.opening_journal_id
    ).correlate(check).exists()
    query = (
        select(check)
        .where(check.company_id == access.company_id, ~clearance, or_(settlement, opening))
        .order_by(check.due_date, check.id)
    )
    return list(session.scalars(query))


class LoanPayment(NamedTuple):
    loan_id: uuid.UUID
    position: int
    due_date: date
    reference: str
    remaining_irr: int


def loan_payments(session: Session, access: CompanyAccess, posted: CTE) -> list[LoanPayment]:
    event = TreasuryDocument
    documents = list(
        session.scalars(
            select(event)
            .join(posted, posted.c.treasury_document_id == event.id)
            .where(
                event.company_id == access.company_id,
                event.kind.in_(("loan_draw", "loan_payment")),
            )
        )
    )
    active = {document.scope_id for document in documents if document.kind == "loan_draw"}
    if not active:
        return []
    by_loan: defaultdict[uuid.UUID, list[TreasuryDocument]] = defaultdict(list)
    for document in documents:
        by_loan[document.scope_id].append(document)
    installment, commitment = LoanInstallment, TreasuryCommitment
    query = (
        select(installment, commitment.reference)
        .join(
            commitment,
            and_(
                commitment.company_id == installment.company_id,
                commitment.id == installment.commitment_id,
            ),
        )
        .where(installment.company_id == access.company_id, installment.commitment_id.in_(active))
        .order_by(installment.due_date, installment.commitment_id, installment.position)
    )
    result = []
    for row, reference in session.execute(query):
        paid_parts = paid(by_loan[row.commitment_id], row.position)
        remaining = sum(int(getattr(row, field)) - int(paid_parts[field]) for field in COMPONENTS)
        if remaining > 0:
            result.append(
                LoanPayment(row.commitment_id, row.position, row.due_date, reference, remaining)
            )
    return result


def unbilled_purchase_orders(
    session: Session, access: CompanyAccess, as_of: date, posted: CTE
) -> list[tuple[uuid.UUID, str, date]]:
    order, line = TradeOrder, TradeOrderLine
    invoice = TradeDocumentLine
    billed = (
        select(func.coalesce(func.sum(invoice.quantity), 0))
        .join(posted, posted.c.purchase_invoice_id == invoice.document_id)
        .where(invoice.company_id == access.company_id, invoice.order_line_id == line.id)
        .correlate(line)
        .scalar_subquery()
    )
    pending = (
        select(1)
        .where(
            line.company_id == access.company_id,
            line.order_id == order.id,
            line.quantity > billed,
        )
        .exists()
    )
    approval = PurchaseOrderApproval
    query = (
        select(order.id, order.counterparty_name, approval.expected_receipt_date)
        .join(
            approval, and_(approval.company_id == order.company_id, approval.order_id == order.id)
        )
        .where(
            order.company_id == access.company_id,
            order.order_date <= as_of,
            cast(func.timezone("Asia/Tehran", approval.approved_at), Date) <= as_of,
            pending,
        )
    )
    if access.branch_scope != "all":
        query = query.where(order.branch_id.in_(access.branch_ids))
    return list(session.execute(query.order_by(order.order_date, order.id)).tuples())


def unsettled_channel_receipts(
    session: Session, access: CompanyAccess, as_of: date, posted: CTE
) -> list[tuple[uuid.UUID, str]]:
    receipt, allocation, void = (
        TreasuryChannelReceipt,
        TreasuryPayoutAllocation,
        TreasuryChannelReceiptVoid,
    )
    cleared = (
        select(func.coalesce(func.sum(allocation.amount_irr), 0))
        .join(posted, posted.c.treasury_document_id == allocation.document_id)
        .where(allocation.company_id == access.company_id, allocation.receipt_id == receipt.id)
        .correlate(receipt)
        .scalar_subquery()
    )
    voided = (
        select(1)
        .where(
            void.company_id == access.company_id,
            void.receipt_id == receipt.id,
            cast(func.timezone("Asia/Tehran", void.created_at), Date) <= as_of,
        )
        .exists()
    )
    query = (
        select(receipt.id, receipt.reference)
        .join(posted, posted.c.id == receipt.journal_id)
        .where(
            receipt.company_id == access.company_id,
            receipt.receipt_date <= as_of,
            ~voided,
            receipt.amount_irr > cleared,
        )
        .order_by(receipt.receipt_date, receipt.id)
    )
    return list(session.execute(query).tuples())


def cash_in_transit(session: Session, access: CompanyAccess, posted: CTE) -> list[TreasuryTransfer]:
    transfer, stage = TreasuryTransfer, TreasuryPosting
    effective_stages = (
        select(stage.transfer_id, stage.stage)
        .join(posted, posted.c.id == stage.journal_id)
        .where(stage.company_id == access.company_id)
        .cte("forecast_effective_transfer_stages")
    )
    arrived = (
        select(1)
        .where(
            effective_stages.c.transfer_id == transfer.id,
            effective_stages.c.stage == "receipt",
        )
        .correlate(transfer)
        .exists()
    )
    query = (
        select(transfer)
        .join(effective_stages, effective_stages.c.transfer_id == transfer.id)
        .where(
            transfer.company_id == access.company_id,
            effective_stages.c.stage == "dispatch",
            ~arrived,
        )
        .order_by(transfer.transfer_date, transfer.id)
    )
    if access.branch_scope != "all":
        query = query.where(
            or_(transfer.branch_id.is_(None), transfer.branch_id.in_(access.branch_ids))
        )
    return list(session.scalars(query))

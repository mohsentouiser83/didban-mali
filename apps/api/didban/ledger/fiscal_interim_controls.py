"""Reconcile interim control accounts to their dated commercial source effects."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Numeric, String, and_, case, cast, func, select
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess
from didban.ledger.journal_inputs import Side
from didban.ledger.journals import current_revision_join
from didban.ledger.ledger_reports import posted_lines_query
from didban.payroll import loan_evidence
from didban.persistence.check_models import TreasuryCheck
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.models import ChartAccountRole
from didban.persistence.payroll_models import PayrollPayment
from didban.persistence.purchase_invoice_models import PurchaseInvoiceAllocation
from didban.persistence.sales_dispatch_models import SalesDispatchLine
from didban.persistence.sales_invoice_models import (
    SalesInvoiceAllocation,
    SalesInvoiceDeliveryAllocation,
)
from didban.persistence.settlement_models import Settlement, SettlementPosting
from didban.persistence.trade_document_models import TradeDocument
from didban.persistence.treasury_models import (
    TreasuryDocument,
    TreasuryPosting,
    TreasuryTransfer,
    TreasuryTransferReversal,
)


def received_not_invoiced(session: Session, access: CompanyAccess, cutoff: date) -> Decimal:
    receipt, allocation, invoice = PurchaseReceiptLayer, PurchaseInvoiceAllocation, TradeDocument
    received = session.scalar(
        select(func.coalesce(func.sum(receipt.value_irr), 0)).where(
            receipt.company_id == access.company_id,
            receipt.document_date <= cutoff,
        )
    )
    billed = session.scalar(
        select(func.coalesce(func.sum(allocation.cleared_irr), 0))
        .join(
            invoice,
            and_(invoice.company_id == allocation.company_id, invoice.id == allocation.invoice_id),
        )
        .where(allocation.company_id == access.company_id, invoice.document_date <= cutoff)
    )
    return Decimal(int(received) - int(billed))


def unbilled_sales(session: Session, access: CompanyAccess, cutoff: date) -> Decimal:
    line, document = SalesDispatchLine, TradeDocument
    dispatched = (
        select(line.dispatch_line_id, line.revenue_irr)
        .join(
            document,
            and_(document.company_id == line.company_id, document.id == line.dispatch_id),
        )
        .where(line.company_id == access.company_id, document.document_date <= cutoff)
        .cte("dispatched")
    )
    recognized = session.scalar(select(func.coalesce(func.sum(dispatched.c.revenue_irr), 0)))
    allocation = SalesInvoiceAllocation
    after = session.scalar(
        select(func.coalesce(func.sum(allocation.cleared_irr), 0))
        .join(
            document,
            and_(
                document.company_id == allocation.company_id, document.id == allocation.invoice_id
            ),
        )
        .where(allocation.company_id == access.company_id, document.document_date <= cutoff)
    )
    before = SalesInvoiceDeliveryAllocation
    billed_before = session.scalar(
        select(func.coalesce(func.sum(before.relieved_irr + before.discount_irr), 0))
        .join(dispatched, dispatched.c.dispatch_line_id == before.dispatch_line_id)
        .where(before.company_id == access.company_id)
    )
    return Decimal(int(recognized) - int(after) - int(billed_before))


def cash_in_transit(session: Session, access: CompanyAccess, cutoff: date) -> tuple[Decimal, int]:
    sent, received, reversed_transfer = (
        TreasuryPosting,
        aliased(TreasuryPosting),
        TreasuryTransferReversal,
    )
    transfer = TreasuryTransfer
    amount, count = session.execute(
        select(func.coalesce(func.sum(transfer.amount_irr), 0), func.count())
        .join(sent, and_(sent.company_id == transfer.company_id, sent.transfer_id == transfer.id))
        .where(
            transfer.company_id == access.company_id,
            sent.stage == "dispatch",
            sent.posting_date <= cutoff,
            ~select(received.journal_id)
            .where(
                received.company_id == transfer.company_id,
                received.transfer_id == transfer.id,
                received.stage == "receipt",
                received.posting_date <= cutoff,
            )
            .exists(),
            ~select(reversed_transfer.id)
            .where(
                reversed_transfer.company_id == transfer.company_id,
                reversed_transfer.transfer_id == transfer.id,
                reversed_transfer.document_date <= cutoff,
            )
            .exists(),
        )
    ).one()
    return amount, count


def control_balance(
    session: Session,
    access: CompanyAccess,
    cutoff: date,
    role: str,
    side: Side,
) -> tuple[Decimal | None, tuple[str, ...]]:
    current = select(ChartAccountRole.account_id).where(
        ChartAccountRole.company_id == access.company_id,
        ChartAccountRole.role == role,
    )
    mapping = JournalVersion.operation["account_mappings"]
    operation_role = {
        "goods_received_not_invoiced": mapping["goods_received_not_invoiced"]["account_id"].astext,
        "unbilled_sales": mapping["sales"]["unbilled_sales"]["account_id"].astext,
        "cash_in_transit": mapping["cash_in_transit"]["account_id"].astext,
        "payroll_payable": JournalVersion.operation["accounts"]["payroll_payable"][
            "account_id"
        ].astext,
        "notes_receivable": mapping["notes_receivable"]["account_id"].astext,
        "notes_payable": mapping["notes_payable"]["account_id"].astext,
        "notes_in_collection": cast(JournalLine.account_id, String),
    }[role]
    historical = (
        select(operation_role)
        .select_from(Journal)
        .join(JournalVersion, current_revision_join())
        .where(
            Journal.company_id == access.company_id,
            Journal.posted_at.is_not(None),
            JournalVersion.document_date <= cutoff,
            operation_role.is_not(None),
        )
    )
    if role == "notes_in_collection":
        historical = (
            historical.join(
                TreasuryDocument,
                and_(
                    TreasuryDocument.company_id == Journal.company_id,
                    TreasuryDocument.id == Journal.treasury_document_id,
                ),
            )
            .join(
                JournalLine,
                and_(
                    JournalLine.company_id == Journal.company_id,
                    JournalLine.journal_id == Journal.id,
                    JournalLine.version == Journal.current_version,
                    JournalLine.position == 1,
                ),
            )
            .where(TreasuryDocument.kind == "check_presentment")
        )
    # Combine UUIDs in Python because historical mapping values are immutable JSON text.
    ids = set(session.scalars(current))
    ids.update(uuid.UUID(value) for value in session.scalars(historical))
    if not ids:
        return None, ()
    balance = session.scalar(
        posted_lines_query(
            select(
                func.coalesce(
                    func.sum(
                        case(
                            (JournalLine.side == side, JournalLine.amount_irr),
                            else_=-JournalLine.amount_irr,
                        )
                    ),
                    0,
                )
            ),
            access,
            cutoff,
        ).where(JournalLine.account_id.in_(ids))
    )
    return balance, tuple(sorted(map(str, ids)))


def payroll_payable(session: Session, access: CompanyAccess, cutoff: date) -> Decimal:
    operation = JournalVersion.operation
    accrued, paid = session.execute(
        select(
            func.coalesce(
                func.sum(operation["amounts"]["net_irr"].astext.cast(Numeric)).filter(
                    Journal.payroll_slip_id.is_not(None)
                ),
                0,
            ),
            func.coalesce(func.sum(PayrollPayment.amount_irr), 0),
        )
        .select_from(Journal)
        .join(JournalVersion, current_revision_join())
        .outerjoin(
            PayrollPayment,
            and_(
                PayrollPayment.company_id == Journal.company_id,
                PayrollPayment.id == Journal.payroll_payment_id,
            ),
        )
        .where(
            Journal.company_id == access.company_id,
            Journal.posted_at.is_not(None),
            JournalVersion.document_date <= cutoff,
            Journal.payroll_slip_id.is_not(None) | Journal.payroll_payment_id.is_not(None),
        )
    ).one()
    return Decimal(int(accrued) - int(paid)) - loan_evidence.salary_offsets(
        session, access.company_id, through=cutoff,
    )


def _not_reversed(company, original, cutoff: date):
    reversal, revision = aliased(Journal), aliased(JournalVersion)
    return (
        ~select(reversal.id)
        .join(
            revision,
            and_(
                revision.company_id == reversal.company_id,
                revision.journal_id == reversal.id,
                revision.version == reversal.current_version,
            ),
        )
        .where(
            reversal.company_id == company,
            reversal.reverses_id == original,
            reversal.posted_at.is_not(None),
            revision.document_date <= cutoff,
        )
        .exists()
    )


def _check_stage(kind: str, cutoff: date):
    document, journal = aliased(TreasuryDocument), aliased(Journal)
    return (
        select(document.id)
        .join(
            journal,
            and_(
                journal.company_id == document.company_id,
                journal.treasury_document_id == document.id,
            ),
        )
        .where(
            document.company_id == TreasuryCheck.company_id,
            document.scope_id == TreasuryCheck.id,
            document.kind == kind,
            document.document_date <= cutoff,
            journal.posted_at.is_not(None),
            _not_reversed(journal.company_id, journal.id, cutoff),
        )
        .exists()
    )


def outstanding_checks(
    session: Session,
    access: CompanyAccess,
    cutoff: date,
) -> dict[str, tuple[Decimal, int]]:
    check, settlement, posting = TreasuryCheck, Settlement, SettlementPosting
    role = case(
        (check.direction == "payment", "notes_payable"),
        (_check_stage("check_presentment", cutoff), "notes_in_collection"),
        else_="notes_receivable",
    ).label("role")
    rows = session.execute(
        select(role, func.sum(check.amount_irr), func.count())
        .join(
            settlement,
            and_(
                settlement.company_id == check.company_id,
                settlement.treasury_check_id == check.id,
            ),
        )
        .join(
            posting,
            and_(
                posting.company_id == settlement.company_id,
                posting.settlement_id == settlement.id,
            ),
        )
        .where(
            check.company_id == access.company_id,
            settlement.settlement_date <= cutoff,
            _not_reversed(posting.company_id, posting.journal_id, cutoff),
            ~_check_stage("check_clearance", cutoff),
        )
        .group_by(role)
    )
    return {name: (amount, count) for name, amount, count in rows}

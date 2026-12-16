"""Reconcile posted invoice obligations and their reductions to trade control accounts."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import (
    String,
    Uuid,
    and_,
    case,
    cast,
    func,
    literal,
    null,
    select,
    union,
    union_all,
)
from sqlalchemy.orm import Session
from sqlalchemy.sql.selectable import CTE, Exists, Subquery

from didban.access.service import CompanyAccess
from didban.ledger.fiscal_carryforward import line_branch
from didban.ledger.journal_inputs import money
from didban.ledger.journal_references import require_branch
from didban.ledger.journals import allowed_revisions, current_revision_join
from didban.ledger.ledger_reports import posted_lines_query
from didban.persistence.currency_rate_models import FxInvoiceRevaluation
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.models import ChartAccount, ChartAccountRole
from didban.persistence.purchase_invoice_models import PurchaseInvoicePayable, PurchaseReturnPosting
from didban.persistence.sales_invoice_models import SalesInvoiceReceivable, SalesReturnPosting
from didban.persistence.settlement_models import (
    AdvanceApplication,
    OpeningInvoice,
    Settlement,
    SettlementAllocation,
    SettlementPosting,
)
from didban.persistence.stage2_models import SettlementAdjustment, TradeReturn
from didban.persistence.trade_document_models import TradeDocument
from didban.reconciliation.comparison import discrepancy_page
from didban.settlement.adjustment_evidence import WORKFLOW as ADJUSTMENT_WORKFLOW

Direction = Literal["receipt", "payment"]
CounterpartyStatus = Literal["matched", "differences", "no_activity", "missing_trade_account"]
CoverageLimit = Literal["branch_scope", "confidential_scope", "missing_trade_account"]


@dataclass(frozen=True)
class CounterpartyDifference:
    journal_id: uuid.UUID
    document_date: date
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID | None
    source_document_ids: tuple[uuid.UUID, ...]
    subledger_irr: str
    ledger_irr: str
    difference_irr: str


@dataclass(frozen=True)
class CounterpartyReconciliation:
    direction: Direction
    through_date: date
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID | None
    status: CounterpartyStatus
    coverage_limits: tuple[CoverageLimit, ...]
    subledger_irr: str
    ledger_irr: str | None
    difference_irr: str | None
    control_account_ids: tuple[uuid.UUID, ...]
    discrepancy_count: int
    differences: tuple[CounterpartyDifference, ...]
    policy_version: int = 1


def _posted_journals(access: CompanyAccess) -> CTE:
    return (
        select(
            Journal.id.label("journal_id"),
            Journal.reverses_id,
            Journal.purchase_invoice_id,
            Journal.sales_invoice_id,
            Journal.settlement_id,
            Journal.advance_application_id,
            JournalVersion.document_date,
            JournalVersion.branch_id,
            JournalVersion.operation,
        )
        .select_from(Journal)
        .join(JournalVersion, current_revision_join())
        .where(
            Journal.company_id == access.company_id,
            Journal.posted_at.is_not(None),
            *allowed_revisions(access),
        )
        .cte("visible_posted_journals")
    )


def _control_accounts(
    access: CompanyAccess, through_date: date, posted: CTE, is_receipt: bool
) -> tuple[CTE, Exists]:
    role = "receivable_trade" if is_receipt else "payable_trade"
    invoice_role = "receivable" if is_receipt else "payable"
    current = select(ChartAccountRole.account_id).where(
        ChartAccountRole.company_id == access.company_id, ChartAccountRole.role == role
    )
    journal = posted.c
    origin_id = journal.sales_invoice_id if is_receipt else journal.purchase_invoice_id
    mapping = journal.operation["account_mappings"]
    historical = select(
        case(
            (origin_id.is_not(None), mapping[invoice_role]["account_id"].as_string()),
            else_=mapping[role]["account_id"].as_string(),
        )
    ).where(
        journal.document_date <= through_date,
        origin_id.is_not(None) | journal.settlement_id.is_not(None),
    )
    previous = select(ChartAccount.id).where(
        ChartAccount.company_id == access.company_id,
        cast(ChartAccount.id, String).in_(historical),
    )
    return union(current, previous).cte("trade_control_accounts"), current.exists()


def _obligation_events(access: CompanyAccess, posted: CTE, is_receipt: bool) -> Subquery:
    if is_receipt:
        invoice, party = SalesInvoiceReceivable, SalesInvoiceReceivable.customer_id
        returned, credit = SalesReturnPosting, SalesReturnPosting.receivable_reduction_irr
        allocated_invoice = SettlementAllocation.sales_invoice_id
        applied_invoice = AdvanceApplication.sales_invoice_id
    else:
        invoice, party = PurchaseInvoicePayable, PurchaseInvoicePayable.supplier_id
        returned, credit = PurchaseReturnPosting, PurchaseReturnPosting.payable_reduction_irr
        allocated_invoice = SettlementAllocation.purchase_invoice_id
        applied_invoice = AdvanceApplication.purchase_invoice_id

    company = access.company_id
    recognized = (
        select(
            invoice.journal_id.label("journal_id"),
            TradeDocument.document_date.label("document_date"),
            TradeDocument.branch_id.label("branch_id"),
            party.label("counterparty_id"),
            invoice.invoice_id.label("source_document_id"),
            invoice.amount_irr.label("amount_irr"),
        )
        .join(
            TradeDocument,
            and_(TradeDocument.company_id == company, TradeDocument.id == invoice.invoice_id),
        )
        .where(invoice.company_id == company)
    )

    returns = (
        select(
            returned.journal_id,
            TradeReturn.document_date,
            TradeReturn.branch_id,
            TradeReturn.counterparty_id,
            TradeReturn.id,
            -credit,
        )
        .join(
            TradeReturn,
            and_(TradeReturn.company_id == company, TradeReturn.id == returned.return_id),
        )
        .where(returned.company_id == company, credit > 0)
    )

    allocation = SettlementAllocation
    applied = (
        select(
            SettlementPosting.journal_id.label("journal_id"),
            Settlement.settlement_date,
            Settlement.branch_id,
            Settlement.counterparty_id,
            Settlement.id.label("source_document_id"),
            (-allocation.amount_irr).label("amount_irr"),
        )
        .join(
            Settlement,
            and_(Settlement.company_id == company, Settlement.id == allocation.settlement_id),
        )
        .join(
            SettlementPosting,
            and_(
                SettlementPosting.company_id == company,
                SettlementPosting.settlement_id == Settlement.id,
            ),
        )
        .where(
            allocation.company_id == company,
            allocated_invoice.is_not(None)
            | (allocation.opening_invoice_id.is_not(None)
               & (Settlement.direction == ("receipt" if is_receipt else "payment"))),
        )
    )
    clearing = applied.cte("invoice_settlement_events")
    reversed_journal = posted.alias("settlement_reversal")
    reversal = reversed_journal.c
    restored = select(
        reversal.journal_id,
        reversal.document_date,
        reversal.branch_id,
        clearing.c.counterparty_id,
        clearing.c.source_document_id,
        -clearing.c.amount_irr,
    ).join_from(clearing, reversed_journal, reversal.reverses_id == clearing.c.journal_id)

    journal = posted.c
    advance = (
        select(
            journal.journal_id,
            AdvanceApplication.document_date,
            journal.branch_id,
            Settlement.counterparty_id,
            AdvanceApplication.id,
            -func.coalesce(AdvanceApplication.invoice_reduction_irr, AdvanceApplication.amount_irr),
        )
        .join_from(
            posted, AdvanceApplication, AdvanceApplication.id == journal.advance_application_id
        )
        .join(
            Settlement,
            and_(
                Settlement.company_id == company, Settlement.id == AdvanceApplication.settlement_id
            ),
        )
        .where(AdvanceApplication.company_id == company, applied_invoice.is_not(None))
    )
    extra = _additional_subledger_events(access, posted, is_receipt)
    return union_all(recognized, returns, select(clearing), restored, advance, *extra).subquery()


def _additional_subledger_events(access: CompanyAccess, posted: CTE, is_receipt: bool):
    direction = "receipt" if is_receipt else "payment"
    model = SalesInvoiceReceivable if is_receipt else PurchaseInvoicePayable
    party = model.customer_id if is_receipt else model.supplier_id
    opening, adjustment, revaluation = OpeningInvoice, SettlementAdjustment, FxInvoiceRevaluation
    journal = posted.c
    imported = select(
        opening.source_journal_id.label("journal_id"), opening.recognized_on.label("document_date"),
        opening.branch_id, opening.counterparty_id, opening.id.label("source_document_id"),
        opening.amount_irr,
    ).where(opening.company_id == access.company_id, opening.direction == direction)
    adjusted = select(
        journal.journal_id, journal.document_date, adjustment.branch_id, adjustment.counterparty_id,
        adjustment.id.label("source_document_id"), (-adjustment.amount_irr).label("amount_irr"),
    ).join_from(posted, adjustment, adjustment.journal_id == journal.journal_id).where(
        adjustment.company_id == access.company_id, adjustment.status == "posted",
        journal.operation["workflow"].as_string() == ADJUSTMENT_WORKFLOW,
        journal.operation["direction"].as_string() == direction,
        journal.operation["target_invoice_id"].as_string().is_not(None),
    )
    revalued = select(
        journal.journal_id, journal.document_date, journal.branch_id,
        party.label("counterparty_id"), revaluation.invoice_id.label("source_document_id"),
        (revaluation.after_irr - revaluation.before_irr).label("amount_irr"),
    ).join_from(posted, revaluation, revaluation.journal_id == journal.journal_id).join(
        model, and_(
            model.company_id == revaluation.company_id, model.invoice_id == revaluation.invoice_id,
        ),
    ).where(revaluation.company_id == access.company_id)
    revalued_opening = select(
        journal.journal_id, journal.document_date, journal.branch_id,
        opening.counterparty_id, opening.id.label("source_document_id"),
        (revaluation.after_irr - revaluation.before_irr).label("amount_irr"),
    ).join_from(posted, revaluation, revaluation.journal_id == journal.journal_id).join(
        opening, and_(
            opening.company_id == revaluation.company_id,
            opening.id == revaluation.opening_invoice_id,
        ),
    ).where(revaluation.company_id == access.company_id, opening.direction == direction)
    changes = union_all(
        imported, adjusted, revalued, revalued_opening,
    ).cte("opening_adjustment_and_fx_events")
    reversed_journal = posted.alias("subledger_change_reversals")
    reversal = reversed_journal.c
    reversed_changes = select(
        reversal.journal_id, reversal.document_date, reversal.branch_id,
        changes.c.counterparty_id, changes.c.source_document_id, -changes.c.amount_irr,
    ).join_from(changes, reversed_journal, reversal.reverses_id == changes.c.journal_id)
    return select(changes), reversed_changes


def _comparison(
    access: CompanyAccess, through_date: date, posted: CTE, accounts: CTE, is_receipt: bool
) -> Subquery:
    expected = _obligation_events(access, posted, is_receipt)
    event = expected.c
    zero = literal(0)
    subledger = (
        select(
            event.journal_id,
            event.document_date,
            event.branch_id,
            event.counterparty_id,
            event.source_document_id,
            event.amount_irr.label("subledger_irr"),
            zero.label("ledger_irr"),
        )
        .join_from(expected, posted, posted.c.journal_id == event.journal_id)
        .where(event.document_date <= through_date)
    )

    normal_side = "debit" if is_receipt else "credit"
    counterparty = case(
        (ChartAccount.detail1_type == "counterparty", JournalLine.detail1_id),
        (ChartAccount.detail2_type == "counterparty", JournalLine.detail2_id),
        else_=cast(null(), Uuid),
    )
    ledger = (
        posted_lines_query(
            select(
                Journal.id.label("journal_id"),
                JournalVersion.document_date,
                line_branch().label("branch_id"),
                counterparty.label("counterparty_id"),
                cast(null(), Uuid).label("source_document_id"),
                zero.label("subledger_irr"),
                case(
                    (JournalLine.side == normal_side, JournalLine.amount_irr),
                    else_=-JournalLine.amount_irr,
                ).label("ledger_irr"),
            ),
            access,
            through_date,
        )
        .join(
            ChartAccount,
            and_(
                ChartAccount.company_id == JournalLine.company_id,
                ChartAccount.id == JournalLine.account_id,
            ),
        )
        .where(JournalLine.account_id.in_(select(accounts.c.account_id)))
    )
    return union_all(subledger, ledger).subquery()


def counterparty_reconciliation(
    session: Session,
    access: CompanyAccess,
    *,
    direction: Direction,
    through_date: date,
    branch_id: uuid.UUID | None = None,
    counterparty_id: uuid.UUID | None = None,
    offset: int = 0,
    limit: int = 100,
) -> CounterpartyReconciliation:
    is_receipt = direction == "receipt"
    for module in (
        "reconciliation",
        "reports",
        "settlements",
        "counterparties",
        "sales" if is_receipt else "purchasing",
    ):
        access.require(module, "view")
    if branch_id is not None:
        require_branch(session, access, branch_id, allow_inactive=True)

    posted = _posted_journals(access)
    accounts, configured = _control_accounts(access, through_date, posted, is_receipt)
    event = _comparison(access, through_date, posted, accounts, is_receipt).c
    key = (event.document_date, event.branch_id, event.journal_id, event.counterparty_id)
    grouped = select(
        *key,
        func.array_agg(event.source_document_id.distinct())
        .filter(event.source_document_id.is_not(None))
        .label("source_document_ids"),
        func.sum(event.subledger_irr).label("subledger_irr"),
        func.sum(event.ledger_irr).label("ledger_irr"),
        func.sum(event.subledger_irr - event.ledger_irr).label("difference_irr"),
    ).group_by(*key)
    if branch_id is not None:
        grouped = grouped.where(event.branch_id == branch_id)
    if counterparty_id is not None:
        grouped = grouped.where(event.counterparty_id == counterparty_id)
    entries = grouped.cte("trade_reconciliation_entries")
    data = discrepancy_page(
        session,
        entries,
        accounts,
        configured,
        order_by=("document_date", "branch_id", "journal_id", "counterparty_id"),
        offset=offset,
        limit=limit,
    )
    summary = data[0]

    coverage: list[CoverageLimit] = []
    if access.branch_scope != "all":
        coverage.append("branch_scope")
    if not access.can("payroll", "view"):
        coverage.append("confidential_scope")
    if not summary["configured"]:
        coverage.append("missing_trade_account")
        status: CounterpartyStatus = "missing_trade_account"
    elif summary["discrepancy_count"]:
        status = "differences"
    else:
        status = "matched" if summary["entry_count"] else "no_activity"
    return CounterpartyReconciliation(
        direction=direction,
        through_date=through_date,
        branch_id=branch_id,
        counterparty_id=counterparty_id,
        status=status,
        coverage_limits=tuple(coverage),
        subledger_irr=money(summary["subledger_total"]),
        ledger_irr=money(summary["ledger_total"]) if summary["configured"] else None,
        difference_irr=money(summary["difference_total"]) if summary["configured"] else None,
        control_account_ids=tuple(sorted(summary["account_ids"] or ())),
        discrepancy_count=summary["discrepancy_count"] if summary["configured"] else 0,
        differences=tuple(
            CounterpartyDifference(
                journal_id=item["journal_id"],
                document_date=item["document_date"],
                branch_id=item["branch_id"],
                counterparty_id=item["counterparty_id"],
                source_document_ids=tuple(sorted(item["source_document_ids"] or ())),
                subledger_irr=money(item["subledger_irr"]),
                ledger_irr=money(item["ledger_irr"]),
                difference_irr=money(item["difference_irr"]),
            )
            for item in data
            if item["journal_id"] is not None
        ),
    )

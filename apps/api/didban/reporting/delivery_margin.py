"""Reconcile initial delivery margins and other booked sales effects to the ledger."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from typing import Literal

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import NotFoundError
from didban.ledger import ledger_reports, statement_rows
from didban.ledger.journal_inputs import digest, money
from didban.persistence.journal_models import Journal
from didban.persistence.models import Company
from didban.persistence.sales_dispatch_models import SalesDispatchLine
from didban.persistence.sales_invoice_models import SalesReturnPosting
from didban.persistence.settlement_models import AdvanceApplication
from didban.persistence.trade_models import TradeOrder, TradeOrderLine
from didban.reporting.operational import SALES_DISCOUNT_ACCOUNT_PREFIX
from didban.trade.delivery_obligations import billed_deliveries

MODULES = ("reports", "sales", "inventory", "journals")
AdjustmentKind = Literal["booked_discount", "sales_return", "late_purchase_cost", "other_ledger"]


@dataclass(frozen=True)
class AdvanceRateAdjustment:
    revenue_irr: str
    evidence_path: str


@dataclass(frozen=True)
class Delivery:
    item_id: uuid.UUID
    item_name: str
    unit: str
    quantity: str
    revenue_irr: str
    cost_irr: str
    dispatch_id: uuid.UUID
    dispatch_line_id: uuid.UUID
    order_id: uuid.UUID
    document_date: date
    journal_id: uuid.UUID
    journal_version: int
    journal_digest: str
    document_path: str
    cost_path: str
    kind: Literal["delivery"] = "delivery"
    customer_id: uuid.UUID | None = None
    customer_name: str | None = None
    sales_channel_id: uuid.UUID | None = None
    sales_channel_name: str | None = None
    advance_rate_adjustments: tuple[AdvanceRateAdjustment, ...] = ()


@dataclass(frozen=True)
class Return:
    item_id: uuid.UUID
    item_name: str
    customer_id: uuid.UUID | None
    customer_name: str | None
    sales_channel_id: uuid.UUID | None
    sales_channel_name: str | None
    return_id: uuid.UUID
    invoice_id: uuid.UUID
    invoice_line_id: uuid.UUID
    dispatch_line_id: uuid.UUID
    revenue_change_irr: str
    cost_change_irr: str
    evidence_path: str
    kind: Literal["sales_return"] = "sales_return"


@dataclass(frozen=True)
class Adjustment:
    kind: AdjustmentKind
    amount_irr: str
    document_date: date
    journal_id: uuid.UUID
    journal_version: int
    journal_digest: str
    evidence_path: str
    operation_path: str | None


@dataclass(frozen=True)
class Period:
    start_date: date
    end_date: date
    branch_id: uuid.UUID | None
    delivery_margin_irr: str | None
    booked_discount_irr: str | None
    sales_return_irr: str | None
    late_purchase_cost_irr: str | None
    other_ledger_irr: str | None
    ledger_margin_irr: str | None
    coverage_limits: tuple[str, ...]
    source_version: str


@dataclass(frozen=True)
class PeriodEvidence:
    period: Period
    deliveries: tuple[Delivery, ...]
    adjustments: tuple[Adjustment, ...]


def available(session: Session, access: CompanyAccess) -> bool:
    return all(access.can(module, "view") for module in MODULES) and _is_commercial(session, access)


def _is_commercial(session: Session, access: CompanyAccess) -> bool:
    return session.scalar(select(Company.profile).where(Company.id == access.company_id)) == (
        "commercial"
    )


def authorize(session: Session, access: CompanyAccess) -> None:
    for module in MODULES:
        access.require(module, "view")
    if not _is_commercial(session, access):
        raise NotFoundError("commercial delivery margin analysis not found")


def _deliveries(
    session: Session, access: CompanyAccess, entries: list[statement_rows.Entry]
) -> tuple[Delivery, ...]:
    journals = {
        entry.journal.sales_dispatch_id: entry
        for entry in entries
        if entry.journal.sales_dispatch_id is not None
    }
    if not journals:
        return ()
    line, order_line, order = SalesDispatchLine, TradeOrderLine, TradeOrder
    query = (
        select(line, order_line.item_name, order_line.unit, order)
        .join(
            order_line,
            and_(order_line.id == line.order_line_id, order_line.company_id == line.company_id),
        )
        .join(order, and_(order.id == line.order_id, order.company_id == line.company_id))
        .where(line.company_id == access.company_id, line.dispatch_id.in_(journals))
        .order_by(line.item_id, line.dispatch_id, line.dispatch_line_id)
    )
    if access.branch_scope != "all":
        query = query.where(order.branch_id.in_(access.branch_ids))
    base = f"/api/companies/{access.company_id}/trade/sale/orders"
    records = []
    channels_visible = access.can("dimensions", "view")
    customers_visible = access.can("counterparties", "view")
    adjustments = _advance_rate_adjustments(session, access, entries)
    for row, name, unit, source in session.execute(query):
        revision = journals[row.dispatch_id].revision
        document = f"{base}/{row.order_id}/documents/movement/{row.dispatch_id}"
        records.append(
            Delivery(
                row.item_id,
                name,
                unit,
                money(row.quantity),
                money(row.revenue_irr),
                money(row.cost_irr),
                row.dispatch_id,
                row.dispatch_line_id,
                row.order_id,
                revision.document_date,
                revision.journal_id,
                revision.version,
                revision.digest,
                document,
                f"{document}/posting",
                customer_id=source.counterparty_id if customers_visible else None,
                customer_name=source.counterparty_name if customers_visible else None,
                sales_channel_id=source.sales_channel_id if channels_visible else None,
                sales_channel_name=source.sales_channel_name if channels_visible else None,
                advance_rate_adjustments=tuple(adjustments.get(row.dispatch_line_id, ())),
            )
        )
    return tuple(records)


def _advance_rate_adjustments(
    session: Session, access: CompanyAccess, entries: list[statement_rows.Entry],
) -> dict[uuid.UUID, list[AdvanceRateAdjustment]]:
    revisions = {
        row.journal.id: row.revision for row in entries
        if row.journal.advance_application_id is not None
    }
    if not revisions:
        return {}
    application, billed = AdvanceApplication, billed_deliveries
    query = (
        select(billed.dispatch_line_id, Journal.id, application.amount_irr
               - application.invoice_reduction_irr)
        .join(application, and_(
            application.company_id == billed.company_id,
            application.sales_invoice_id == billed.invoice_id,
        ))
        .join(Journal, and_(
            Journal.company_id == application.company_id,
            Journal.advance_application_id == application.id,
        ))
        .where(
            application.company_id == access.company_id,
            application.delivery_journal_id.is_not(None),
            Journal.id.in_(revisions),
        )
        .order_by(Journal.id)
    )
    base = f"/api/companies/{access.company_id}/journals"
    adjustments = defaultdict(list)
    for line, journal, revenue in session.execute(query):
        adjustments[line].append(AdvanceRateAdjustment(
            money(revenue), f"{base}/{journal}/versions/{revisions[journal].version}",
        ))
    return adjustments


def _adjustments(
    access: CompanyAccess, entries: list[statement_rows.Entry], deliveries: tuple[Delivery, ...]
) -> tuple[tuple[Adjustment, ...], int, bool]:
    represented: dict[uuid.UUID, int] = defaultdict(int)
    for delivery in deliveries:
        represented[delivery.journal_id] += int(delivery.revenue_irr) - int(delivery.cost_irr)
    expected_delivery_journals = {
        entry.journal.id for entry in entries if entry.journal.sales_dispatch_id is not None
    }
    amounts: dict[tuple[uuid.UUID, AdjustmentKind], int] = defaultdict(int)
    revisions = {entry.journal.id: entry.revision for entry in entries}
    journals = {entry.journal.id: entry.journal for entry in entries}
    gross = 0
    for entry in entries:
        code = entry.line.account_code
        if not code.startswith(("6", "7")):
            continue
        if entry.journal.sales_return_id is not None and _return_exchange(entry):
            continue
        journal_id = entry.journal.id
        gross -= entry.debit
        kind: AdjustmentKind = "other_ledger"
        if entry.journal.sales_return_id is not None:
            kind = "sales_return"
        elif entry.journal.purchase_cost_id is not None:
            kind = "late_purchase_cost"
        elif entry.journal.sales_dispatch_id is None and code.startswith(
            SALES_DISCOUNT_ACCOUNT_PREFIX
        ):
            kind = "booked_discount"
        amounts[journal_id, kind] -= entry.debit
    for journal_id, value in represented.items():
        amounts[journal_id, "other_ledger"] -= value
    base = f"/api/companies/{access.company_id}"
    records = tuple(
        Adjustment(
            kind,
            str(value),
            revisions[id_].document_date,
            id_,
            revisions[id_].version,
            revisions[id_].digest,
            f"{base}/journals/{id_}/versions/{revisions[id_].version}",
            _operation_path(base, journals[id_]),
        )
        for (id_, kind), value in sorted(amounts.items())
        if value
    )
    return records, gross, bool(expected_delivery_journals - represented.keys())


def _return_exchange(entry: statement_rows.Entry) -> bool:
    operation = entry.revision.operation or {}
    accounts = operation.get("accounts", {})
    exchange = accounts.get("exchange_account_id")
    if exchange is not None:
        return str(entry.line.account_id) == exchange
    return (
        accounts.get("exchange_role_version") is not None
        and entry.line.side == "credit" and entry.line.account_code.startswith("6")
        and int(entry.line.amount_irr)
        == int(operation["original_sale_value_irr"]) - int(operation["receivable_reduction_irr"])
    )


def matched_returns(
    session: Session, access: CompanyAccess, adjustments: tuple[Adjustment, ...]
) -> tuple[Return, ...]:
    """Attribute only posted return movements whose exact gross effect reconciles."""
    amounts = {row.journal_id: row for row in adjustments if row.kind == "sales_return"}
    if not amounts:
        return ()
    returned, line, order_line, order = (
        SalesReturnPosting,
        SalesDispatchLine,
        TradeOrderLine,
        TradeOrder,
    )
    query = (
        select(returned, line.item_id, order_line.item_name, order)
        .join(
            line,
            and_(
                line.company_id == returned.company_id,
                line.dispatch_line_id == returned.dispatch_line_id,
            ),
        )
        .join(
            order_line,
            and_(order_line.id == line.order_line_id, order_line.company_id == line.company_id),
        )
        .join(order, and_(order.id == line.order_id, order.company_id == line.company_id))
        .where(returned.company_id == access.company_id, returned.journal_id.in_(amounts))
        .order_by(returned.return_id)
    )
    if access.branch_scope != "all":
        query = query.where(order.branch_id.in_(access.branch_ids))
    channels_visible = access.can("dimensions", "view")
    customers_visible = access.can("counterparties", "view")
    records = []
    for row, item_id, item_name, source in session.execute(query):
        revenue = -int(row.sale_value_irr)
        cost = -int(row.restored_cost_irr)
        evidence = amounts[row.journal_id]
        if revenue - cost == int(evidence.amount_irr):
            records.append(
                Return(
                    item_id,
                    item_name,
                    source.counterparty_id if customers_visible else None,
                    source.counterparty_name if customers_visible else None,
                    source.sales_channel_id if channels_visible else None,
                    source.sales_channel_name if channels_visible else None,
                    row.return_id,
                    row.invoice_id,
                    row.invoice_line_id,
                    row.dispatch_line_id,
                    str(revenue),
                    str(cost),
                    evidence.operation_path or evidence.evidence_path,
                )
            )
    return tuple(records)


def _operation_path(base: str, journal: Journal) -> str | None:
    if journal.purchase_cost_id is not None:
        return f"{base}/inventory/purchase-costs/{journal.purchase_cost_id}/impact"
    if journal.sales_return_id is not None:
        return f"{base}/stage2/sales-returns/{journal.sales_return_id}/posting"
    return None


def period(
    session: Session,
    access: CompanyAccess,
    filters: ledger_reports.Filters,
) -> PeriodEvidence:
    basis = ledger_reports.report_basis(session, access, filters, "view")
    limits: tuple[str, ...] = (
        *basis.coverage_reasons,
        "initial_delivery_cost_basis",
        "embedded_discounts_in_recorded_prices",
        "booked_discounts_account_60103",
    )
    if basis.branch_id is not None:
        limits += ("branch_filter",)
    covered = "missing_period" not in limits
    entries = statement_rows.entries(session, access, basis) if covered else []
    closing_ids = statement_rows.closing_ids_for(entries)
    activity = [
        row
        for row in entries
        if not row.before and not row.revision.is_opening and row.journal.id not in closing_ids
    ]
    deliveries = _deliveries(session, access, activity)
    adjustments, gross, missing_deliveries = _adjustments(access, activity, deliveries)
    if missing_deliveries:
        limits += ("some_delivery_evidence_unavailable",)
    amounts: dict[AdjustmentKind, int] = defaultdict(int)
    for row in adjustments:
        amounts[row.kind] += int(row.amount_irr)
    initial_margin = sum(int(row.revenue_irr) - int(row.cost_irr) for row in deliveries)
    revision_ids = sorted({(row.journal.id, row.revision.digest) for row in activity})
    version = digest(
        (
            access.company_id,
            basis.start_date,
            basis.end_date,
            basis.branch_id,
            basis.policy_version,
            basis.settings_version,
            limits,
            revision_ids,
            [asdict(row) for row in deliveries],
            [asdict(row) for row in adjustments],
        )
    )
    data = Period(
        basis.start_date,
        basis.end_date,
        basis.branch_id,
        str(initial_margin) if covered else None,
        str(amounts["booked_discount"]) if covered else None,
        str(amounts["sales_return"]) if covered else None,
        str(amounts["late_purchase_cost"]) if covered else None,
        str(amounts["other_ledger"]) if covered else None,
        str(gross) if covered else None,
        limits,
        version,
    )
    return PeriodEvidence(data, deliveries, adjustments)

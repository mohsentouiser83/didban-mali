"""Compare VAT policy to the commercial invoice's dated line basis."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import master_data
from didban.errors import InvalidInputError, NotFoundError
from didban.ledger import journals
from didban.ledger.journal_inputs import money
from didban.persistence.models import Company
from didban.persistence.tax_models import VatRuleVersion
from didban.persistence.trade_document_models import TradeDocument
from didban.persistence.trade_models import TradeOrder
from didban.tax import rates
from didban.trade import documents
from didban.trade.orders import OrderKind


@dataclass(frozen=True, slots=True)
class InvoiceSource:
    order: TradeOrder
    invoice: TradeDocument
    journal: journals.JournalRecord | None

    @property
    def posted(self) -> journals.JournalRecord | None:
        if self.journal is not None and self.journal.journal.posted_at is not None:
            return self.journal
        return None


@dataclass(frozen=True, slots=True)
class PreviewLine:
    line_id: uuid.UUID
    item_id: uuid.UUID
    basis_irr: Decimal
    rule: VatRuleVersion | None
    calculated_vat_irr: Decimal | None


@dataclass(frozen=True, slots=True)
class Preview:
    source: InvoiceSource
    lines: tuple[PreviewLine, ...]
    basis_irr: Decimal
    calculated_vat_irr: Decimal | None
    covered_vat_irr: Decimal
    fractional_rial: bool


def source(
    session: Session,
    access: CompanyAccess,
    direction: OrderKind,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
) -> InvoiceSource:
    access.require("journals", "view")
    company = session.get(Company, access.company_id)
    if company is None or company.profile != "commercial" or company.status != "active":
        raise NotFoundError("commercial invoice not found")
    order, invoice = documents.get_document(
        session,
        access,
        kind=direction,
        order_id=order_id,
        document_type="invoice",
        document_id=invoice_id,
    )
    if invoice.currency_code not in (None, "IRR") and not (
        direction == "purchase" and invoice.warehouse_id is None
    ):
        raise InvalidInputError(
            "the fiscal review supports domestic rial invoices", field_name="invoice_id"
        )
    detail = (
        journals.purchase_invoice_detail
        if direction == "purchase"
        else journals.sales_invoice_detail
    )
    current = detail(session, access, invoice.id)
    return InvoiceSource(order, invoice, current)


def preview(
    session: Session,
    access: CompanyAccess,
    direction: OrderKind,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
) -> Preview:
    access.require("tax", "view")
    invoice_source = source(session, access, direction, order_id, invoice_id)
    invoice = invoice_source.invoice
    lines = documents.document_lines(session, invoice)
    active = rates.applicable(
        session,
        access.company_id,
        {order_line.item_id for _, order_line in lines},
        direction,
        invoice.document_date,
    )
    reviewed = {}
    if invoice_source.journal is not None:
        reviewed = {
            entry["invoice_line_id"]: Decimal(entry["net_irr"])
            for entry in invoice_source.journal.revision.operation["lines"]
        }
    with localcontext(prec=65):
        result = []
        for line, order_line in lines:
            if line.unit_price_irr is None:
                raise InvalidInputError("invoice unit price is missing", field_name="invoice_id")
            rule = active.get(order_line.item_id)
            basis = reviewed.get(str(line.id), line.quantity * line.unit_price_irr)
            vat = basis * rule.rate_percent / 100 if rule is not None else None
            result.append(PreviewLine(line.id, order_line.item_id, basis, rule, vat))
        covered = [
            line.calculated_vat_irr for line in result if line.calculated_vat_irr is not None
        ]
        total = sum(covered, Decimal(0))
        return Preview(
            invoice_source,
            tuple(result),
            sum((line.basis_irr for line in result), Decimal(0)),
            total if len(covered) == len(result) else None,
            total,
            any(value != value.to_integral_value() for value in covered),
        )


@dataclass(frozen=True)
class PurchaseDraftVat:
    basis_irr: str
    calculated_vat_irr: str
    missing_rules: bool
    fractional_rial: bool


def preview_purchase_draft(
    session: Session,
    access: CompanyAccess,
    day: date,
    lines: tuple[documents.LineInput, ...],
) -> PurchaseDraftVat:
    access.require("purchasing", "create")
    access.require("tax", "view")
    item_ids = {line.order_line_id for line in lines}
    for item_id in sorted(item_ids):
        master_data.require_reference(
            session, access, record_id=item_id, kind="item", field_name="lines",
        )
    net = documents.rial_invoice_line_amounts(lines)
    active = rates.applicable(session, access.company_id, item_ids, "purchase", day)
    with localcontext(prec=65):
        basis = sum(net, Decimal(0))
        taxes = [
            amount * active[line.order_line_id].rate_percent / 100
            for line, amount in zip(lines, net, strict=True)
            if line.order_line_id in active
        ]
        return PurchaseDraftVat(
            basis_irr=money(basis),
            calculated_vat_irr=money(sum(taxes, Decimal(0))),
            missing_rules=active.keys() != item_ids,
            fractional_rial=any(amount != amount.to_integral_value() for amount in taxes),
        )

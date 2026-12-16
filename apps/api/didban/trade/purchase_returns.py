"""Approve a supplier return against its billed receipt and eligible FIFO stock."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.budgets import purchases
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory.costing import PURCHASE_VAT_SOURCE
from didban.inventory.ledger import (
    LayerConsumption,
    StockPosition,
    StockSource,
    lock_stock_items,
    plan_outbound,
    post_outbound,
)
from didban.inventory.reservations import unreserved_quantity
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, LineInput, digest, money, required_text
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import get_accounts, require_branch
from didban.ledger.receipt_evidence import posted_inventory_debits
from didban.persistence.inventory_ledger_models import InventoryLayerAdjustment
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.purchase_invoice_models import (
    PurchaseInvoiceAllocation,
    PurchaseInvoicePayable,
    PurchaseReturnPosting,
)
from didban.persistence.stage2_models import TradeReturn, TradeReturnLine
from didban.persistence.trade_document_models import TradeDocument, TradeDocumentLine
from didban.settlement.invoice_balances import has_later_settlement_effect, outstanding
from didban.settlement.service import lock_invoice
from didban.tax import invoice_vat
from didban.trade import documents, orders
from didban.trade.return_evidence import (
    counterparty_leg,
    original_leg,
    posted_revision,
    rounded_share,
)


@dataclass(frozen=True, slots=True)
class ReturnInput:
    invoice_id: uuid.UUID
    invoice_line_id: uuid.UUID
    receipt_line_id: uuid.UUID
    document_date: date
    quantity: str
    reference: str
    return_evidence: str


@dataclass(frozen=True, slots=True)
class ReturnRecord:
    source: TradeReturn
    line: TradeReturnLine
    journal: journals.JournalRecord | None


@dataclass(frozen=True, slots=True)
class _Plan:
    posting: PurchaseReturnPosting
    position: StockPosition
    consumed: LayerConsumption
    operation: dict[str, object]
    entries: tuple[LineInput, ...]


def _require_view(access: CompanyAccess) -> None:
    access.require("purchasing", "view")
    access.require("inventory", "view")
    access.require("journals", "view")


def _invoice(
    session: Session,
    access: CompanyAccess,
    invoice_id: uuid.UUID,
) -> tuple[PurchaseInvoicePayable, TradeDocument]:
    payable = session.get(PurchaseInvoicePayable, (access.company_id, invoice_id))
    if payable is None:
        raise NotFoundError("posted purchase invoice not found")
    _, invoice = documents.get_document(
        session,
        access,
        kind="purchase",
        order_id=payable.order_id,
        document_type="invoice",
        document_id=invoice_id,
    )
    if payable.currency_code not in (None, "IRR"):
        raise InvalidInputError("select a posted rial purchase invoice", field_name="invoice_id")
    return payable, invoice


def _allocation(
    session: Session,
    invoice: TradeDocument,
    invoice_line_id: uuid.UUID,
    receipt_line_id: uuid.UUID,
) -> tuple[PurchaseInvoiceAllocation, PurchaseReceiptLayer]:
    billed, receipt = PurchaseInvoiceAllocation, PurchaseReceiptLayer
    matched = session.execute(
        select(billed, receipt)
        .join(
            receipt,
            and_(
                receipt.company_id == billed.company_id,
                receipt.receipt_line_id == billed.receipt_line_id,
            ),
        )
        .where(
            billed.company_id == invoice.company_id,
            billed.invoice_id == invoice.id,
            billed.invoice_line_id == invoice_line_id,
            billed.receipt_line_id == receipt_line_id,
            receipt.warehouse_id == invoice.warehouse_id,
            receipt.order_id == invoice.order_id,
            receipt.branch_id.is_not_distinct_from(invoice.branch_id),
        )
    ).one_or_none()
    if matched is None:
        raise InvalidInputError(
            "select a receipt matched to the invoice line", field_name="receipt_line_id"
        )
    return tuple(matched)


def _scoped(
    session: Session,
    access: CompanyAccess,
    return_id: uuid.UUID,
) -> tuple[TradeReturn, TradeReturnLine]:
    row = session.scalar(
        select(TradeReturn).where(
            TradeReturn.company_id == access.company_id,
            TradeReturn.id == return_id,
            TradeReturn.source_purchase_invoice_id.is_not(None),
            TradeReturn.direction == "purchase",
        )
    )
    if row is None:
        raise NotFoundError("purchase return not found")
    _invoice(session, access, row.source_purchase_invoice_id)
    line = session.get(TradeReturnLine, (access.company_id, row.id, 1))
    if line is None:
        raise ConflictError("purchase return is missing its source line")
    return row, line


def get(session: Session, access: CompanyAccess, return_id: uuid.UUID) -> ReturnRecord:
    _require_view(access)
    row, line = _scoped(session, access, return_id)
    return ReturnRecord(row, line, journals.purchase_return_detail(session, access, row.id))


def create(
    session: Session,
    access: CompanyAccess,
    *,
    value: ReturnInput,
    request_key: str,
) -> ReturnRecord:
    access = orders.lock_current_membership(session, access)
    _require_view(access)
    access.require("purchasing", "create")
    access.require("inventory", "create")
    payable, invoice = _invoice(session, access, value.invoice_id)
    require_branch(session, access, invoice.branch_id, lock=True)
    quantity = orders.parse_decimal(value.quantity, "quantity", positive=True)
    reference = required_text(value.reference, "reference", maximum=120)
    evidence = required_text(value.return_evidence, "return_evidence", maximum=500)
    key = required_text(request_key, "idempotency_key", maximum=orders.MAX_REQUEST_KEY)
    request_digest = digest(
        (
            value.invoice_id,
            value.invoice_line_id,
            value.receipt_line_id,
            value.document_date,
            money(quantity),
            reference,
            evidence,
        )
    )
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {
            "key": f"didban.trade.purchase-return:{access.company_id}:{key}",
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
                "purchase return request is already in use", field_name="idempotency_key"
            )
        return get(session, access, previous.id)
    billed, receipt = _allocation(session, invoice, value.invoice_line_id, value.receipt_line_id)
    if value.document_date < max(invoice.document_date, receipt.document_date):
        raise InvalidInputError(
            "return cannot precede its receipt or invoice", field_name="document_date"
        )
    if quantity > billed.quantity:
        raise InvalidInputError(
            "return exceeds the billed receipt quantity", field_name="quantity"
        )
    invoice_line = session.get(TradeDocumentLine, billed.invoice_line_id)
    if invoice_line is None or invoice_line.unit_price_irr is None:
        raise ConflictError("original invoice price evidence is unavailable")
    row = TradeReturn(
        id=uuid.uuid4(),
        company_id=access.company_id,
        direction="purchase",
        document_date=value.document_date,
        warehouse_id=invoice.warehouse_id,
        branch_id=invoice.branch_id,
        counterparty_id=payable.supplier_id,
        source_purchase_invoice_id=invoice.id,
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
        item_id=receipt.item_id,
        source_line_id=value.invoice_line_id,
        receipt_line_id=value.receipt_line_id,
        stock_state="available",
        inspection_evidence=evidence,
        quantity=quantity,
        unit_price_irr=invoice_line.unit_price_irr,
    )
    session.add(line)
    record_audit(session, access, event="purchase_return.created", detail={"id": str(row.id)})
    session.flush()
    return ReturnRecord(row, line, None)


def _reject_later_invoice_effect(
    session: Session, row: TradeReturn, invoice_id: uuid.UUID
) -> None:
    later_return = (
        select(PurchaseReturnPosting.return_id)
        .join(
            TradeReturn,
            and_(
                TradeReturn.company_id == PurchaseReturnPosting.company_id,
                TradeReturn.id == PurchaseReturnPosting.return_id,
            ),
        )
        .where(
            PurchaseReturnPosting.company_id == row.company_id,
            PurchaseReturnPosting.invoice_id == invoice_id,
            TradeReturn.document_date > row.document_date,
        )
    )
    if has_later_settlement_effect(session, row.company_id, invoice_id, row.document_date) or (
        session.scalar(select(later_return.exists()))
    ):
        raise ConflictError(
            "the invoice has a later posted payment or return", field_name="document_date"
        )


def _fifo_issue(
    session: Session,
    row: TradeReturn,
    line: TradeReturnLine,
    receipt: PurchaseReceiptLayer,
    capitalized_vat_invoice: uuid.UUID | None,
) -> tuple[StockPosition, LayerConsumption]:
    source = session.get(TradeDocumentLine, receipt.receipt_line_id)
    if source is None:
        raise ConflictError("the original receipt line is unavailable")
    position = StockPosition(line.item_id, row.warehouse_id, row.branch_id, source.lot_id)
    if line.quantity > unreserved_quantity(session, row.company_id, position):
        raise InvalidInputError("return exceeds unreserved stock", field_name="quantity")
    (layers,) = plan_outbound(
        session,
        company_id=row.company_id,
        document_date=row.document_date,
        lines=((position, line.quantity),),
    )
    if len(layers) != 1 or (
        layers[0].source_kind != "purchase_receipt"
        or layers[0].source_line_id != receipt.receipt_line_id
        or layers[0].journal_id != receipt.journal_id
        or layers[0].moved
    ):
        raise InvalidInputError(
            "FIFO does not select the original receipt layer", field_name="receipt_line_id"
        )
    layer = layers[0]
    adjustment = InventoryLayerAdjustment
    unsupported = select(adjustment.id).where(
        adjustment.company_id == row.company_id, adjustment.layer_id == layer.layer_id,
    )
    if capitalized_vat_invoice is not None:
        unsupported = unsupported.where(~and_(
            adjustment.source_kind == PURCHASE_VAT_SOURCE,
            adjustment.source_document_id == capitalized_vat_invoice,
        ))
    if layer.landed_cost is not None or session.scalar(unsupported.limit(1)) is not None:
        raise InvalidInputError(
            "the original receipt layer has cost adjustments", field_name="receipt_line_id"
        )
    return position, layer


def _entries(
    session: Session,
    access: CompanyAccess,
    payable: PurchaseInvoicePayable,
    receipt: PurchaseReceiptLayer,
    posting: PurchaseReturnPosting,
    supplier_claim_account_id: uuid.UUID | None,
) -> tuple[tuple[LineInput, ...], dict[str, object]]:
    chart.lock_chart(session, access.company_id, for_posting=True)
    invoice_version = posted_revision(session, access.company_id, payable.journal_id)
    account_id = (
        (invoice_version.operation or {})
        .get("account_mappings", {})
        .get("payable", {})
        .get("account_id")
    )
    supplier_payable = original_leg(session, invoice_version, account_id, "credit")
    receipt_entry = posted_inventory_debits(
        session,
        access.company_id,
        {receipt.receipt_line_id},
        warehouse_id=receipt.warehouse_id,
        branch_id=receipt.branch_id,
    ).get(receipt.receipt_line_id)
    if receipt_entry is None:
        raise ConflictError("original inventory debit evidence is unavailable")
    inventory = LedgerLeg.from_line(receipt_entry)
    ids = {inventory.account_id, supplier_payable.account_id}
    if posting.supplier_claim_irr:
        if supplier_claim_account_id is None:
            raise InvalidInputError(
                "select the supplier claim account", field_name="supplier_claim_account_id"
            )
        ids.add(supplier_claim_account_id)
    accounts = get_accounts(session, access, ids)
    if accounts.keys() != ids or not all(account.is_active for account in accounts.values()):
        raise InvalidInputError(
            "a purchase return account is unavailable", field_name="account_mapping"
        )
    entries = supplier_payable.whole_rial_lines(int(posting.payable_reduction_irr), "debit")
    if posting.supplier_claim_irr:
        claim = accounts[supplier_claim_account_id]
        if (
            claim.level != "subsidiary"
            or claim.normal_balance != "debit"
            or not claim.code.startswith("1")
            or claim.id == inventory.account_id
            or "counterparty" not in (claim.detail1_type, claim.detail2_type)
        ):
            raise InvalidInputError(
                "select an asset account with a supplier detail",
                field_name="supplier_claim_account_id",
            )
        entries.extend(
            counterparty_leg(claim, payable.supplier_id).whole_rial_lines(
                int(posting.supplier_claim_irr),
                "debit",
            )
        )
    entries.extend(inventory.whole_rial_lines(int(posting.inventory_cost_irr), "credit"))
    entries.extend(invoice_vat.reversal_lines(
        session, invoice_version, posting.vat_irr, purchase=True, other_accounts=ids,
    ))
    return tuple(entries), {
        "invoice_digest": invoice_version.digest,
        "receipt_journal_id": str(receipt_entry.journal_id),
        "receipt_journal_version": receipt_entry.version,
        "receipt_debit_position": receipt_entry.position,
        "account_versions": {
            str(identity): account.version for identity, account in accounts.items()
        },
    }


def _plan(
    session: Session,
    access: CompanyAccess,
    row: TradeReturn,
    line: TradeReturnLine,
    supplier_claim_account_id: uuid.UUID | None,
) -> _Plan:
    payable, invoice = _invoice(session, access, row.source_purchase_invoice_id)
    documents.lock_order_documents(session, access.company_id, payable.order_id)
    session.refresh(row)
    if row.status != "draft":
        raise ConflictError("purchase return is already posted")
    lock_invoice(session, access.company_id, invoice.id)
    warehouse = documents.get_active_warehouse(session, access, row.warehouse_id)
    if warehouse.branch_id is not None and warehouse.branch_id != row.branch_id:
        raise ConflictError("the return warehouse branch changed", field_name="warehouse_id")
    require_branch(session, access, row.branch_id, lock=True)
    lock_stock_items(session, access.company_id, warehouse.id, (line.item_id,))
    _reject_later_invoice_effect(session, row, invoice.id)
    billed, receipt = _allocation(session, invoice, line.source_line_id, line.receipt_line_id)
    posted = PurchaseReturnPosting
    prior = session.scalar(
        select(func.coalesce(func.sum(posted.quantity), 0)).where(
            posted.company_id == access.company_id,
            posted.invoice_line_id == billed.invoice_line_id,
            posted.receipt_line_id == billed.receipt_line_id,
        )
    )
    if prior + line.quantity > billed.quantity:
        raise InvalidInputError(
            "return exceeds the remaining billed receipt quantity", field_name="quantity"
        )
    invoice_version = posted_revision(session, access.company_id, payable.journal_id)
    capitalized = invoice_vat.is_capitalized_line(
        (invoice_version.operation or {}).get("vat", {}), str(billed.invoice_line_id),
    )
    position, consumed = _fifo_issue(
        session, row, line, receipt, invoice.id if capitalized else None,
    )
    capitalized_tax = session.scalar(select(func.didban_returned_capitalized_vat(
        access.company_id, payable.journal_id, billed.invoice_line_id, receipt.receipt_line_id,
        billed.quantity, prior, line.quantity,
    ))) if capitalized else Decimal(0)
    credit = Decimal(rounded_share(billed.cleared_irr, billed.quantity, prior, line.quantity))
    credit += capitalized_tax
    if not credit or credit != consumed.value_irr:
        raise InvalidInputError(
            "the invoice credit differs from the returnable FIFO cost", field_name="quantity"
        )
    tax = 0 if capitalized else invoice_vat.returned_amount(
        session, invoice_version, billed.invoice_line_id, line.quantity, purchase=True,
    )
    gross = credit + tax
    applied = min(gross, max(Decimal(0), outstanding(session, payable)))
    posting = PurchaseReturnPosting(
        company_id=access.company_id,
        return_id=row.id,
        invoice_id=invoice.id,
        invoice_line_id=billed.invoice_line_id,
        receipt_line_id=receipt.receipt_line_id,
        original_layer_id=consumed.layer_id,
        quantity=line.quantity,
        payable_reduction_irr=applied,
        supplier_claim_irr=gross - applied,
        inventory_cost_irr=credit,
        vat_irr=Decimal(tax),
    )
    entries, evidence = _entries(
        session, access, payable, receipt, posting, supplier_claim_account_id
    )
    operation = {
        "return_id": str(row.id),
        "return_version": row.version,
        "invoice_id": str(invoice.id),
        "invoice_line_id": str(billed.invoice_line_id),
        "receipt_line_id": str(receipt.receipt_line_id),
        "layer_id": str(consumed.layer_id),
        "quantity": money(line.quantity),
        "return_evidence": line.inspection_evidence,
        "payable_reduction_irr": money(applied),
        "supplier_claim_irr": money(posting.supplier_claim_irr),
        "inventory_cost_irr": money(credit),
        **({
            "vat_irr": str(tax), "vat_account_id": invoice_version.operation["vat"]["account_id"],
        } if tax else {}),
        **({
            "vat_irr": money(capitalized_tax), "nonrecoverable_vat_irr": money(capitalized_tax),
        } if capitalized else {}),
        "supplier_claim_account_id": str(supplier_claim_account_id)
        if supplier_claim_account_id
        else None,
        "original_entries": evidence,
    }
    return _Plan(posting, position, consumed, operation, entries)


def prepare(
    session: Session,
    access: CompanyAccess,
    *,
    return_id: uuid.UUID,
    version: int | None,
    supplier_claim_account_id: uuid.UUID | None,
) -> ReturnRecord:
    access = orders.lock_current_membership(session, access)
    _require_view(access)
    access.require("purchasing", "create")
    access.require("inventory", "create")
    row, line = _scoped(session, access, return_id)
    plan = _plan(session, access, row, line, supplier_claim_account_id)
    journal = journals.prepare_purchase_return(
        session,
        access,
        return_id=return_id,
        expected_version=version,
        draft=DraftInput(
            row.document_date, row.branch_id, f"برگشت از خرید {row.reference}", plan.entries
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
    access.require("purchasing", "approve")
    access.require("inventory", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    row, line = _scoped(session, access, return_id)
    payable, _ = _invoice(session, access, row.source_purchase_invoice_id)
    documents.lock_order_documents(session, access.company_id, payable.order_id)
    session.refresh(row)
    draft = journals.purchase_return_detail(session, access, return_id)
    if draft is None:
        raise NotFoundError("purchase return journal draft not found")
    if draft.version != version or draft.digest != approved_digest:
        raise ConflictError("journal version changed", field_name="version")
    if draft.journal.posted_at is not None:
        return ReturnRecord(row, line, draft)
    order = orders.get_order(session, access, kind="purchase", order_id=payable.order_id)
    purchases.lock_order_scope(session, order)
    approved = draft.revision.operation or {}
    claim_account = approved.get("supplier_claim_account_id")
    try:
        plan = _plan(
            session, access, row, line, uuid.UUID(claim_account) if claim_account else None
        )
    except InvalidInputError as exc:
        raise ConflictError(
            "purchase return review evidence changed", field_name="version"
        ) from exc
    if approved != plan.operation:
        raise ConflictError("purchase return review evidence changed", field_name="version")
    journal = journals.post(
        session,
        access,
        journal_id=draft.id,
        version=version,
        approved_digest=approved_digest,
        purchase_return_id=row.id,
    )
    plan.posting.journal_id = journal.id
    session.add(plan.posting)
    session.flush()
    issued = post_outbound(
        session,
        company_id=access.company_id,
        kind="purchase_return",
        position=plan.position,
        source=StockSource(
            "purchase_return", row.id, row.id, row.document_date, journal.id, access.actor.user_id
        ),
        quantity=line.quantity,
    )
    if issued.consumptions != (plan.consumed,):
        raise ConflictError("purchase return FIFO evidence changed", field_name="version")
    row.status = "posted"
    row.version += 1
    row.posted_at = journal.journal.posted_at
    row.posted_by = access.actor.user_id
    session.flush()
    return ReturnRecord(row, line, journal)

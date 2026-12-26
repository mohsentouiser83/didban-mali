"""Approve a supplier return against its billed receipt and eligible FIFO stock."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext

from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.budgets import purchases
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.fx_rates import carrying
from didban.fx_rates import service as fx_rates
from didban.inventory import purchase_cost_reclassification, receipt_costs
from didban.inventory.costing import PURCHASE_RETURN_VAT_SOURCE, PURCHASE_VAT_SOURCE
from didban.inventory.ledger import (
    LayerConsumption,
    StockPosition,
    StockSource,
    plan_outbound,
    post_outbound,
)
from didban.inventory.reservations import unreserved_quantity
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, LineInput, digest, money, required_text
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import get_accounts, require_branch
from didban.ledger.landed_cost_evidence import posted_landed_cost_debits
from didban.ledger.receipt_evidence import layer_inventory_debits
from didban.persistence.inventory_ledger_models import InventoryCostLayer, InventoryLayerAdjustment
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.journal_models import JournalLine
from didban.persistence.models import ChartAccount, ChartAccountRole
from didban.persistence.purchase_invoice_models import (
    PurchaseInvoiceAllocation,
    PurchaseInvoicePayable,
    PurchaseReturnPosting,
)
from didban.persistence.stage2_models import TradeReturn, TradeReturnLine
from didban.persistence.trade_document_models import TradeDocument, TradeDocumentLine
from didban.settlement import foreign_credits
from didban.settlement.invoice_balances import has_later_settlement_effect, outstanding
from didban.settlement.service import invoice_balance, lock_invoice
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
    receipt_line_id: uuid.UUID | None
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
class LandedDisposition:
    expense_account_id: uuid.UUID | None = None
    claim_account_id: uuid.UUID | None = None
    claim_counterparty_id: uuid.UUID | None = None
    claim_irr: int = 0
    evidence: str = ""
    linked_freight_irr: int = 0
    linked_claim_irr: int = 0
    price_difference_account_id: uuid.UUID | None = None
    linked_vat_reallocation_irr: int | None = None
    linked_evidence: str = ""


_NO_LANDED_DISPOSITION = LandedDisposition()


@dataclass(frozen=True, slots=True)
class _Plan:
    posting: PurchaseReturnPosting
    position: StockPosition
    consumed: LayerConsumption
    operation: dict[str, object]
    entries: tuple[LineInput, ...]
    tax_costs: tuple[receipt_costs.LayerCost, ...]


def _require_view(access: CompanyAccess) -> None:
    access.require("purchase_returns", "view")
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
    if invoice.warehouse_id is not None:
        access.require("inventory", "view")
    if invoice.warehouse_id is not None and payable.currency_code not in (None, "IRR"):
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


def foreign_credit_balance(
    session: Session,
    access: CompanyAccess,
    return_id: uuid.UUID,
    day: date,
) -> foreign_credits.CreditBalance:
    _require_view(access)
    access.require("settlements", "view")
    row, _ = _scoped(session, access, return_id)
    posting = session.get(PurchaseReturnPosting, (access.company_id, row.id))
    if posting is None or posting.credit_original_amount is None or row.document_date > day:
        raise NotFoundError("foreign supplier claim not found for this date")
    return foreign_credits.balance(session, posting, day)


def get(session: Session, access: CompanyAccess, return_id: uuid.UUID) -> ReturnRecord:
    _require_view(access)
    row, line = _scoped(session, access, return_id)
    return ReturnRecord(row, line, journals.purchase_return_detail(session, access, row.id))


def list_for_invoice(
    session: Session,
    access: CompanyAccess,
    invoice_id: uuid.UUID,
) -> list[ReturnRecord]:
    _require_view(access)
    _invoice(session, access, invoice_id)
    ids = session.scalars(
        select(TradeReturn.id)
        .where(
            TradeReturn.company_id == access.company_id,
            TradeReturn.source_purchase_invoice_id == invoice_id,
            TradeReturn.direction == "purchase",
        )
        .order_by(TradeReturn.created_at, TradeReturn.id)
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
    access.require("purchase_returns", "create")
    payable, invoice = _invoice(session, access, value.invoice_id)
    if invoice.warehouse_id is not None:
        access.require("inventory", "create")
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
        if previous.request_digest != request_digest or previous.created_by != access.actor.user_id:
            raise ConflictError(
                "purchase return request is already in use", field_name="idempotency_key"
            )
        return get(session, access, previous.id)
    if invoice.warehouse_id is None:
        if value.receipt_line_id is not None:
            raise InvalidInputError("service return has no receipt", field_name="receipt_line_id")
        matched = next(
            (
                pair
                for pair in documents.document_lines(session, invoice)
                if pair[0].id == value.invoice_line_id
            ),
            None,
        )
        if matched is None:
            raise InvalidInputError(
                "select a line of this service invoice", field_name="invoice_line_id"
            )
        invoice_line, ordered = matched
        if ordered.asset_category_id:
            raise InvalidInputError(
                "asset purchases require an asset correction", field_name="invoice_line_id"
            )
        item_id = ordered.item_id
        billed_quantity = invoice_line.quantity
        earliest = invoice.document_date
    else:
        if value.receipt_line_id is None:
            raise InvalidInputError(
                "select a receipt matched to the invoice line", field_name="receipt_line_id"
            )
        billed, receipt = _allocation(
            session, invoice, value.invoice_line_id, value.receipt_line_id
        )
        invoice_line = session.get(TradeDocumentLine, billed.invoice_line_id)
        item_id = receipt.item_id
        billed_quantity = billed.quantity
        earliest = max(invoice.document_date, receipt.document_date)
    if value.document_date < earliest:
        raise InvalidInputError(
            "return cannot precede its receipt or invoice", field_name="document_date"
        )
    if quantity > billed_quantity:
        raise InvalidInputError("return exceeds the billed receipt quantity", field_name="quantity")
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
        item_id=item_id,
        source_line_id=value.invoice_line_id,
        receipt_line_id=value.receipt_line_id,
        stock_state="available" if invoice.warehouse_id is not None else None,
        inspection_evidence=evidence,
        quantity=quantity,
        unit_price_irr=invoice_line.unit_price_irr,
    )
    session.add(line)
    record_audit(session, access, event="purchase_return.created", detail={"id": str(row.id)})
    session.flush()
    return ReturnRecord(row, line, None)


def _reject_later_invoice_effect(session: Session, row: TradeReturn, invoice_id: uuid.UUID) -> None:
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
    ):
        raise InvalidInputError(
            "FIFO does not select the original receipt layer", field_name="receipt_line_id"
        )
    layer = layers[0]
    current = session.get(InventoryCostLayer, layer.layer_id)
    if layer.moved and (current is None or current.accounting_movement_id is None):
        raise InvalidInputError(
            "FIFO does not select the original receipt layer", field_name="receipt_line_id"
        )
    adjustment = InventoryLayerAdjustment
    unsupported = select(adjustment.id).where(
        adjustment.company_id == row.company_id,
        adjustment.layer_id == layer.layer_id,
        adjustment.source_kind.not_in(
            (
                PURCHASE_VAT_SOURCE,
                PURCHASE_RETURN_VAT_SOURCE,
                "purchase_linked_cost",
                "purchase_advance_application",
            )
        ),
        adjustment.adjustment_kind != "landed_cost",
    )
    if session.scalar(unsupported.limit(1)) is not None:
        raise InvalidInputError(
            "the original receipt layer has cost adjustments", field_name="receipt_line_id"
        )
    return position, layer


def _landed_account_ids(
    session: Session,
    access: CompanyAccess,
    posting: PurchaseReturnPosting,
    consumed: LayerConsumption,
    disposition: LandedDisposition,
    ids: set[uuid.UUID],
) -> JournalLine | None:
    landed = consumed.landed_cost
    landed_entry = None
    if landed is not None and landed.value_irr:
        landed_entry = posted_landed_cost_debits(
            session, access.company_id, {landed.adjustment_id}
        ).get(landed.adjustment_id)
        if landed_entry is None or landed_entry.journal_id != landed.journal_id:
            raise ConflictError("capitalized landed cost evidence unavailable")
        ids.add(landed_entry.account_id)
    if posting.landed_expense_irr or posting.linked_freight_expense_irr:
        if disposition.expense_account_id is None:
            raise InvalidInputError(
                "select an expense account for unrecoverable landed cost",
                field_name="landed_expense_account_id",
            )
        ids.add(disposition.expense_account_id)
    if posting.landed_claim_irr or posting.linked_freight_claim_irr:
        if disposition.claim_account_id is None or disposition.claim_counterparty_id is None:
            raise InvalidInputError(
                "select a claim account and counterparty", field_name="landed_claim_account_id"
            )
        ids.add(disposition.claim_account_id)
    return landed_entry


def _landed_disposition_entries(
    session: Session,
    access: CompanyAccess,
    posting: PurchaseReturnPosting,
    disposition: LandedDisposition,
    accounts: dict[uuid.UUID, ChartAccount],
    inventory: LedgerLeg,
    landed_entry: JournalLine | None,
    branch_id: uuid.UUID | None,
) -> list[LineInput]:
    entries: list[LineInput] = []
    if posting.landed_expense_irr or posting.linked_freight_expense_irr:
        expense = accounts[disposition.expense_account_id]
        if (
            expense.level != "subsidiary"
            or expense.normal_balance != "debit"
            or not expense.code.startswith(("7", "8"))
            or expense.detail1_required
            or expense.detail2_required
        ):
            raise InvalidInputError(
                "select an active landed cost expense account",
                field_name="landed_expense_account_id",
            )
        entries.extend(
            LedgerLeg(expense.id, None, None).whole_rial_lines(
                int(posting.landed_expense_irr + posting.linked_freight_expense_irr), "debit"
            )
        )
    if posting.landed_claim_irr or posting.linked_freight_claim_irr:
        claim = accounts[disposition.claim_account_id]
        if (
            claim.level != "subsidiary"
            or claim.normal_balance != "debit"
            or not claim.code.startswith("104")
            or "counterparty" not in (claim.detail1_type, claim.detail2_type)
            or claim.id in {inventory.account_id, landed_entry.account_id if landed_entry else None}
        ):
            raise InvalidInputError(
                "select an active separate receivable account", field_name="landed_claim_account_id"
            )
        master_data.require_reference(
            session,
            access,
            record_id=disposition.claim_counterparty_id,
            kind="counterparty",
            field_name="landed_claim_counterparty_id",
            branch_id=branch_id,
        )
        entries.extend(
            counterparty_leg(claim, disposition.claim_counterparty_id).whole_rial_lines(
                int(posting.landed_claim_irr + posting.linked_freight_claim_irr), "debit"
            )
        )
    return entries


def _entries(
    session: Session,
    access: CompanyAccess,
    payable: PurchaseInvoicePayable,
    receipt: PurchaseReceiptLayer,
    posting: PurchaseReturnPosting,
    supplier_claim_account_id: uuid.UUID | None,
    tax_costs: tuple[receipt_costs.LayerCost, ...],
    consumed: LayerConsumption,
    disposition: LandedDisposition,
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
    receipt_entry = layer_inventory_debits(
        session,
        access.company_id,
        {consumed.layer_id: receipt.receipt_line_id},
    ).get(consumed.layer_id)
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
    landed_entry = _landed_account_ids(session, access, posting, consumed, disposition, ids)
    if posting.price_difference_irr:
        if (
            disposition.price_difference_account_id is None
            or disposition.price_difference_account_id in ids
        ):
            raise InvalidInputError(
                "select a return cost difference account", field_name="price_difference_account_id"
            )
        ids.add(disposition.price_difference_account_id)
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
    landed_total = int(posting.landed_expense_irr + posting.landed_claim_irr)
    entries.extend(
        _landed_disposition_entries(
            session,
            access,
            posting,
            disposition,
            accounts,
            inventory,
            landed_entry,
            receipt.branch_id,
        )
    )
    if posting.price_difference_irr:
        difference = accounts[disposition.price_difference_account_id]
        if (
            difference.level != "subsidiary"
            or not difference.code.startswith(("6", "7", "8"))
            or difference.detail1_required
            or difference.detail2_required
        ):
            raise InvalidInputError(
                "select an income or expense account for the difference",
                field_name="price_difference_account_id",
            )
        amount = int(posting.price_difference_irr)
        entries.extend(
            LedgerLeg(difference.id, None, None).whole_rial_lines(
                abs(amount), "debit" if amount > 0 else "credit"
            )
        )
    stock_entries = receipt_costs.journal_lines(
        tax_costs,
        inventory_credit=(inventory, int(posting.inventory_cost_irr) - landed_total),
    )
    if landed_entry is not None:
        stock_entries += tuple(
            LedgerLeg.from_line(landed_entry).whole_rial_lines(landed_total, "credit")
        )
    stock_accounts = {inventory.account_id} | ({landed_entry.account_id} if landed_entry else set())
    if any(entry.account_id in ids - stock_accounts for entry in stock_entries):
        raise InvalidInputError("use separate purchase cost accounts", field_name="account_mapping")
    entries.extend(stock_entries)
    entries.extend(
        invoice_vat.reversal_lines(
            session,
            invoice_version,
            posting.vat_irr,
            purchase=True,
            other_accounts=ids | {entry.account_id for entry in stock_entries},
        )
    )
    return tuple(entries), {
        "invoice_digest": invoice_version.digest,
        "receipt_journal_id": str(receipt_entry.journal_id),
        "receipt_journal_version": receipt_entry.version,
        "receipt_debit_position": receipt_entry.position,
        "account_versions": {
            str(identity): account.version for identity, account in accounts.items()
        },
    }


def _adjustment_sources(session: Session, company: uuid.UUID, layer_id: uuid.UUID) -> set[str]:
    seen = set()
    sources = set()
    while layer_id is not None:
        if layer_id in seen:
            raise ConflictError("purchase return cost lineage is inconsistent")
        seen.add(layer_id)
        layer = session.get(InventoryCostLayer, layer_id)
        if layer is None or layer.company_id != company:
            raise ConflictError("purchase return cost lineage unavailable")
        sources.update(
            session.scalars(
                select(InventoryLayerAdjustment.source_kind).where(
                    InventoryLayerAdjustment.company_id == company,
                    InventoryLayerAdjustment.layer_id == layer_id,
                    InventoryLayerAdjustment.remaining_share_irr != 0,
                )
            )
        )
        layer_id = layer.origin_layer_id
    return sources


def _linked_disposition(
    session: Session,
    row: TradeReturn,
    consumed: LayerConsumption,
    residual: Decimal,
    disposition: LandedDisposition,
    capitalized: bool,
):
    sources = _adjustment_sources(session, row.company_id, consumed.layer_id)
    has_linked = bool(sources & {"purchase_linked_cost", "purchase_advance_application"})
    if not has_linked:
        if (
            any(
                (
                    disposition.linked_freight_irr,
                    disposition.linked_claim_irr,
                    disposition.price_difference_account_id,
                    disposition.linked_evidence,
                )
            )
            or disposition.linked_vat_reallocation_irr is not None
        ):
            raise InvalidInputError(
                "linked purchase adjustment evidence is unavailable", field_name="linked_evidence"
            )
        return residual, 0, 0, 0, {}
    proof = required_text(disposition.linked_evidence, "linked_evidence", maximum=500)
    if (
        capitalized or sources & {PURCHASE_VAT_SOURCE, PURCHASE_RETURN_VAT_SOURCE}
    ) and disposition.linked_vat_reallocation_irr is None:
        raise InvalidInputError(
            "review the VAT reallocation separately", field_name="linked_vat_reallocation_irr"
        )
    vat = Decimal(disposition.linked_vat_reallocation_irr or 0)
    if vat and not (capitalized or sources & {PURCHASE_VAT_SOURCE, PURCHASE_RETURN_VAT_SOURCE}):
        raise InvalidInputError(
            "VAT cost evidence unavailable", field_name="linked_vat_reallocation_irr"
        )
    freight, claim = disposition.linked_freight_irr, disposition.linked_claim_irr
    # Positive incidental charges survive a separate negative purchase price correction.
    # Bound their reviewed classification by the documented positive acquisition shares.
    positive_share = 0
    layer = session.get(InventoryCostLayer, consumed.layer_id)
    for charge in session.scalars(
        select(InventoryLayerAdjustment).where(
            InventoryLayerAdjustment.company_id == row.company_id,
            InventoryLayerAdjustment.layer_id == consumed.layer_id,
            InventoryLayerAdjustment.source_kind == "purchase_linked_cost",
            InventoryLayerAdjustment.remaining_share_irr > 0,
        )
    ):
        basis = charge.capitalized_quantity or layer.quantity
        positive_share += receipt_costs.apportioned(
            int(charge.remaining_share_irr), [consumed.quantity, basis - consumed.quantity]
        )[0]
    if not 0 <= claim <= freight <= max(0, residual - vat, positive_share):
        raise InvalidInputError(
            "freight and claim must match the positive reviewed carrying difference",
            field_name="linked_freight_irr",
        )
    difference = residual - vat - freight
    return (
        vat,
        freight - claim,
        claim,
        difference,
        {
            "linked_freight_irr": str(freight),
            "linked_claim_irr": str(claim),
            "linked_evidence": proof,
            "linked_vat_reallocation_irr": str(vat),
            "price_difference_irr": money(difference),
            "price_difference_account_id": str(disposition.price_difference_account_id)
            if disposition.price_difference_account_id
            else None,
        },
    )


def _plan(
    session: Session,
    access: CompanyAccess,
    row: TradeReturn,
    line: TradeReturnLine,
    supplier_claim_account_id: uuid.UUID | None,
    disposition: LandedDisposition = _NO_LANDED_DISPOSITION,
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
    billed, receipt = _allocation(session, invoice, line.source_line_id, line.receipt_line_id)
    receipt_costs.lock_receipt_stock(session, access.company_id, {receipt.receipt_line_id})
    _reject_later_invoice_effect(session, row, invoice.id)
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
        (invoice_version.operation or {}).get("vat", {}),
        str(billed.invoice_line_id),
    )
    position, consumed = _fifo_issue(session, row, line, receipt)
    capitalized_tax = (
        session.scalar(
            select(
                func.didban_returned_capitalized_vat(
                    access.company_id,
                    payable.journal_id,
                    billed.invoice_line_id,
                    receipt.receipt_line_id,
                    billed.quantity,
                    prior,
                    line.quantity,
                )
            )
        )
        if capitalized
        else Decimal(0)
    )
    net_credit = Decimal(rounded_share(billed.cleared_irr, billed.quantity, prior, line.quantity))
    credit = net_credit + capitalized_tax
    if not credit:
        raise InvalidInputError("the supplier credit must have a value", field_name="quantity")
    landed_total = consumed.landed_cost.value_irr if consumed.landed_cost else Decimal(0)
    claim = Decimal(disposition.claim_irr)
    if claim < 0 or claim > landed_total:
        raise InvalidInputError(
            "claim must not exceed the returned landed cost", field_name="landed_claim_irr"
        )
    landed_expense = landed_total - claim
    proof = (
        required_text(disposition.evidence, "landed_evidence", maximum=500) if landed_total else ""
    )
    residual = consumed.value_irr - landed_total - credit
    reallocation, linked_expense, linked_claim, difference, linked_evidence = _linked_disposition(
        session, row, consumed, residual, disposition, capitalized
    )
    costs = ()
    if reallocation:
        unadjusted = session.scalar(
            select(
                func.didban_purchase_return_base_fifo(
                    access.company_id,
                    consumed.layer_id,
                    line.quantity,
                )
            )
        )
        if unadjusted != net_credit and not (
            (consumed.moved or linked_evidence)
            and billed.cleared_irr * receipt.quantity == receipt.value_irr * billed.quantity
        ):
            raise InvalidInputError(
                "the invoice net credit differs from the returnable FIFO cost",
                field_name="quantity",
            )
        costs = receipt_costs.plan(
            session,
            access,
            day=row.document_date,
            branch_id=row.branch_id,
            shares={receipt.receipt_line_id: int(reallocation)},
            returned=receipt_costs.PendingPurchaseReturn(
                line.quantity, consumed.value_irr - landed_total, consumed.layer_id
            ),
            linked=True,
        )
    tax = (
        0
        if capitalized
        else invoice_vat.returned_amount(
            session,
            invoice_version,
            billed.invoice_line_id,
            line.quantity,
            purchase=True,
        )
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
        inventory_cost_irr=consumed.value_irr,
        vat_cost_reallocation_irr=reallocation,
        landed_expense_irr=landed_expense,
        landed_claim_irr=claim,
        linked_freight_expense_irr=linked_expense,
        linked_freight_claim_irr=linked_claim,
        price_difference_irr=difference,
        vat_irr=Decimal(tax),
    )
    entries, evidence = _entries(
        session,
        access,
        payable,
        receipt,
        posting,
        supplier_claim_account_id,
        costs,
        consumed,
        disposition,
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
        "inventory_cost_irr": money(consumed.value_irr),
        **linked_evidence,
        **(
            {
                "linked_freight_expense_irr": str(linked_expense),
                "linked_freight_claim_irr": str(linked_claim),
                "landed_expense_account_id": str(disposition.expense_account_id)
                if disposition.expense_account_id
                else None,
                "landed_claim_account_id": str(disposition.claim_account_id)
                if disposition.claim_account_id
                else None,
                "landed_claim_counterparty_id": str(disposition.claim_counterparty_id)
                if disposition.claim_counterparty_id
                else None,
            }
            if linked_evidence
            else {}
        ),
        **(
            {
                "landed_expense_irr": money(landed_expense),
                "landed_claim_irr": money(claim),
                "landed_evidence": proof,
                "landed_expense_account_id": str(disposition.expense_account_id)
                if disposition.expense_account_id
                else None,
                "landed_claim_account_id": str(disposition.claim_account_id)
                if disposition.claim_account_id
                else None,
                "landed_claim_counterparty_id": str(disposition.claim_counterparty_id)
                if disposition.claim_counterparty_id
                else None,
                "landed_adjustment_id": str(consumed.landed_cost.adjustment_id),
            }
            if landed_total
            else {}
        ),
        **(
            {
                "vat_cost_reallocation_irr": money(reallocation),
                "purchase_costs": [cost.evidence() for cost in costs],
            }
            if costs
            else {}
        ),
        **(
            {
                "vat_irr": str(tax),
                "vat_account_id": invoice_version.operation["vat"]["account_id"],
            }
            if tax
            else {}
        ),
        **(
            {
                "vat_irr": money(capitalized_tax),
                "nonrecoverable_vat_irr": money(capitalized_tax),
            }
            if capitalized
            else {}
        ),
        "supplier_claim_account_id": str(supplier_claim_account_id)
        if supplier_claim_account_id
        else None,
        "original_entries": evidence,
    }
    return _Plan(posting, position, consumed, operation, entries, costs)


@dataclass(frozen=True)
class ServiceCreditRate:
    effective_date: date
    version: int
    rate_irr: Decimal
    source: str


def _foreign_service_credit(
    session: Session,
    access: CompanyAccess,
    payable: PurchaseInvoicePayable,
    source: TradeDocumentLine,
    row: TradeReturn,
    quantity: Decimal,
    historical: Decimal,
    original_tax: Decimal,
    selected_rate: ServiceCreditRate | None,
) -> tuple[Decimal, Decimal, dict, dict]:
    latest = carrying.changes(session, access.company_id, {payable.invoice_id}, None).get(
        payable.invoice_id
    )
    if latest and latest.day >= row.document_date:
        raise ConflictError(
            "the return must follow the latest revaluation", field_name="document_date"
        )
    balance = invoice_balance(
        session, access, "payment", payable.invoice_id, as_of=row.document_date
    )
    if source.unit_price_currency is None or balance.open_original_amount is None:
        raise ConflictError("original foreign service invoice evidence is unavailable")
    with localcontext(prec=65):
        original = (source.unit_price_currency * quantity + original_tax).normalize()
        if (
            original <= 0
            or original != original.quantize(Decimal("1e-10"))
            or original * payable.carrying_rate_irr != historical
        ):
            raise InvalidInputError(
                "return does not convert exactly to invoice currency", field_name="quantity"
            )
        applied_original = min(original, Decimal(balance.open_original_amount))
        excess = original - applied_original
        carried_rate = latest.rate_irr if latest else payable.carrying_rate_irr
        reduction = applied_original * carried_rate
    rate, confirmation = None, None
    if excess:
        if selected_rate:
            rate = fx_rates.require_stored_rate(
                session,
                access.company_id,
                payable.currency_code,
                selected_rate.effective_date,
                selected_rate.version,
                rate_irr=selected_rate.rate_irr,
                source=selected_rate.source,
                target_date=row.document_date,
                field_name="credit_rate_version",
            )
            confirmation = fx_rates.rate_confirmation(
                session, rate, row.document_date, field_name="credit_rate_version"
            )
        else:
            rate = fx_rates.default_rate_on(
                session, access, payable.currency_code, row.document_date
            )
    with localcontext(prec=65):
        claim = excess * rate.rate_irr if rate else Decimal(0)
        difference = reduction + claim - historical
    if any(value != value.to_integral_value() for value in (reduction, claim, difference)):
        raise InvalidInputError(
            "return must convert the invoice reduction and credit to whole rials",
            field_name="quantity",
        )
    reduction, claim, difference = (
        value.to_integral_value() for value in (reduction, claim, difference)
    )
    columns = {
        "original_amount": original,
        "exchange_difference_irr": difference,
        **(
            {
                "credit_original_amount": excess,
                "credit_currency_code": rate.currency_code,
                "credit_rate_irr": rate.rate_irr,
                "credit_rate_date": rate.effective_date,
                "credit_rate_version": rate.version,
            }
            if rate
            else {}
        ),
    }
    evidence = {
        "currency_code": payable.currency_code,
        "original_amount": money(original),
        "vat_original_amount": money(original_tax),
        "carrying_rate_irr": money(carried_rate),
        "exchange_difference_irr": money(difference),
        **(
            {
                "credit_original_amount": money(excess),
                "credit_rate_irr": money(rate.rate_irr),
                "credit_rate_date": rate.effective_date.isoformat(),
                "credit_rate_version": rate.version,
                "credit_rate_source": rate.source,
                **fx_rates.confirmation_evidence(confirmation),
            }
            if rate
            else {}
        ),
    }
    return reduction, claim, columns, evidence


def _service_plan(  # noqa: PLR0912, PLR0915
    session: Session,
    access: CompanyAccess,
    row: TradeReturn,
    line: TradeReturnLine,
    supplier_claim_account_id: uuid.UUID | None,
    credit_rate: ServiceCreditRate | None = None,
) -> tuple[PurchaseReturnPosting, dict[str, object], tuple[LineInput, ...]]:
    payable, invoice = _invoice(session, access, row.source_purchase_invoice_id)
    documents.lock_order_documents(session, access.company_id, payable.order_id)
    session.refresh(row)
    if row.status != "draft":
        raise ConflictError("purchase return is already posted")
    if payable.currency_code is not None:
        carrying.lock_invoices_book(session, access.company_id)
    lock_invoice(session, access.company_id, invoice.id)
    require_branch(session, access, row.branch_id, lock=True)
    _reject_later_invoice_effect(session, row, invoice.id)
    source = session.get(TradeDocumentLine, line.source_line_id)
    if source is None or source.document_id != invoice.id or source.service_account_id is None:
        raise ConflictError("original service line evidence is unavailable")
    prior = session.scalar(
        select(func.coalesce(func.sum(PurchaseReturnPosting.quantity), 0)).where(
            PurchaseReturnPosting.company_id == access.company_id,
            PurchaseReturnPosting.invoice_line_id == source.id,
        )
    )
    if prior + line.quantity > source.quantity:
        raise InvalidInputError(
            "return exceeds the remaining invoiced service quantity", field_name="quantity"
        )
    with localcontext(prec=65):
        net = rounded_share(
            source.quantity * source.unit_price_irr, source.quantity, prior, line.quantity
        )
    if net <= 0:
        raise InvalidInputError("the supplier credit must have a value", field_name="quantity")
    original = posted_revision(session, access.company_id, payable.journal_id)
    op = original.operation or {}
    vat = op.get("vat", {})
    tax = invoice_vat.returned_amount(session, original, source.id, line.quantity, purchase=True)
    capitalized = invoice_vat.is_capitalized_line(vat, str(source.id))
    service_credit = net + (tax if capitalized else 0)
    tax_credit = 0 if capitalized else tax
    gross = Decimal(service_credit + tax_credit)
    applied = min(gross, max(Decimal(0), outstanding(session, payable)))
    claim_amount = gross - applied
    fx_columns, fx_evidence = {}, {}
    if payable.currency_code is not None:
        with localcontext(prec=65):
            line_tax = next(
                (Decimal(entry["amount_original"]) for entry in vat.get("lines", ())
                 if entry["invoice_line_id"] == str(source.id)), Decimal(0)
            )
            original_tax = line_tax * line.quantity / source.quantity
        applied, claim_amount, fx_columns, fx_evidence = _foreign_service_credit(
            session,
            access,
            payable,
            source,
            row,
            line.quantity,
            gross,
            original_tax,
            credit_rate,
        )
    chart.lock_chart(session, access.company_id, for_posting=True)
    service_leg = original_leg(session, original, str(source.service_account_id), "debit")
    payable_leg = original_leg(
        session,
        original,
        op.get("account_mappings", {}).get("payable", {}).get("account_id"),
        "credit",
    )
    account_ids = {service_leg.account_id, payable_leg.account_id}
    if claim_amount:
        if supplier_claim_account_id is None:
            raise InvalidInputError(
                "select the supplier claim account", field_name="supplier_claim_account_id"
            )
        account_ids.add(supplier_claim_account_id)
    accounts = get_accounts(session, access, account_ids)
    if accounts.keys() != account_ids or not all(
        account.is_active for account in accounts.values()
    ):
        raise InvalidInputError(
            "a purchase return account is unavailable", field_name="account_mapping"
        )
    entries = payable_leg.whole_rial_lines(int(applied), "debit")
    if claim_amount:
        claim = accounts[supplier_claim_account_id]
        if (
            claim.level != "subsidiary"
            or claim.normal_balance != "debit"
            or not claim.code.startswith("1")
            or claim.id in {service_leg.account_id, payable_leg.account_id}
            or "counterparty" not in (claim.detail1_type, claim.detail2_type)
        ):
            raise InvalidInputError(
                "select an asset account with a supplier detail",
                field_name="supplier_claim_account_id",
            )
        entries.extend(
            counterparty_leg(claim, payable.supplier_id).whole_rial_lines(
                int(claim_amount), "debit"
            )
        )
    entries.extend(service_leg.whole_rial_lines(service_credit, "credit"))
    entries.extend(
        invoice_vat.reversal_lines(
            session, original, Decimal(tax_credit), purchase=True, other_accounts=account_ids
        )
    )
    difference = fx_columns.get("exchange_difference_irr", Decimal(0))
    if difference:
        role = "fx_gain" if difference > 0 else "fx_loss"
        mapping = session.get(ChartAccountRole, (access.company_id, role), populate_existing=True)
        exchange = session.get(ChartAccount, mapping.account_id) if mapping else None
        if not exchange or not exchange.is_active or exchange.id in account_ids:
            raise InvalidInputError(
                "select an active separate exchange account", field_name="account_mapping"
            )
        entries.extend(
            LedgerLeg(exchange.id, None, None).whole_rial_lines(
                abs(int(difference)), "credit" if difference > 0 else "debit"
            )
        )
        fx_evidence.update(
            exchange_account_id=str(exchange.id), exchange_role_version=mapping.version
        )
    posting = PurchaseReturnPosting(
        company_id=access.company_id,
        return_id=row.id,
        invoice_id=invoice.id,
        invoice_line_id=source.id,
        receipt_line_id=None,
        original_layer_id=None,
        quantity=line.quantity,
        payable_reduction_irr=applied,
        supplier_claim_irr=claim_amount,
        inventory_cost_irr=Decimal(0),
        service_cost_irr=Decimal(service_credit),
        vat_irr=Decimal(tax_credit),
        **fx_columns,
    )
    operation = {
        "return_id": str(row.id),
        "return_version": row.version,
        "invoice_id": str(invoice.id),
        "invoice_line_id": str(source.id),
        "quantity": money(line.quantity),
        "return_evidence": line.inspection_evidence,
        "payable_reduction_irr": money(applied),
        "supplier_claim_irr": money(claim_amount),
        "service_cost_irr": str(service_credit),
        **fx_evidence,
        "service_account_id": str(service_leg.account_id),
        "supplier_claim_account_id": str(supplier_claim_account_id) if claim_amount else None,
        **(
            {"vat_irr": str(tax), "nonrecoverable_vat_irr": str(tax)} if tax and capitalized else {}
        ),
        **(
            {"vat_irr": str(tax), "vat_account_id": vat.get("account_id")}
            if tax and not capitalized
            else {}
        ),
        "original_entries": {
            "invoice_journal_id": str(original.journal_id),
            "invoice_version": original.version,
            "accounts": {str(account.id): account.version for account in accounts.values()},
        },
    }
    return posting, operation, tuple(entries)


def prepare(
    session: Session,
    access: CompanyAccess,
    *,
    return_id: uuid.UUID,
    version: int | None,
    supplier_claim_account_id: uuid.UUID | None,
    disposition: LandedDisposition = _NO_LANDED_DISPOSITION,
    credit_rate: ServiceCreditRate | None = None,
) -> ReturnRecord:
    access = orders.lock_current_membership(session, access)
    _require_view(access)
    access.require("purchase_returns", "create")
    row, line = _scoped(session, access, return_id)
    if row.warehouse_id is None:
        if disposition != _NO_LANDED_DISPOSITION:
            raise InvalidInputError("service returns have no stock cost disposition")
        _, operation, entries = _service_plan(
            session, access, row, line, supplier_claim_account_id, credit_rate
        )
        journal = journals.prepare_purchase_return(
            session,
            access,
            return_id=return_id,
            expected_version=version,
            draft=DraftInput(
                row.document_date, row.branch_id, f"برگشت خرید خدمات {row.reference}", entries
            ),
            operation=operation,
        )
        return ReturnRecord(row, line, journal)
    access.require("inventory", "create")
    plan = _plan(session, access, row, line, supplier_claim_account_id, disposition)
    related = purchase_cost_reclassification.prepare(
        session,
        access,
        "purchase_return",
        row.id,
        purchase_cost_reclassification.drafts(
            session, access, plan.tax_costs, row.branch_id, row.document_date
        ),
    )
    if related:
        plan.operation["linked_cost_journals"] = related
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


def _post_service_return(
    session: Session,
    access: CompanyAccess,
    row: TradeReturn,
    line: TradeReturnLine,
    draft: journals.JournalRecord,
    approved_digest: str,
    version: int,
) -> ReturnRecord:
    approved = draft.revision.operation or {}
    claim_id = approved.get("supplier_claim_account_id")
    credit_rate = (
        ServiceCreditRate(
            date.fromisoformat(approved["credit_rate_date"]),
            int(approved["credit_rate_version"]),
            Decimal(approved["credit_rate_irr"]),
            approved["credit_rate_source"],
        )
        if approved.get("credit_rate_version")
        else None
    )
    posting, operation, _ = _service_plan(
        session, access, row, line, uuid.UUID(claim_id) if claim_id else None, credit_rate
    )
    if approved != operation:
        raise ConflictError("purchase return review evidence changed", field_name="version")
    journal = journals.post(
        session,
        access,
        journal_id=draft.id,
        version=version,
        approved_digest=approved_digest,
        purchase_return_id=row.id,
    )
    posting.journal_id = journal.id
    session.add(posting)
    row.status = "posted"
    row.version += 1
    row.posted_at = journal.journal.posted_at
    row.posted_by = access.actor.user_id
    session.flush()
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
    access.require("purchase_returns", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    row, line = _scoped(session, access, return_id)
    if row.warehouse_id is not None:
        access.require("inventory", "approve")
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
    if row.warehouse_id is None:
        return _post_service_return(session, access, row, line, draft, approved_digest, version)
    order = orders.get_order(session, access, kind="purchase", order_id=payable.order_id)
    purchases.lock_order_scope(session, order)
    approved = draft.revision.operation or {}
    claim_account = approved.get("supplier_claim_account_id")

    def approved_id(key: str) -> uuid.UUID | None:
        value = approved.get(key)
        return uuid.UUID(value) if value else None

    disposition = LandedDisposition(
        approved_id("landed_expense_account_id"),
        approved_id("landed_claim_account_id"),
        approved_id("landed_claim_counterparty_id"),
        int(approved.get("landed_claim_irr", "0")),
        approved.get("landed_evidence", ""),
        int(approved.get("linked_freight_irr", "0")),
        int(approved.get("linked_claim_irr", "0")),
        approved_id("price_difference_account_id"),
        int(approved["linked_vat_reallocation_irr"])
        if "linked_vat_reallocation_irr" in approved
        else None,
        approved.get("linked_evidence", ""),
    )
    try:
        plan = _plan(
            session,
            access,
            row,
            line,
            uuid.UUID(claim_account) if claim_account else None,
            disposition,
        )
    except InvalidInputError as exc:
        raise ConflictError(
            "purchase return review evidence changed", field_name="version"
        ) from exc
    related = purchase_cost_reclassification.verify(
        session,
        access,
        "purchase_return",
        row.id,
        approved,
        purchase_cost_reclassification.drafts(
            session, access, plan.tax_costs, row.branch_id, row.document_date
        ),
    )
    if {
        key: value for key, value in approved.items() if key != "linked_cost_journals"
    } != plan.operation:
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
    purchase_cost_reclassification.post(session, access, row.id, related)
    if plan.tax_costs:
        receipt_costs.apply(
            session,
            access,
            PURCHASE_RETURN_VAT_SOURCE,
            row.id,
            journal.journal,
            row.document_date,
            plan.tax_costs,
        )
    row.status = "posted"
    row.version += 1
    row.posted_at = journal.journal.posted_at
    row.posted_by = access.actor.user_id
    session.flush()
    return ReturnRecord(row, line, journal)

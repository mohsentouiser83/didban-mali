"""Linked movement and invoice drafts with exact, bidirectional matches."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal, localcontext
from typing import Final, Literal

from sqlalchemy import Numeric, Select, and_, func, or_, select, text
from sqlalchemy.orm import InstrumentedAttribute, Session

from didban.access.permissions import TRADE_ORDER_MODULES
from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.fx_rates import service as fx_rates
from didban.inventory.ledger import current_profile
from didban.ledger.journal_inputs import digest, money, required_text
from didban.persistence.currency_rate_models import CurrencyRate
from didban.persistence.fixed_asset_models import FixedAsset
from didban.persistence.inventory_ledger_models import InventoryLot
from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import Company, IssuedDocumentNumber
from didban.persistence.purchase_invoice_models import (
    PurchaseInvoiceAllocation,
    PurchaseInvoicePayable,
    PurchaseReturnPosting,
)
from didban.persistence.sales_invoice_models import SalesInvoiceReceivable, SalesReturnPosting
from didban.persistence.stage2_models import TradeReturn
from didban.persistence.trade_document_models import (
    PurchaseInvoiceWithdrawal,
    TradeDocument,
    TradeDocumentLine,
    TradeDocumentMatch,
)
from didban.persistence.trade_models import TradeOrder, TradeOrderLine
from didban.trade import matching, orders
from didban.trade.delivery_obligations import billed_deliveries

DocumentType = Literal["movement", "invoice"]
DocumentStatus = Literal["draft", "posted", "withdrawn"]
MAX_MATCHES_PER_LINE: Final = 100
MAX_MATCHES_PER_DOCUMENT: Final = 1000
MAX_ASSET_UNITS: Final = 1000


@dataclass(frozen=True)
class MatchInput:
    document_line_id: uuid.UUID
    quantity: str


@dataclass(frozen=True)
class LineInput:
    order_line_id: uuid.UUID
    quantity: str
    unit_price_irr: str | None
    unit_price_currency: str | None = None
    matches: tuple[MatchInput, ...] = ()
    lot_id: uuid.UUID | None = None
    unit_discount: str | None = None
    asset_category_id: uuid.UUID | None = None


@dataclass(frozen=True)
class InvoiceCostInput:
    cost_date: date
    counterparty_id: uuid.UUID | None
    basis: Literal["value", "quantity", "weight"]
    amount_irr: str
    reference: str


@dataclass(frozen=True)
class DraftInput:
    document_date: date
    warehouse_id: uuid.UUID | None
    lines: tuple[LineInput, ...]
    currency_code: str | None = None
    rate_effective_date: date | None = None
    rate_version: int | None = None
    rate_irr: Decimal | None = None
    rate_source: str | None = None
    costs: tuple[InvoiceCostInput, ...] = ()


@dataclass(frozen=True)
class MatchRecord:
    document_id: uuid.UUID
    document_line_id: uuid.UUID
    quantity: str


@dataclass(frozen=True)
class LineRecord:
    id: uuid.UUID
    position: int
    order_line_id: uuid.UUID
    item_name: str
    unit: str
    quantity: str
    unit_price_irr: str | None
    unit_price_currency: str | None
    order_unit_price_irr: str
    matches: tuple[MatchRecord, ...]
    lot_id: uuid.UUID | None = None
    available_match_quantity: str | None = None
    unit_discount: str | None = None
    asset_category_id: uuid.UUID | None = None
    assets_registered: bool = False


@dataclass(frozen=True)
class DocumentRecord:
    id: uuid.UUID
    document_type: str
    document_date: date
    warehouse_id: uuid.UUID | None
    warehouse_name: str
    branch_id: uuid.UUID | None
    version: int
    status: DocumentStatus
    original_currency_amount: str | None
    currency_code: str | None
    rate_effective_date: date | None
    rate_version: int | None
    rate_irr: str | None
    rate_source: str | None
    created_at: datetime
    lines: tuple[LineRecord, ...]
    number: str | None = None


@dataclass(frozen=True)
class _PreparedLine:
    order_line_id: uuid.UUID
    quantity: Decimal
    unit_price_irr: Decimal | None
    unit_price_currency: Decimal | None
    matches: tuple[tuple[uuid.UUID, Decimal], ...]
    lot_id: uuid.UUID | None
    unit_discount: Decimal | None = None
    asset_category_id: uuid.UUID | None = None


def _branch_visible(access: CompanyAccess, branch_id: uuid.UUID | None) -> bool:
    return access.branch_scope == "all" or branch_id in access.branch_ids


def _order_for_documents(
    session: Session,
    access: CompanyAccess,
    *,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: DocumentType,
) -> TradeOrder:
    if document_type == "movement":
        access.require("inventory", "view")
    return orders.get_order(session, access, kind=kind, order_id=order_id)


def _match_columns(
    document_type: DocumentType,
) -> tuple[InstrumentedAttribute[uuid.UUID], InstrumentedAttribute[uuid.UUID]]:
    invoice = TradeDocumentMatch.invoice_line_id
    movement = TradeDocumentMatch.movement_line_id
    return (invoice, movement) if document_type == "invoice" else (movement, invoice)


def _visible_matches(
    session: Session,
    access: CompanyAccess,
    document_type: DocumentType,
    line_ids: list[uuid.UUID],
) -> dict[uuid.UUID, list[MatchRecord]]:
    if not line_ids or (document_type == "invoice" and not access.can("inventory", "view")):
        return {}
    source, target = _match_columns(document_type)
    query = (
        select(source, TradeDocument.id, target, TradeDocumentMatch.quantity)
        .select_from(TradeDocumentMatch)
        .join(
            TradeDocumentLine,
            and_(
                TradeDocumentLine.company_id == TradeDocumentMatch.company_id,
                TradeDocumentLine.id == target,
            ),
        )
        .join(
            TradeDocument,
            and_(
                TradeDocument.company_id == TradeDocumentLine.company_id,
                TradeDocument.id == TradeDocumentLine.document_id,
            ),
        )
        .where(TradeDocumentMatch.company_id == access.company_id, source.in_(line_ids))
        .order_by(source, target)
    )
    if access.branch_scope != "all":
        query = query.where(TradeDocument.branch_id.in_(access.branch_ids))
    records: dict[uuid.UUID, list[MatchRecord]] = defaultdict(list)
    for source_id, document_id, target_id, quantity in session.execute(query):
        records[source_id].append(MatchRecord(document_id, target_id, money(quantity)))
    return records


def _document_record(
    document: TradeDocument, lines: Sequence[LineRecord], *,
    status: DocumentStatus, number: str | None = None,
) -> DocumentRecord:
    return DocumentRecord(
        id=document.id,
        document_type=document.document_type,
        document_date=document.document_date,
        warehouse_id=document.warehouse_id,
        warehouse_name=document.warehouse_name,
        branch_id=document.branch_id,
        version=document.version,
        status=status,
        original_currency_amount=(
            money(document.original_currency_amount)
            if document.original_currency_amount is not None
            else None
        ),
        currency_code=document.currency_code,
        rate_effective_date=document.rate_effective_date,
        rate_version=document.rate_version,
        rate_irr=money(document.rate_irr) if document.rate_irr is not None else None,
        rate_source=document.rate_source,
        created_at=document.created_at,
        lines=tuple(lines),
        number=number,
    )


def _document_states(
    session: Session, access: CompanyAccess, document_type: DocumentType,
    document_ids: list[uuid.UUID],
) -> dict[uuid.UUID, tuple[DocumentStatus, str | None]]:
    if not document_ids:
        return {}
    sources = (
        (Journal.purchase_receipt_id, Journal.sales_dispatch_id)
        if document_type == "movement"
        else (Journal.purchase_invoice_id, Journal.sales_invoice_id)
    )
    posted_query = select(*sources, Journal.approval).where(
        Journal.company_id == access.company_id,
        or_(*(source.in_(document_ids) for source in sources)),
        Journal.posted_at.is_not(None),
    )
    posted = {
        source_id: (approval or {}).get("source_number")
        for first, second, approval in session.execute(posted_query)
        for source_id in (first, second)
        if source_id is not None
    }
    withdrawn = (
        set(
            session.scalars(
                select(PurchaseInvoiceWithdrawal.invoice_id).where(
                    PurchaseInvoiceWithdrawal.company_id == access.company_id,
                    PurchaseInvoiceWithdrawal.invoice_id.in_(document_ids),
                )
            )
        )
        if document_type == "invoice"
        else set()
    )
    return {
        key: (
            "withdrawn" if key in withdrawn else "posted" if key in posted else "draft",
            posted.get(key),
        )
        for key in document_ids
    }


def _load_records(
    session: Session,
    access: CompanyAccess,
    document_type: DocumentType,
    documents: Sequence[TradeDocument],
) -> list[DocumentRecord]:
    if not documents:
        return []
    document_ids = [document.id for document in documents]
    query = (
        select(TradeDocumentLine, TradeOrderLine)
        .join(
            TradeOrderLine,
            and_(
                TradeOrderLine.company_id == TradeDocumentLine.company_id,
                TradeOrderLine.id == TradeDocumentLine.order_line_id,
            ),
        )
        .where(
            TradeDocumentLine.company_id == access.company_id,
            TradeDocumentLine.document_id.in_(document_ids),
        )
        .order_by(TradeDocumentLine.document_id, TradeDocumentLine.position)
    )
    entries = session.execute(query).all()
    registered: set[uuid.UUID] = set()
    asset_lines = [line.id for line, item in entries if item.asset_category_id]
    if asset_lines and access.can("asset_register", "view"):
        registered = set(session.scalars(select(FixedAsset.purchase_line_id).where(
            FixedAsset.company_id == access.company_id,
            FixedAsset.purchase_line_id.in_(asset_lines),
        ).distinct()))
    matches = _visible_matches(session, access, document_type, [line.id for line, _ in entries])
    matched_ids = {match.document_id for values in matches.values() for match in values}
    withdrawn_matches = set(session.scalars(select(PurchaseInvoiceWithdrawal.invoice_id).where(
        PurchaseInvoiceWithdrawal.company_id == access.company_id,
        PurchaseInvoiceWithdrawal.invoice_id.in_(matched_ids),
    ))) if document_type == "movement" and matched_ids else set()
    by_document: dict[uuid.UUID, list[LineRecord]] = defaultdict(list)
    for line, order_line in entries:
        by_document[line.document_id].append(
            LineRecord(
                id=line.id,
                position=line.position,
                order_line_id=line.order_line_id,
                asset_category_id=order_line.asset_category_id,
                assets_registered=line.id in registered,
                item_name=order_line.item_name,
                unit=order_line.unit,
                quantity=money(line.quantity),
                unit_price_irr=money(line.unit_price_irr)
                if line.unit_price_irr is not None
                else None,
                unit_price_currency=money(line.unit_price_currency)
                if line.unit_price_currency is not None
                else None,
                order_unit_price_irr=money(order_line.unit_price_irr),
                unit_discount=money(line.unit_discount) if line.unit_discount is not None else None,
                matches=tuple(matches.get(line.id, ())),
                lot_id=line.lot_id,
                available_match_quantity=(
                    None if order_line.asset_category_id or (
                        document_type == "invoice" and not access.can("inventory", "view")
                    )
                    else money(max(Decimal(0), line.quantity - sum(
                        Decimal(match.quantity) for match in matches.get(line.id, ())
                        if match.document_id not in withdrawn_matches
                    )))
                ),
            )
        )
    states = _document_states(session, access, document_type, document_ids)
    return [
        _document_record(
            document,
            by_document[document.id],
            number=states[document.id][1],
            status=states[document.id][0],
        )
        for document in documents
    ]


def _scoped_documents(
    access: CompanyAccess, order_id: uuid.UUID, document_type: DocumentType
) -> Select[tuple[TradeDocument]]:
    query = select(TradeDocument).where(
        TradeDocument.company_id == access.company_id,
        TradeDocument.order_id == order_id,
        TradeDocument.document_type == document_type,
    )
    if access.branch_scope != "all":
        query = query.where(TradeDocument.branch_id.in_(access.branch_ids))
    return query


def list_documents(
    session: Session,
    access: CompanyAccess,
    *,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: DocumentType,
    limit: int | None,
    offset: int,
    warehouse_id: uuid.UUID | None,
) -> list[DocumentRecord]:
    _order_for_documents(session, access, kind=kind, order_id=order_id, document_type=document_type)
    scoped = _scoped_documents(access, order_id, document_type)
    if warehouse_id is not None:
        scoped = scoped.where(TradeDocument.warehouse_id == warehouse_id)
    query = (
        scoped.order_by(
            TradeDocument.document_date.desc(),
            TradeDocument.created_at.desc(),
            TradeDocument.id.desc(),
        )
        .offset(offset)
        .limit(limit)
    )
    return _load_records(session, access, document_type, session.scalars(query).all())


@dataclass(frozen=True)
class RegisterRow:
    id: uuid.UUID
    invoice_id: uuid.UUID
    order_id: uuid.UUID
    counterparty_name: str
    reference: str | None
    document_date: date
    status: str
    is_service: bool
    amount_irr: str | None
    currency_code: str | None = None
    original_amount: str | None = None
    number: str | None = None
    has_assets: bool = False


def _require_register_access(
    access: CompanyAccess, kind: orders.OrderKind, *, returns: bool, services: bool,
    assets_only: bool, exclude_assets: bool, return_sources: bool,
) -> None:
    access.require(TRADE_ORDER_MODULES[kind], "view")
    if return_sources and (returns or assets_only or exclude_assets):
        raise InvalidInputError("expected invoice sources", field_name="return_sources")
    if assets_only and exclude_assets:
        raise InvalidInputError("conflicting asset filters", field_name="assets_only")
    if assets_only:
        access.require("asset_register", "view")
        if kind != "purchase" or returns or services:
            raise InvalidInputError("expected purchase invoices", field_name="assets_only")
    if returns or return_sources:
        module = "purchase_returns" if kind == "purchase" else "sales_returns"
        access.require(module, "view")
        if kind == "sale" or (return_sources and not services):
            access.require("inventory", "view")
        access.require("journals", "view")
        if return_sources:
            access.require(module, "create")
            if not services:
                access.require("inventory", "create")


def _return_sources(query: Select, kind: orders.OrderKind, services: bool) -> Select:
    if kind == "sale":
        return query.where(
            Journal.posted_at.is_not(None),
            SalesInvoiceReceivable.invoice_id.is_not(None),
            select(billed_deliveries.invoice_line_id).where(
                billed_deliveries.company_id == TradeDocument.company_id,
                billed_deliveries.invoice_id == TradeDocument.id,
            ).exists(),
        )
    query = query.where(
        Journal.posted_at.is_not(None), PurchaseInvoicePayable.invoice_id.is_not(None)
    )
    if services:
        return query
    return query.where(
        or_(
            PurchaseInvoicePayable.currency_code.is_(None),
            PurchaseInvoicePayable.currency_code == "IRR",
        ),
        select(PurchaseInvoiceAllocation.invoice_line_id).where(
            PurchaseInvoiceAllocation.company_id == TradeDocument.company_id,
            PurchaseInvoiceAllocation.invoice_id == TradeDocument.id,
        ).exists(),
    )


def list_invoice_register(
    session: Session,
    access: CompanyAccess,
    *,
    kind: orders.OrderKind,
    returns: bool,
    services: bool,
    limit: int,
    offset: int,
    assets_only: bool = False,
    exclude_assets: bool = False,
    return_sources: bool = False,
) -> list[RegisterRow]:
    _require_register_access(
        access, kind, returns=returns, services=services, assets_only=assets_only,
        exclude_assets=exclude_assets, return_sources=return_sources,
    )
    invoice = PurchaseInvoicePayable if kind == "purchase" else SalesInvoiceReceivable
    order_scope = orders._scope_orders(access, kind).subquery()
    has_asset_lines = (
        select(TradeDocumentLine.id)
        .join(
            TradeOrderLine,
            and_(
                TradeOrderLine.company_id == TradeDocumentLine.company_id,
                TradeOrderLine.id == TradeDocumentLine.order_line_id,
            ),
        )
        .where(
            TradeDocumentLine.company_id == TradeDocument.company_id,
            TradeDocumentLine.document_id == TradeDocument.id,
            TradeOrderLine.asset_category_id.is_not(None),
        )
        .exists()
    )
    query = (
        select(
            TradeDocument,
            order_scope.c.counterparty_name,
            order_scope.c.is_service,
            has_asset_lines,
            func.coalesce(
                invoice.invoice_reference, JournalVersion.operation["invoice_reference"].astext
            ),
            invoice.amount_irr,
            func.coalesce(
                invoice.original_amount,
                JournalVersion.operation["payable_original_amount"].astext.cast(Numeric),
                TradeDocument.original_currency_amount,
            ),
        )
        .join(
            order_scope,
            and_(
                order_scope.c.company_id == TradeDocument.company_id,
                order_scope.c.id == TradeDocument.order_id,
            ),
        )
        .outerjoin(
            invoice,
            and_(
                invoice.company_id == TradeDocument.company_id,
                invoice.invoice_id == TradeDocument.id,
            ),
        )
        .outerjoin(
            Journal,
            and_(
                Journal.company_id == TradeDocument.company_id,
                (Journal.purchase_invoice_id if kind == "purchase" else Journal.sales_invoice_id)
                == TradeDocument.id,
            ),
        )
        .outerjoin(
            JournalVersion,
            and_(
                JournalVersion.company_id == Journal.company_id,
                JournalVersion.journal_id == Journal.id,
                JournalVersion.version == Journal.current_version,
            ),
        )
        .where(
            TradeDocument.company_id == access.company_id,
            TradeDocument.document_type == "invoice",
        )
    )
    if assets_only:
        query = query.where(has_asset_lines)
    elif exclude_assets:
        query = query.where(~has_asset_lines)
    if return_sources:
        query = _return_sources(query, kind, services)
    if not returns or kind == "sale":
        query = query.where(order_scope.c.is_service.is_(services))
    elif not access.can("inventory", "view"):
        query = query.where(order_scope.c.is_service.is_(True))
    if access.branch_scope != "all":
        query = query.where(TradeDocument.branch_id.in_(access.branch_ids))
    if returns:
        source = (
            TradeReturn.source_purchase_invoice_id
            if kind == "purchase"
            else TradeReturn.source_invoice_id
        )
        query = query.add_columns(TradeReturn).join(
            TradeReturn,
            and_(
                TradeReturn.company_id == TradeDocument.company_id,
                source == TradeDocument.id,
                TradeReturn.direction == kind,
            ),
        )
        returned_posting = PurchaseReturnPosting if kind == "purchase" else SalesReturnPosting
        amount = (
            PurchaseReturnPosting.payable_reduction_irr + PurchaseReturnPosting.supplier_claim_irr
            if kind == "purchase"
            else SalesReturnPosting.receivable_reduction_irr
            + SalesReturnPosting.customer_credit_irr
        )
        query = query.add_columns(amount, returned_posting.original_amount).outerjoin(
            returned_posting,
            and_(
                returned_posting.company_id == TradeReturn.company_id,
                returned_posting.return_id == TradeReturn.id,
            ),
        )
        if access.branch_scope != "all":
            query = query.where(TradeReturn.branch_id.in_(access.branch_ids))
        query = query.add_columns(IssuedDocumentNumber.number).outerjoin(
            IssuedDocumentNumber,
            and_(
                IssuedDocumentNumber.company_id == TradeReturn.company_id,
                IssuedDocumentNumber.document_type == (
                    "purchase_return" if kind == "purchase" else "sales_return"
                ),
                IssuedDocumentNumber.source_id == TradeReturn.id,
            ),
        )
        rows = session.execute(
            query.order_by(TradeReturn.document_date.desc(), TradeReturn.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return [
            RegisterRow(
                row.id,
                doc.id,
                doc.order_id,
                name,
                row.reference,
                row.document_date,
                row.status,
                service,
                money(return_amount) if return_amount is not None else None,
                doc.currency_code,
                money(return_original) if return_original is not None else None,
                number,
                has_assets,
            )
            for (
                doc, name, service, has_assets, _, _, _, row, return_amount, return_original, number
            ) in rows
        ]
    rows = session.execute(
        query.order_by(TradeDocument.document_date.desc(), TradeDocument.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    states = _document_states(session, access, "invoice", [doc.id for doc, *_ in rows])
    return [
        RegisterRow(
            doc.id,
            doc.id,
            doc.order_id,
            name,
            reference,
            doc.document_date,
            states[doc.id][0],
            service,
            money(amount) if amount is not None else None,
            doc.currency_code,
            money(original) if original is not None else None,
            states[doc.id][1],
            has_assets,
        )
        for doc, name, service, has_assets, reference, amount, original in rows
    ]


def get_document(
    session: Session,
    access: CompanyAccess,
    *,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: DocumentType,
    document_id: uuid.UUID,
) -> tuple[TradeOrder, TradeDocument]:
    order = _order_for_documents(
        session, access, kind=kind, order_id=order_id, document_type=document_type
    )
    query = _scoped_documents(access, order_id, document_type).where(
        TradeDocument.id == document_id
    )
    document = session.scalar(query)
    if document is None:
        raise NotFoundError("document not found")
    return order, document


def document_detail(
    session: Session,
    access: CompanyAccess,
    *,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: DocumentType,
    document_id: uuid.UUID,
) -> DocumentRecord:
    _, document = get_document(
        session,
        access,
        kind=kind,
        order_id=order_id,
        document_type=document_type,
        document_id=document_id,
    )
    return _load_records(session, access, document_type, [document])[0]


def document_lines(
    session: Session, document: TradeDocument
) -> list[tuple[TradeDocumentLine, TradeOrderLine]]:
    query = (
        select(TradeDocumentLine, TradeOrderLine)
        .join(
            TradeOrderLine,
            and_(
                TradeOrderLine.company_id == TradeDocumentLine.company_id,
                TradeOrderLine.order_id == TradeDocumentLine.order_id,
                TradeOrderLine.id == TradeDocumentLine.order_line_id,
            ),
        )
        .where(
            TradeDocumentLine.company_id == document.company_id,
            TradeDocumentLine.document_id == document.id,
        )
        .order_by(TradeDocumentLine.position)
    )
    return list(session.execute(query).tuples())


def _net_unit_price(
    gross: Decimal, discount: Decimal | None, path: str, *, foreign: bool = False,
) -> Decimal:
    net = gross - (discount or 0)
    if net < 0 or (foreign and net == 0):
        raise InvalidInputError(
            "unit discount exceeds the supported price", field_name=f"{path}.unit_discount"
        )
    return net


def _prepare_line(
    line: LineInput,
    index: int,
    document_type: DocumentType,
    *,
    currency_code: str | None,
    rate_irr: Decimal | None,
) -> _PreparedLine:
    path = f"lines.{index}"
    if len(line.matches) > MAX_MATCHES_PER_LINE:
        raise InvalidInputError("too many matches for this line", field_name=f"{path}.matches")
    quantity = orders.parse_decimal(line.quantity, f"{path}.quantity", positive=True)
    price_field = f"{path}.unit_price_irr"
    discount = (
        orders.parse_decimal(line.unit_discount, f"{path}.unit_discount")
        if line.unit_discount is not None else None
    ) or None
    if document_type == "invoice":
        if line.lot_id is not None:
            raise InvalidInputError("select lots on stock movements", field_name=f"{path}.lot_id")
        if currency_code is not None:
            if line.unit_price_currency is None or rate_irr is None:
                raise InvalidInputError(
                    "foreign invoice price and rate are required", field_name=price_field
                )
            price_currency = orders.parse_decimal(
                line.unit_price_currency, f"{path}.unit_price_currency", positive=True
            )
            price_currency = _net_unit_price(price_currency, discount, path, foreign=True)
            with localcontext() as context:
                context.prec = 65
                price = (price_currency * rate_irr).normalize()
                if price >= Decimal("1e18") or price != price.quantize(Decimal("1e-6")):
                    raise InvalidInputError(
                        "converted unit price exceeds the supported rial precision",
                        field_name=f"{path}.unit_price_currency",
                    )
        else:
            if line.unit_price_irr is None:
                raise InvalidInputError("invoice unit price is required", field_name=price_field)
            price = _net_unit_price(
                orders.parse_decimal(line.unit_price_irr, price_field), discount, path,
            )
            price_currency = None
    else:
        if line.unit_price_irr is not None or line.unit_price_currency is not None:
            raise InvalidInputError(
                "movement drafts cannot specify a unit price", field_name=price_field
            )
        price = None
        price_currency = None
    matches = tuple(
        (
            match.document_line_id,
            orders.parse_decimal(
                match.quantity, f"{path}.matches.{match_index}.quantity", positive=True
            ),
        )
        for match_index, match in enumerate(line.matches)
    )
    return _PreparedLine(
        line.order_line_id, quantity, price, price_currency, matches, line.lot_id, discount,
        line.asset_category_id,
    )


def _prepare_lines(draft: DraftInput, document_type: DocumentType) -> tuple[_PreparedLine, ...]:
    if not 1 <= len(draft.lines) <= orders.MAX_LINES:
        raise InvalidInputError(
            f"a draft requires 1 to {orders.MAX_LINES} lines", field_name="lines"
        )
    if sum(len(line.matches) for line in draft.lines) > MAX_MATCHES_PER_DOCUMENT:
        raise InvalidInputError("too many matches for this draft", field_name="lines")
    return tuple(
        _prepare_line(
            line,
            index,
            document_type,
            currency_code=draft.currency_code,
            rate_irr=draft.rate_irr,
        )
        for index, line in enumerate(draft.lines)
    )


def rial_invoice_line_amounts(lines: tuple[LineInput, ...]) -> tuple[Decimal, ...]:
    prepared = _prepare_lines(DraftInput(date.min, None, lines), "invoice")
    with localcontext(prec=65):
        return tuple(line.quantity * line.unit_price_irr for line in prepared)


def _validate_currency_rate(
    session: Session,
    access: CompanyAccess,
    draft: DraftInput,
    document_type: DocumentType,
    lines: Sequence[_PreparedLine],
) -> tuple[CurrencyRate | None, Decimal | None]:
    if draft.currency_code is None:
        if draft.rate_effective_date or draft.rate_version or draft.rate_irr or draft.rate_source:
            raise InvalidInputError(
                "currency rate fields require a foreign currency", field_name="currency_code"
            )
        return None, None
    if document_type != "invoice":
        raise InvalidInputError(
            "only invoices may use foreign currency", field_name="currency_code"
        )
    if not all((draft.rate_effective_date, draft.rate_version, draft.rate_irr, draft.rate_source)):
        raise InvalidInputError(
            "currency, rate date, version and source are required", field_name="rate_version"
        )
    rate = fx_rates.require_stored_rate(
        session,
        access.company_id,
        draft.currency_code.upper(),
        draft.rate_effective_date,
        draft.rate_version,
        rate_irr=draft.rate_irr,
        source=draft.rate_source,
        target_date=draft.document_date,
        field_name="rate_version",
    )
    with localcontext() as context:
        context.prec = 65
        original_total = sum(
            (line.quantity * (line.unit_price_currency or Decimal(0)) for line in lines),
            Decimal(0),
        )
        if original_total >= Decimal("1e20") or original_total != original_total.quantize(
            Decimal("1e-10")
        ):
            raise InvalidInputError(
                "original invoice amount exceeds its precision", field_name="lines"
            )
    return rate, original_total


def invoice_rate_evidence(session: Session, invoice: TradeDocument) -> dict[str, str]:
    if invoice.currency_code is None:
        return {}
    rate = fx_rates.require_stored_rate(
        session,
        invoice.company_id,
        invoice.currency_code,
        invoice.rate_effective_date,
        invoice.rate_version,
        rate_irr=invoice.rate_irr,
        source=invoice.rate_source,
        target_date=invoice.document_date,
        field_name="rate_version",
    )
    confirmation = fx_rates.rate_confirmation(
        session, rate, invoice.document_date, field_name="rate_version"
    )
    return {
        "currency_code": rate.currency_code,
        "rate_effective_date": rate.effective_date.isoformat(),
        "rate_version": str(rate.version),
        "rate_irr": money(rate.rate_irr),
        "rate_source": rate.source,
        "original_currency_amount": money(invoice.original_currency_amount),
        **fx_rates.confirmation_evidence(confirmation),
    }


def _request_digest(draft: DraftInput, lines: Sequence[_PreparedLine]) -> str:
    return digest(
        (
            draft.document_date,
            draft.warehouse_id,
            draft.currency_code,
            draft.rate_effective_date,
            draft.rate_version,
            money(draft.rate_irr) if draft.rate_irr is not None else None,
            [
                (
                    line.order_line_id,
                    money(line.quantity),
                    money(line.unit_price_irr) if line.unit_price_irr is not None else None,
                    money(line.unit_price_currency)
                    if line.unit_price_currency is not None
                    else None,
                    [(target, money(quantity)) for target, quantity in line.matches],
                )
                + ((line.lot_id,) if line.lot_id is not None else ())
                + ((line.asset_category_id,) if line.asset_category_id is not None else ())
                + (
                    (("unit_discount", money(line.unit_discount)),)
                    if line.unit_discount is not None else ()
                )
                for line in lines
            ],
        ) + ((draft.costs,) if draft.costs else ())
    )


def lock_order_documents(session: Session, company_id: uuid.UUID, order_id: uuid.UUID) -> None:
    """Serialize order links and receipt capacity across its documents."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:request, 0))"),
        {"request": f"didban.trade.documents:{company_id}:{order_id}"},
    )


def _prior_request(
    session: Session,
    access: CompanyAccess,
    *,
    order_id: uuid.UUID,
    document_type: DocumentType,
    key: str,
    request_digest: str,
) -> TradeDocument | None:
    lock_order_documents(session, access.company_id, order_id)
    saved = session.scalar(
        select(TradeDocument).where(
            TradeDocument.company_id == access.company_id,
            TradeDocument.order_id == order_id,
            TradeDocument.document_type == document_type,
            TradeDocument.request_key == key,
        )
    )
    if saved is not None:
        if not _branch_visible(access, saved.branch_id):
            raise NotFoundError("document not found")
        if saved.request_digest != request_digest or saved.created_by != access.actor.user_id:
            raise ConflictError("document request is already in use", field_name="idempotency_key")
    return saved


def get_active_warehouse(
    session: Session, access: CompanyAccess, warehouse_id: uuid.UUID
) -> MasterDataRecord:
    query = select(MasterDataRecord).where(
        MasterDataRecord.company_id == access.company_id,
        MasterDataRecord.id == warehouse_id,
        MasterDataRecord.kind == "warehouse",
        MasterDataRecord.is_active,
    )
    if access.branch_scope != "all":
        query = query.where(
            or_(
                MasterDataRecord.branch_id.is_(None),
                MasterDataRecord.branch_id.in_(access.branch_ids),
            )
        )
    warehouse = session.scalar(
        query.with_for_update(read=True).execution_options(populate_existing=True)
    )
    if warehouse is None:
        raise InvalidInputError("active warehouse not found", field_name="warehouse_id")
    return warehouse


def _validate_order_quantities(
    session: Session, order: TradeOrder, lines: Sequence[_PreparedLine], *,
    document_type: DocumentType,
) -> None:
    query = select(TradeOrderLine).where(
        TradeOrderLine.company_id == order.company_id,
        TradeOrderLine.order_id == order.id,
        TradeOrderLine.id.in_({line.order_line_id for line in lines}),
    )
    ordered = {row.id: row for row in session.scalars(query)}
    serial_items = (
        {item_id for item_id in {row.item_id for row in ordered.values()
                                 if not row.asset_category_id}
         if current_profile(session, order.company_id, item_id).tracks_serials}
        if document_type == "movement" else set()
    )
    serials: set[uuid.UUID] = set()
    requested: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    with localcontext() as context:
        context.prec = 28
        for index, line in enumerate(lines):
            source = ordered.get(line.order_line_id)
            if source is None:
                raise InvalidInputError(
                    "order line not found", field_name=f"lines.{index}.order_line_id"
                )
            if source.asset_category_id != line.asset_category_id or (
                source.asset_category_id and document_type != "invoice"
            ):
                raise InvalidInputError(
                    "asset purchases belong to their original invoice",
                    field_name=f"lines.{index}.order_line_id",
                )
            capacity, item_id = source.quantity, source.item_id
            if item_id in serial_items:
                _validate_serial_line(line, index, serials)
            if line.lot_id is not None:
                lot = session.get(InventoryLot, line.lot_id)
                if lot is None or lot.company_id != order.company_id or lot.item_id != item_id:
                    raise InvalidInputError(
                        "select a lot of this item", field_name=f"lines.{index}.lot_id"
                    )
            requested[line.order_line_id] += line.quantity
            if requested[line.order_line_id] > capacity:
                raise InvalidInputError(
                    "draft quantity exceeds order line quantity",
                    field_name=f"lines.{index}.quantity",
                )


def _validate_serial_line(line: _PreparedLine, index: int, serials: set[uuid.UUID]) -> None:
    if line.lot_id is None or line.lot_id in serials:
        raise InvalidInputError(
            "select a distinct serial number", field_name=f"lines.{index}.lot_id",
        )
    if line.quantity != 1:
        raise InvalidInputError(
            "record one unit per serial number", field_name=f"lines.{index}.quantity",
        )
    serials.add(line.lot_id)


def _match_targets(
    session: Session,
    access: CompanyAccess,
    document: TradeDocument,
    lines: Sequence[_PreparedLine],
) -> dict[uuid.UUID, matching.MatchTarget]:
    target_ids = {target for line in lines for target, _ in line.matches}
    if not target_ids:
        return {}
    query = (
        select(TradeDocumentLine)
        .join(
            TradeDocument,
            and_(
                TradeDocument.company_id == TradeDocumentLine.company_id,
                TradeDocument.id == TradeDocumentLine.document_id,
            ),
        )
        .where(
            TradeDocumentLine.company_id == access.company_id,
            TradeDocumentLine.order_id == document.order_id,
            TradeDocumentLine.warehouse_id == document.warehouse_id,
            TradeDocumentLine.document_type != document.document_type,
            TradeDocumentLine.id.in_(target_ids),
            ~select(PurchaseInvoiceWithdrawal.invoice_id)
            .where(
                PurchaseInvoiceWithdrawal.company_id == TradeDocument.company_id,
                PurchaseInvoiceWithdrawal.invoice_id == TradeDocument.id,
            )
            .exists(),
        )
    )
    if access.branch_scope != "all":
        query = query.where(TradeDocument.branch_id.in_(access.branch_ids))
    by_id = {line.id: line for line in session.scalars(query)}
    for index, line in enumerate(lines):
        for match_index, (target_id, _) in enumerate(line.matches):
            target = by_id.get(target_id)
            if target is None or target.order_line_id != line.order_line_id:
                raise InvalidInputError(
                    "matching document line not found",
                    field_name=f"lines.{index}.matches.{match_index}.document_line_id",
                )
    _, target_column = _match_columns(document.document_type)
    totals = session.execute(
        select(target_column, func.sum(TradeDocumentMatch.quantity))
        .where(
            TradeDocumentMatch.company_id == access.company_id,
            target_column.in_(target_ids),
            ~select(PurchaseInvoiceWithdrawal.invoice_id)
            .join(
                TradeDocumentLine,
                and_(
                    TradeDocumentLine.company_id == PurchaseInvoiceWithdrawal.company_id,
                    TradeDocumentLine.document_id == PurchaseInvoiceWithdrawal.invoice_id,
                ),
            )
            .where(
                TradeDocumentLine.company_id == TradeDocumentMatch.company_id,
                TradeDocumentLine.id == TradeDocumentMatch.invoice_line_id,
            )
            .exists(),
        )
        .group_by(target_column)
    )
    allocated = {target_id: total for target_id, total in totals}
    return {
        target_id: matching.MatchTarget(target.quantity, allocated.get(target_id, Decimal(0)))
        for target_id, target in by_id.items()
    }


def _save_document(
    session: Session,
    document: TradeDocument,
    document_type: DocumentType,
    lines: Sequence[_PreparedLine],
    service_accounts: Sequence[uuid.UUID] | None = None,
) -> None:
    session.add(document)
    session.flush()
    document_lines = [
        TradeDocumentLine(
            id=uuid.uuid4(),
            company_id=document.company_id,
            document_id=document.id,
            order_id=document.order_id,
            document_type=document.document_type,
            warehouse_id=None if line.asset_category_id else document.warehouse_id,
            order_line_id=line.order_line_id,
            service_account_id=service_accounts[position - 1] if service_accounts else None,
            lot_id=line.lot_id,
            position=position,
            quantity=line.quantity,
            unit_price_currency=line.unit_price_currency,
            unit_price_irr=line.unit_price_irr,
            unit_discount=line.unit_discount,
        )
        for position, line in enumerate(lines, start=1)
    ]
    session.add_all(document_lines)
    session.flush()
    for document_line, line in zip(document_lines, lines, strict=True):
        for target_id, quantity in line.matches:
            invoice, movement = (
                (document_line.id, target_id)
                if document_type == "invoice"
                else (target_id, document_line.id)
            )
            session.add(
                TradeDocumentMatch(
                    id=uuid.uuid4(),
                    company_id=document.company_id,
                    order_id=document.order_id,
                    warehouse_id=document.warehouse_id,
                    order_line_id=line.order_line_id,
                    invoice_line_id=invoice,
                    movement_line_id=movement,
                    quantity=quantity,
                    created_by=document.created_by,
                )
            )
    session.flush()


def _validated_document(
    session: Session,
    access: CompanyAccess,
    order: TradeOrder,
    document_type: DocumentType,
    draft: DraftInput,
    lines: Sequence[_PreparedLine],
    *,
    key: str,
    request_digest: str,
    rate: CurrencyRate | None,
    original_total: Decimal | None,
) -> TradeDocument:
    warehouse = (
        get_active_warehouse(session, access, draft.warehouse_id) if draft.warehouse_id else None
    )
    _validate_order_quantities(session, order, lines, document_type=document_type)
    document = TradeDocument(
        id=uuid.uuid4(),
        company_id=access.company_id,
        order_id=order.id,
        document_type=document_type,
        document_date=draft.document_date,
        warehouse_id=warehouse.id if warehouse else None,
        warehouse_name=warehouse.name if warehouse else "دارایی ثابت",
        branch_id=warehouse.branch_id if warehouse and warehouse.branch_id else order.branch_id,
        version=1,
        status="draft",
        request_key=key,
        request_digest=request_digest,
        created_by=access.actor.user_id,
        currency_code=rate.currency_code if rate is not None else None,
        rate_effective_date=rate.effective_date if rate is not None else None,
        rate_version=rate.version if rate is not None else None,
        rate_irr=rate.rate_irr if rate is not None else None,
        rate_source=rate.source if rate is not None else None,
        original_currency_amount=original_total,
    )
    targets = _match_targets(session, access, document, lines)
    matching.validate_match_capacity(((line.quantity, line.matches) for line in lines), targets)
    return document


@dataclass(frozen=True)
class InvoiceDraftReview:
    content_digest: str
    subtotal_irr: str
    duplicate_id: uuid.UUID | None


def review_invoice_draft(
    session: Session,
    access: CompanyAccess,
    *,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    draft: DraftInput,
) -> InvoiceDraftReview:
    """Check the same inputs as draft creation, without saving a business record."""
    order = orders.get_order(session, access, kind=kind, order_id=order_id)
    access.require(TRADE_ORDER_MODULES[kind], "create")
    access.require("warehouses", "view")
    lines = _prepare_lines(draft, "invoice")
    rate, original_total = _validate_currency_rate(session, access, draft, "invoice", lines)
    if any(line.matches for line in lines):
        access.require("inventory", "view")
    request_digest = _request_digest(draft, lines)
    withdrawn = (
        select(PurchaseInvoiceWithdrawal.invoice_id)
        .where(
            PurchaseInvoiceWithdrawal.company_id == access.company_id,
            PurchaseInvoiceWithdrawal.invoice_id == TradeDocument.id,
        )
        .exists()
    )
    duplicate_id = session.scalar(
        _scoped_documents(access, order_id, "invoice")
        .with_only_columns(TradeDocument.id)
        .where(TradeDocument.request_digest == request_digest, ~withdrawn)
        .order_by(TradeDocument.created_at, TradeDocument.id)
        .limit(1)
    )
    if duplicate_id is None:
        _validated_document(
            session,
            access,
            order,
            "invoice",
            draft,
            lines,
            key="review",
            request_digest=request_digest,
            rate=rate,
            original_total=original_total,
        )
    with localcontext() as context:
        context.prec = 65
        subtotal = sum(
            (
                line.quantity * line.unit_price_irr
                for line in lines
                if line.unit_price_irr is not None
            ),
            Decimal(0),
        )
    return InvoiceDraftReview(digest((order_id, request_digest)), money(subtotal), duplicate_id)


def create_draft(
    session: Session,
    access: CompanyAccess,
    *,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: DocumentType,
    request_key: str,
    draft: DraftInput,
) -> DocumentRecord:
    access = orders.lock_current_membership(session, access)
    order = _order_for_documents(
        session, access, kind=kind, order_id=order_id, document_type=document_type
    )
    if order.is_service:
        raise InvalidInputError("use the service purchase invoice workflow")
    if draft.costs:
        if kind != "purchase" or document_type != "invoice":
            raise InvalidInputError("costs require a goods purchase invoice", field_name="costs")
        access.require("inventory", "create")
    module = "inventory" if document_type == "movement" else TRADE_ORDER_MODULES[kind]
    access.require(module, "create")
    if draft.warehouse_id is not None:
        access.require("warehouses", "view")
    elif not all(line.asset_category_id for line in draft.lines):
        raise InvalidInputError("select a warehouse", field_name="warehouse_id")
    lines = _prepare_lines(draft, document_type)
    rate, original_total = _validate_currency_rate(session, access, draft, document_type, lines)
    if any(line.matches for line in lines):
        access.require("inventory", "view")
    key = required_text(request_key, "idempotency_key", maximum=orders.MAX_REQUEST_KEY)
    request_digest = _request_digest(draft, lines)
    saved = _prior_request(
        session,
        access,
        order_id=order.id,
        document_type=document_type,
        key=key,
        request_digest=request_digest,
    )
    if saved is not None:
        return _load_records(session, access, document_type, [saved])[0]
    document = _validated_document(
        session,
        access,
        order,
        document_type,
        draft,
        lines,
        key=key,
        request_digest=request_digest,
        rate=rate,
        original_total=original_total,
    )
    _save_document(session, document, document_type, lines)
    if draft.costs:
        from didban.inventory import purchase_costs  # noqa: PLC0415

        for index, cost in enumerate(draft.costs):
            try:
                purchase_costs.create(
                    session,
                    access,
                    values=purchase_costs.CostInput(
                        cost.cost_date, document.branch_id, cost.counterparty_id,
                        cost.basis, cost.amount_irr, cost.reference,
                        digest(("invoice-cost", document.id, index)), document.id,
                    ),
                )
            except InvalidInputError as exc:
                raise InvalidInputError(
                    str(exc),
                    field_name=f"costs.{index}.{exc.field_name}" if exc.field_name else "costs",
                ) from exc
    return _load_records(session, access, document_type, [document])[0]



def _validate_asset_purchase(
    session: Session, access: CompanyAccess, kind: orders.OrderKind, draft: DraftInput,
    prepared: Sequence[_PreparedLine],
) -> None:
    from didban.fixed_assets import register  # noqa: PLC0415

    profile = session.scalar(select(Company.profile).where(Company.id == access.company_id))
    if kind != "purchase" or profile != "commercial":
        raise InvalidInputError("asset categories require a purchase invoice", field_name="lines")
    access.require("asset_categories", "view")
    access.require("chart_of_accounts", "view")
    if draft.currency_code:
        raise InvalidInputError(
            "asset purchases require a rial invoice", field_name="currency_code"
        )
    if draft.costs:
        raise InvalidInputError("allocate stock costs separately", field_name="costs")
    count = 0
    for index, line in enumerate(prepared):
        if not line.asset_category_id:
            continue
        path = f"lines.{index}"
        count += int(line.quantity)
        if line.quantity != int(line.quantity) or count > MAX_ASSET_UNITS:
            raise InvalidInputError(
                "asset quantities must be whole, up to 1000 per invoice",
                field_name=f"{path}.quantity",
            )
        total = line.quantity * line.unit_price_irr
        if total < line.quantity or total != int(total):
            raise InvalidInputError(
                "asset cost must cover every unit in whole rials",
                field_name=f"{path}.unit_price_irr",
            )
        try:
            register.category(session, access, line.asset_category_id)
        except NotFoundError:
            raise InvalidInputError(
                "select a company asset category", field_name=f"{path}.asset_category_id"
            ) from None


def create_direct_invoice(
    session: Session,
    access: CompanyAccess,
    *,
    kind: orders.OrderKind,
    branch_id: uuid.UUID | None,
    counterparty_id: uuid.UUID,
    request_key: str,
    draft: DraftInput,
) -> tuple[uuid.UUID, DocumentRecord]:
    """Create the commercial order evidence and invoice together, before posting either."""
    access = orders.lock_current_membership(session, access)
    access.require(TRADE_ORDER_MODULES[kind], "create")
    access.require("counterparties", "view")
    access.require("items", "view")
    if kind != "purchase" and any(line.unit_discount is not None for line in draft.lines):
        raise InvalidInputError("unit discounts require a purchase invoice", field_name="lines")
    key = required_text(request_key, "idempotency_key", maximum=orders.MAX_REQUEST_KEY)
    prepared = _prepare_lines(draft, "invoice")
    if any(line.asset_category_id for line in draft.lines):
        _validate_asset_purchase(session, access, kind, draft, prepared)
    if any(not line.asset_category_id for line in draft.lines):
        access.require("warehouses", "view")
        if draft.warehouse_id is None:
            raise InvalidInputError("select a warehouse", field_name="warehouse_id")
        warehouse = get_active_warehouse(session, access, draft.warehouse_id)
        if warehouse.branch_id is not None and warehouse.branch_id != branch_id:
            raise InvalidInputError("select the warehouse branch", field_name="branch_id")
    elif draft.warehouse_id is not None or draft.costs:
        raise InvalidInputError("asset-only invoices have no warehouse", field_name="warehouse_id")
    for index, line in enumerate(draft.lines):
        if draft.currency_code is None and line.unit_price_currency is not None:
            raise InvalidInputError(
                "foreign price requires a currency", field_name=f"lines.{index}.unit_price_currency"
            )
        if draft.currency_code is not None and line.unit_price_irr is not None:
            raise InvalidInputError(
                "foreign price must be entered in its currency",
                field_name=f"lines.{index}.unit_price_irr",
            )
    _validate_currency_rate(session, access, draft, "invoice", prepared)
    order = orders.create_draft(
        session,
        access,
        kind=kind,
        request_key=digest(("direct-invoice", key)),
        draft=orders.OrderDraftInput(
            draft.document_date, branch_id, counterparty_id,
            tuple(
                orders.OrderLineInput(
                    line.order_line_id, money(line.quantity), money(line.unit_price_irr),
                    asset_category_id=line.asset_category_id,
                )
                for line in prepared
            ),
        ),
    )
    invoice = create_draft(
        session,
        access,
        kind=kind,
        order_id=order.summary.id,
        document_type="invoice",
        request_key=key,
        draft=replace(draft, lines=tuple(
            replace(line, order_line_id=ordered.id)
            for line, ordered in zip(draft.lines, order.lines, strict=True)
        )),
    )
    return order.summary.id, invoice

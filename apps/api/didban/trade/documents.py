"""Linked movement and invoice drafts with exact, bidirectional matches."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, localcontext
from typing import Final, Literal

from sqlalchemy import Select, and_, func, or_, select, text
from sqlalchemy.orm import InstrumentedAttribute, Session

from didban.access.permissions import TRADE_ORDER_MODULES
from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger.journal_inputs import digest, money, required_text
from didban.persistence.journal_models import Journal
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.trade_document_models import (
    TradeDocument,
    TradeDocumentLine,
    TradeDocumentMatch,
)
from didban.persistence.trade_models import TradeOrder, TradeOrderLine
from didban.trade import matching, orders

DocumentType = Literal["movement", "invoice"]
DocumentStatus = Literal["draft", "posted"]
MAX_MATCHES_PER_LINE: Final = 100
MAX_MATCHES_PER_DOCUMENT: Final = 1000


@dataclass(frozen=True)
class MatchInput:
    document_line_id: uuid.UUID
    quantity: str


@dataclass(frozen=True)
class LineInput:
    order_line_id: uuid.UUID
    quantity: str
    unit_price_irr: str | None
    matches: tuple[MatchInput, ...]


@dataclass(frozen=True)
class DraftInput:
    document_date: date
    warehouse_id: uuid.UUID
    lines: tuple[LineInput, ...]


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
    order_unit_price_irr: str
    matches: tuple[MatchRecord, ...]


@dataclass(frozen=True)
class DocumentRecord:
    id: uuid.UUID
    document_type: str
    document_date: date
    warehouse_id: uuid.UUID
    warehouse_name: str
    branch_id: uuid.UUID | None
    version: int
    status: DocumentStatus
    created_at: datetime
    lines: tuple[LineRecord, ...]


@dataclass(frozen=True)
class _PreparedLine:
    order_line_id: uuid.UUID
    quantity: Decimal
    unit_price_irr: Decimal | None
    matches: tuple[tuple[uuid.UUID, Decimal], ...]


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
    document: TradeDocument, lines: Sequence[LineRecord], *, posted: bool
) -> DocumentRecord:
    return DocumentRecord(
        id=document.id,
        document_type=document.document_type,
        document_date=document.document_date,
        warehouse_id=document.warehouse_id,
        warehouse_name=document.warehouse_name,
        branch_id=document.branch_id,
        version=document.version,
        status="posted" if posted else "draft",
        created_at=document.created_at,
        lines=tuple(lines),
    )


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
    matches = _visible_matches(session, access, document_type, [line.id for line, _ in entries])
    by_document: dict[uuid.UUID, list[LineRecord]] = defaultdict(list)
    for line, order_line in entries:
        by_document[line.document_id].append(
            LineRecord(
                id=line.id,
                position=line.position,
                order_line_id=line.order_line_id,
                item_name=order_line.item_name,
                unit=order_line.unit,
                quantity=money(line.quantity),
                unit_price_irr=money(line.unit_price_irr)
                if line.unit_price_irr is not None
                else None,
                order_unit_price_irr=money(order_line.unit_price_irr),
                matches=tuple(matches.get(line.id, ())),
            )
        )
    sources = (
        (Journal.purchase_receipt_id, Journal.sales_dispatch_id)
        if document_type == "movement"
        else (Journal.purchase_invoice_id, Journal.sales_invoice_id)
    )
    posted_query = select(*sources).where(
        Journal.company_id == access.company_id,
        or_(*(source.in_(document_ids) for source in sources)),
        Journal.posted_at.is_not(None),
    )
    posted = {
        source_id
        for row in session.execute(posted_query)
        for source_id in row
        if source_id is not None
    }
    return [
        _document_record(document, by_document[document.id], posted=document.id in posted)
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
    limit: int,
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


def _prepare_line(line: LineInput, index: int, document_type: DocumentType) -> _PreparedLine:
    path = f"lines.{index}"
    if len(line.matches) > MAX_MATCHES_PER_LINE:
        raise InvalidInputError("too many matches for this line", field_name=f"{path}.matches")
    quantity = orders.parse_decimal(line.quantity, f"{path}.quantity", positive=True)
    price_field = f"{path}.unit_price_irr"
    if document_type == "invoice":
        if line.unit_price_irr is None:
            raise InvalidInputError("invoice unit price is required", field_name=price_field)
        price = orders.parse_decimal(line.unit_price_irr, price_field)
    else:
        if line.unit_price_irr is not None:
            raise InvalidInputError(
                "movement drafts cannot specify a unit price", field_name=price_field
            )
        price = None
    matches = tuple(
        (
            match.document_line_id,
            orders.parse_decimal(
                match.quantity, f"{path}.matches.{match_index}.quantity", positive=True
            ),
        )
        for match_index, match in enumerate(line.matches)
    )
    return _PreparedLine(line.order_line_id, quantity, price, matches)


def _prepare_lines(draft: DraftInput, document_type: DocumentType) -> tuple[_PreparedLine, ...]:
    if not 1 <= len(draft.lines) <= orders.MAX_LINES:
        raise InvalidInputError(
            f"a draft requires 1 to {orders.MAX_LINES} lines", field_name="lines"
        )
    if sum(len(line.matches) for line in draft.lines) > MAX_MATCHES_PER_DOCUMENT:
        raise InvalidInputError("too many matches for this draft", field_name="lines")
    return tuple(
        _prepare_line(line, index, document_type) for index, line in enumerate(draft.lines)
    )


def _request_digest(draft: DraftInput, lines: Sequence[_PreparedLine]) -> str:
    return digest(
        (
            draft.document_date,
            draft.warehouse_id,
            [
                (
                    line.order_line_id,
                    money(line.quantity),
                    money(line.unit_price_irr) if line.unit_price_irr is not None else None,
                    [(target, money(quantity)) for target, quantity in line.matches],
                )
                for line in lines
            ],
        )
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
    session: Session, order: TradeOrder, lines: Sequence[_PreparedLine]
) -> None:
    query = select(TradeOrderLine.id, TradeOrderLine.quantity).where(
        TradeOrderLine.company_id == order.company_id,
        TradeOrderLine.order_id == order.id,
        TradeOrderLine.id.in_({line.order_line_id for line in lines}),
    )
    ordered = dict(session.execute(query).tuples().all())
    requested: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    with localcontext() as context:
        context.prec = 28
        for index, line in enumerate(lines):
            capacity = ordered.get(line.order_line_id)
            if capacity is None:
                raise InvalidInputError(
                    "order line not found", field_name=f"lines.{index}.order_line_id"
                )
            requested[line.order_line_id] += line.quantity
            if requested[line.order_line_id] > capacity:
                raise InvalidInputError(
                    "draft quantity exceeds order line quantity",
                    field_name=f"lines.{index}.quantity",
                )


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
        .where(TradeDocumentMatch.company_id == access.company_id, target_column.in_(target_ids))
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
            warehouse_id=document.warehouse_id,
            order_line_id=line.order_line_id,
            position=position,
            quantity=line.quantity,
            unit_price_irr=line.unit_price_irr,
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
    module = "inventory" if document_type == "movement" else TRADE_ORDER_MODULES[kind]
    access.require(module, "create")
    access.require("warehouses", "view")
    lines = _prepare_lines(draft, document_type)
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
    warehouse = get_active_warehouse(session, access, draft.warehouse_id)
    _validate_order_quantities(session, order, lines)
    document = TradeDocument(
        id=uuid.uuid4(),
        company_id=access.company_id,
        order_id=order.id,
        document_type=document_type,
        document_date=draft.document_date,
        warehouse_id=warehouse.id,
        warehouse_name=warehouse.name,
        branch_id=warehouse.branch_id if warehouse.branch_id is not None else order.branch_id,
        version=1,
        status="draft",
        request_key=key,
        request_digest=request_digest,
        created_by=access.actor.user_id,
    )
    targets = _match_targets(session, access, document, lines)
    matching.validate_match_capacity(((line.quantity, line.matches) for line in lines), targets)
    _save_document(session, document, document_type, lines)
    return _load_records(session, access, document_type, [document])[0]

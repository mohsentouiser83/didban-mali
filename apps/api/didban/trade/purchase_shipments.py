"""Purchase shipment and customs evidence kept against an approved order."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Final, Literal

from sqlalchemy import Select, and_, func, select, text
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess, record_audit
from didban.company import service as numbering
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger.journal_inputs import digest, required_text
from didban.persistence.inventory_ledger_models import (
    InventoryCostLayer,
    InventoryLayerConsumption,
    InventoryMovement,
)
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.trade_models import PurchaseShipment, PurchaseShipmentEvent, TradeOrder
from didban.trade import documents, orders

EventKind = Literal[
    "dispatched", "arrived", "customs_filed", "customs_cleared", "receipt_linked", "cancelled",
]
_PRIOR: Final = {
    "arrived": "dispatched",
    "customs_cleared": "customs_filed",
    "receipt_linked": "arrived",
}


@dataclass(frozen=True)
class ShipmentInput:
    reference: str
    carrier: str
    transport_reference: str
    opened_on: date
    evidence: str


@dataclass(frozen=True)
class EventInput:
    version: int
    kind: EventKind
    occurred_on: date
    reference: str
    evidence: str
    receipt_id: uuid.UUID | None = None


def _lock(session: Session, key: str) -> None:
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key})


def _shipments(order: TradeOrder) -> Select[tuple[PurchaseShipment]]:
    return select(PurchaseShipment).where(
        PurchaseShipment.company_id == order.company_id, PurchaseShipment.order_id == order.id,
    )


def _shipment(
    session: Session, order: TradeOrder, shipment_id: uuid.UUID, *, lock: bool = False,
) -> PurchaseShipment:
    query = _shipments(order).where(PurchaseShipment.id == shipment_id)
    if lock:
        query = query.with_for_update()
    shipment = session.scalar(query)
    if shipment is None:
        raise NotFoundError("purchase shipment not found")
    return shipment


def _events(
    session: Session, shipment: PurchaseShipment, *, include_receipts: bool,
) -> list[PurchaseShipmentEvent]:
    query = select(PurchaseShipmentEvent).where(
        PurchaseShipmentEvent.company_id == shipment.company_id,
        PurchaseShipmentEvent.order_id == shipment.order_id,
        PurchaseShipmentEvent.shipment_id == shipment.id,
    )
    if not include_receipts:
        query = query.where(PurchaseShipmentEvent.receipt_id.is_(None))
    return list(session.scalars(query.order_by(PurchaseShipmentEvent.version)))


def list_shipments(
    session: Session, access: CompanyAccess, order_id: uuid.UUID, *, limit: int, offset: int,
) -> list[PurchaseShipment]:
    order = orders.get_order(session, access, kind="purchase", order_id=order_id)
    query = _shipments(order).order_by(
        PurchaseShipment.opened_on.desc(), PurchaseShipment.created_at.desc(),
        PurchaseShipment.id.desc(),
    )
    return list(session.scalars(query.limit(limit).offset(offset)))


def detail(
    session: Session, access: CompanyAccess, order_id: uuid.UUID, shipment_id: uuid.UUID,
) -> tuple[PurchaseShipment, list[PurchaseShipmentEvent]]:
    order = orders.get_order(session, access, kind="purchase", order_id=order_id)
    shipment = _shipment(session, order, shipment_id)
    return shipment, _events(session, shipment, include_receipts=access.can("inventory", "view"))


def create(
    session: Session, access: CompanyAccess, order_id: uuid.UUID, *,
    request_key: str, values: ShipmentInput,
) -> PurchaseShipment:
    access = orders.lock_current_membership(session, access)
    access.require("purchase_shipments", "create")
    order = orders.get_order(session, access, kind="purchase", order_id=order_id)
    if orders.purchase_approval(session, order) is None:
        raise ConflictError("approve the purchase order before registering a shipment")
    if values.opened_on < order.order_date:
        raise InvalidInputError("shipment date precedes the order", field_name="opened_on")
    reference = required_text(values.reference, "reference", maximum=120)
    carrier = required_text(values.carrier, "carrier", maximum=200)
    transport = required_text(values.transport_reference, "transport_reference", maximum=120)
    evidence = required_text(values.evidence, "evidence", maximum=500)
    key = required_text(request_key, "idempotency_key", maximum=120)
    request_digest = digest((reference, carrier, transport, values.opened_on, evidence))
    _lock(session, f"didban.purchase.shipments:{order.company_id}:{order.id}")
    prior = session.scalar(_shipments(order).where(PurchaseShipment.request_key == key))
    if prior is not None:
        if prior.request_digest != request_digest or prior.created_by != access.actor.user_id:
            raise ConflictError("shipment request is already in use", field_name="idempotency_key")
        return prior
    if session.scalar(_shipments(order).where(PurchaseShipment.reference == reference)) is not None:
        raise ConflictError("shipment reference is already in use", field_name="reference")
    shipment = PurchaseShipment(
        id=uuid.uuid4(), company_id=order.company_id, order_id=order.id,
        reference=reference, carrier=carrier, transport_reference=transport,
        opened_on=values.opened_on, evidence=evidence, version=1,
        request_key=key, request_digest=request_digest, created_by=access.actor.user_id,
    )
    session.add(shipment)
    numbering.issue_document_number(
        session, access, "purchase_shipment", shipment.id, shipment.opened_on
    )
    session.flush()
    record_audit(session, access, event="purchase_shipment.created", detail={
        "order_id": str(order.id), "shipment_id": str(shipment.id),
    })
    return shipment


def _check_event(
    shipment: PurchaseShipment, prior: list[PurchaseShipmentEvent], values: EventInput,
) -> None:
    milestones = {event.kind: event.occurred_on for event in prior}
    if "cancelled" in milestones:
        raise ConflictError("the shipment is cancelled", field_name="kind")
    if values.kind != "receipt_linked" and values.kind in milestones:
        raise ConflictError("this shipment milestone is already recorded", field_name="kind")
    previous = _PRIOR.get(values.kind)
    if previous is not None and previous not in milestones:
        raise ConflictError(f"record the {previous} milestone first", field_name="kind")
    earliest = milestones.get(previous or "", shipment.opened_on)
    if values.kind == "cancelled":
        if {"arrived", "customs_cleared"} & milestones.keys():
            raise ConflictError("an arrived or cleared shipment cannot be cancelled",
                                field_name="kind")
        earliest = max(milestones.values(), default=shipment.opened_on)
    if values.occurred_on < earliest:
        raise InvalidInputError(
            "event date precedes its supporting milestone", field_name="occurred_on",
        )


def _require_receipt(
    session: Session,
    access: CompanyAccess,
    order: TradeOrder,
    receipt_id: uuid.UUID,
    on: date,
) -> None:
    _, receipt = documents.get_document(
        session,
        access,
        kind="purchase",
        order_id=order.id,
        document_type="movement",
        document_id=receipt_id,
    )
    _lock(session, f"didban.purchase.shipment_receipt:{order.company_id}:{receipt_id}")
    posted = session.scalar(
        select(PurchaseReceiptLayer.receipt_id)
        .where(
            PurchaseReceiptLayer.company_id == order.company_id,
            PurchaseReceiptLayer.order_id == order.id,
            PurchaseReceiptLayer.receipt_id == receipt_id,
        )
        .limit(1)
    )
    if posted is None:
        raise ConflictError("post the purchase receipt before linking it", field_name="receipt_id")
    physical_date = receipt.document_date
    original = aliased(InventoryMovement)
    arrival = aliased(InventoryMovement)
    layer, used = InventoryCostLayer, InventoryLayerConsumption
    transit = select(original.id).where(
        original.company_id == order.company_id,
        original.source_document_id == receipt_id,
        original.source_kind == "purchase_receipt",
        original.stock_state == "in_transit",
    )
    if session.scalar(transit.limit(1)) is not None:
        quantities = session.execute(
            select(
                layer.quantity,
                func.coalesce(func.sum(used.quantity).filter(arrival.id.is_not(None)), 0),
                func.max(arrival.document_date),
            )
            .join_from(
                layer,
                original,
                and_(original.company_id == layer.company_id, original.id == layer.movement_id),
            )
            .outerjoin(used, and_(used.company_id == layer.company_id, used.layer_id == layer.id))
            .outerjoin(
                arrival,
                and_(
                    arrival.company_id == used.company_id,
                    arrival.id == used.movement_id,
                    arrival.source_kind == "purchase_transit_arrival",
                ),
            )
            .where(layer.company_id == order.company_id, original.id.in_(transit))
            .group_by(layer.id, layer.quantity)
        ).all()
        if any(total != received or arrived is None for total, received, arrived in quantities):
            raise ConflictError(
                "complete physical delivery before linking the receipt", field_name="receipt_id"
            )
        physical_date = max(arrived for _, _, arrived in quantities)
    if physical_date != on:
        raise InvalidInputError("use the posted receipt date", field_name="occurred_on")
    linked = session.scalar(
        select(PurchaseShipmentEvent.shipment_id).where(
            PurchaseShipmentEvent.company_id == order.company_id,
            PurchaseShipmentEvent.receipt_id == receipt_id,
        )
    )
    if linked is not None:
        raise ConflictError("purchase receipt is already linked", field_name="receipt_id")


def append_event(
    session: Session,
    access: CompanyAccess,
    order_id: uuid.UUID,
    shipment_id: uuid.UUID,
    values: EventInput,
) -> PurchaseShipmentEvent:
    access = orders.lock_current_membership(session, access)
    access.require("purchase_shipments", "create")
    order = orders.get_order(session, access, kind="purchase", order_id=order_id)
    shipment = _shipment(session, order, shipment_id, lock=True)
    reference = required_text(values.reference, "reference", maximum=120)
    evidence = required_text(values.evidence, "evidence", maximum=500)
    receipt_id = values.receipt_id
    if (values.kind == "receipt_linked") != (receipt_id is not None):
        raise InvalidInputError(
            "a receipt link requires a receipt identifier", field_name="receipt_id",
        )
    if receipt_id is not None:
        access.require("inventory", "view")
    events = _events(session, shipment, include_receipts=True)
    for event in events:
        if event.version == values.version + 1 and event.created_by == access.actor.user_id:
            actual = (
                event.kind, event.occurred_on, event.reference, event.evidence, event.receipt_id,
            )
            if actual == (values.kind, values.occurred_on, reference, evidence, receipt_id):
                return event
    if values.version != shipment.version:
        raise ConflictError("the purchase shipment has changed", field_name="version")
    _check_event(shipment, events, values)
    if receipt_id is not None:
        _require_receipt(session, access, order, receipt_id, values.occurred_on)
    event = PurchaseShipmentEvent(
        company_id=order.company_id, order_id=order.id, shipment_id=shipment.id,
        version=shipment.version + 1, kind=values.kind, occurred_on=values.occurred_on,
        reference=reference, evidence=evidence, receipt_id=receipt_id,
        created_by=access.actor.user_id,
    )
    shipment.version = event.version
    session.add(event)
    session.flush()
    record_audit(session, access, event="purchase_shipment.event_recorded", detail={
        "order_id": str(order.id), "shipment_id": str(shipment.id),
        "kind": event.kind, "version": event.version,
    })
    return event

"""Inventory profile operations attached to master data permissions."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory.ledger import current_profile
from didban.ledger.journal_inputs import required_text
from didban.persistence.inventory_ledger_models import (
    InventoryItemBarcode,
    InventoryItemProfile,
    InventoryLot,
    InventoryUnitConversion,
)
from didban.persistence.master_data_models import MasterDataRecord


def get(
    session: Session, access: CompanyAccess, item_id: uuid.UUID,
) -> InventoryItemProfile:
    access.require("inventory", "view")
    master_data.require_reference(
        session, access, record_id=item_id, kind="item", field_name="item_id", allow_inactive=True,
    )
    return current_profile(session, access.company_id, item_id)


def list_lots(session: Session, access: CompanyAccess, item_id: uuid.UUID) -> list[InventoryLot]:
    get(session, access, item_id)
    return list(session.scalars(select(InventoryLot).where(
        InventoryLot.company_id == access.company_id, InventoryLot.item_id == item_id,
    ).order_by(InventoryLot.lot_code, InventoryLot.id)))


def register_lot(
    session: Session,
    access: CompanyAccess,
    *,
    item_id: uuid.UUID,
    lot_code: str,
    expires_on: date | None,
) -> InventoryLot:
    access.require("inventory", "create")
    master_data.require_reference(
        session, access, record_id=item_id, kind="item", field_name="item_id"
    )
    if not current_profile(session, access.company_id, item_id).tracks_lots:
        raise InvalidInputError("select an item configured for lots", field_name="item_id")
    code = required_text(lot_code, "lot_code", maximum=60)
    lot = session.scalar(
        insert(InventoryLot)
        .values(
            id=uuid.uuid4(),
            company_id=access.company_id,
            item_id=item_id,
            lot_code=code,
            expires_on=expires_on,
            created_by=access.actor.user_id,
        )
        .on_conflict_do_nothing(index_elements=["company_id", "item_id", "lot_code"])
        .returning(InventoryLot)
    )
    if lot is not None:
        record_audit(session, access, event="inventory_lot.created", detail={"id": str(lot.id)})
        return lot
    previous = session.scalar(
        select(InventoryLot).where(
            InventoryLot.company_id == access.company_id,
            InventoryLot.item_id == item_id,
            InventoryLot.lot_code == code,
        )
    )
    if previous is None or previous.expires_on != expires_on:
        raise ConflictError(
            "the lot code already has different expiry evidence", field_name="lot_code"
        )
    return previous


def set_weight(
    session: Session,
    access: CompanyAccess,
    *,
    item_id: uuid.UUID,
    version: int,
    weight_per_base_unit: Decimal,
) -> InventoryItemProfile:
    access.require("inventory", "edit")
    item = session.scalar(
        select(MasterDataRecord).where(
            MasterDataRecord.company_id == access.company_id,
            MasterDataRecord.id == item_id,
            MasterDataRecord.kind == "item",
        )
    )
    if item is None:
        raise NotFoundError("item not found")
    current = session.scalar(
        select(InventoryItemProfile)
        .where(
            InventoryItemProfile.company_id == access.company_id,
            InventoryItemProfile.item_id == item_id,
        )
        .order_by(InventoryItemProfile.version.desc())
        .with_for_update()
    )
    if current is None:
        raise ConflictError("the item has no inventory profile", field_name="item_id")
    if current.version != version:
        raise ConflictError(
            "the inventory profile was changed by someone else", field_name="version"
        )
    if not weight_per_base_unit.is_finite() or weight_per_base_unit <= 0:
        raise InvalidInputError("weight must be positive", field_name="weight_per_base_unit")
    updated = InventoryItemProfile(
        company_id=access.company_id,
        item_id=item_id,
        version=current.version + 1,
        base_unit=current.base_unit,
        quantity_scale=current.quantity_scale,
        valuation_method=current.valuation_method,
        tracks_lots=current.tracks_lots,
        tracks_serials=current.tracks_serials,
        valuation_start_date=current.valuation_start_date,
        weight_per_base_unit=weight_per_base_unit,
        created_by=access.actor.user_id,
    )
    session.add(updated)
    session.flush()
    return updated


def list_units(
    session: Session, access: CompanyAccess, item_id: uuid.UUID,
) -> list[InventoryUnitConversion]:
    get(session, access, item_id)
    return list(session.scalars(select(InventoryUnitConversion).where(
        InventoryUnitConversion.company_id == access.company_id,
        InventoryUnitConversion.item_id == item_id,
    ).order_by(InventoryUnitConversion.unit)))


def register_unit(
    session: Session, access: CompanyAccess, item_id: uuid.UUID, unit: str, base_quantity: Decimal,
) -> InventoryUnitConversion:
    access.require("inventory", "edit")
    profile = get(session, access, item_id)
    unit = required_text(unit, "unit", maximum=40)
    if unit == profile.base_unit:
        raise InvalidInputError("choose an alternate unit", field_name="unit")
    if not base_quantity.is_finite() or not 0 < base_quantity < Decimal("1e18"):
        raise InvalidInputError("enter a positive base quantity", field_name="base_quantity")
    if base_quantity != base_quantity.quantize(Decimal(1).scaleb(-profile.quantity_scale)):
        raise InvalidInputError("base quantity exceeds item precision", field_name="base_quantity")
    row = session.scalar(insert(InventoryUnitConversion).values(
        company_id=access.company_id, item_id=item_id, unit=unit,
        base_quantity=base_quantity.normalize(), created_by=access.actor.user_id,
    ).on_conflict_do_nothing().returning(InventoryUnitConversion))
    if row is None:
        existing = session.get(InventoryUnitConversion, (access.company_id, item_id, unit))
        if existing is None or existing.base_quantity != base_quantity:
            raise ConflictError("unit already has a different conversion", field_name="unit")
        return existing
    record_audit(session, access, event="inventory.unit_registered",
                 detail={"item_id": str(item_id), "unit": unit})
    return row


def list_barcodes(
    session: Session, access: CompanyAccess, item_id: uuid.UUID,
) -> list[InventoryItemBarcode]:
    get(session, access, item_id)
    return list(session.scalars(select(InventoryItemBarcode).where(
        InventoryItemBarcode.company_id == access.company_id,
        InventoryItemBarcode.item_id == item_id,
    ).order_by(InventoryItemBarcode.barcode)))


def register_barcode(
    session: Session, access: CompanyAccess, item_id: uuid.UUID, barcode: str, unit: str | None,
) -> InventoryItemBarcode:
    access.require("inventory", "edit")
    get(session, access, item_id)
    barcode = required_text(barcode, "barcode", maximum=64)
    if unit is not None and session.get(
        InventoryUnitConversion, (access.company_id, item_id, unit),
    ) is None:
        raise InvalidInputError("select a registered alternate unit", field_name="unit")
    row = session.scalar(insert(InventoryItemBarcode).values(
        company_id=access.company_id, item_id=item_id, barcode=barcode, unit=unit,
        created_by=access.actor.user_id,
    ).on_conflict_do_nothing().returning(InventoryItemBarcode))
    if row is None:
        existing = session.get(InventoryItemBarcode, (access.company_id, barcode))
        if existing is None or (existing.item_id, existing.unit) != (item_id, unit):
            raise ConflictError("barcode is already registered", field_name="barcode")
        return existing
    record_audit(session, access, event="inventory.barcode_registered",
                 detail={"item_id": str(item_id)})
    return row


def lookup_barcode(
    session: Session, access: CompanyAccess, barcode: str,
) -> InventoryItemBarcode:
    access.require("inventory", "view")
    value = required_text(barcode, "barcode", maximum=64)
    record = session.get(InventoryItemBarcode, (access.company_id, value))
    if record is None:
        raise NotFoundError("barcode not found")
    get(session, access, record.item_id)
    return record

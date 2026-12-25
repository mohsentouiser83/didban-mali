"""Exact, append-only unit mappings for item inventory profiles."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError
from didban.ledger.journal_inputs import required_text
from didban.persistence.inventory_ledger_models import InventoryItemProfile, InventoryUnitConversion


def validate_factor(
    base_quantity: Decimal, *, scale: int = 6, field: str = "base_quantity",
) -> Decimal:
    if not base_quantity.is_finite() or not 0 < base_quantity < Decimal("1e18"):
        raise InvalidInputError("enter a positive base quantity", field_name=field)
    if base_quantity != base_quantity.quantize(Decimal(1).scaleb(-scale)):
        raise InvalidInputError("base quantity exceeds item precision", field_name=field)
    return base_quantity.normalize()


def register(
    session: Session, access: CompanyAccess, profile: InventoryItemProfile,
    unit: str, base_quantity: Decimal, *, field: str = "unit",
) -> InventoryUnitConversion:
    access.require("inventory", "edit")
    item_id = profile.item_id
    unit = required_text(unit, field, maximum=40)
    if unit == profile.base_unit:
        raise InvalidInputError("choose an alternate unit", field_name=field)
    base_quantity = validate_factor(
        base_quantity, scale=profile.quantity_scale,
        field="base_quantity" if field == "unit" else field,
    )
    row = session.scalar(insert(InventoryUnitConversion).values(
        company_id=access.company_id, item_id=item_id, unit=unit,
        base_quantity=base_quantity, created_by=access.actor.user_id,
    ).on_conflict_do_nothing().returning(InventoryUnitConversion))
    if row is None:
        existing = session.get(InventoryUnitConversion, (access.company_id, item_id, unit))
        if existing is None or existing.base_quantity != base_quantity:
            raise ConflictError("unit already has a different conversion", field_name=field)
        return existing
    record_audit(session, access, event="inventory.unit_registered",
                 detail={"item_id": str(item_id), "unit": unit})
    return row

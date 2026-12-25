"""Company-wide base units and their direct children."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Literal

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, lock_current_membership, record_audit
from didban.errors import ConflictError, InvalidInputError, PermissionDeniedError
from didban.inventory.unit_conversions import validate_factor
from didban.persistence.master_data_models import MeasurementUnit

_MAX_NAME_LENGTH = 40
_NAME_TRANSLATION = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩يك", "01234567890123456789یک", "\u200e\u200f\u061c",
)


def normalize_name(value: str) -> str:
    return value.translate(_NAME_TRANSLATION).strip().lower()


def list_units(
    session: Session, access: CompanyAccess, *, permission: Literal["view", "export"] = "view",
) -> list[MeasurementUnit]:
    access.require("items", permission)
    return list(session.scalars(
        select(MeasurementUnit)
        .where(MeasurementUnit.company_id == access.company_id)
        .order_by(MeasurementUnit.name, MeasurementUnit.id)
    ))


def _write_access(session: Session, access: CompanyAccess, action: str) -> CompanyAccess:
    access = lock_current_membership(session, access)
    access.require("items", "view")
    access.require("items", action)
    if access.branch_scope != "all":
        raise PermissionDeniedError("company-wide records require access to all branches")
    return access


def create_unit(
    session: Session, access: CompanyAccess, *, name: str, parent_id: uuid.UUID | None,
    base_quantity: Decimal | None,
) -> MeasurementUnit:
    access = _write_access(session, access, "create")
    name = name.strip()
    if not name or len(name) > _MAX_NAME_LENGTH or not name.replace("\u200c", "").isprintable():
        raise InvalidInputError("invalid unit name", field_name="name")
    if parent_id is not None:
        parent = session.scalar(select(MeasurementUnit).where(
            MeasurementUnit.company_id == access.company_id,
            MeasurementUnit.id == parent_id,
            MeasurementUnit.parent_id.is_(None),
        ))
        if parent is None:
            raise InvalidInputError("select a registered base unit", field_name="parent_id")
        if parent.name == name:
            raise InvalidInputError("unit must differ from its base", field_name="name")
        if base_quantity is None:
            raise InvalidInputError("unit factor is required", field_name="base_quantity")
        base_quantity = validate_factor(base_quantity)
    elif base_quantity is not None:
        raise InvalidInputError("base unit cannot have a factor", field_name="base_quantity")
    unit = session.scalar(
        insert(MeasurementUnit)
        .values(id=uuid.uuid4(), company_id=access.company_id, name=name,
                parent_id=parent_id, base_quantity=base_quantity, created_by=access.actor.user_id)
        .on_conflict_do_nothing(index_elements=["company_id", "parent_id", "name"])
        .returning(MeasurementUnit)
    )
    if unit is None:
        raise ConflictError("unit already exists", field_name="name")
    record_audit(session, access, event="measurement_unit.created", detail={
        "id": str(unit.id), "parent_id": str(parent_id) if parent_id else None,
        "base_quantity": str(base_quantity) if base_quantity is not None else None,
    })
    return unit


def set_missing_factor(
    session: Session, access: CompanyAccess, unit_id: uuid.UUID, base_quantity: Decimal,
) -> MeasurementUnit:
    access = _write_access(session, access, "edit")
    factor = validate_factor(base_quantity)
    unit = session.scalar(update(MeasurementUnit).where(
        MeasurementUnit.company_id == access.company_id,
        MeasurementUnit.id == unit_id,
        MeasurementUnit.parent_id.is_not(None),
        MeasurementUnit.base_quantity.is_(None),
    ).values(base_quantity=factor).returning(MeasurementUnit))
    if unit is None:
        raise ConflictError("unit factor cannot be changed", field_name="base_quantity")
    record_audit(session, access, event="measurement_unit.factor_set", detail={
        "id": str(unit.id), "base_quantity": str(factor),
    })
    return unit


def factor_for(
    session: Session, company_id: uuid.UUID, base: str, secondary: str | None,
    *, required: bool = False,
) -> Decimal | None:
    base_id = session.scalar(select(MeasurementUnit.id).where(
        MeasurementUnit.company_id == company_id, MeasurementUnit.parent_id.is_(None),
        MeasurementUnit.name == base,
    ))
    if base_id is None and required:
        raise InvalidInputError("select a registered base unit", field_name="unit")
    if secondary is None or base_id is None:
        return None
    child = session.scalar(select(MeasurementUnit).where(
        MeasurementUnit.company_id == company_id,
        MeasurementUnit.parent_id == base_id,
        MeasurementUnit.name == secondary,
    ))
    if child is None and required:
        raise InvalidInputError("select a child of the base unit", field_name="secondary_unit")
    if child is None:
        return None
    if child.base_quantity is None and required:
        raise InvalidInputError("set the unit factor first", field_name="secondary_unit")
    return child.base_quantity

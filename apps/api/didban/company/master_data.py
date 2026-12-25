"""Company-scoped master registers and journal reference validation."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final, Literal, TypedDict

from sqlalchemy import Select, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, with_expression

from didban.access.service import CompanyAccess, record_audit
from didban.company import currencies, measurement_units
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.inventory import unit_conversions
from didban.inventory.ledger import current_profile
from didban.persistence.inventory_ledger_models import (
    InventoryItemProfile,
    InventoryStockBalance,
    InventoryUnitConversion,
)
from didban.persistence.master_data_models import CounterpartyCommercialProfile, MasterDataRecord
from didban.persistence.models import Branch

RecordKind = Literal[
    "counterparty",
    "item",
    "warehouse",
    "bank_account",
    "cash_box",
    "employee",
    "project",
    "cost_center",
    "sales_channel",
]
MODULE_BY_KIND: Final = {
    "counterparty": "counterparties",
    "item": "items",
    "warehouse": "warehouses",
    "bank_account": "bank_accounts",
    "cash_box": "cashboxes",
    "employee": "payroll",
    "project": "dimensions",
    "cost_center": "dimensions",
    "sales_channel": "dimensions",
}
_BRANCHED: Final = frozenset({"warehouse", "bank_account", "cash_box"})
_MONETARY: Final = frozenset({"bank_account", "cash_box"})
_CODE_UNIQUE: Final = "master_data_record_code_unique"
_MAX_VAT_PERCENT: Final = 100
_VAT_DECIMAL_PLACES: Final = 4


BankAccountType = Literal["current", "savings", "deposit", "other"]
_BANK_TYPES = ("current", "savings", "deposit", "other")
_IBAN_SHAPE = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}")
_BANK_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


@dataclass(frozen=True)
class BankDetailsInput:
    account_number: str | None = None
    iban: str | None = None
    account_type: BankAccountType | None = None


class ItemFields(TypedDict, total=False):
    secondary_unit: str | None
    tax_item_id: str | None
    vat_percent: Decimal | None


@dataclass(frozen=True)
class RecordInput:
    code: str
    name: str
    branch_id: uuid.UUID | None = None
    currency_code: str | None = None
    unit: str | None = None
    is_active: bool = True
    is_service: bool = False
    tracks_lots: bool = False
    tracks_serials: bool = False
    parent_warehouse_id: uuid.UUID | None = None
    bank_details: BankDetailsInput | None = None
    item_fields: ItemFields = field(default_factory=ItemFields)


def _require_action(access: CompanyAccess, kind: str, action: str) -> None:
    try:
        module = MODULE_BY_KIND[kind]
    except KeyError:
        raise NotFoundError("master data register not found") from None
    if kind == "employee":
        access.require(module, "view")
    access.require(module, action)


def _branch_in_scope(access: CompanyAccess, branch_id: uuid.UUID | None) -> bool:
    return branch_id is None or access.branch_scope == "all" or branch_id in access.branch_ids


def _require_branch(
    session: Session, access: CompanyAccess, branch_id: uuid.UUID, *, lock: bool = False
) -> None:
    query = select(Branch.id).where(
        Branch.id == branch_id, Branch.company_id == access.company_id, Branch.is_active.is_(True)
    )
    if lock:
        query = query.with_for_update(read=True)
    if not _branch_in_scope(access, branch_id) or session.scalar(query) is None:
        raise InvalidInputError("active branch not found", field_name="branch_id")


def _require_write_scope(access: CompanyAccess, branch_id: uuid.UUID | None) -> None:
    if branch_id is None and access.branch_scope != "all":
        raise PermissionDeniedError("company-wide records require access to all branches")


def _required(value: str, field: str, limit: int) -> str:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > limit or "\x00" in cleaned:
        raise InvalidInputError(f"{field} must be 1 to {limit} characters", field_name=field)
    return cleaned


def _warehouse_location_scope(
    session: Session, access: CompanyAccess, kind: str, values: RecordInput,
    existing: MasterDataRecord | None,
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    branch_id = values.branch_id
    parent_id = values.parent_warehouse_id
    if parent_id is not None and kind != "warehouse":
        raise InvalidInputError(
            "only warehouses have storage locations", field_name="parent_warehouse_id"
        )
    if existing is not None:
        if parent_id is not None and parent_id != existing.parent_warehouse_id:
            raise InvalidInputError(
                "warehouse location parent is fixed", field_name="parent_warehouse_id"
            )
        parent_id = existing.parent_warehouse_id
        if kind == "warehouse" and branch_id != existing.branch_id:
            if parent_id is not None or _has_locations(session, existing):
                raise InvalidInputError(
                    "warehouse hierarchy branch is fixed", field_name="branch_id"
                )
    if parent_id is not None:
        parent = _lookup_record(session, access, parent_id, "warehouse", editing=False)
        if (
            parent is None or parent.parent_warehouse_id is not None
            or (not parent.is_active and (existing is None or existing.is_active))
        ):
            raise InvalidInputError(
                "select an active root warehouse", field_name="parent_warehouse_id"
            )
        if branch_id is not None and branch_id != parent.branch_id:
            raise InvalidInputError("use the parent warehouse branch", field_name="branch_id")
        branch_id = parent.branch_id
    return branch_id, parent_id


def _bank_details(kind: str, data: BankDetailsInput | None) -> dict[str, str | None]:
    if data is None:
        return {}
    if kind != "bank_account":
        raise InvalidInputError("bank details require a bank account", field_name="bank_details")
    account = (
        _required(data.account_number.translate(_BANK_DIGITS), "bank_details.account_number", 80)
        if data.account_number else None
    )
    iban = "".join((data.iban or "").translate(_BANK_DIGITS).split()).upper() or None
    if iban is not None and not _IBAN_SHAPE.fullmatch(iban):
        raise InvalidInputError("invalid IBAN format", field_name="bank_details.iban")
    if data.account_type is not None and data.account_type not in _BANK_TYPES:
        raise InvalidInputError("invalid bank account type", field_name="bank_details.account_type")
    return {
        "bank_account_number": account, "bank_iban": iban, "bank_account_type": data.account_type,
    }


def _item_fields(fields: ItemFields) -> ItemFields:
    tax_id = fields.get("tax_item_id")
    if tax_id is not None and not re.fullmatch(r"[0-9]{13}", tax_id):
        raise InvalidInputError("invalid tax item identifier", field_name="tax_item_id")
    rate = fields.get("vat_percent")
    if rate is not None and (
        not rate.is_finite() or not 0 <= rate <= _MAX_VAT_PERCENT
        or rate != rate.quantize(Decimal(1).scaleb(-_VAT_DECIMAL_PLACES))
    ):
        raise InvalidInputError("invalid item VAT percent", field_name="vat_percent")
    if rate is not None:
        fields = {**fields, "vat_percent": rate.normalize()}
    return fields


def _record_data(
    session: Session,
    access: CompanyAccess,
    kind: str,
    values: RecordInput,
    *,
    existing: MasterDataRecord | None = None,
) -> dict[str, str | uuid.UUID | Decimal | None]:
    branch_id, parent_id = _warehouse_location_scope(session, access, kind, values, existing)
    if branch_id is not None:
        if kind not in _BRANCHED:
            raise InvalidInputError("this record cannot specify a branch", field_name="branch_id")
        if existing is None or existing.branch_id != branch_id:
            _require_branch(session, access, branch_id, lock=True)
    _require_write_scope(access, branch_id)

    currency = values.currency_code
    if kind in _MONETARY:
        if existing is not None:
            if (
                currency is not None
                and currencies.currency_code(currency) != existing.currency_code
            ):
                raise InvalidInputError(
                    "the currency of this account is fixed", field_name="currency_code"
                )
            currency = existing.currency_code
        else:
            currency = currencies.currency_code(currency if currency is not None else "IRR")
            currencies.require_currency(session, access.company_id, currency)
    elif currency is not None:
        raise InvalidInputError("this record cannot specify a currency", field_name="currency_code")

    unit = values.unit
    item_fields: ItemFields = {}
    if kind == "item":
        unit = _required(unit or "", "unit", 40)
        item_fields = _item_fields(values.item_fields)
    elif values.item_fields:
        raise InvalidInputError("item fields require an item", field_name="kind")
    elif unit is not None:
        raise InvalidInputError("this record cannot specify a unit", field_name="unit")
    return {
        "code": _required(values.code, "code", 40),
        "name": _required(values.name, "name", 200),
        "branch_id": branch_id,
        "parent_warehouse_id": parent_id,
        "currency_code": currency,
        "unit": unit,
        **item_fields,
        **_bank_details(kind, values.bank_details),
    }


def _visible_records(
    session: Session, access: CompanyAccess, *, kind: str, branch_id: uuid.UUID | None = None,
    permission: Literal["view", "export"] = "view",
) -> Select[tuple[MasterDataRecord]]:
    _require_action(access, kind, permission)
    query = select(MasterDataRecord).where(
        MasterDataRecord.company_id == access.company_id, MasterDataRecord.kind == kind
    )
    if branch_id is not None:
        _require_branch(session, access, branch_id)
        query = query.where(
            or_(MasterDataRecord.branch_id.is_(None), MasterDataRecord.branch_id == branch_id)
        )
    elif access.branch_scope != "all":
        query = query.where(
            or_(
                MasterDataRecord.branch_id.is_(None),
                MasterDataRecord.branch_id.in_(access.branch_ids),
            )
        )
    return query.order_by(MasterDataRecord.code, MasterDataRecord.id)


def list_records(
    session: Session, access: CompanyAccess, *, kind: str, branch_id: uuid.UUID | None = None,
    permission: Literal["view", "export"] = "view",
) -> list[MasterDataRecord]:
    query = _visible_records(
        session, access, kind=kind, branch_id=branch_id, permission=permission
    )
    if kind == "counterparty" and permission == "view":
        profile = CounterpartyCommercialProfile
        latest_role = (
            select(profile.role)
            .where(
                profile.company_id == MasterDataRecord.company_id,
                profile.counterparty_id == MasterDataRecord.id,
            )
            .order_by(profile.version.desc())
            .limit(1)
            .scalar_subquery()
        )
        query = query.options(
            with_expression(MasterDataRecord.counterparty_role, func.coalesce(latest_role, "both"))
        )
    return list(session.scalars(query))


def reference_options(
    session: Session, access: CompanyAccess, *, kind: Literal["counterparty", "item", "service"],
    search: str, offset: int, limit: int, record_id: uuid.UUID | None,
) -> list[MasterDataRecord]:
    query = _visible_records(session, access, kind="item" if kind == "service" else kind)
    query = query.where(MasterDataRecord.is_active.is_(True))
    if kind != "counterparty":
        query = query.where(MasterDataRecord.is_service.is_(kind == "service"))
    if record_id is not None:
        query = query.where(MasterDataRecord.id == record_id)
    elif term := search.strip():
        raw = "يك۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩"
        normalized = "یک01234567890123456789"
        term = term.translate(str.maketrans(raw, normalized))
        query = query.where(or_(*(
            func.translate(column, raw, normalized).icontains(term, autoescape=True)
            for column in (MasterDataRecord.name, MasterDataRecord.code)
        )))
    return list(session.scalars(query.offset(offset).limit(limit)))


def _lookup_record(
    session: Session, access: CompanyAccess, record_id: uuid.UUID, kind: str, *, editing: bool
) -> MasterDataRecord | None:
    query = (
        select(MasterDataRecord)
        .where(
            MasterDataRecord.id == record_id,
            MasterDataRecord.company_id == access.company_id,
            MasterDataRecord.kind == kind,
        )
        .with_for_update(read=not editing)
        .execution_options(populate_existing=True)
    )
    record = session.scalar(query)
    if record is None or not _branch_in_scope(access, record.branch_id):
        return None
    return record


def require_reference(
    session: Session,
    access: CompanyAccess,
    *,
    record_id: uuid.UUID,
    kind: str,
    field_name: str,
    branch_id: uuid.UUID | None = None,
    allow_inactive: bool = False,
) -> MasterDataRecord:
    """Validate a selected journal reference within the caller's transaction."""
    _require_action(access, kind, "view")
    record = _lookup_record(session, access, record_id, kind, editing=False)
    if (
        record is None
        or (record.branch_id is not None and record.branch_id != branch_id)
        or (not record.is_active and not allow_inactive)
    ):
        raise InvalidInputError("an applicable reference is required", field_name=field_name)
    return record


def _audit_record(
    session: Session, access: CompanyAccess, record: MasterDataRecord, action: str
) -> None:
    record_audit(
        session,
        access,
        event=f"master_data.{action}",
        detail={"kind": record.kind, "record_id": str(record.id), "version": record.version},
    )


def _duplicate_code() -> ConflictError:
    return ConflictError("the code already exists in this register", field_name="code")


def create_record(
    session: Session,
    access: CompanyAccess,
    *,
    kind: str,
    values: RecordInput,
) -> MasterDataRecord:
    _require_action(access, kind, "create")
    if values.is_service and (kind != "item" or values.tracks_lots or values.tracks_serials):
        raise InvalidInputError("services cannot track inventory", field_name="is_service")
    if values.tracks_lots or values.tracks_serials:
        if kind != "item":
            field = "tracks_serials" if values.tracks_serials else "tracks_lots"
            raise InvalidInputError("only items can track stock identities", field_name=field)
        access.require("inventory", "create")
    if not values.is_active:
        _require_action(access, kind, "delete")
    data = _record_data(session, access, kind, values)
    factor = _selection_factor(session, access, values) if kind == "item" else None
    query = (
        insert(MasterDataRecord)
        .values(
            id=uuid.uuid4(),
            company_id=access.company_id,
            kind=kind,
            is_active=values.is_active,
            is_service=values.is_service,
            version=1,
            updated_by=access.actor.user_id,
            **data,
        )
        .on_conflict_do_nothing(constraint=_CODE_UNIQUE)
        .returning(MasterDataRecord)
    )
    record = session.scalar(query)
    if record is None:
        raise _duplicate_code()
    if kind == "item" and not values.is_service:
        _create_item_profile(session, access, record, values)
    _apply_unit_selection(session, access, record, factor)
    _audit_record(session, access, record, "created")
    return record


def _selection_factor(
    session: Session, access: CompanyAccess, values: RecordInput,
    existing: MasterDataRecord | None = None,
) -> Decimal | None:
    previous = existing.secondary_unit if existing else None
    secondary = values.item_fields.get("secondary_unit", previous)
    if "secondary_unit" not in values.item_fields and secondary is None:
        return None
    base = (values.unit or "").strip()
    if existing is not None and existing.unit == base and existing.secondary_unit == secondary:
        if secondary is None or existing.is_service or "secondary_unit" not in values.item_fields:
            return None
        # A legacy item can already have a selected child but no inventory mapping.
        if session.get(InventoryUnitConversion, (access.company_id, existing.id, secondary)):
            return None
    return measurement_units.factor_for(
        session, access.company_id, base, secondary, required=True,
    )


def _apply_unit_selection(
    session: Session, access: CompanyAccess, record: MasterDataRecord, factor: Decimal | None,
) -> None:
    if record.is_service or record.secondary_unit is None or factor is None:
        return
    profile = current_profile(session, access.company_id, record.id)
    if profile.base_unit != record.unit:
        raise InvalidInputError("unit differs from inventory profile", field_name="unit")
    unit_conversions.register(
        session, access, profile, record.secondary_unit, factor, field="secondary_unit",
    )


def _create_item_profile(
    session: Session, access: CompanyAccess, record: MasterDataRecord, values: RecordInput,
) -> None:
    """Give a new item its first inventory profile with the 0022 backfill defaults (D37)."""
    session.add(
        InventoryItemProfile(
            company_id=record.company_id,
            item_id=record.id,
            version=1,
            base_unit=record.unit,
            quantity_scale=0 if values.tracks_serials else 6,
            tracks_lots=values.tracks_lots or values.tracks_serials,
            tracks_serials=values.tracks_serials,
            valuation_start_date=record.created_at.date(),
            created_by=access.actor.user_id,
        )
    )
    session.flush()


def _editable_record(
    session: Session,
    access: CompanyAccess,
    *,
    kind: str,
    record_id: uuid.UUID,
    version: int,
    action: str,
) -> MasterDataRecord:
    _require_action(access, kind, "create")
    record = _lookup_record(session, access, record_id, kind, editing=True)
    if record is None:
        raise NotFoundError("record not found")
    _require_write_scope(access, record.branch_id)
    if record.version != version:
        raise ConflictError("the record was changed by someone else", field_name="version")
    return record


def _touch_record(record: MasterDataRecord, access: CompanyAccess) -> None:
    record.version += 1
    record.updated_by = access.actor.user_id
    record.updated_at = datetime.now(UTC)


def update_record(
    session: Session,
    access: CompanyAccess,
    *,
    kind: str,
    record_id: uuid.UUID,
    version: int,
    values: RecordInput,
) -> MasterDataRecord:
    record = _editable_record(
        session, access, kind=kind, record_id=record_id, version=version, action="edit"
    )
    data = _record_data(session, access, kind, values, existing=record)
    factor = _selection_factor(session, access, values, record) if kind == "item" else None
    unchanged = all(getattr(record, field) == value for field, value in data.items())
    if factor is None and unchanged:
        return record
    try:
        with session.begin_nested():
            for field, value in data.items():
                if field not in ("currency_code", "parent_warehouse_id"):
                    setattr(record, field, value)
            _touch_record(record, access)
            session.flush()
            _apply_unit_selection(session, access, record, factor)
    except IntegrityError as exc:
        if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == _CODE_UNIQUE:
            raise _duplicate_code() from None
        raise
    _audit_record(session, access, record, "updated")
    return record


def _has_locations(
    session: Session, warehouse: MasterDataRecord, *, active_only: bool = False
) -> bool:
    query = select(MasterDataRecord.id).where(
        MasterDataRecord.company_id == warehouse.company_id,
        MasterDataRecord.parent_warehouse_id == warehouse.id,
    )
    if active_only:
        query = query.where(MasterDataRecord.is_active.is_(True))
    return session.scalar(query.limit(1)) is not None


def set_record_activity(
    session: Session,
    access: CompanyAccess,
    *,
    kind: str,
    record_id: uuid.UUID,
    version: int,
    is_active: bool,
) -> MasterDataRecord:
    record = _editable_record(
        session,
        access,
        kind=kind,
        record_id=record_id,
        version=version,
        action="edit" if is_active else "delete",
    )
    if record.is_active == is_active:
        return record
    if is_active and record.branch_id is not None:
        _require_branch(session, access, record.branch_id, lock=True)
    if kind == "warehouse":
        if is_active and record.parent_warehouse_id is not None:
            parent = _lookup_record(
                session, access, record.parent_warehouse_id, kind, editing=False
            )
            if parent is None or not parent.is_active:
                raise ConflictError(
                    "activate the parent warehouse first", field_name="is_active"
                )
        if not is_active:
            if _has_locations(session, record, active_only=True):
                raise ConflictError(
                    "archive active storage locations first", field_name="is_active"
                )
            if record.parent_warehouse_id is not None and session.scalar(
                select(InventoryStockBalance.id).where(
                    InventoryStockBalance.company_id == access.company_id,
                    InventoryStockBalance.warehouse_id == record.id,
                    or_(InventoryStockBalance.quantity != 0, InventoryStockBalance.value_irr != 0),
                ).limit(1)
            ) is not None:
                raise ConflictError(
                    "storage location still holds inventory", field_name="is_active"
                )
    record.is_active = is_active
    _touch_record(record, access)
    session.flush()
    _audit_record(session, access, record, "reactivated" if is_active else "archived")
    return record


CounterpartyRole = Literal["customer", "supplier", "both", "employee"]


def current_commercial_profile(
    session: Session, access: CompanyAccess, counterparty_id: uuid.UUID,
) -> CounterpartyCommercialProfile | None:
    require_reference(session, access, record_id=counterparty_id, kind="counterparty",
                      field_name="counterparty_id", allow_inactive=True)
    return session.scalar(select(CounterpartyCommercialProfile).where(
        CounterpartyCommercialProfile.company_id == access.company_id,
        CounterpartyCommercialProfile.counterparty_id == counterparty_id,
    ).order_by(CounterpartyCommercialProfile.version.desc()).limit(1))


def commercial_profile_details(profile: CounterpartyCommercialProfile) -> dict[str, object]:
    # Older immutable versions retain their original commercial terms and classification.
    return {key: profile.details.get(key, []) for key in ("contacts", "addresses")}


def set_commercial_profile(
    session: Session, access: CompanyAccess, counterparty_id: uuid.UUID, *,
    version: int, role: CounterpartyRole, details: dict[str, object],
    creating: bool = False,
) -> CounterpartyCommercialProfile:
    if creating:
        access.require("counterparties", "create")
    else:
        access.require("counterparties", "edit")
    record = _lookup_record(session, access, counterparty_id, "counterparty", editing=True)
    if record is None:
        raise NotFoundError("counterparty not found")
    _require_write_scope(access, record.branch_id)
    prior = current_commercial_profile(session, access, counterparty_id)
    if (creating and prior is not None) or version != (prior.version if prior else 0):
        raise ConflictError("counterparty profile changed", field_name="commercial_profile.version")
    if prior and prior.role == role and commercial_profile_details(prior) == details:
        return prior
    profile = CounterpartyCommercialProfile(
        company_id=access.company_id, counterparty_id=counterparty_id,
        version=version + 1, role=role, details=details, created_by=access.actor.user_id,
    )
    session.add(profile)
    record_audit(session, access, event="counterparty.commercial_profile_saved",
                 detail={"counterparty_id": str(counterparty_id), "version": profile.version})
    session.flush()
    return profile


def require_counterparty_role(
    session: Session, access: CompanyAccess, counterparty_id: uuid.UUID, role: CounterpartyRole,
) -> None:
    profile = current_commercial_profile(session, access, counterparty_id)
    if profile is not None and profile.role not in (role, "both"):
        raise InvalidInputError("counterparty role does not allow this order",
                                field_name="counterparty_id")

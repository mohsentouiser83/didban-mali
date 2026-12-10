"""Perpetual stock movements backed by exact, human-approved journal versions."""

from collections import deque
from datetime import date, datetime
from decimal import Decimal, localcontext
from zoneinfo import ZoneInfo

from fastapi.encoders import jsonable_encoder
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models as m
from .accounting_models import Account, Draft
from .accounting_service import capabilities, save_draft, validate_lines
from .errors import DomainError, require
from .inventory_fifo import consume_fifo, load_lots
from .inventory_models import (
    InventoryItem,
    InventoryMovement,
    InventoryUnit,
    InventoryWarehouse,
    InventoryWarehouseItem,
)
from .money_type import canonical_money
from .native_reporting_models import NativeAccountRole
from .numbering_service import allocate_number
from .operation_models import OperationDraft
from .operation_numbering import WAREHOUSE_VOUCHER_KINDS, allocate_reference
from .operation_service import POLICY
from .posting_models import NativeJournal
from .security import membership, module_override
from .services import check_version, get_entity
from .workflow import audit, serialize_fact

GOODS_KINDS = frozenset({"purchase_goods", "sale_goods"})
INVENTORY_OPERATION_KINDS = GOODS_KINDS | {"opening_stock", "transfer_goods", "stock_adjustment"}
STOCK_POLICY = "perpetual-fifo-v1"
MOVEMENT_LIMIT = 100
MAX_STOCK_QUANTITY = 2**53 - 1


def next_movement_sequence(db: Session, company: str) -> int:
    return db.scalar(select(func.max(InventoryMovement.sequence)).where(InventoryMovement.company_id == company)) or 0


def _warehouse_quantity(
    db: Session, company: str, item_id: str, warehouse_id: str, as_of: date | None = None
) -> tuple[int, date | None]:
    filters = [
        InventoryMovement.company_id == company,
        InventoryMovement.item_id == item_id,
        InventoryMovement.warehouse_id == warehouse_id,
    ]
    if as_of is not None:
        filters.append(InventoryMovement.date <= as_of)
    total_qty, latest = db.execute(
        select(
            func.coalesce(func.sum(InventoryMovement.quantity), 0),
            func.max(InventoryMovement.date),
        ).where(*filters)
    ).one()
    return int(total_qty or 0), latest


def _require_catalog_permission(db: Session, company: str, user: m.User) -> None:
    ability = capabilities(db, company, user)
    require(
        ability["can_manage_accounts"] or ability["can_prepare"],
        "permission_denied",
        "اجازه تعریف کالا و انبار ندارید.",
        403,
    )


def list_units(db: Session, company: str, member: m.Membership) -> dict:
    rows = db.scalars(
        select(InventoryUnit).where(InventoryUnit.company_id == company)
    ).all()
    legacy_names = db.scalars(
        select(InventoryItem.base_unit).where(InventoryItem.company_id == company)
    ).all()

    by_id: dict[str, InventoryUnit] = {row.id: row for row in rows}
    by_name: dict[str, InventoryUnit] = {row.name: row for row in rows}
    children_by_parent: dict[str, list[dict]] = {}
    roots: list[dict] = []

    for row in sorted(rows, key=lambda item: item.name):
        if row.parent_id and row.parent_id in by_id:
            children_by_parent.setdefault(row.parent_id, []).append(
                {
                    "id": row.id,
                    "name": row.name,
                    "parent_id": row.parent_id,
                    "children": [],
                }
            )

    seen_root_names: set[str] = set()
    for row in sorted(rows, key=lambda item: item.name):
        if not row.parent_id or row.parent_id not in by_id:
            seen_root_names.add(row.name)
            roots.append(
                {
                    "id": row.id,
                    "name": row.name,
                    "parent_id": None,
                    "children": children_by_parent.get(row.id, []),
                }
            )

    all_names = {"عدد", *(row.name for row in rows if row.name.strip()), *(name for name in legacy_names if name.strip())}
    for name in sorted(all_names):
        if name not in seen_root_names and name not in by_name:
            roots.append(
                {
                    "id": None,
                    "name": name,
                    "parent_id": None,
                    "children": [],
                }
            )
    roots.sort(key=lambda node: node["name"])

    override = module_override(member, ("inventory", "create"))
    return {
        "items": sorted(all_names),
        "tree": roots,
        "can_create": override if override is not None else member.role in ("owner", "finance_manager", "advisor"),
    }


def add_unit(
    db: Session,
    company: str,
    user: m.User,
    name: str,
    parent_id: str | None = None,
    parent_name: str | None = None,
) -> dict:
    duplicate = DomainError("inventory_unit_exists", "این واحد قبلاً تعریف شده است.", 409)
    existing = db.scalar(
        select(InventoryItem.id).where(InventoryItem.company_id == company, InventoryItem.base_unit == name).limit(1)
    )
    if name == "عدد" or existing is not None:
        raise duplicate

    resolved_parent_id: str | None = None
    if parent_id:
        parent = db.scalar(
            select(InventoryUnit).where(
                InventoryUnit.company_id == company,
                InventoryUnit.id == parent_id,
            )
        )
        require(parent is not None, "invalid_parent_unit", "واحد اصلی انتخاب‌شده معتبر نیست.")
        require(parent.parent_id is None, "invalid_parent_unit", "واحد فرعی فقط می‌تواند زیرمجموعه یک واحد اصلی باشد.")
        resolved_parent_id = parent.id
    elif parent_name:
        clean_parent = parent_name.strip()
        require(bool(clean_parent), "invalid_parent_unit", "واحد اصلی انتخاب‌شده معتبر نیست.")
        parent = db.scalar(
            select(InventoryUnit).where(
                InventoryUnit.company_id == company,
                InventoryUnit.name == clean_parent,
            )
        )
        if parent is None:
            is_known = clean_parent == "عدد" or db.scalar(
                select(InventoryItem.id).where(
                    InventoryItem.company_id == company,
                    InventoryItem.base_unit == clean_parent,
                ).limit(1)
            ) is not None
            require(is_known, "invalid_parent_unit", "واحد اصلی انتخاب‌شده معتبر نیست.")
            parent = InventoryUnit(company_id=company, name=clean_parent, parent_id=None)
            db.add(parent)
            db.flush()
        require(parent.parent_id is None, "invalid_parent_unit", "واحد فرعی فقط می‌تواند زیرمجموعه یک واحد اصلی باشد.")
        resolved_parent_id = parent.id

    unit = InventoryUnit(company_id=company, name=name, parent_id=resolved_parent_id)
    try:
        with db.begin_nested():
            db.add(unit)
            db.flush()
    except IntegrityError as error:
        raise duplicate from error
    audit(db, company, user.id, "inventory.unit_created", unit.id)
    result: dict = {"name": unit.name}
    if unit.parent_id is not None:
        result["parent_id"] = unit.parent_id
    return result


def _require_account(db: Session, company: str, account_id: str | None, expected_role: str) -> None:
    if not account_id:
        return
    from .account_catalogue_service import require_postable_account

    account = get_entity(db, Account, company, account_id)
    require(account.active, "inactive_account", "حساب غیرفعال است.")
    require_postable_account(db, company, account)
    role = db.scalar(
        select(NativeAccountRole.role).where(
            NativeAccountRole.company_id == company, NativeAccountRole.account_id == account_id
        )
    )
    require(
        role is None or role == expected_role or role in ("asset", "other_asset"),
        "inventory_account_role",
        f"نقش حساب «{account.name}» با کاربرد آن در عملیات کالا سازگار نیست.",
        409,
    )


def _add_catalog(
    db: Session,
    company: str,
    user: m.User,
    data: dict,
    model: type[InventoryItem] | type[InventoryWarehouse],
    event: str,
) -> dict:
    entity_type = "inventory_item" if model is InventoryItem else "inventory_warehouse"
    code = allocate_number(db, company, entity_type, model, "code")
    row = model(company_id=company, **(data | {"code": code}))
    db.add(row)
    db.flush()
    audit(db, company, user.id, event, row.id)
    return serialize_fact(row)


def add_item(db: Session, company: str, user: m.User, data: dict) -> dict:
    _require_catalog_permission(db, company, user)
    from .account_catalogue_service import non_postable_account_ids

    blocked = non_postable_account_ids(db, company)
    default_account = next(
        (
            account_id
            for account_id, role in db.execute(
                select(Account.id, NativeAccountRole.role)
                .outerjoin(NativeAccountRole, and_(
                    NativeAccountRole.company_id == company,
                    NativeAccountRole.account_id == Account.id,
                ))
                .where(Account.company_id == company, Account.active.is_(True))
                .order_by(Account.code)
            )
            if account_id not in blocked and role in (None, "asset", "other_asset")
        ),
        None,
    )
    require(default_account is not None, "inventory_account_required", "برای ثبت کالا یا خدمت، یک حساب دارایی قابل ثبت تعریف کنید.")
    sec_unit = (data.get("secondary_unit") or "").strip() or None
    base_unit = (data.get("base_unit") or "عدد").strip()
    require(sec_unit != base_unit, "invalid_secondary_unit", "واحد فرعی نمی‌تواند با واحد پایه یکسان باشد.")
    conv_factor = (data.get("unit_conversion_factor") or "").strip() or None
    if conv_factor is not None:
        require(Decimal(conv_factor) > 0, "invalid_conversion_factor", "ضریب تبدیل واحد باید مثبت باشد.")
    return _add_catalog(
        db,
        company,
        user,
        data
        | {
            "base_unit": base_unit,
            "secondary_unit": sec_unit,
            "unit_conversion_factor": conv_factor,
            "is_vat_subject": bool(data.get("is_vat_subject", False)),
            "inventory_account_id": default_account,
        },
        InventoryItem,
        "inventory.item_created",
    )


def add_warehouse(db: Session, company: str, user: m.User, data: dict) -> dict:
    _require_catalog_permission(db, company, user)
    return _add_catalog(db, company, user, data, InventoryWarehouse, "inventory.warehouse_created")


def list_item_warehouses(db: Session, company: str, member: m.Membership, item_id: str) -> dict:
    item = get_entity(db, InventoryItem, company, item_id)
    override = module_override(member, ("inventory", "edit"))
    may_link = override if override is not None else member.role in ("owner", "finance_manager", "advisor")
    return {
        "warehouse_ids": list(db.scalars(
            select(InventoryWarehouseItem.warehouse_id).where(
                InventoryWarehouseItem.company_id == company,
                InventoryWarehouseItem.item_id == item_id,
            ).order_by(InventoryWarehouseItem.warehouse_id)
        )),
        "can_link": item.active and item.item_kind == "goods" and may_link,
    }


def link_item_warehouse(db: Session, company: str, user: m.User, item_id: str, warehouse_id: str) -> dict:
    membership(db, company, user, "write", scope=("inventory", "edit"))
    warehouse = get_entity(db, InventoryWarehouse, company, warehouse_id)
    item = get_entity(db, InventoryItem, company, item_id)
    existing = db.scalar(select(InventoryWarehouseItem.id).where(
        InventoryWarehouseItem.company_id == company,
        InventoryWarehouseItem.warehouse_id == warehouse_id,
        InventoryWarehouseItem.item_id == item_id,
    ))
    if existing is not None:
        return {"warehouse_id": warehouse_id}
    require(warehouse.active, "inactive_warehouse", "انبار غیرفعال است.", 409)
    require(item.active and item.item_kind == "goods", "invalid_warehouse_item", "فقط کالای فعال قابل اتصال است.", 409)
    db.add(InventoryWarehouseItem(company_id=company, warehouse_id=warehouse_id, item_id=item_id))
    audit(db, company, user.id, "inventory.warehouse_item_linked", warehouse_id, {"item_id": item_id})
    return {"warehouse_id": warehouse_id}


def update_item(
    db: Session, company: str, user: m.User, item_id: str, data: dict, version: int | None = None
) -> dict:
    _require_catalog_permission(db, company, user)
    item = get_entity(db, InventoryItem, company, item_id)
    if version is not None:
        check_version(item, version)
    if "name" in data and data["name"] is not None:
        item.name = data["name"]
    if "active" in data and data["active"] is not None:
        item.active = bool(data["active"])
    has_movements = db.scalar(
        select(InventoryMovement.id)
        .where(InventoryMovement.company_id == company, InventoryMovement.item_id == item_id)
        .limit(1)
    )
    if data.get("base_unit") is not None and data["base_unit"] != item.base_unit:
        require(
            not has_movements,
            "inventory_unit_locked",
            "واحد پایهٔ کالایی که گردش دارد قابل تغییر نیست.",
            409,
        )
        item.base_unit = data["base_unit"]
    if "secondary_unit" in data:
        sec_unit = (data.get("secondary_unit") or "").strip() or None
        require(sec_unit != item.base_unit, "invalid_secondary_unit", "واحد فرعی نمی‌تواند با واحد پایه یکسان باشد.")
        item.secondary_unit = sec_unit
    if "unit_conversion_factor" in data:
        conv_factor = (data.get("unit_conversion_factor") or "").strip() or None
        if conv_factor is not None:
            require(Decimal(conv_factor) > 0, "invalid_conversion_factor", "ضریب تبدیل واحد باید مثبت باشد.")
        item.unit_conversion_factor = conv_factor
    if "is_vat_subject" in data and data["is_vat_subject"] is not None:
        item.is_vat_subject = bool(data["is_vat_subject"])
    if data.get("item_kind") is not None and data["item_kind"] != item.item_kind:
        require(
            not has_movements,
            "inventory_kind_locked",
            "نوع کالایی که گردش دارد قابل تغییر نیست.",
            409,
        )
        item.item_kind = data["item_kind"]
    item.version += 1
    db.flush()
    audit(db, company, user.id, "inventory.item_updated", item.id)
    return serialize_fact(item)


def update_warehouse(
    db: Session, company: str, user: m.User, warehouse_id: str, data: dict, version: int | None = None
) -> dict:
    _require_catalog_permission(db, company, user)
    wh = get_entity(db, InventoryWarehouse, company, warehouse_id)
    if version is not None:
        check_version(wh, version)
    if "name" in data and data["name"] is not None:
        wh.name = data["name"]
    if "active" in data and data["active"] is not None:
        wh.active = bool(data["active"])
    wh.version += 1
    db.flush()
    audit(db, company, user.id, "inventory.warehouse_updated", wh.id)
    return serialize_fact(wh)


def _catalogue_draft_reference(db: Session, company: str, record_id: str, *fields: str) -> bool:
    return db.scalar(
        select(OperationDraft.id)
        .where(
            OperationDraft.company_id == company,
            OperationDraft.kind.in_(INVENTORY_OPERATION_KINDS),
            or_(*(OperationDraft.payload[field].as_string() == record_id for field in fields)),
        )
        .limit(1)
    ) is not None


def _voucher_item_reference(db: Session, company: str, item_id: str) -> bool:
    payloads = db.scalars(
        select(OperationDraft.payload)
        .where(OperationDraft.company_id == company, OperationDraft.kind.in_(WAREHOUSE_VOUCHER_KINDS))
        .execution_options(yield_per=250)
    )
    return any(row["item_id"] == item_id for payload in payloads for row in payload["items"])


def delete_item(
    db: Session, company: str, user: m.User, item_id: str, version: int | None = None
) -> dict:
    _require_catalog_permission(db, company, user)
    item = get_entity(db, InventoryItem, company, item_id)
    if version is not None:
        check_version(item, version)
    has_movements = db.scalar(
        select(InventoryMovement.id)
        .where(InventoryMovement.company_id == company, InventoryMovement.item_id == item_id)
        .limit(1)
    )
    require(
        not has_movements,
        "inventory_item_referenced",
        "این کالا دارای گردش انبار است و قابل حذف نیست؛ می‌توانید آن را غیرفعال کنید.",
        409,
    )
    require(
        not _catalogue_draft_reference(db, company, item_id, "item_id")
        and not _voucher_item_reference(db, company, item_id),
        "inventory_item_draft_referenced",
        "این کالا در پیش‌نویس انبار استفاده شده است و قابل حذف نیست.",
        409,
    )
    db.delete(item)
    db.flush()
    audit(db, company, user.id, "inventory.item_deleted", item_id)
    return {"deleted": True, "id": item_id}


def delete_warehouse(
    db: Session, company: str, user: m.User, warehouse_id: str, version: int | None = None
) -> dict:
    _require_catalog_permission(db, company, user)
    wh = get_entity(db, InventoryWarehouse, company, warehouse_id)
    if version is not None:
        check_version(wh, version)
    has_movements = db.scalar(
        select(InventoryMovement.id)
        .where(InventoryMovement.company_id == company, InventoryMovement.warehouse_id == warehouse_id)
        .limit(1)
    )
    require(
        not has_movements,
        "inventory_warehouse_referenced",
        "این انبار دارای گردش است و قابل حذف نیست؛ می‌توانید آن را غیرفعال کنید.",
        409,
    )
    require(
        not _catalogue_draft_reference(db, company, warehouse_id, "warehouse_id", "source_warehouse_id", "destination_warehouse_id"),
        "inventory_warehouse_draft_referenced",
        "این انبار در پیش‌نویس انبار استفاده شده است و قابل حذف نیست.",
        409,
    )
    db.delete(wh)
    db.flush()
    audit(db, company, user.id, "inventory.warehouse_deleted", warehouse_id)
    return {"deleted": True, "id": warehouse_id}


def summary(db: Session, company: str, user: m.User, *, as_of: date | None = None) -> dict:
    ability = capabilities(db, company, user)
    scope = [InventoryMovement.company_id == company]
    if as_of is not None:
        scope.append(InventoryMovement.date <= as_of)
    balances: dict[tuple[str, str], tuple[int, Decimal]] = {}
    recent = deque(maxlen=MOVEMENT_LIMIT)
    movement_count = 0
    with localcontext() as context:
        context.prec = 60
        rows = db.execute(
            select(
                InventoryMovement.id,
                InventoryMovement.item_id,
                InventoryMovement.warehouse_id,
                InventoryMovement.journal_id,
                InventoryMovement.operation_id,
                InventoryMovement.kind,
                InventoryMovement.date,
                InventoryMovement.quantity,
                InventoryMovement.value_irr,
            )
            .where(*scope)
            .order_by(InventoryMovement.sequence)
            .execution_options(yield_per=500)
        ).mappings()
        for row in rows:
            bucket = (row["item_id"], row["warehouse_id"])
            quantity, value = balances.get(bucket, (0, Decimal(0)))
            balances[bucket] = (quantity + row["quantity"], value + Decimal(row["value_irr"]))
            recent.append(dict(row))
            movement_count += 1
    return {
        "items": [
            serialize_fact(row)
            for row in db.scalars(
                select(InventoryItem).where(InventoryItem.company_id == company).order_by(InventoryItem.code)
            )
        ],
        "warehouses": [
            serialize_fact(row)
            for row in db.scalars(
                select(InventoryWarehouse)
                .where(InventoryWarehouse.company_id == company)
                .order_by(InventoryWarehouse.code)
            )
        ],
        "balances": [
            {
                "item_id": item,
                "warehouse_id": warehouse,
                "quantity": quantity,
                "value_irr": canonical_money(value),
            }
            for (item, warehouse), (quantity, value) in balances.items()
        ],
        "as_of": as_of.isoformat() if as_of else None,
        "movements": list(reversed(recent)),
        "movements_truncated": movement_count > MOVEMENT_LIMIT,
        "can_prepare": ability["can_prepare"] and ability["posting_available"],
        "can_manage_catalog": ability["can_manage_accounts"] or ability["can_prepare"],
        "purchase_enabled": True,
        "sale_enabled": True,
    }


def _stock_money(value: str | Decimal | int) -> str:
    try:
        return canonical_money(value)
    except ValueError as error:
        raise DomainError(
            "invalid_amount", "مبلغ عملیات کالا معتبر نیست یا از محدوده مجاز بزرگ‌تر است."
        ) from error


def _stock_date(db: Session, company: str, movement_date: date, latest: date | None) -> None:
    today = datetime.now(ZoneInfo(db.get(m.Company, company).timezone)).date()
    require(movement_date <= today, "inventory_future_date", "تاریخ گردش کالا در آینده است.", 409)
    require(
        latest is None or latest <= movement_date,
        "inventory_date_order",
        "تاریخ گردش نمی‌تواند پیش از آخرین گردش این کالا در انبار باشد.",
        409,
    )


def _check_capacity_qty(available: int, added: int) -> None:
    require(
        available + added <= MAX_STOCK_QUANTITY,
        "inventory_quantity_overflow",
        "مجموع موجودی کالا از سقف مجاز سامانه بیشتر می‌شود.",
        409,
    )


def _stock_and_lines(
    db: Session, company: str, data: dict, operation_id: str
) -> tuple[dict, list[dict], dict[str, str], str]:
    kind = data["kind"]
    purchase = kind == "purchase_goods"
    item = get_entity(db, InventoryItem, company, data["item_id"])
    require(item.item_kind == "goods", "item_not_goods", "گردش انبار فقط برای کالای انباری مجاز است.")
    warehouse = get_entity(db, InventoryWarehouse, company, data["warehouse_id"])
    require(item.active, "inactive_item", "کالای انتخاب‌شده غیرفعال است.", 409)
    require(warehouse.active, "inactive_warehouse", "انبار انتخاب‌شده غیرفعال است.", 409)
    settlement_type = data.get("settlement_type", "on_account")
    if purchase:
        require(
            data.get("revenue_account_id") is None and data.get("cost_account_id") is None,
            "inventory_unexpected_account",
            "حساب درآمد و بهای فروش برای خرید کالا کاربرد ندارند.",
        )
        if settlement_type in ("cash", "mixed"):
            roles = {"other_asset": item.inventory_account_id}
            if data.get("cash_account_id"):
                roles["bank"] = data["cash_account_id"]
            if data.get("cheque_account_id"):
                roles["notes_payable"] = data["cheque_account_id"]
            if data.get("counterparty_account_id"):
                roles["trade_payable"] = data["counterparty_account_id"]
        else:
            roles = {
                "other_asset": item.inventory_account_id,
                "trade_payable": data["counterparty_account_id"],
            }
    else:
        require(
            bool(data.get("revenue_account_id")),
            "inventory_sale_accounts_required",
            "حساب درآمد فروش را انتخاب کنید.",
        )
        if settlement_type in ("cash", "mixed"):
            roles = {
                "revenue": data["revenue_account_id"],
            }
            if data.get("cash_account_id"):
                roles["bank"] = data["cash_account_id"]
            if data.get("cheque_account_id"):
                roles["notes_receivable"] = data["cheque_account_id"]
            if data.get("counterparty_account_id"):
                roles["trade_receivable"] = data["counterparty_account_id"]
        else:
            roles = {
                "trade_receivable": data["counterparty_account_id"],
                "revenue": data["revenue_account_id"],
            }
    require(
        len(set(roles.values())) == len(roles),
        "inventory_accounts_overlap",
        "حساب‌های گردش کالا باید متفاوت باشند.",
    )
    for role, account_id in roles.items():
        expected_r = (
            "other_liability"
            if role == "notes_payable"
            else "other_asset"
            if role == "notes_receivable"
            else role
        )
        _require_account(db, company, account_id, expected_r)

    quantity = data["quantity"]
    available, latest = _warehouse_quantity(db, company, item.id, warehouse.id)
    _stock_date(db, company, data["date"], latest)
    price = Decimal(_stock_money(data["unit_price"]))
    require(
        price > 0 and price == price.to_integral_value(),
        "inventory_invalid_unit_price",
        "قیمت واحد باید یک عدد صحیح مثبت باشد.",
    )
    factor = 10 if data.get("unit", "IRR") == "TOMAN" else 1
    with localcontext() as context:
        context.prec = 60
        amount = _stock_money(price * quantity)
        unit_price_irr = _stock_money(price * factor)
        amount_irr = _stock_money(Decimal(unit_price_irr) * quantity)
        if purchase:
            _check_capacity_qty(available, quantity)
            cost_layers = []
            value_irr = amount_irr
            cost_irr = Decimal(0)
        else:
            company_row = db.get(m.Company, company)
            allow_neg = bool(company_row and company_row.allow_negative_inventory)
            if not allow_neg:
                require(available >= quantity, "inventory_insufficient", "موجودی ثبت‌شده کافی نیست.", 409)
            lots, _ = load_lots(db, company, item.id, warehouse.id)
            cost_layers, cost_irr = consume_fifo(lots, quantity, allow_negative=allow_neg)
            value_irr = _stock_money(-cost_irr)
        values = [amount, amount]
        cost = _stock_money(cost_irr / factor)

    if settlement_type in ("cash", "mixed"):
        from .operation_service import validate_and_build_settlement_lines

        settle_lines = validate_and_build_settlement_lines(
            direction="purchase" if purchase else "sale",
            total_amount=amount,
            settlement_type=settlement_type,
            cash_amount=data.get("cash_amount", 0),
            cheque_amount=data.get("cheque_amount", 0),
            on_account_amount=data.get("on_account_amount", 0),
            cash_account_id=data.get("cash_account_id"),
            cheque_account_id=data.get("cheque_account_id"),
            counterparty_account_id=data.get("counterparty_account_id"),
            party_id=data.get("party_id", ""),
            cheque_number=data.get("cheque_number"),
            cheque_due_date=str(data.get("cheque_due_date")) if data.get("cheque_due_date") else None,
            db=db,
            company=company,
        )
        if purchase:
            lines = [
                {"account_id": item.inventory_account_id, "party_id": "", "debit": amount, "credit": "0"},
                *settle_lines,
            ]
        else:
            rev_line = {
                "account_id": data["revenue_account_id"],
                "party_id": data.get("party_id", ""),
                "debit": "0",
                "credit": amount,
            }
            lines = [*settle_lines, rev_line]
            if cost_irr > 0 and data.get("cost_account_id"):
                cost_str = cost
                lines.extend(
                    [
                        {"account_id": data["cost_account_id"], "party_id": "", "debit": cost_str, "credit": "0"},
                        {"account_id": item.inventory_account_id, "party_id": "", "debit": "0", "credit": cost_str},
                    ]
                )
    else:
        lines = [
            {
                "account_id": account_id,
                "party_id": data["party_id"]
                if role in ("trade_receivable", "trade_payable", "revenue")
                else "",
                "debit": value if index % 2 == 0 else "0",
                "credit": value if index % 2 == 1 else "0",
            }
            for index, ((role, account_id), value) in enumerate(zip(roles.items(), values, strict=True))
        ]
        if not purchase and cost_irr > 0 and data.get("cost_account_id"):
            cost_str = cost
            lines.extend(
                [
                    {"account_id": data["cost_account_id"], "party_id": "", "debit": cost_str, "credit": "0"},
                    {"account_id": item.inventory_account_id, "party_id": "", "debit": "0", "credit": cost_str},
                ]
            )
    return (
        {
            "kind": kind,
            "item_id": item.id,
            "item_code": item.code,
            "item_name": item.name,
            "warehouse_id": warehouse.id,
            "warehouse_code": warehouse.code,
            "warehouse_name": warehouse.name,
            "operation_id": operation_id,
            "source_reference": data["source_reference"],
            "quantity": quantity if purchase else -quantity,
            "unit_price": _stock_money(price),
            "unit_price_irr": unit_price_irr,
            "amount_irr": amount_irr,
            "value_irr": value_irr,
            "cost_layers": cost_layers,
            "policy_version": STOCK_POLICY,
        },
        lines,
        roles,
        amount,
    )


def create_draft(
    db: Session,
    company: str,
    user: m.User,
    data: dict,
    *,
    allow_credit_override: bool = False,
    credit_override_reason: str = "",
) -> dict:
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه تهیه سند ندارید.", 403)
    require(
        ability["posting_available"], "primary_accounting_required", "کاربرد حسابداری اصلی لازم است.", 409
    )
    data = data | {"source_reference": allocate_reference(db, company, data["kind"])}
    identifier = m.uid()
    stock, lines, accounts, amount = _stock_and_lines(db, company, data, identifier)
    if data["kind"] == "sale_goods":
        from .commercial_service import check_credit_limit, sale_credit_amount

        check_credit_limit(
            db, company, user, data.get("party_id", ""), sale_credit_amount(data, amount),
            allow_override=allow_credit_override, override_reason=credit_override_reason,
        )
    result = save_draft(db, company, user, data | {"lines": lines})
    origin = OperationDraft(
        id=identifier,
        company_id=company,
        draft_id=result["id"],
        kind=data["kind"],
        source_reference=data["source_reference"],
        payload=jsonable_encoder(
            data | {
                "amounts": {"amount": amount}, "accounts": accounts, "lines": lines, "stock": stock,
                "credit_override_reason": credit_override_reason.strip() if allow_credit_override else "",
            }
        ),
        actor_id=user.id,
        policy_version=POLICY,
    )
    db.add(origin)
    db.flush()
    audit(
        db,
        company,
        user.id,
        "inventory.operation_prepared",
        identifier,
        {"draft_id": result["id"], "kind": origin.kind, "policy_version": STOCK_POLICY},
    )
    return {"operation_id": identifier, "draft": result, "source_reference": data["source_reference"], "financial_effect": False, "policy_version": POLICY}


def _opening_stock_and_lines(
    db: Session, company: str, data: dict, operation_id: str
) -> tuple[dict, list[dict], dict[str, str], str]:
    item = get_entity(db, InventoryItem, company, data["item_id"])
    require(item.item_kind == "goods", "item_not_goods", "گردش انبار فقط برای کالای انباری مجاز است.")
    warehouse = get_entity(db, InventoryWarehouse, company, data["warehouse_id"])
    require(item.active, "inactive_item", "کالای انتخاب‌شده غیرفعال است.", 409)
    require(warehouse.active, "inactive_warehouse", "انبار انتخاب‌شده غیرفعال است.", 409)
    _require_account(db, company, data["equity_account_id"], "equity")

    duplicate = db.scalar(
        select(OperationDraft.id)
        .join(Draft, and_(Draft.company_id == company, Draft.id == OperationDraft.draft_id))
        .where(
            OperationDraft.company_id == company,
            OperationDraft.id != operation_id,
            OperationDraft.kind == "opening_stock",
            OperationDraft.payload["item_id"].as_string() == item.id,
            OperationDraft.payload["warehouse_id"].as_string() == warehouse.id,
            OperationDraft.payload["period_id"].as_string() == data["period_id"],
            Draft.state != "discarded",
        )
        .limit(1)
    )
    require(
        not duplicate, "opening_stock_exists", "موجودی اول دوره این کالا در این انبار قبلاً ثبت شده است.", 409
    )

    quantity = data["quantity"]
    price = Decimal(_stock_money(data["unit_price"]))
    require(
        price > 0 and price == price.to_integral_value(),
        "inventory_invalid_unit_price",
        "قیمت واحد باید عدد صحیح مثبت باشد.",
    )
    factor = 10 if data.get("unit", "IRR") == "TOMAN" else 1
    with localcontext() as context:
        context.prec = 60
        amount = _stock_money(price * quantity)
        unit_price_irr = _stock_money(price * factor)
        amount_irr = _stock_money(Decimal(unit_price_irr) * quantity)

    roles = {"other_asset": item.inventory_account_id, "equity": data["equity_account_id"]}
    lines = [
        {"account_id": item.inventory_account_id, "party_id": "", "debit": amount, "credit": "0"},
        {"account_id": data["equity_account_id"], "party_id": "", "debit": "0", "credit": amount},
    ]
    stock = {
        "kind": "opening_stock",
        "item_id": item.id,
        "item_code": item.code,
        "item_name": item.name,
        "warehouse_id": warehouse.id,
        "warehouse_code": warehouse.code,
        "warehouse_name": warehouse.name,
        "operation_id": operation_id,
        "source_reference": data["source_reference"],
        "quantity": quantity,
        "unit_price": _stock_money(price),
        "unit_price_irr": unit_price_irr,
        "amount_irr": amount_irr,
        "value_irr": amount_irr,
        "policy_version": STOCK_POLICY,
    }
    return stock, lines, roles, amount


def create_opening_stock_draft(db: Session, company: str, user: m.User, data: dict) -> dict:
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه تهیه سند ندارید.", 403)
    require(
        ability["posting_available"], "primary_accounting_required", "کاربرد حسابداری اصلی لازم است.", 409
    )
    period = get_entity(db, m.Period, company, data["period_id"])
    data = {"date": period.start, "description": "موجودی اول دوره انبار", "unit": "IRR"} | data
    data = data | {"source_reference": allocate_reference(db, company, 'opening_stock')}
    identifier = m.uid()
    stock, lines, accounts, amount = _opening_stock_and_lines(db, company, data, identifier)
    result = save_draft(db, company, user, data | {"lines": lines})
    origin = OperationDraft(
        id=identifier,
        company_id=company,
        draft_id=result["id"],
        kind="opening_stock",
        source_reference=data["source_reference"],
        payload=jsonable_encoder(
            data
            | {
                "kind": "opening_stock",
                "amounts": {"amount": amount},
                "accounts": accounts,
                "lines": lines,
                "stock": stock,
            }
        ),
        actor_id=user.id,
        policy_version=POLICY,
    )
    db.add(origin)
    db.flush()
    audit(
        db,
        company,
        user.id,
        "inventory.operation_prepared",
        identifier,
        {"draft_id": result["id"], "kind": origin.kind, "policy_version": STOCK_POLICY},
    )
    return {"operation_id": identifier, "draft": result, "source_reference": data["source_reference"], "financial_effect": False, "policy_version": POLICY}


def _transfer_stock_and_lines(
    db: Session, company: str, data: dict, operation_id: str
) -> tuple[dict, list[dict], dict[str, str], str]:
    item = get_entity(db, InventoryItem, company, data["item_id"])
    require(item.item_kind == "goods", "item_not_goods", "گردش انبار فقط برای کالای انباری مجاز است.")
    src_wh = get_entity(db, InventoryWarehouse, company, data["source_warehouse_id"])
    dst_wh = get_entity(db, InventoryWarehouse, company, data["destination_warehouse_id"])
    require(item.active, "inactive_item", "کالای انتخاب‌شده غیرفعال است.", 409)
    require(src_wh.active, "inactive_warehouse", "انبار مبدأ غیرفعال است.", 409)
    require(dst_wh.active, "inactive_warehouse", "انبار مقصد غیرفعال است.", 409)
    require(
        src_wh.id != dst_wh.id, "inventory_same_warehouse", "انبار مبدأ و مقصد نمی‌توانند یکسان باشند.", 409
    )

    quantity = data["quantity"]
    src_qty, latest = _warehouse_quantity(db, company, item.id, src_wh.id)
    _stock_date(db, company, data["date"], latest)
    require(src_qty >= quantity, "inventory_insufficient", "موجودی ثبت‌شده کافی نیست.", 409)

    dst_qty, _ = _warehouse_quantity(db, company, item.id, dst_wh.id)
    _check_capacity_qty(dst_qty, quantity)

    lots, _ = load_lots(db, company, item.id, src_wh.id)
    cost_layers, cost_irr = consume_fifo(lots, quantity, allow_negative=False)
    cost_irr_str = _stock_money(cost_irr)
    unit_cost_irr = _stock_money((cost_irr / quantity).quantize(Decimal("0.000001"))) if quantity > 0 else "0"

    lines = [
        {"account_id": item.inventory_account_id, "party_id": "", "debit": cost_irr_str, "credit": "0"},
        {"account_id": item.inventory_account_id, "party_id": "", "debit": "0", "credit": cost_irr_str},
    ]
    roles = {"other_asset": item.inventory_account_id}
    stock = {
        "kind": "transfer_goods",
        "item_id": item.id,
        "item_code": item.code,
        "item_name": item.name,
        "warehouse_id": src_wh.id,
        "source_warehouse_id": src_wh.id,
        "destination_warehouse_id": dst_wh.id,
        "operation_id": operation_id,
        "quantity": quantity,
        "cost_irr": cost_irr_str,
        "policy_version": STOCK_POLICY,
        "movements": [
            {
                "kind": "transfer_out",
                "item_id": item.id,
                "warehouse_id": src_wh.id,
                "operation_id": operation_id,
                "quantity": -quantity,
                "value_irr": _stock_money(-cost_irr),
                "cost_layers": cost_layers,
                "source_reference": data["source_reference"],
            },
            {
                "kind": "transfer_in",
                "item_id": item.id,
                "warehouse_id": dst_wh.id,
                "operation_id": operation_id,
                "quantity": quantity,
                "value_irr": cost_irr_str,
                "unit_price_irr": unit_cost_irr,
                "source_reference": data["source_reference"],
            },
        ],
    }
    return stock, lines, roles, cost_irr_str


def create_transfer_draft(db: Session, company: str, user: m.User, data: dict) -> dict:
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه تهیه سند ندارید.", 403)
    require(
        ability["posting_available"], "primary_accounting_required", "کاربرد حسابداری اصلی لازم است.", 409
    )
    data = data | {"source_reference": allocate_reference(db, company, 'transfer_goods')}
    identifier = m.uid()
    stock, lines, accounts, amount = _transfer_stock_and_lines(db, company, data, identifier)
    result = save_draft(db, company, user, data | {"unit": "IRR", "lines": lines})
    origin = OperationDraft(
        id=identifier,
        company_id=company,
        draft_id=result["id"],
        kind="transfer_goods",
        source_reference=data["source_reference"],
        payload=jsonable_encoder(
            data
            | {
                "kind": "transfer_goods",
                "unit": "IRR",
                "amounts": {"amount": amount},
                "accounts": accounts,
                "lines": lines,
                "stock": stock,
            }
        ),
        actor_id=user.id,
        policy_version=POLICY,
    )
    db.add(origin)
    db.flush()
    audit(
        db,
        company,
        user.id,
        "inventory.operation_prepared",
        identifier,
        {"draft_id": result["id"], "kind": origin.kind, "policy_version": STOCK_POLICY},
    )
    return {"operation_id": identifier, "draft": result, "source_reference": data["source_reference"], "financial_effect": False, "policy_version": POLICY}


def _adjustment_stock_and_lines(
    db: Session, company: str, data: dict, operation_id: str
) -> tuple[dict, list[dict], dict[str, str], str]:
    item = get_entity(db, InventoryItem, company, data["item_id"])
    require(item.item_kind == "goods", "item_not_goods", "گردش انبار فقط برای کالای انباری مجاز است.")
    warehouse = get_entity(db, InventoryWarehouse, company, data["warehouse_id"])
    require(item.active, "inactive_item", "کالای انتخاب‌شده غیرفعال است.", 409)
    require(warehouse.active, "inactive_warehouse", "انبار انتخاب‌شده غیرفعال است.", 409)

    system_quantity, latest = _warehouse_quantity(db, company, item.id, warehouse.id)
    _stock_date(db, company, data["date"], latest)

    counted_quantity = data["counted_quantity"]
    diff = counted_quantity - system_quantity
    require(
        diff != 0,
        "inventory_no_difference",
        "تعداد شمارش‌شده با موجودی سیستم برابر است و نیازی به تعدیل ندارد.",
        409,
    )

    adj_account = get_entity(db, Account, company, data["adjustment_account_id"])
    require(adj_account.active, "inactive_account", "حساب تعدیل غیرفعال است.")

    if diff < 0:
        require(system_quantity >= abs(diff), "inventory_insufficient", "موجودی ثبت‌شده کافی نیست.", 409)
        lots, _ = load_lots(db, company, item.id, warehouse.id)
        cost_layers, cost_irr = consume_fifo(lots, abs(diff), allow_negative=False)
        val_str = _stock_money(-cost_irr)
        adj_amt = _stock_money(cost_irr)
        unit_p_irr = "0"
        lines = [
            {"account_id": data["adjustment_account_id"], "party_id": "", "debit": adj_amt, "credit": "0"},
            {"account_id": item.inventory_account_id, "party_id": "", "debit": "0", "credit": adj_amt},
        ]
    else:
        _check_capacity_qty(system_quantity, diff)
        unit_p = Decimal(_stock_money(data.get("unit_price") or 0))
        cost_irr = unit_p * diff
        val_str = _stock_money(cost_irr)
        adj_amt = val_str
        unit_p_irr = _stock_money(unit_p)
        cost_layers = []
        lines = [
            {"account_id": item.inventory_account_id, "party_id": "", "debit": adj_amt, "credit": "0"},
            {"account_id": data["adjustment_account_id"], "party_id": "", "debit": "0", "credit": adj_amt},
        ]

    stock = {
        "kind": "adjustment",
        "item_id": item.id,
        "item_code": item.code,
        "item_name": item.name,
        "warehouse_id": warehouse.id,
        "warehouse_code": warehouse.code,
        "warehouse_name": warehouse.name,
        "operation_id": operation_id,
        "source_reference": data["source_reference"],
        "quantity": diff,
        "value_irr": val_str,
        "unit_price_irr": unit_p_irr,
        "cost_layers": cost_layers,
        "difference": diff,
        "system_quantity": system_quantity,
        "counted_quantity": counted_quantity,
        "policy_version": STOCK_POLICY,
    }
    roles = {"inventory": item.inventory_account_id, "adjustment": data["adjustment_account_id"]}
    return stock, lines, roles, adj_amt


def create_adjustment_draft(db: Session, company: str, user: m.User, data: dict) -> dict:
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه تهیه سند ندارید.", 403)
    require(
        ability["posting_available"], "primary_accounting_required", "کاربرد حسابداری اصلی لازم است.", 409
    )
    data = data | {"source_reference": allocate_reference(db, company, 'stock_adjustment')}
    identifier = m.uid()
    stock, lines, accounts, amount = _adjustment_stock_and_lines(db, company, data, identifier)
    unit = data.get("unit", "IRR")
    result = save_draft(db, company, user, data | {"unit": unit, "lines": lines})
    origin = OperationDraft(
        id=identifier,
        company_id=company,
        draft_id=result["id"],
        kind="stock_adjustment",
        source_reference=data["source_reference"],
        payload=jsonable_encoder(
            data
            | {
                "kind": "stock_adjustment",
                "unit": unit,
                "amounts": {"amount": amount},
                "accounts": accounts,
                "lines": lines,
                "stock": stock,
            }
        ),
        actor_id=user.id,
        policy_version=POLICY,
    )
    db.add(origin)
    db.flush()
    audit(
        db,
        company,
        user.id,
        "inventory.operation_prepared",
        identifier,
        {"draft_id": result["id"], "kind": origin.kind, "policy_version": STOCK_POLICY},
    )
    return {"operation_id": identifier, "draft": result, "source_reference": data["source_reference"], "financial_effect": False, "policy_version": POLICY}


def _negated_value(value) -> str:
    amount = Decimal(str(value or "0"))
    return _stock_money(-amount if amount else Decimal(0))


def _reversal_stock(db: Session, company: str, draft: Draft, correction: dict) -> dict | None:
    original = get_entity(db, NativeJournal, company, correction["original_journal_id"])
    stock = original.snapshot.get("inventory")
    if not stock:
        return None
    require(
        correction["kind"] == "reversal",
        "inventory_replacement_required",
        "برای جایگزینی سند کالا، پس از برگشت عملیات جدید کالا بسازید.",
        409,
    )
    if "movements" in stock:
        movements = []
        for movement in stock["movements"]:
            available, latest = _warehouse_quantity(db, company, movement["item_id"], movement["warehouse_id"])
            _stock_date(db, company, draft.date, latest)
            quantity = movement["quantity"]
            if quantity > 0:
                require(available >= quantity, "inventory_insufficient", "موجودی ثبت‌شده برای برگشت کافی نیست.", 409)
                lots, _ = load_lots(db, company, movement["item_id"], movement["warehouse_id"])
                lot = lots.get(original.id)
                require(
                    lot is not None and lot.remaining == quantity,
                    "inventory_receipt_consumed",
                    "ابتدا گردش‌های مصرف‌کنندهٔ این رسید را برگشت دهید.",
                    409,
                )
            else:
                _check_capacity_qty(available, -quantity)
            movements.append(movement | {
                "kind": "reversal", "reversed_kind": movement["kind"], "reversal_of": original.id,
                "quantity": -quantity, "value_irr": _negated_value(movement.get("value_irr")),
            })
        return stock | {"kind": "reversal", "movements": movements}
    available, latest = _warehouse_quantity(db, company, stock["item_id"], stock["warehouse_id"])
    _stock_date(db, company, draft.date, latest)
    if stock["kind"] == "purchase_goods":
        lots, _ = load_lots(db, company, stock["item_id"], stock["warehouse_id"])
        lot = lots.get(original.id)
        require(
            lot is not None and lot.remaining == stock["quantity"],
            "inventory_purchase_consumed",
            "بخشی از این خرید مصرف شده است؛ ابتدا فروش‌های وابسته را برگشت دهید.",
            409,
        )
    elif stock["quantity"] > 0:
        require(available >= stock["quantity"], "inventory_insufficient", "موجودی ثبت‌شده برای برگشت کافی نیست.", 409)
    else:
        _check_capacity_qty(available, -stock["quantity"])
    return stock | {
        "kind": "reversal",
        "reversed_kind": stock["kind"],
        "reversal_of": original.id,
        "quantity": -stock["quantity"],
        "value_irr": _negated_value(stock.get("value_irr")),
    }


def validate_posting(db: Session, company: str, draft: Draft, correction: dict | None) -> dict | None:
    if correction:
        return _reversal_stock(db, company, draft, correction)
    origin = db.scalar(
        select(OperationDraft).where(
            OperationDraft.company_id == company,
            OperationDraft.draft_id == draft.id,
            OperationDraft.kind.in_(INVENTORY_OPERATION_KINDS),
        )
    )
    if origin is None:
        return None
    data = origin.payload | {"date": date.fromisoformat(origin.payload["date"])}
    expected = validate_lines(db, company, {"unit": data.get("unit", "IRR"), "lines": data["lines"]})
    require(
        draft.lines == expected
        and draft.date == data["date"]
        and draft.period_id == data["period_id"]
        and draft.original_unit == data.get("unit", "IRR")
        and draft.description == data["description"],
        "inventory_draft_changed",
        "پیش‌نویس با عملیات کالا یکسان نیست؛ از مسیر کالا پیش‌نویس تازه بسازید.",
        409,
    )
    if origin.kind in GOODS_KINDS:
        stock, _lines, _accounts, _amount = _stock_and_lines(db, company, data, origin.id)
    elif origin.kind == "opening_stock":
        stock, _lines, _accounts, _amount = _opening_stock_and_lines(db, company, data, origin.id)
    elif origin.kind == "transfer_goods":
        stock, _lines, _accounts, _amount = _transfer_stock_and_lines(db, company, data, origin.id)
    elif origin.kind in WAREHOUSE_VOUCHER_KINDS:
        from .warehouse_voucher_service import voucher_stock_and_lines

        stock, lines = voucher_stock_and_lines(db, company, data, origin.id)
        require(lines == data["lines"], "inventory_draft_changed", "حساب یا مبلغ سند انبار تغییر کرده است.", 409)
    elif origin.kind == "stock_adjustment":
        stock, _lines, _accounts, _amount = _adjustment_stock_and_lines(db, company, data, origin.id)
    else:
        return None
    require(
        stock == data["stock"],
        "inventory_cost_changed",
        "مبنای بهای کالا تغییر کرده است؛ پیش‌نویس را کنار بگذارید و دوباره بسازید.",
        409,
    )
    return stock


def add_posted_movement(db: Session, company: str, journal: NativeJournal, stock: dict) -> list[InventoryMovement]:
    movements = stock.get("movements")
    base_seq = (
        db.scalar(select(func.max(InventoryMovement.sequence)).where(InventoryMovement.company_id == company))
        or 0
    )
    created: list[InventoryMovement] = []
    if movements and isinstance(movements, list):
        for idx, m_data in enumerate(movements):
            base_seq += 1
            row = InventoryMovement(
                company_id=company,
                journal_id=journal.id,
                date=journal.date,
                sequence=base_seq,
                line_index=int(m_data.get("line_index", idx)),
                document_line_id=m_data.get("document_line_id"),
                item_id=m_data["item_id"],
                warehouse_id=m_data["warehouse_id"],
                operation_id=m_data["operation_id"],
                kind=m_data["kind"],
                quantity=m_data["quantity"],
                value_irr=m_data["value_irr"],
                evidence=m_data,
            )
            db.add(row)
            created.append(row)
    else:
        base_seq += 1
        row = InventoryMovement(
            company_id=company,
            journal_id=journal.id,
            date=journal.date,
            sequence=base_seq,
            line_index=int(stock.get("line_index", 0)),
            document_line_id=stock.get("document_line_id"),
            item_id=stock["item_id"],
            warehouse_id=stock["warehouse_id"],
            operation_id=stock["operation_id"],
            kind=stock["kind"],
            quantity=stock["quantity"],
            value_irr=stock["value_irr"],
            evidence=stock,
        )
        db.add(row)
        created.append(row)
    db.flush()
    return created


def kardex(
    db: Session,
    company: str,
    user: m.User,
    *,
    warehouse_id: str | None = None,
    item_id: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict:
    membership(db, company, user, scope=("inventory", "view"))
    stmt = select(InventoryMovement).where(InventoryMovement.company_id == company)
    if warehouse_id:
        stmt = stmt.where(InventoryMovement.warehouse_id == warehouse_id)
    if item_id:
        stmt = stmt.where(InventoryMovement.item_id == item_id)
    if start_date:
        stmt = stmt.where(InventoryMovement.date >= start_date)
    if end_date:
        stmt = stmt.where(InventoryMovement.date <= end_date)
    rows = list(
        db.scalars(
            stmt.order_by(
                InventoryMovement.date.asc(),
                InventoryMovement.sequence.asc(),
                InventoryMovement.line_index.asc(),
            )
        )
    )
    items_map = {
        i.id: i
        for i in db.scalars(select(InventoryItem).where(InventoryItem.company_id == company))
    }
    wh_map = {
        w.id: w
        for w in db.scalars(select(InventoryWarehouse).where(InventoryWarehouse.company_id == company))
    }
    bal_qty = 0
    bal_val = Decimal(0)
    total_in_qty = 0
    total_out_qty = 0
    total_in_val = Decimal(0)
    total_out_val = Decimal(0)
    result_rows: list[dict] = []
    for row in rows:
        qty = int(row.quantity)
        val = Decimal(str(row.value_irr or "0"))
        in_qty = qty if qty > 0 else 0
        out_qty = abs(qty) if qty < 0 else 0
        in_val = val if qty > 0 else Decimal(0)
        out_val = val if qty < 0 else Decimal(0)
        bal_qty += qty
        bal_val += in_val - out_val
        total_in_qty += in_qty
        total_out_qty += out_qty
        total_in_val += in_val
        total_out_val += out_val
        ev = row.evidence or {}
        item_obj = items_map.get(row.item_id)
        wh_obj = wh_map.get(row.warehouse_id)
        abs_qty = abs(qty)
        unit_cost = ev.get("unit_cost_irr") or (str(int(val // abs_qty)) if abs_qty > 0 and val > 0 else "0")
        result_rows.append(
            {
                "id": row.id,
                "date": row.date.isoformat(),
                "kind": ev.get("voucher_type") or ev.get("voucher_kind") or row.kind,
                "source_reference": ev.get("source_reference") or row.operation_id,
                "item_id": row.item_id,
                "item_code": item_obj.code if item_obj else ev.get("item_code", ""),
                "item_name": item_obj.name if item_obj else ev.get("item_name", ""),
                "warehouse_id": row.warehouse_id,
                "warehouse_name": wh_obj.name if wh_obj else ev.get("warehouse_name", ""),
                "in_qty": in_qty,
                "out_qty": out_qty,
                "balance_qty": bal_qty,
                "unit_cost_irr": str(unit_cost),
                "in_value_irr": str(int(in_val)),
                "out_value_irr": str(int(out_val)),
                "balance_value_irr": str(int(bal_val)),
            }
        )
    return {
        "items": result_rows,
        "totals": {
            "total_in_qty": total_in_qty,
            "total_out_qty": total_out_qty,
            "final_balance_qty": bal_qty,
            "total_in_value_irr": str(int(total_in_val)),
            "total_out_value_irr": str(int(total_out_val)),
            "final_balance_value_irr": str(int(bal_val)),
        },
    }


from .inventory_reporting_service import (  # noqa: E402, F401
    assess_nrv,
    cardex,
    create_nrv_adjustment_draft,
    item_profit_report,
    valuation_report,
)



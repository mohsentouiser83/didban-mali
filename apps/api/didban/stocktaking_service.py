"""Quantity-only physical inventory count (stocktaking) without financial valuation."""

from datetime import date

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .accounting_models import Draft
from .errors import require
from .http import paginate
from .inventory_models import InventoryItem, InventoryMovement, InventoryWarehouse, InventoryWarehouseItem
from .inventory_service import STOCK_POLICY, _stock_date, _warehouse_quantity, next_movement_sequence
from .operation_models import OperationDraft
from .operation_numbering import allocate_reference
from .operation_service import POLICY
from .posting_models import NativeJournal
from .security import membership, module_override
from .services import get_entity
from .workflow import audit

CREATE_SCOPE = ("inventory", "create")
STOCKTAKING_LABEL = "انبارگردانی"


def stocktaking_options(db: Session, company: str, user: m.User, member: m.Membership) -> dict:
    """Return active warehouses for quantity-only stocktaking."""
    grant = module_override(member, CREATE_SCOPE)
    if grant is False or (grant is None and member.role not in ("owner", "finance_manager", "advisor")):
        return {"can_create": False, "warehouses": []}

    warehouses = db.scalars(
        select(InventoryWarehouse)
        .where(InventoryWarehouse.company_id == company, InventoryWarehouse.active.is_(True))
        .order_by(InventoryWarehouse.code)
    )
    return {
        "can_create": True,
        "warehouses": [{"value": w.id, "label": w.name} for w in warehouses],
    }


def stocktaking_sheet(db: Session, company: str, warehouse_id: str, as_of: date) -> dict:
    """Build a warehouse count sheet showing quantity-only book balances."""
    warehouse = get_entity(db, InventoryWarehouse, company, warehouse_id)
    require(warehouse.active, "inactive_warehouse", "انبار انتخاب‌شده غیرفعال است.", 409)

    linked_ids = set(db.scalars(
        select(InventoryWarehouseItem.item_id).where(
            InventoryWarehouseItem.company_id == company,
            InventoryWarehouseItem.warehouse_id == warehouse.id,
        )
    ))
    goods = list(db.scalars(
        select(InventoryItem)
        .where(
            InventoryItem.company_id == company,
            InventoryItem.item_kind == "goods",
            InventoryItem.active.is_(True),
        )
        .order_by(InventoryItem.code)
    ))

    rows: list[tuple[bool, dict]] = []
    for item in goods:
        system_qty, latest = _warehouse_quantity(db, company, item.id, warehouse.id, as_of=as_of)
        is_relevant = system_qty > 0 or item.id in linked_ids
        rows.append((
            not is_relevant,
            {
                "item_id": item.id,
                "item_code": item.code,
                "item_name": item.name,
                "base_unit": item.base_unit,
                "system_quantity": system_qty,
                "latest_movement_date": latest,
            },
        ))
    rows.sort(key=lambda pair: (pair[0], pair[1]["item_code"]))
    return {
        "warehouse_id": warehouse.id,
        "warehouse_name": warehouse.name,
        "as_of": as_of,
        "items": [item for _, item in rows],
    }


def list_stocktaking(db: Session, company: str, limit: int, cursor: str | None) -> dict:
    """List paginated stocktaking operations and their current state."""
    page = paginate(
        db, OperationDraft, company, limit, cursor,
        filters=[OperationDraft.kind == "stocktaking"],
        transform=lambda op: op,
    )
    operations = page["items"]
    draft_ids = [op.draft_id for op in operations if op.draft_id]
    states: dict[str, str] = {}
    reversed_drafts: set[str] = set()
    if draft_ids:
        states = dict(db.execute(
            select(Draft.id, Draft.state).where(Draft.company_id == company, Draft.id.in_(draft_ids))
        ).tuples().all())
        reversal = NativeJournal.__table__.alias("stocktaking_reversals")
        reversed_drafts = set(db.scalars(
            select(NativeJournal.draft_id)
            .join(reversal, (reversal.c.company_id == company) & (reversal.c.reversal_of == NativeJournal.id))
            .where(NativeJournal.company_id == company, NativeJournal.draft_id.in_(draft_ids))
        ))

    items = []
    for op in operations:
        movements = op.payload.get("stock", {}).get("movements", [])
        shortage_count = sum(1 for mov in movements if mov.get("quantity", 0) < 0)
        surplus_count = sum(1 for mov in movements if mov.get("quantity", 0) > 0)
        if op.draft_id:
            state = "reversed" if op.draft_id in reversed_drafts else states.get(op.draft_id, "posted")
        else:
            state = "posted"
        items.append({
            "id": op.id,
            "draft_id": op.draft_id,
            "source_reference": op.source_reference,
            "date": op.payload["date"],
            "warehouse_name": op.payload["stock"]["warehouse_name"],
            "counted_item_count": len(op.payload.get("items", [])),
            "variance_item_count": len(movements),
            "shortage_count": shortage_count,
            "surplus_count": surplus_count,
            "reference": op.payload.get("reference", ""),
            "description": op.payload.get("description", ""),
            "state": state,
        })
    return page | {"items": items}


def create_stocktaking(db: Session, company: str, user: m.User, data: dict) -> dict:
    """Record a quantity-only physical inventory count without financial valuation."""
    membership(db, company, user, "write", scope=CREATE_SCOPE)
    warehouse = get_entity(db, InventoryWarehouse, company, data["warehouse_id"])
    require(warehouse.active, "inactive_warehouse", "انبار انتخاب‌شده غیرفعال است.", 409)
    require(
        len({row["item_id"] for row in data["items"]}) == len(data["items"]),
        "duplicate_stocktaking_item", "هر کالا را یک‌بار در برگه انبارگردانی وارد کنید.",
    )

    identifier = m.uid()
    source_reference = allocate_reference(db, company, "stocktaking")
    movements: list[dict] = []
    for index, row in enumerate(data["items"]):
        item = get_entity(db, InventoryItem, company, row["item_id"])
        require(item.active and item.item_kind == "goods", "invalid_voucher_item", "کالای انباری فعال انتخاب کنید.", 409)
        system_quantity, latest = _warehouse_quantity(db, company, item.id, warehouse.id)
        _stock_date(db, company, data["date"], latest)

        counted_quantity = row["counted_quantity"]
        diff = counted_quantity - system_quantity
        if diff == 0:
            continue
        raw_cost = row.get("unit_cost_irr")
        unit_cost = int(str(raw_cost).strip()) if raw_cost not in (None, "") else 0
        diff_value = abs(diff) * unit_cost

        movements.append({
            "kind": "adjustment",
            "voucher_kind": "stocktaking",
            "line_index": index,
            "item_id": item.id,
            "item_code": item.code,
            "item_name": item.name,
            "base_unit": item.base_unit,
            "warehouse_id": warehouse.id,
            "warehouse_code": warehouse.code,
            "warehouse_name": warehouse.name,
            "operation_id": identifier,
            "source_reference": source_reference,
            "system_quantity": system_quantity,
            "counted_quantity": counted_quantity,
            "difference": diff,
            "quantity": diff,
            "unit_cost_irr": str(unit_cost),
            "value_irr": str(diff_value),
            "shortage_account_id": data.get("shortage_account_id") if diff < 0 else None,
            "surplus_account_id": data.get("surplus_account_id") if diff > 0 else None,
            "policy_version": STOCK_POLICY,
        })

    require(
        len(movements) > 0,
        "inventory_no_difference",
        "هیچ مغایرتی بین موجودی سیستم و شمارش ثبت نشده است؛ سند تعدیل نیاز نیست.",
        409,
    )

    stock = {
        "kind": "stocktaking",
        "operation_id": identifier,
        "warehouse_name": warehouse.name,
        "movements": movements,
    }
    payload = jsonable_encoder(data | {
        "kind": "stocktaking",
        "description": data["description"].strip() or STOCKTAKING_LABEL,
        "reference": data["reference"].strip(),
        "source_reference": source_reference,
        "stock": stock,
    })
    db.add(OperationDraft(
        id=identifier,
        company_id=company,
        draft_id=None,
        kind="stocktaking",
        source_reference=source_reference,
        payload=payload,
        actor_id=user.id,
        policy_version=POLICY,
    ))
    db.flush()

    seq = next_movement_sequence(db, company)
    for mov in movements:
        seq += 1
        db.add(InventoryMovement(
            company_id=company,
            journal_id=None,
            date=data["date"],
            sequence=seq,
            line_index=int(mov["line_index"]),
            document_line_id=None,
            item_id=mov["item_id"],
            warehouse_id=mov["warehouse_id"],
            operation_id=identifier,
            kind=mov["kind"],
            quantity=mov["quantity"],
            value_irr="0",
            evidence=mov,
        ))
    db.flush()
    audit(db, company, user.id, "inventory.stocktaking_recorded", identifier, {
        "kind": "stocktaking", "source_reference": source_reference, "policy_version": STOCK_POLICY,
    })
    return {"operation_id": identifier, "draft": None, "source_reference": source_reference, "financial_effect": False}

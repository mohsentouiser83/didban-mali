"""Warehouse receipts and issues recorded as FIFO stock movements without separate journal posting."""

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .accounting_models import Account, Draft
from .errors import require
from .http import paginate
from .inventory_models import InventoryItem, InventoryMovement, InventoryWarehouse
from .inventory_service import STOCK_POLICY, _stock_date, _warehouse_quantity, next_movement_sequence
from .operation_models import OperationDraft
from .operation_numbering import allocate_reference
from .operation_service import POLICY
from .posting_models import NativeJournal
from .security import membership, module_override
from .services import get_entity
from .workflow import audit

VOUCHER_LABELS = {"warehouse_receipt": "رسید انبار", "warehouse_issue": "خروج انبار"}
DIRECTION_KINDS = {"receipts": "warehouse_receipt", "issues": "warehouse_issue"}
CREATE_SCOPE = ("inventory", "create")


def voucher_options(db: Session, company: str, user: m.User, member: m.Membership) -> dict:
    """Return active goods items and warehouses for quantity-only vouchers."""
    grant = module_override(member, CREATE_SCOPE)
    if grant is False or (grant is None and member.role not in ("owner", "finance_manager", "advisor")):
        return {"can_create": False, "items": [], "warehouses": [], "accounts": []}

    goods = list(db.scalars(
        select(InventoryItem)
        .where(InventoryItem.company_id == company, InventoryItem.item_kind == "goods")
        .order_by(InventoryItem.code)
    ))
    warehouses = db.scalars(
        select(InventoryWarehouse)
        .where(InventoryWarehouse.company_id == company, InventoryWarehouse.active.is_(True))
        .order_by(InventoryWarehouse.code)
    )
    from .account_catalogue_service import non_postable_account_ids

    accounts = db.scalars(
        select(Account).where(Account.company_id == company, Account.active.is_(True)).order_by(Account.code)
    )
    blocked = non_postable_account_ids(db, company) | {item.inventory_account_id for item in goods}
    return {
        "can_create": True,
        "items": [
            {"value": item.id, "label": f"{item.code} · {item.name}", "unit": item.base_unit}
            for item in goods if item.active
        ],
        "warehouses": [{"value": warehouse.id, "label": warehouse.name} for warehouse in warehouses],
        "accounts": [
            {"value": account.id, "label": f"{account.code} · {account.name}"}
            for account in accounts if account.id not in blocked
        ],
    }


def list_vouchers(db: Session, company: str, direction: str, limit: int, cursor: str | None) -> dict:
    """List paginated warehouse receipts or issues."""
    page = paginate(
        db, OperationDraft, company, limit, cursor,
        filters=[OperationDraft.kind == DIRECTION_KINDS[direction]],
        transform=lambda operation: operation,
    )
    operations = page["items"]
    draft_ids = [operation.draft_id for operation in operations if operation.draft_id]
    states: dict[str, str] = {}
    reversed_drafts: set[str] = set()
    if draft_ids:
        states = dict(db.execute(
            select(Draft.id, Draft.state).where(Draft.company_id == company, Draft.id.in_(draft_ids))
        ).tuples().all())
        reversal = NativeJournal.__table__.alias("voucher_reversals")
        reversed_drafts = set(db.scalars(
            select(NativeJournal.draft_id)
            .join(reversal, (reversal.c.company_id == company) & (reversal.c.reversal_of == NativeJournal.id))
            .where(NativeJournal.company_id == company, NativeJournal.draft_id.in_(draft_ids))
        ))
    return page | {
        "items": [
            {
                "id": operation.id,
                "draft_id": operation.draft_id,
                "source_reference": operation.source_reference,
                "date": operation.payload["date"],
                "warehouse_name": operation.payload["stock"]["warehouse_name"],
                "item_count": len(operation.payload["items"]),
                "reference": operation.payload.get("reference", ""),
                "description": operation.payload.get("description", ""),
                "state": (
                    "reversed" if operation.draft_id in reversed_drafts else states.get(operation.draft_id, "posted")
                ) if operation.draft_id else "posted",
            }
            for operation in operations
        ],
    }


def create_voucher(db: Session, company: str, user: m.User, kind: str, data: dict) -> dict:
    """Record a quantity-only warehouse receipt or issue without financial journal posting."""
    membership(db, company, user, "write", scope=CREATE_SCOPE)
    warehouse = get_entity(db, InventoryWarehouse, company, data["warehouse_id"])
    require(warehouse.active, "inactive_warehouse", "انبار انتخاب‌شده غیرفعال است.", 409)
    require(
        len({row["item_id"] for row in data["items"]}) == len(data["items"]),
        "duplicate_voucher_item", "هر کالا را یک‌بار در سند وارد کنید.",
    )

    identifier = m.uid()
    source_reference = allocate_reference(db, company, kind)
    receipt = kind == "warehouse_receipt"
    movements: list[dict] = []

    for index, row in enumerate(data["items"]):
        item = get_entity(db, InventoryItem, company, row["item_id"])
        require(item.active and item.item_kind == "goods", "invalid_voucher_item", "کالای انباری فعال انتخاب کنید.", 409)
        available, latest = _warehouse_quantity(db, company, item.id, warehouse.id)
        _stock_date(db, company, data["date"], latest)
        quantity = row["quantity"]
        if not receipt:
            company_row = db.get(m.Company, company)
            if not (company_row and company_row.allow_negative_inventory):
                require(
                    available >= quantity,
                    "inventory_insufficient",
                    f"موجودی کالای «{item.name}» در انبار کافی نیست.",
                    409,
                )
        raw_unit_cost = row.get("unit_cost_irr")
        unit_cost = int(str(raw_unit_cost).strip()) if raw_unit_cost not in (None, "") else 0
        total_cost = unit_cost * quantity
        movements.append({
            "kind": "adjustment",
            "voucher_kind": kind,
            "voucher_type": data.get("voucher_type", "other"),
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
            "quantity": quantity if receipt else -quantity,
            "unit_cost_irr": str(unit_cost),
            "value_irr": str(total_cost),
            "policy_version": STOCK_POLICY,
        })

    stock = {
        "kind": kind,
        "operation_id": identifier,
        "warehouse_name": warehouse.name,
        "movements": movements,
    }
    payload = jsonable_encoder(data | {
        "kind": kind,
        "description": data.get("description", "").strip() or VOUCHER_LABELS[kind],
        "reference": data.get("reference", "").strip(),
        "source_reference": source_reference,
        "stock": stock,
    })
    db.add(OperationDraft(
        id=identifier,
        company_id=company,
        draft_id=None,
        kind=kind,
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
    audit(db, company, user.id, "inventory.voucher_recorded", identifier, {
        "kind": kind, "source_reference": source_reference, "policy_version": STOCK_POLICY,
    })
    return {"operation_id": identifier, "draft": None, "source_reference": source_reference, "financial_effect": False}

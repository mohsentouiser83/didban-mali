"""Inventory cardex, valuation, item profit, and D35 LCNRV reporting."""

from datetime import date
from decimal import Decimal, localcontext

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .accounting_capabilities import capabilities
from .accounting_models import Account
from .accounting_service import save_draft
from .errors import DomainError, require
from .inventory_models import InventoryItem, InventoryMovement, InventoryWarehouse
from .money_type import aggregate_money, canonical_money
from .native_reporting_models import NativeAccountRole
from .security import membership
from .services import get_entity
from .workflow import audit


def _stock_money(value: str | Decimal | int) -> str:
    try:
        return canonical_money(value)
    except ValueError as error:
        raise DomainError(
            "invalid_amount", "مبلغ عملیات کالا معتبر نیست یا از محدوده مجاز بزرگ‌تر است."
        ) from error

def cardex(
    db: Session,
    company: str,
    user: m.User,
    *,
    item_id: str | None = None,
    warehouse_id: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    kind: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    membership(db, company, user)
    require(not (from_date and to_date) or from_date <= to_date, "invalid_date_range", "پایان بازه نباید پیش از شروع باشد.")
    items = {
        row.id: row for row in db.scalars(select(InventoryItem).where(InventoryItem.company_id == company))
    }
    warehouses = {
        row.id: row
        for row in db.scalars(select(InventoryWarehouse).where(InventoryWarehouse.company_id == company))
    }

    # Opening balance before from_date
    opening_qty = 0
    opening_val = Decimal(0)
    if from_date:
        prior_stmt = select(InventoryMovement).where(
            InventoryMovement.company_id == company,
            InventoryMovement.date < from_date,
        )
        if item_id:
            prior_stmt = prior_stmt.where(InventoryMovement.item_id == item_id)
        if warehouse_id:
            prior_stmt = prior_stmt.where(InventoryMovement.warehouse_id == warehouse_id)

        with localcontext() as context:
            context.prec = 60
            for pm in db.scalars(prior_stmt):
                opening_qty += pm.quantity
                opening_val += Decimal(pm.value_irr)

    # Movements in range
    stmt = select(InventoryMovement).where(InventoryMovement.company_id == company)
    if item_id:
        stmt = stmt.where(InventoryMovement.item_id == item_id)
    if warehouse_id:
        stmt = stmt.where(InventoryMovement.warehouse_id == warehouse_id)
    if from_date:
        stmt = stmt.where(InventoryMovement.date >= from_date)
    if to_date:
        stmt = stmt.where(InventoryMovement.date <= to_date)
    if kind:
        stmt = stmt.where(InventoryMovement.kind == kind)

    all_movements = list(db.scalars(stmt.order_by(InventoryMovement.date, InventoryMovement.sequence)))
    total_records = len(all_movements)

    running_qty = opening_qty
    running_val = opening_val
    total_in_qty = 0
    total_in_val = Decimal(0)
    total_out_qty = 0
    total_out_val = Decimal(0)

    rows = []
    with localcontext() as context:
        context.prec = 60
        for m_row in all_movements:
            qty = m_row.quantity
            val = Decimal(m_row.value_irr)

            if qty > 0:
                in_qty = qty
                in_val = val
                out_qty = 0
                out_val = Decimal(0)
                total_in_qty += in_qty
                total_in_val += in_val
            else:
                in_qty = 0
                in_val = Decimal(0)
                out_qty = abs(qty)
                out_val = abs(val)
                total_out_qty += out_qty
                total_out_val += out_val

            running_qty += qty
            running_val += val

            item_obj = items.get(m_row.item_id)
            wh_obj = warehouses.get(m_row.warehouse_id)
            ev = m_row.evidence or {}

            rows.append(
                {
                    "id": m_row.id,
                    "sequence": m_row.sequence,
                    "date": m_row.date.isoformat(),
                    "kind": m_row.kind,
                    **({"voucher_kind": ev["voucher_kind"]} if ev.get("voucher_kind") else {}),
                    "item_id": m_row.item_id,
                    "item_code": item_obj.code if item_obj else "",
                    "item_name": item_obj.name if item_obj else "",
                    "warehouse_id": m_row.warehouse_id,
                    "warehouse_name": wh_obj.name if wh_obj else "",
                    "source_reference": ev.get("source_reference", ""),
                    "journal_id": m_row.journal_id,
                    "operation_id": m_row.operation_id,
                    "in_quantity": in_qty,
                    "in_value_irr": aggregate_money(in_val),
                    "out_quantity": out_qty,
                    "out_value_irr": aggregate_money(out_val),
                    "balance_quantity": running_qty,
                    "balance_value_irr": aggregate_money(running_val),
                }
            )

    paginated_rows = rows[offset : offset + limit]

    return {
        "total_records": total_records,
        "limit": limit,
        "offset": offset,
        "opening_quantity": opening_qty,
        "opening_value_irr": aggregate_money(opening_val),
        "total_in_quantity": total_in_qty,
        "total_in_value_irr": aggregate_money(total_in_val),
        "total_out_quantity": total_out_qty,
        "total_out_value_irr": aggregate_money(total_out_val),
        "closing_quantity": running_qty,
        "closing_value_irr": aggregate_money(running_val),
        "rows": paginated_rows,
    }


def valuation_report(
    db: Session,
    company: str,
    user: m.User,
    *,
    as_of: date | None = None,
) -> dict:
    membership(db, company, user)
    items = {
        row.id: row for row in db.scalars(select(InventoryItem).where(InventoryItem.company_id == company))
    }
    warehouses = {
        row.id: row
        for row in db.scalars(select(InventoryWarehouse).where(InventoryWarehouse.company_id == company))
    }

    stmt = select(InventoryMovement).where(InventoryMovement.company_id == company)
    if as_of:
        stmt = stmt.where(InventoryMovement.date <= as_of)

    movements = list(db.scalars(stmt))
    balances: dict[tuple[str, str], tuple[int, Decimal]] = {}

    with localcontext() as context:
        context.prec = 60
        for m_row in movements:
            bucket = (m_row.item_id, m_row.warehouse_id)
            q, v = balances.get(bucket, (0, Decimal(0)))
            balances[bucket] = (q + m_row.quantity, v + Decimal(m_row.value_irr))

    report_rows = []
    total_val = Decimal(0)
    for (i_id, w_id), (qty, val) in sorted(balances.items()):
        total_val += val
        item_obj = items.get(i_id)
        wh_obj = warehouses.get(w_id)
        unit_cost = (val / qty) if qty > 0 else Decimal(0)
        report_rows.append(
            {
                "item_id": i_id,
                "item_code": item_obj.code if item_obj else "",
                "item_name": item_obj.name if item_obj else "",
                "warehouse_id": w_id,
                "warehouse_name": wh_obj.name if wh_obj else "",
                "quantity": qty,
                "unit_cost_irr": aggregate_money(unit_cost),
                "total_value_irr": aggregate_money(val),
            }
        )

    return {
        "as_of": as_of.isoformat() if as_of else None,
        "total_inventory_value_irr": aggregate_money(total_val),
        "items_count": len(report_rows),
        "rows": report_rows,
    }


def item_profit_report(
    db: Session,
    company: str,
    user: m.User,
    *,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict:
    membership(db, company, user)
    items = {
        row.id: row for row in db.scalars(select(InventoryItem).where(InventoryItem.company_id == company))
    }

    stmt = select(InventoryMovement).where(
        InventoryMovement.company_id == company,
        InventoryMovement.kind == "sale_goods",
    )
    if from_date:
        stmt = stmt.where(InventoryMovement.date >= from_date)
    if to_date:
        stmt = stmt.where(InventoryMovement.date <= to_date)

    sales = list(db.scalars(stmt))
    by_item: dict[str, dict] = {}

    total_revenue = Decimal(0)
    total_cogs = Decimal(0)

    with localcontext() as context:
        context.prec = 60
        for s in sales:
            i_id = s.item_id
            ev = s.evidence or {}
            qty = abs(s.quantity)
            revenue = Decimal(ev.get("amount_irr", "0"))
            cogs = abs(Decimal(s.value_irr))

            total_revenue += revenue
            total_cogs += cogs

            if i_id not in by_item:
                item_obj = items.get(i_id)
                by_item[i_id] = {
                    "item_id": i_id,
                    "item_code": item_obj.code if item_obj else "",
                    "item_name": item_obj.name if item_obj else "",
                    "quantity_sold": 0,
                    "revenue_irr": Decimal(0),
                    "cogs_irr": Decimal(0),
                }

            rec = by_item[i_id]
            rec["quantity_sold"] += qty
            rec["revenue_irr"] += revenue
            rec["cogs_irr"] += cogs

    rows = []
    for i_id, rec in sorted(by_item.items()):
        rev = rec["revenue_irr"]
        cg = rec["cogs_irr"]
        gp = rev - cg
        margin = round(float((gp / rev) * 100), 2) if rev > Decimal(0) else 0.0
        rows.append(
            {
                "item_id": i_id,
                "item_code": rec["item_code"],
                "item_name": rec["item_name"],
                "quantity_sold": rec["quantity_sold"],
                "revenue_irr": aggregate_money(rev),
                "cogs_irr": aggregate_money(cg),
                "gross_profit_irr": aggregate_money(gp),
                "margin_percent": margin,
            }
        )

    total_gp = total_revenue - total_cogs
    overall_margin = round(float((total_gp / total_revenue) * 100), 2) if total_revenue > Decimal(0) else 0.0

    return {
        "from_date": from_date.isoformat() if from_date else None,
        "to_date": to_date.isoformat() if to_date else None,
        "total_revenue_irr": aggregate_money(total_revenue),
        "total_cogs_irr": aggregate_money(total_cogs),
        "total_gross_profit_irr": aggregate_money(total_gp),
        "overall_margin_percent": overall_margin,
        "rows": rows,
    }


def assess_nrv(
    db: Session,
    company: str,
    user: m.User,
    *,
    as_of: date | None = None,
    market_prices: list[dict] | None = None,
) -> dict:
    """Assess LCNRV (Standard No. 8) write-down and reversal ceiling per (item, warehouse)."""
    membership(db, company, user)
    val = valuation_report(db, company, user, as_of=as_of)
    price_map: dict[tuple[str, str | None], dict] = {}
    for entry in market_prices or []:
        price_map[(entry["item_id"], entry.get("warehouse_id"))] = entry

    items_out = []
    total_cost = Decimal(0)
    total_lcnrv = Decimal(0)
    total_write_down = Decimal(0)
    total_reversible = Decimal(0)

    with localcontext() as ctx:
        ctx.prec = 60
        for row in val["rows"]:
            qty = row["quantity"]
            cost_val = Decimal(row["total_value_irr"])
            total_cost += cost_val
            quote = price_map.get((row["item_id"], row["warehouse_id"])) or price_map.get((row["item_id"], None))
            if quote is None or qty <= 0:
                total_lcnrv += cost_val
                items_out.append(
                    row
                    | {
                        "nrv_status": "missing_nrv_quote" if qty > 0 else "zero_quantity",
                        "nrv_unit_irr": None,
                        "nrv_total_irr": None,
                        "lcnrv_value_irr": row["total_value_irr"],
                        "write_down_irr": "0",
                        "reversible_irr": "0",
                    }
                )
                continue
            sell_p = Decimal(_stock_money(quote["estimated_selling_price_irr"]))
            sell_c = Decimal(_stock_money(quote.get("estimated_selling_cost_irr", 0)))
            prior_wd = Decimal(_stock_money(quote.get("prior_write_down_irr", 0)))
            nrv_unit = sell_p - sell_c
            nrv_total = nrv_unit * qty
            carrying_before = cost_val - prior_wd
            target_lcnrv = min(cost_val, max(Decimal(0), nrv_total))
            write_down = max(Decimal(0), carrying_before - target_lcnrv)
            reversible = max(Decimal(0), target_lcnrv - carrying_before)
            total_lcnrv += target_lcnrv
            total_write_down += write_down
            total_reversible += reversible
            items_out.append(
                row
                | {
                    "nrv_status": "write_down_required" if write_down > 0 else ("reversal_eligible" if reversible > 0 else "ok"),
                    "nrv_unit_irr": aggregate_money(nrv_unit),
                    "nrv_total_irr": aggregate_money(nrv_total),
                    "lcnrv_value_irr": aggregate_money(target_lcnrv),
                    "write_down_irr": aggregate_money(write_down),
                    "reversible_irr": aggregate_money(reversible),
                }
            )

    return {
        "standard": "Iranian Accounting Standard No. 8 (LCNRV)",
        "method": "allowance_contra_asset",
        "as_of": val["as_of"],
        "total_cost_irr": aggregate_money(total_cost),
        "total_lcnrv_irr": aggregate_money(total_lcnrv),
        "total_write_down_irr": aggregate_money(total_write_down),
        "total_reversible_irr": aggregate_money(total_reversible),
        "policy_status": "approved_allowance_draft_only",
        "financial_effect": False,
        "rows": items_out,
    }


def _resolve_nrv_role_account(
    db: Session, company: str, role_key: str, explicit_id: str | None
) -> str:
    if explicit_id:
        acc = get_entity(db, Account, company, explicit_id)
        require(acc.active, "inactive_account", "حساب انتخاب‌شده غیرفعال است.", 409)
        return acc.id
    assigned_id = db.scalar(
        select(NativeAccountRole.account_id).where(
            NativeAccountRole.company_id == company,
            NativeAccountRole.role == role_key,
        )
    )
    require(
        bool(assigned_id),
        f"missing_role_{role_key}",
        f"حسابی با نقش «{role_key}» برای تعدیل کاهش ارزش موجودی تعیین نشده است.",
        409,
    )
    assert assigned_id
    acc = get_entity(db, Account, company, assigned_id)
    require(acc.active, "inactive_account", "حساب انتخاب‌شده غیرفعال است.", 409)
    return acc.id


def create_nrv_adjustment_draft(
    db: Session,
    company: str,
    user: m.User,
    data: dict,
) -> dict:
    """Prepare a balanced LCNRV allowance draft (Standard No. 8 / D35); human approval required to post."""
    require(
        capabilities(db, company, user)["can_prepare"],
        "permission_denied",
        "اجازه تهیه پیش‌نویس تعدیل موجودی ندارید.",
        403,
    )
    report = assess_nrv(
        db,
        company,
        user,
        as_of=data.get("as_of") or data["date"],
        market_prices=data.get("items") or [],
    )
    needs_wd = [r for r in report["rows"] if Decimal(r["write_down_irr"]) > 0]
    needs_rev = [r for r in report["rows"] if Decimal(r["reversible_irr"]) > 0]
    require(
        bool(needs_wd or needs_rev),
        "nrv_no_adjustment_required",
        "در قیمت‌های اعلام‌شده هیچ تعدیل کاهش ارزش یا برگشت ذخیره لازم نیست.",
        409,
    )
    allowance_id = _resolve_nrv_role_account(
        db, company, "inventory_nrv_allowance", data.get("allowance_account_id")
    )
    lines: list[dict] = []
    if needs_wd:
        expense_id = _resolve_nrv_role_account(
            db, company, "inventory_nrv_expense", data.get("expense_account_id")
        )
        for row in needs_wd:
            amt = row["write_down_irr"]
            desc = f"ذخیره کاهش ارزش موجودی (استاندارد ۸) — {row['item_name']}"[:500]
            lines.append({"account_id": expense_id, "party_id": "", "debit": amt, "credit": "0", "description": desc})
            lines.append({"account_id": allowance_id, "party_id": "", "debit": "0", "credit": amt, "description": desc})
    if needs_rev:
        recovery_id = _resolve_nrv_role_account(
            db, company, "inventory_nrv_recovery", data.get("recovery_account_id")
        )
        for row in needs_rev:
            amt = row["reversible_irr"]
            desc = f"برگشت ذخیره کاهش ارزش موجودی (استاندارد ۸) — {row['item_name']}"[:500]
            lines.append({"account_id": allowance_id, "party_id": "", "debit": amt, "credit": "0", "description": desc})
            lines.append({"account_id": recovery_id, "party_id": "", "debit": "0", "credit": amt, "description": desc})

    draft = save_draft(
        db,
        company,
        user,
        {
            "period_id": data["period_id"],
            "date": data["date"],
            "description": data["description"],
            "unit": "IRR",
            "lines": lines,
        },
    )
    audit(
        db,
        company,
        user.id,
        "inventory.nrv_adjustment_draft_created",
        draft["id"],
        {
            "method": "allowance_contra_asset",
            "total_write_down_irr": report["total_write_down_irr"],
            "total_reversible_irr": report["total_reversible_irr"],
        },
    )
    return {
        "draft": draft,
        "assessment": report,
        "method": "allowance_contra_asset",
        "financial_effect": False,
    }

"""Sales overview aggregation across commercial sale documents, items, counterparties, and settlement modes."""

from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .commercial_doc_models import CommercialDocument, CommercialDocumentLine, CommercialReturn
from .commercial_doc_service import _open_invoice_balance
from .commercial_models import CommercialCounterparty
from .inventory_models import InventoryItem, InventoryWarehouse
from .money_type import aggregate_money

ZERO = Decimal("0")
HUNDRED = Decimal("100")
POSTED_SALE_STATUSES = ("posted", "partially_returned", "fully_returned")

SETTLEMENT_LABELS: dict[str, str] = {
    "cash": "نقدی",
    "on_account": "نسیه",
    "mixed": "ترکیبی",
}


def _dec(val: Any) -> Decimal:
    if val is None or val == "":
        return ZERO
    return Decimal(str(val))


def _pct(part: Decimal, total: Decimal) -> str:
    if total <= ZERO:
        return "0"
    val = (part * HUNDRED / total).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    text = format(val, "f")
    return "0" if val == 0 else text.rstrip("0").rstrip(".") if "." in text else text


def _non_cash_amount(doc: CommercialDocument) -> Decimal:
    return _dec(doc.cheque_amount_irr) + _dec(doc.on_account_amount_irr) + _dec(doc.applied_credit_irr)


def get_sales_overview(
    db: Session,
    company: str,
    *,
    period_id: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    settlement_type: Literal["cash", "on_account", "mixed"] | None = None,
    payment_mode: Literal["cash", "non_cash"] | None = None,
    counterparty_id: str | None = None,
    item_id: str | None = None,
    warehouse_id: str | None = None,
) -> dict[str, Any]:
    """Aggregate posted commercial sales by item/service, counterparty, settlement type, and date."""
    doc_stmt = select(CommercialDocument).where(
        CommercialDocument.company_id == company,
        CommercialDocument.direction == "sale",
        CommercialDocument.status.in_(POSTED_SALE_STATUSES),
    )
    if period_id:
        doc_stmt = doc_stmt.where(CommercialDocument.period_id == period_id)
    if date_from:
        doc_stmt = doc_stmt.where(CommercialDocument.issue_date >= date_from)
    if date_to:
        doc_stmt = doc_stmt.where(CommercialDocument.issue_date <= date_to)
    if settlement_type:
        doc_stmt = doc_stmt.where(CommercialDocument.settlement_type == settlement_type)
    if counterparty_id:
        doc_stmt = doc_stmt.where(CommercialDocument.counterparty_id == counterparty_id)

    docs = list(
        db.scalars(
            doc_stmt.order_by(CommercialDocument.issue_date.desc(), CommercialDocument.created_at.desc())
        ).all()
    )

    if payment_mode == "cash":
        docs = [d for d in docs if _dec(d.cash_amount_irr) > ZERO]
    elif payment_mode == "non_cash":
        docs = [d for d in docs if _non_cash_amount(d) > ZERO]

    doc_ids = [d.id for d in docs]
    all_lines: list[CommercialDocumentLine] = []
    if doc_ids:
        line_stmt = select(CommercialDocumentLine).where(
            CommercialDocumentLine.company_id == company,
            CommercialDocumentLine.document_id.in_(doc_ids),
        )
        if item_id:
            line_stmt = line_stmt.where(CommercialDocumentLine.item_id == item_id)
        all_lines = list(
            db.scalars(line_stmt.order_by(CommercialDocumentLine.document_id, CommercialDocumentLine.line_index)).all()
        )

    if item_id or warehouse_id:
        doc_by_id = {d.id: d for d in docs}
        if warehouse_id:
            all_lines = [
                line
                for line in all_lines
                if (line.warehouse_id or doc_by_id[line.document_id].warehouse_id) == warehouse_id
            ]
        matched_doc_ids = {line.document_id for line in all_lines}
        if warehouse_id and not item_id:
            matched_doc_ids |= {
                d.id
                for d in docs
                if d.warehouse_id == warehouse_id and not any(line.document_id == d.id for line in all_lines)
            }
        docs = [d for d in docs if d.id in matched_doc_ids]
        doc_ids = [d.id for d in docs]

    lines_by_doc: dict[str, list[CommercialDocumentLine]] = defaultdict(list)
    for line in all_lines:
        lines_by_doc[line.document_id].append(line)

    returns_by_doc: dict[str, Decimal] = defaultdict(lambda: ZERO)
    if doc_ids:
        returns = db.scalars(
            select(CommercialReturn).where(
                CommercialReturn.company_id == company,
                CommercialReturn.direction == "sale_return",
                CommercialReturn.status == "posted",
                CommercialReturn.document_id.in_(doc_ids),
            )
        ).all()
        for ret in returns:
            returns_by_doc[ret.document_id] += _dec(ret.total_return_amount_irr)

    counterparty_ids = {d.counterparty_id for d in docs}
    cp_map: dict[str, CommercialCounterparty] = {}
    if counterparty_ids:
        cps = db.scalars(
            select(CommercialCounterparty).where(
                CommercialCounterparty.company_id == company,
                CommercialCounterparty.id.in_(counterparty_ids),
            )
        ).all()
        cp_map = {cp.id: cp for cp in cps}

    item_ids = {line.item_id for line in all_lines if line.item_id}
    item_map: dict[str, InventoryItem] = {}
    if item_ids:
        items = db.scalars(
            select(InventoryItem).where(
                InventoryItem.company_id == company,
                InventoryItem.id.in_(item_ids),
            )
        ).all()
        item_map = {it.id: it for it in items}

    warehouse_ids = {d.warehouse_id for d in docs if d.warehouse_id} | {
        line.warehouse_id for line in all_lines if line.warehouse_id
    }
    warehouse_map: dict[str, InventoryWarehouse] = {}
    if warehouse_ids:
        warehouses = db.scalars(
            select(InventoryWarehouse).where(
                InventoryWarehouse.company_id == company,
                InventoryWarehouse.id.in_(warehouse_ids),
            )
        ).all()
        warehouse_map = {wh.id: wh for wh in warehouses}

    # Accumulators
    gross_sales = ZERO
    discount_total = ZERO
    additions_total = ZERO
    vat_total = ZERO
    net_sales = ZERO
    returns_total = ZERO
    cash_total = ZERO
    non_cash_total = ZERO
    cheque_total = ZERO
    on_account_total = ZERO
    applied_credit_total = ZERO
    cost_total = ZERO
    missing_cost = False
    settlement_counts: dict[str, int] = defaultdict(int)

    settlement_acc: dict[str, dict[str, Any]] = {
        key: {
            "settlement_type": key,
            "label": label,
            "invoice_count": 0,
            "net_amount": ZERO,
            "cash_amount": ZERO,
            "non_cash_amount": ZERO,
            "cheque_amount": ZERO,
            "on_account_amount": ZERO,
            "applied_credit": ZERO,
        }
        for key, label in SETTLEMENT_LABELS.items()
    }

    cp_acc: dict[str, dict[str, Any]] = {}
    date_acc: dict[date, dict[str, Any]] = {}
    item_acc: dict[str, dict[str, Any]] = {}
    wh_acc: dict[str, dict[str, Any]] = {}
    invoice_rows: list[dict[str, Any]] = []

    for doc in docs:
        doc_lines = lines_by_doc.get(doc.id, [])
        doc_net = _dec(doc.net_amount_irr)
        doc_gross = _dec(doc.gross_amount_irr)
        doc_disc = _dec(doc.line_discount_total_irr) + _dec(doc.invoice_discount_irr)
        doc_add = _dec(doc.additions_total_irr)
        doc_vat = _dec(doc.vat_total_irr)
        doc_ret = returns_by_doc.get(doc.id, ZERO)
        doc_cash = _dec(doc.cash_amount_irr)
        doc_cheque = _dec(doc.cheque_amount_irr)
        doc_on_account = _dec(doc.on_account_amount_irr)
        doc_credit = _dec(doc.applied_credit_irr)
        doc_non_cash = doc_cheque + doc_on_account + doc_credit
        doc_cost = sum((_dec(line.cost_irr) for line in doc_lines), ZERO)
        if any(line.line_kind == "goods" and line.quantity > 0 and _dec(line.cost_irr) <= ZERO for line in doc_lines):
            missing_cost = True
        doc_open = _open_invoice_balance(db, company, doc)

        gross_sales += doc_gross
        discount_total += doc_disc
        additions_total += doc_add
        vat_total += doc_vat
        net_sales += doc_net
        returns_total += doc_ret
        cash_total += doc_cash
        non_cash_total += doc_non_cash
        cheque_total += doc_cheque
        on_account_total += doc_on_account
        applied_credit_total += doc_credit
        cost_total += doc_cost
        settlement_counts[doc.settlement_type] += 1

        s_bucket = settlement_acc.get(doc.settlement_type)
        if s_bucket:
            s_bucket["invoice_count"] += 1
            s_bucket["net_amount"] += doc_net
            s_bucket["cash_amount"] += doc_cash
            s_bucket["non_cash_amount"] += doc_non_cash
            s_bucket["cheque_amount"] += doc_cheque
            s_bucket["on_account_amount"] += doc_on_account
            s_bucket["applied_credit"] += doc_credit

        cp = cp_map.get(doc.counterparty_id)
        cp_name = (cp.name if cp else None) or (doc.party_snapshot or {}).get("name") or doc.counterparty_id
        cp_code = cp.code if cp else None
        if doc.counterparty_id not in cp_acc:
            cp_acc[doc.counterparty_id] = {
                "counterparty_id": doc.counterparty_id,
                "counterparty_code": cp_code,
                "counterparty_name": str(cp_name),
                "invoice_count": 0,
                "gross_amount": ZERO,
                "discount": ZERO,
                "vat_amount": ZERO,
                "net_amount": ZERO,
                "returns_total": ZERO,
                "cash_amount": ZERO,
                "non_cash_amount": ZERO,
                "cheque_amount": ZERO,
                "on_account_amount": ZERO,
                "open_balance": ZERO,
            }
        cb = cp_acc[doc.counterparty_id]
        cb["invoice_count"] += 1
        cb["gross_amount"] += doc_gross
        cb["discount"] += doc_disc
        cb["vat_amount"] += doc_vat
        cb["net_amount"] += doc_net
        cb["returns_total"] += doc_ret
        cb["cash_amount"] += doc_cash
        cb["non_cash_amount"] += doc_non_cash
        cb["cheque_amount"] += doc_cheque
        cb["on_account_amount"] += doc_on_account
        cb["open_balance"] += doc_open

        if doc.issue_date not in date_acc:
            date_acc[doc.issue_date] = {
                "date": doc.issue_date,
                "invoice_count": 0,
                "net_amount": ZERO,
                "cash_amount": ZERO,
                "non_cash_amount": ZERO,
            }
        db_row = date_acc[doc.issue_date]
        db_row["invoice_count"] += 1
        db_row["net_amount"] += doc_net
        db_row["cash_amount"] += doc_cash
        db_row["non_cash_amount"] += doc_non_cash

        for line in doc_lines:
            inv_item = item_map.get(line.item_id) if line.item_id else None
            key = f"item:{line.item_id}" if line.item_id else f"desc:{line.line_kind}:{line.description.strip()}"
            if key not in item_acc:
                item_acc[key] = {
                    "key": key,
                    "item_id": line.item_id,
                    "item_code": inv_item.code if inv_item else None,
                    "item_name": inv_item.name if inv_item else line.description,
                    "line_kind": line.line_kind,
                    "unit": (inv_item.base_unit if inv_item else None) or line.unit or "عدد",
                    "doc_ids": set(),
                    "quantity_sold": 0,
                    "quantity_returned": 0,
                    "gross_amount": ZERO,
                    "discount": ZERO,
                    "vat_amount": ZERO,
                    "net_amount": ZERO,
                    "cost": ZERO,
                    "missing_cost": False,
                }
            ib = item_acc[key]
            ib["doc_ids"].add(doc.id)
            ib["quantity_sold"] += int(line.quantity or 0)
            ib["quantity_returned"] += int(line.returned_healthy_qty or 0) + int(line.returned_defective_qty or 0)
            ib["gross_amount"] += _dec(line.gross_amount_irr)
            ib["discount"] += _dec(line.line_discount_irr) + _dec(line.allocated_invoice_discount_irr)
            ib["vat_amount"] += _dec(line.vat_amount_irr)
            ib["net_amount"] += _dec(line.net_amount_irr)
            ib["cost"] += _dec(line.cost_irr)
            if line.line_kind == "goods" and (line.quantity or 0) > 0 and _dec(line.cost_irr) <= ZERO:
                ib["missing_cost"] = True

            eff_wh_id = line.warehouse_id or doc.warehouse_id
            wh_obj = warehouse_map.get(eff_wh_id) if eff_wh_id else None
            wh_key = f"wh:{eff_wh_id}" if eff_wh_id else "wh:none"
            if wh_key not in wh_acc:
                wh_acc[wh_key] = {
                    "key": wh_key,
                    "warehouse_id": eff_wh_id,
                    "warehouse_code": wh_obj.code if wh_obj else None,
                    "warehouse_name": wh_obj.name if wh_obj else "بدون انبار",
                    "doc_ids": set(),
                    "item_keys": set(),
                    "quantity_sold": 0,
                    "quantity_returned": 0,
                    "gross_amount": ZERO,
                    "discount": ZERO,
                    "vat_amount": ZERO,
                    "net_amount": ZERO,
                    "cost": ZERO,
                    "missing_cost": False,
                }
            wb = wh_acc[wh_key]
            wb["doc_ids"].add(doc.id)
            wb["item_keys"].add(key)
            wb["quantity_sold"] += int(line.quantity or 0)
            wb["quantity_returned"] += int(line.returned_healthy_qty or 0) + int(line.returned_defective_qty or 0)
            wb["gross_amount"] += _dec(line.gross_amount_irr)
            wb["discount"] += _dec(line.line_discount_irr) + _dec(line.allocated_invoice_discount_irr)
            wb["vat_amount"] += _dec(line.vat_amount_irr)
            wb["net_amount"] += _dec(line.net_amount_irr)
            wb["cost"] += _dec(line.cost_irr)
            if line.line_kind == "goods" and (line.quantity or 0) > 0 and _dec(line.cost_irr) <= ZERO:
                wb["missing_cost"] = True

        doc_wh = warehouse_map.get(doc.warehouse_id) if doc.warehouse_id else None
        invoice_rows.append(
            {
                "id": doc.id,
                "number": doc.number,
                "issue_date": doc.issue_date,
                "due_date": doc.due_date,
                "counterparty_id": doc.counterparty_id,
                "counterparty_name": str(cp_name),
                "settlement_type": doc.settlement_type,
                "status": doc.status,
                "net_amount_irr": aggregate_money(doc_net),
                "cash_amount_irr": aggregate_money(doc_cash),
                "non_cash_amount_irr": aggregate_money(doc_non_cash),
                "cheque_amount_irr": aggregate_money(doc_cheque),
                "on_account_amount_irr": aggregate_money(doc_on_account),
                "applied_credit_irr": aggregate_money(doc_credit),
                "returns_total_irr": aggregate_money(doc_ret),
                "warehouse_name": doc_wh.name if doc_wh else None,
                "line_count": len(doc_lines),
            }
        )

    item_net_total = sum((b["net_amount"] for b in item_acc.values()), ZERO)
    by_settlement = [
        {
            "settlement_type": b["settlement_type"],
            "label": b["label"],
            "invoice_count": b["invoice_count"],
            "net_amount_irr": aggregate_money(b["net_amount"]),
            "cash_amount_irr": aggregate_money(b["cash_amount"]),
            "non_cash_amount_irr": aggregate_money(b["non_cash_amount"]),
            "cheque_amount_irr": aggregate_money(b["cheque_amount"]),
            "on_account_amount_irr": aggregate_money(b["on_account_amount"]),
            "applied_credit_irr": aggregate_money(b["applied_credit"]),
            "share_pct": _pct(b["net_amount"], net_sales),
        }
        for b in settlement_acc.values()
    ]

    by_item = [
        {
            "key": b["key"],
            "item_id": b["item_id"],
            "item_code": b["item_code"],
            "item_name": b["item_name"],
            "line_kind": b["line_kind"],
            "unit": b["unit"],
            "invoice_count": len(b["doc_ids"]),
            "quantity_sold": b["quantity_sold"],
            "quantity_returned": b["quantity_returned"],
            "net_quantity": max(0, b["quantity_sold"] - b["quantity_returned"]),
            "gross_amount_irr": aggregate_money(b["gross_amount"]),
            "discount_irr": aggregate_money(b["discount"]),
            "vat_amount_irr": aggregate_money(b["vat_amount"]),
            "net_amount_irr": aggregate_money(b["net_amount"]),
            "cost_irr": None if b["missing_cost"] else aggregate_money(b["cost"]),
            "gross_profit_irr": None if b["missing_cost"] else aggregate_money(b["net_amount"] - b["vat_amount"] - b["cost"]),
            "share_pct": _pct(b["net_amount"], item_net_total),
        }
        for b in sorted(item_acc.values(), key=lambda x: (-x["net_amount"], x["item_name"]))
    ]

    by_warehouse = [
        {
            "key": b["key"],
            "warehouse_id": b["warehouse_id"],
            "warehouse_code": b["warehouse_code"],
            "warehouse_name": b["warehouse_name"],
            "invoice_count": len(b["doc_ids"]),
            "item_count": len(b["item_keys"]),
            "quantity_sold": b["quantity_sold"],
            "quantity_returned": b["quantity_returned"],
            "net_quantity": max(0, b["quantity_sold"] - b["quantity_returned"]),
            "gross_amount_irr": aggregate_money(b["gross_amount"]),
            "discount_irr": aggregate_money(b["discount"]),
            "vat_amount_irr": aggregate_money(b["vat_amount"]),
            "net_amount_irr": aggregate_money(b["net_amount"]),
            "cost_irr": None if b["missing_cost"] else aggregate_money(b["cost"]),
            "gross_profit_irr": None if b["missing_cost"] else aggregate_money(b["net_amount"] - b["vat_amount"] - b["cost"]),
            "share_pct": _pct(b["net_amount"], item_net_total),
        }
        for b in sorted(wh_acc.values(), key=lambda x: (-x["net_amount"], x["warehouse_name"]))
    ]

    by_counterparty = [
        {
            "counterparty_id": b["counterparty_id"],
            "counterparty_code": b["counterparty_code"],
            "counterparty_name": b["counterparty_name"],
            "invoice_count": b["invoice_count"],
            "gross_amount_irr": aggregate_money(b["gross_amount"]),
            "discount_irr": aggregate_money(b["discount"]),
            "vat_amount_irr": aggregate_money(b["vat_amount"]),
            "net_amount_irr": aggregate_money(b["net_amount"]),
            "returns_total_irr": aggregate_money(b["returns_total"]),
            "cash_amount_irr": aggregate_money(b["cash_amount"]),
            "non_cash_amount_irr": aggregate_money(b["non_cash_amount"]),
            "cheque_amount_irr": aggregate_money(b["cheque_amount"]),
            "on_account_amount_irr": aggregate_money(b["on_account_amount"]),
            "open_balance_irr": aggregate_money(b["open_balance"]),
            "share_pct": _pct(b["net_amount"], net_sales),
        }
        for b in sorted(cp_acc.values(), key=lambda x: (-x["net_amount"], x["counterparty_name"]))
    ]

    by_date = [
        {
            "date": b["date"],
            "invoice_count": b["invoice_count"],
            "net_amount_irr": aggregate_money(b["net_amount"]),
            "cash_amount_irr": aggregate_money(b["cash_amount"]),
            "non_cash_amount_irr": aggregate_money(b["non_cash_amount"]),
        }
        for b in sorted(date_acc.values(), key=lambda x: x["date"])
    ]

    effective_net_sales = net_sales - returns_total
    gross_profit = net_sales - vat_total - cost_total
    limitations: list[str] = []
    if not docs:
        limitations.append("no_posted_commercial_sales")
    if missing_cost:
        limitations.append("missing_valid_goods_cost")

    return {
        "company_id": company,
        "basis": "commercial_documents",
        "unit": "IRR",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "cost_available": not missing_cost,
        "limitations": limitations,
        "period_id": period_id,
        "date_from": date_from,
        "date_to": date_to,
        "settlement_type": settlement_type,
        "payment_mode": payment_mode,
        "counterparty_id": counterparty_id,
        "item_id": item_id,
        "warehouse_id": warehouse_id,
        "summary": {
            "invoice_count": len(docs),
            "cash_invoice_count": settlement_counts.get("cash", 0),
            "on_account_invoice_count": settlement_counts.get("on_account", 0),
            "mixed_invoice_count": settlement_counts.get("mixed", 0),
            "gross_sales_irr": aggregate_money(gross_sales),
            "discount_total_irr": aggregate_money(discount_total),
            "additions_total_irr": aggregate_money(additions_total),
            "vat_total_irr": aggregate_money(vat_total),
            "net_sales_irr": aggregate_money(net_sales),
            "returns_total_irr": aggregate_money(returns_total),
            "effective_net_sales_irr": aggregate_money(effective_net_sales),
            "cash_amount_irr": aggregate_money(cash_total),
            "non_cash_amount_irr": aggregate_money(non_cash_total),
            "cheque_amount_irr": aggregate_money(cheque_total),
            "on_account_amount_irr": aggregate_money(on_account_total),
            "applied_credit_irr": aggregate_money(applied_credit_total),
            "cost_total_irr": None if missing_cost else aggregate_money(cost_total),
            "gross_profit_irr": None if missing_cost else aggregate_money(gross_profit),
        },
        "by_settlement": by_settlement,
        "by_item": by_item,
        "by_warehouse": by_warehouse,
        "by_counterparty": by_counterparty,
        "by_date": by_date,
        "invoices": invoice_rows,
    }

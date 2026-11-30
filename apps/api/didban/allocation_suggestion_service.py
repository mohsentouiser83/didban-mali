"""AI-assisted allocation suggestions between unallocated bank movements and open invoices."""

from __future__ import annotations

from decimal import Decimal, localcontext

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Allocation, BankMovement, Invoice, Settlement
from .services import active_rows
from .treasury_service import bank_movement_used_amount


def suggest_allocations(db: Session, company: str, limit: int = 15) -> list[dict]:
    """Propose ranked bank-to-invoice allocations without applying any mutation."""
    selected = active_rows(db, company)
    if not selected:
        return []

    banks = [
        b
        for b in db.scalars(select(BankMovement).where(BankMovement.company_id == company))
        if b.source_row_id in selected and b.kind not in ("opening", "anchor", "internal", "transfer")
    ]
    invoices = [
        inv
        for inv in db.scalars(select(Invoice).where(Invoice.company_id == company))
        if inv.source_row_id in selected and inv.direction in ("sales", "purchases")
    ]
    if not banks or not invoices:
        return []

    current_allocations = list(
        db.scalars(
            select(Allocation).where(Allocation.company_id == company, Allocation.reversed_at.is_(None))
        )
    )
    imported_settlements = [
        s
        for s in db.scalars(select(Settlement).where(Settlement.company_id == company))
        if s.source_row_id in selected
    ]

    with localcontext() as ctx:
        ctx.prec = 50
        bank_open: list[tuple[BankMovement, Decimal]] = []
        for bank in banks:
            bank_amt = abs(Decimal(bank.amount))
            if bank_amt <= 0:
                continue
            used = bank_movement_used_amount(db, company, bank.id)
            remaining = bank_amt - used
            if remaining > 0:
                bank_open.append((bank, remaining))

        inv_open: list[tuple[Invoice, Decimal]] = []
        for inv in invoices:
            inv_used = sum((Decimal(a.amount) for a in current_allocations if a.invoice_id == inv.id), Decimal(0))
            settled = sum(
                (
                    Decimal(s.amount)
                    for s in imported_settlements
                    if s.invoice_reference == inv.reference
                    and s.direction == ("receipt" if inv.direction == "sales" else "payment")
                ),
                Decimal(0),
            )
            remaining = Decimal(inv.amount) - inv_used - settled
            if remaining > 0:
                inv_open.append((inv, remaining))

        if not bank_open or not inv_open:
            return []

        candidates: list[dict] = []
        for bank, b_rem in bank_open:
            b_val = Decimal(bank.amount)
            is_receipt = b_val > 0
            best_for_bank: dict | None = None
            for inv, i_rem in inv_open:
                if is_receipt and inv.direction != "sales":
                    continue
                if not is_receipt and inv.direction != "purchases":
                    continue
                if bank.party_id and bank.party_id != inv.party_id:
                    continue

                same_party = bool(bank.party_id and bank.party_id == inv.party_id)
                ref_match = bool(
                    inv.reference
                    and bank.reference
                    and (inv.reference.lower() in bank.reference.lower() or bank.reference.lower() in inv.reference.lower())
                )
                exact_amount = b_rem == i_rem
                day_diff = (bank.date - inv.date).days if bank.date and inv.date else 999

                score = 0
                reasons: list[str] = []
                if same_party and exact_amount:
                    score = 95
                    reasons.append("تطابق کامل مبلغ و طرف‌حساب")
                elif ref_match:
                    score = 90
                    reasons.append("تطابق شماره مرجع فاکتور و تراکنش بانکی")
                elif same_party:
                    score = 80
                    reasons.append("تطابق طرف‌حساب و جهت دریافت/پرداخت")
                elif exact_amount and -5 <= day_diff <= 45:
                    score = 70
                    reasons.append("تطابق دقیق مبلغ در بازهٔ زمانی نزدیک")

                if score == 0:
                    continue

                suggested = min(b_rem, i_rem)
                item = {
                    "id": f"sug:{bank.id}:{inv.id}",
                    "direction": "received" if is_receipt else "paid",
                    "bank_id": bank.id,
                    "bank_reference": bank.reference or bank.account,
                    "bank_date": str(bank.date),
                    "bank_remaining": str(b_rem),
                    "invoice_id": inv.id,
                    "invoice_reference": inv.reference,
                    "invoice_date": str(inv.date),
                    "invoice_remaining": str(i_rem),
                    "party_id": inv.party_id,
                    "suggested_amount": str(suggested),
                    "confidence": score,
                    "reason": "؛ ".join(reasons),
                }
                if best_for_bank is None or item["confidence"] > best_for_bank["confidence"]:
                    best_for_bank = item

            if best_for_bank is not None:
                candidates.append(best_for_bank)

        candidates.sort(key=lambda c: (-c["confidence"], c["bank_date"], c["id"]))
        return candidates[:limit]

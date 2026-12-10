"""Deterministic D24/D27/D30 math helpers for multi-line commercial documents and returns."""

from decimal import ROUND_HALF_UP, Decimal, localcontext

from .commercial_doc_models import CommercialDocumentLine
from .inventory_service import _stock_money
from .services import require

COMMERCIAL_OPERATION_KINDS = frozenset(
    {
        "commercial_sale",
        "commercial_purchase",
        "commercial_sale_return",
        "commercial_purchase_return",
        "commercial_quarantine_restock",
    }
)


def _unit_money(total: Decimal, qty: int) -> str:
    if qty <= 0:
        return "0"
    return _stock_money((total / qty).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))


def allocate_invoice_discount(line_nets: list[Decimal], invoice_discount: Decimal) -> list[Decimal]:
    """Allocate invoice-level discount proportionally using largest-remainder integer IRR (D24 & D27)."""
    require(invoice_discount >= 0, "invalid_discount", "تخفیف کل نمی‌تواند منفی باشد.")
    total = sum(line_nets, Decimal(0))
    if invoice_discount == 0 or not line_nets:
        return [Decimal(0)] * len(line_nets)
    require(
        total > 0 and invoice_discount <= total,
        "invoice_discount_exceeds_total",
        "تخفیف کل نمی‌تواند از جمع خالص ردیف‌ها بیشتر باشد.",
    )
    d_int = int(invoice_discount)
    total_int = int(total)
    floors: list[int] = []
    remainders: list[tuple[int, int]] = []
    for idx, net in enumerate(line_nets):
        n_int = int(net)
        num = d_int * n_int
        floors.append(num // total_int)
        remainders.append((num % total_int, idx))
    rem_units = d_int - sum(floors)
    if rem_units > 0:
        # Largest remainder first; exact ties break by earlier line_index (D27).
        for _rem, idx in sorted(remainders, key=lambda pair: (-pair[0], pair[1]))[:rem_units]:
            floors[idx] += 1
    return [Decimal(val) for val in floors]


def _proportional_return_net(
    line: CommercialDocumentLine, qty: int, already_returned_qty: int, prior_net_sum: Decimal
) -> Decimal:
    """Exact remaining proportional net IRR return amount so 100% return equals line.net_amount_irr."""
    remaining_qty = line.quantity - already_returned_qty
    remaining_net = Decimal(line.net_amount_irr) - prior_net_sum
    if qty == remaining_qty:
        return remaining_net
    return (remaining_net * qty) // remaining_qty


def _restore_fifo_layers(
    orig_layers: list[dict], qty: int, prior_restored: dict[str, int]
) -> tuple[list[dict], Decimal]:
    """Restore FIFO layers strictly in original sale consumption order (D30)."""
    remaining = qty
    restored: list[dict] = []
    cost_irr = Decimal(0)
    with localcontext() as ctx:
        ctx.prec = 60
        for layer in orig_layers:
            j_id = layer["journal_id"]
            avail = layer["quantity"] - prior_restored.get(j_id, 0)
            if avail <= 0:
                continue
            take = min(remaining, avail)
            restored.append({"journal_id": j_id, "quantity": take, "unit_cost_irr": layer["unit_cost_irr"]})
            cost_irr += Decimal(layer["unit_cost_irr"]) * take
            prior_restored[j_id] = prior_restored.get(j_id, 0) + take
            remaining -= take
            if remaining == 0:
                break
    return restored, cost_irr

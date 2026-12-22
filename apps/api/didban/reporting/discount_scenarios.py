"""Compare quote-line discounts under an explicit, optional cost assumption."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError
from didban.ledger.journal_inputs import digest, money
from didban.trade import sales_quotes

Percent = Annotated[Decimal, Field(gt=0, le=100, decimal_places=4)]


class Assumptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote_id: uuid.UUID
    quote_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    line_position: int = Field(strict=True, ge=1)
    alternatives: list[Percent] = Field(min_length=1, max_length=10)
    estimated_unit_cost_irr: Annotated[
        Decimal | None, Field(ge=0, max_digits=24, decimal_places=6)
    ] = None


@dataclass(frozen=True)
class Option:
    discount_percent: str
    unit_price_irr: str
    revenue_irr: str
    discount_amount_irr: str
    estimated_gross_margin_irr: str | None


@dataclass(frozen=True)
class Comparison:
    assumptions: Assumptions
    item_id: uuid.UUID
    quantity: str
    baseline: Option
    alternatives: tuple[Option, ...]
    source_path: str
    source_version: str
    coverage_limits: tuple[str, ...]


def _option(quantity: Decimal, price: Decimal, percent: Decimal, cost: Decimal | None) -> Option:
    with localcontext(prec=65):
        discount = price * percent / 100
        discounted = price - discount
        return Option(
            money(percent),
            money(discounted),
            money(quantity * discounted),
            money(quantity * discount),
            money(quantity * (discounted - cost)) if cost is not None else None,
        )


def compare(session: Session, access: CompanyAccess, inputs: Assumptions) -> Comparison:
    access.require("discount_scenarios", "view")
    quote = sales_quotes.get(session, access, inputs.quote_id).quote
    if quote.digest != inputs.quote_digest:
        raise ConflictError("use the reviewed quote version", field_name="quote_digest")
    if inputs.line_position > len(quote.lines):
        raise InvalidInputError("quote line not found", field_name="line_position")
    if len(set(inputs.alternatives)) != len(inputs.alternatives):
        raise InvalidInputError("provide distinct discount values", field_name="alternatives")
    line = quote.lines[inputs.line_position - 1]
    quantity = Decimal(line["quantity"])
    price = Decimal(line["unit_price_irr"])
    cost = inputs.estimated_unit_cost_irr
    version = digest((access.company_id, inputs.model_dump(mode="json")))
    coverage = (
        "quote_quantity_held_constant",
        "taxes_fees_and_cash_timing_unestimated",
        "unit_cost_assumed" if cost is not None else "unit_cost_unavailable",
    )
    return Comparison(
        inputs, uuid.UUID(line["item_id"]), money(quantity),
        _option(quantity, price, Decimal(0), cost),
        tuple(_option(quantity, price, discount, cost) for discount in inputs.alternatives),
        f"/api/companies/{access.company_id}/trade/sale/quotes/{quote.id}",
        version, coverage,
    )

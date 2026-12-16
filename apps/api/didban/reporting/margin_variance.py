"""Attribute changes in recorded delivery margin using prior prices, costs and mix."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError
from didban.ledger.journal_inputs import digest
from didban.ledger.ledger_reports import Basis, Filters
from didban.reporting import delivery_margin

Effect = Literal["price", "volume", "mix", "unit_cost", "assortment"]
PeriodName = Literal["current", "comparison"]
State = Literal["comparable", "current_only", "comparison_only"]
ItemKey = tuple[uuid.UUID, str]
EFFECTS: tuple[Effect, ...] = ("price", "volume", "mix", "unit_cost", "assortment")
_POLICY = "delivery_margin_prior_mix_v1"


@dataclass(frozen=True)
class Amount:
    irr: str
    exact_numerator: str
    exact_denominator: str


@dataclass(frozen=True)
class Item:
    item_id: uuid.UUID
    item_name: str
    unit: str
    state: State
    comparison_quantity: str
    current_quantity: str
    comparison_revenue_irr: str
    current_revenue_irr: str
    comparison_cost_irr: str
    current_cost_irr: str
    margin_change_irr: str
    effects: dict[Effect, Amount | None]


@dataclass(frozen=True)
class Variance:
    comparison: delivery_margin.Period
    current: delivery_margin.Period
    items: tuple[Item, ...]
    delivery_effects_irr: dict[Effect, str] | None
    delivery_margin_change_irr: str | None
    booked_discount_change_irr: str | None
    sales_return_change_irr: str | None
    late_purchase_cost_change_irr: str | None
    other_ledger_change_irr: str | None
    ledger_margin_change_irr: str | None
    coverage_limits: tuple[str, ...]
    source_version: str
    evidence_path: str
    export_path: str
    policy_version: str = _POLICY
    rounding_policy: Literal["whole_rial_largest_remainder_per_item"] = (
        "whole_rial_largest_remainder_per_item"
    )


@dataclass(frozen=True)
class Evidence:
    period: delivery_margin.Period
    source_version: str
    total: int
    rows: tuple[delivery_margin.Delivery | delivery_margin.Adjustment, ...]


@dataclass
class _Totals:
    name: str = ""
    quantity: Fraction = Fraction()
    revenue: int = 0
    cost: int = 0

    @property
    def margin(self) -> int:
        return self.revenue - self.cost


def _totals(rows: tuple[delivery_margin.Delivery, ...]) -> dict[ItemKey, _Totals]:
    totals: dict[ItemKey, _Totals] = defaultdict(_Totals)
    for row in rows:
        group = totals[row.item_id, row.unit]
        group.name = row.item_name
        group.quantity += Fraction(row.quantity)
        group.revenue += int(row.revenue_irr)
        group.cost += int(row.cost_irr)
    return totals


def _quantity(value: Fraction) -> str:
    # Posted delivery quantities have at most six decimal places.
    whole, fractional = divmod(int(value * 1_000_000), 1_000_000)
    return f"{whole}.{fractional:06d}".rstrip("0").rstrip(".")


def _rounded(exact: dict[Effect, Fraction], target: int) -> dict[Effect, Amount | None]:
    """Distribute whole-rial remainders per item without changing the exact total."""
    whole = {key: value.numerator // value.denominator for key, value in exact.items()}
    priority = sorted(exact, key=lambda key: -(exact[key] - whole[key]))
    for key in priority[: target - sum(whole.values())]:
        whole[key] += 1
    return {
        key: Amount(str(whole[key]), str(exact[key].numerator), str(exact[key].denominator))
        if key in exact
        else None
        for key in EFFECTS
    }


def _item(
    key: ItemKey,
    prior: _Totals,
    current: _Totals,
    volume_change: Fraction | None,
) -> Item:
    difference = current.margin - prior.margin
    state: State = "comparable"
    if volume_change is None:
        state = "current_only" if current.quantity else "comparison_only"
        exact = {"assortment": Fraction(difference)}
    else:
        # Price and unit-cost effects apply to current quantities. The volume and
        # mix effects value quantity changes at the prior unit margin.
        prior_price = prior.revenue / prior.quantity
        prior_cost = prior.cost / prior.quantity
        unit_margin = prior_price - prior_cost
        mix_change = current.quantity - prior.quantity - volume_change
        exact = {
            "price": current.revenue - prior_price * current.quantity,
            "volume": volume_change * unit_margin,
            "mix": mix_change * unit_margin,
            "unit_cost": prior_cost * current.quantity - current.cost,
            "assortment": Fraction(),
        }
    return Item(
        key[0],
        current.name or prior.name,
        key[1],
        state,
        _quantity(prior.quantity),
        _quantity(current.quantity),
        str(prior.revenue),
        str(current.revenue),
        str(prior.cost),
        str(current.cost),
        str(difference),
        _rounded(exact, difference),
    )


def _items(
    comparison: tuple[delivery_margin.Delivery, ...],
    current: tuple[delivery_margin.Delivery, ...],
) -> tuple[Item, ...]:
    prior, this = _totals(comparison), _totals(current)
    comparable = prior.keys() & this.keys()
    prior_units: dict[str, Fraction] = defaultdict(Fraction)
    current_units: dict[str, Fraction] = defaultdict(Fraction)
    for key in comparable:
        prior_units[key[1]] += prior[key].quantity
        current_units[key[1]] += this[key].quantity

    rows = []
    for key in sorted(prior.keys() | this.keys()):
        unit = key[1]
        volume_change = (
            (current_units[unit] - prior_units[unit]) * prior[key].quantity / prior_units[unit]
            if key in comparable
            else None
        )
        rows.append(_item(key, prior.get(key, _Totals()), this.get(key, _Totals()), volume_change))
    return tuple(rows)


def _difference(prior: str | None, current: str | None) -> str | None:
    return str(int(current) - int(prior)) if prior is not None and current is not None else None


def _snapshot(
    session: Session,
    access: CompanyAccess,
    current_filters: Filters,
    comparison_filters: Filters,
) -> tuple[delivery_margin.PeriodEvidence, delivery_margin.PeriodEvidence, str]:
    delivery_margin.authorize(session, access)
    current = delivery_margin.period(session, access, current_filters)
    comparison = delivery_margin.period(session, access, comparison_filters)
    version = digest((_POLICY, current.period.source_version, comparison.period.source_version))
    return current, comparison, version


def analysis_path(
    access: CompanyAccess,
    current: Basis | delivery_margin.Period,
    comparison: Basis | delivery_margin.Period,
) -> str:
    filters = {
        "start_date": current.start_date,
        "end_date": current.end_date,
        "comparison_start_date": comparison.start_date,
        "comparison_end_date": comparison.end_date,
        **({"branch_id": current.branch_id} if current.branch_id is not None else {}),
    }
    return (
        f"/api/companies/{access.company_id}/financial-review/margin-variance?{urlencode(filters)}"
    )


def compare(
    session: Session,
    access: CompanyAccess,
    current_filters: Filters,
    comparison_filters: Filters,
) -> Variance:
    current, comparison, version = _snapshot(session, access, current_filters, comparison_filters)
    prior, now = comparison.period, current.period
    limits = tuple(dict.fromkeys((*prior.coverage_limits, *now.coverage_limits)))
    if prior.end_date - prior.start_date != now.end_date - now.start_date:
        limits += ("different_period_durations",)
    if max(prior.start_date, now.start_date) <= min(prior.end_date, now.end_date):
        limits += ("overlapping_periods",)
    if prior.branch_id != now.branch_id:
        limits += ("different_branch_scopes",)
    comparable = "missing_period" not in limits and "different_branch_scopes" not in limits
    items = _items(comparison.deliveries, current.deliveries) if comparable else ()
    effects = None
    if comparable:
        totals = dict.fromkeys(EFFECTS, 0)
        for item in items:
            for key, value in item.effects.items():
                if value is not None:
                    totals[key] += int(value.irr)
        effects = {key: str(total) for key, total in totals.items()}
    path, query = analysis_path(access, now, prior).split("?", 1)
    return Variance(
        prior,
        now,
        items,
        effects,
        _difference(prior.delivery_margin_irr, now.delivery_margin_irr) if comparable else None,
        _difference(prior.booked_discount_irr, now.booked_discount_irr) if comparable else None,
        _difference(prior.sales_return_irr, now.sales_return_irr) if comparable else None,
        _difference(prior.late_purchase_cost_irr, now.late_purchase_cost_irr)
        if comparable
        else None,
        _difference(prior.other_ledger_irr, now.other_ledger_irr) if comparable else None,
        _difference(prior.ledger_margin_irr, now.ledger_margin_irr) if comparable else None,
        limits,
        version,
        f"{path}/evidence?{query}&source_version={version}",
        f"{path}/export?{query}&source_version={version}",
    )


def evidence(
    session: Session,
    access: CompanyAccess,
    current_filters: Filters,
    comparison_filters: Filters,
    *,
    period_name: PeriodName,
    source_version: str,
    item_id: uuid.UUID | None,
    unit: str | None,
    offset: int,
    limit: int,
) -> Evidence:
    current, comparison, version = _snapshot(session, access, current_filters, comparison_filters)
    if source_version != version:
        raise ConflictError("margin analysis evidence changed", field_name="source_version")
    selected = current if period_name == "current" else comparison
    rows: tuple[delivery_margin.Delivery | delivery_margin.Adjustment, ...] = tuple(
        row
        for row in selected.deliveries
        if (item_id is None or row.item_id == item_id) and (unit is None or row.unit == unit)
    )
    if item_id is None and unit is None:
        rows += selected.adjustments
    return Evidence(selected.period, version, len(rows), rows[offset : offset + limit])

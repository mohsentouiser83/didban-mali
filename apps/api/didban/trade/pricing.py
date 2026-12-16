"""Effective sales prices for explicit price groups and quantities."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from didban.errors import ConflictError, InvalidInputError
from didban.persistence.stage2_models import CommercialPriceRule


def effective_rule(
    session: Session,
    company_id: uuid.UUID,
    *,
    item_id: uuid.UUID,
    group: str,
    order_date: date,
    quantity: Decimal,
) -> CommercialPriceRule | None:
    rule = CommercialPriceRule
    candidates = session.scalars(
        select(rule)
        .where(
            rule.company_id == company_id,
            rule.item_id == item_id,
            rule.price_group == group,
            rule.status == "active",
            rule.valid_from <= order_date,
            or_(rule.valid_to.is_(None), rule.valid_to >= order_date),
            rule.min_quantity <= quantity,
        )
        .order_by(rule.min_quantity.desc(), rule.valid_from.desc(), rule.id)
        .limit(2)
    ).all()
    if not candidates:
        return None
    selected = candidates[0]
    if len(candidates) > 1:
        other = candidates[1]
        if (selected.min_quantity, selected.valid_from) == (other.min_quantity, other.valid_from):
            raise ConflictError("overlapping price rules require review", field_name="price_group")
    return selected


def require_rule(
    session: Session,
    company_id: uuid.UUID,
    *,
    rule_id: uuid.UUID,
    item_id: uuid.UUID,
    order_date: date,
    quantity: Decimal,
    unit_price_irr: Decimal,
    field_name: str,
) -> None:
    rule = session.get(CommercialPriceRule, rule_id)
    if rule is None or rule.company_id != company_id or rule.item_id != item_id:
        raise InvalidInputError("select a price rule for this item", field_name=field_name)
    active = effective_rule(
        session,
        company_id,
        item_id=item_id,
        group=rule.price_group,
        order_date=order_date,
        quantity=quantity,
    )
    if active is None or active.id != rule_id or active.unit_price_irr != unit_price_irr:
        raise ConflictError("the applicable price rule or amount changed", field_name=field_name)

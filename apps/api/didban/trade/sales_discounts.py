"""Whole-rial sales discount allocation against approved invoice line values."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Final

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import InvalidInputError
from didban.ledger.journal_inputs import required_text
from didban.ledger.journal_references import get_accounts
from didban.persistence.models import ChartAccount, ChartAccountRole

AMOUNT_PATTERN: Final = r"^[0-9]{1,26}$"


@dataclass(frozen=True)
class LineDiscount:
    invoice_line_id: uuid.UUID
    amount_irr: str


@dataclass(frozen=True)
class DiscountInput:
    invoice_irr: str = "0"
    lines: tuple[LineDiscount, ...] = ()
    evidence: str | None = None


def _amount(raw: str, field: str) -> int:
    if not re.fullmatch(AMOUNT_PATTERN, raw):
        raise InvalidInputError("provide a nonnegative whole rial discount", field_name=field)
    return int(raw)


def allocate(total: int, weights: list[int]) -> list[int]:
    """Allocate by proportional value and largest remainder in source order."""
    if total == 0:
        return [0] * len(weights)
    base = sum(weights)
    quotients = [divmod(total * weight, base) for weight in weights]
    allocated = [value for value, _ in quotients]
    outstanding = total - sum(allocated)
    ranked = sorted(range(len(weights)), key=lambda index: (-quotients[index][1], index))
    for index in ranked[:outstanding]:
        allocated[index] += 1
    return allocated


def amounts(
    values: DiscountInput, lines: dict[uuid.UUID, int],
) -> tuple[list[int], list[int], str | None]:
    invoice = _amount(values.invoice_irr, "discount.invoice_irr")
    by_line = dict.fromkeys(lines, 0)
    used = set()
    for index, entry in enumerate(values.lines):
        field = f"discount.lines.{index}"
        key = entry.invoice_line_id
        if key not in lines or key in used:
            raise InvalidInputError(
                "select each invoice line at most once", field_name=f"{field}.invoice_line_id",
            )
        used.add(key)
        amount = _amount(entry.amount_irr, f"{field}.amount_irr")
        if amount > lines[key]:
            raise InvalidInputError("discount exceeds the line amount",
                                    field_name=f"{field}.amount_irr")
        by_line[key] = amount
    undiscounted = [amount - by_line[key] for key, amount in lines.items()]
    if (invoice or any(by_line.values())) and invoice >= sum(undiscounted):
        raise InvalidInputError(
            "the invoice must retain a positive balance", field_name="discount.invoice_irr",
        )
    evidence = (
        required_text(values.evidence or "", "discount.evidence", maximum=240)
        if invoice or any(by_line.values()) else None
    )
    return list(by_line.values()), allocate(invoice, undiscounted), evidence


def account(session: Session, access: CompanyAccess) -> tuple[ChartAccount, int]:
    mapping = session.get(ChartAccountRole, (access.company_id, "sales_discounts"),
                          populate_existing=True)
    account = (
        get_accounts(session, access, {mapping.account_id}).get(mapping.account_id)
        if mapping is not None else None
    )
    if (
        account is None or not account.is_active or account.level != "subsidiary"
        or account.normal_balance != "debit" or not account.code.startswith("6")
        or any(kind not in (None, "counterparty") for kind in (account.detail1_type,
                                                              account.detail2_type))
    ):
        raise InvalidInputError(
            "configure the sales discount account", field_name="account_mapping",
        )
    return account, mapping.version

"""Journal draft values and exact input-unit conversion."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from typing import Final, Literal

from didban.errors import InvalidInputError

ManualDraftKind = Literal["manual", "template"]
DraftKind = Literal["manual", "opening", "closing", "template"]
JournalKind = Literal["manual", "opening", "closing", "template", "reversal", "replacement"]
Side = Literal["debit", "credit"]
InputUnit = Literal["rial", "toman"]
MIN_LINES: Final = 2
MAX_LINES: Final = 500
MAX_TEXT: Final = 500
POLICY_VERSION: Final = "stage1-ledger-v1"
# D29: ledger amounts are whole rials. A toman amount may carry one decimal
# place (one rial); a rial amount carries none. ``line_amount`` checks the unit.
AMOUNT_PATTERN: Final = r"^[0-9]{1,24}(\.[0-9])?$"
_AMOUNT = re.compile(AMOUNT_PATTERN)


@dataclass(frozen=True)
class LineInput:
    account_id: uuid.UUID
    side: Side
    amount: str
    unit: InputUnit
    detail1_id: uuid.UUID | None = None
    detail2_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    cost_center_id: uuid.UUID | None = None
    sales_channel_id: uuid.UUID | None = None
    description: str | None = None
    amount_currency: str | None = None
    currency_code: str | None = None


@dataclass(frozen=True)
class DraftInput:
    document_date: date | None
    branch_id: uuid.UUID | None
    description: str
    lines: tuple[LineInput, ...]
    currency_code: str | None = None
    rate_effective_date: date | None = None
    rate_version: int | None = None
    rate_irr: Decimal | None = None
    rate_source: str | None = None


@dataclass(frozen=True)
class ReplacementInput:
    description: str
    lines: tuple[LineInput, ...]


def digest(value: object) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def required_text(value: str, field_name: str, *, maximum: int = MAX_TEXT) -> str:
    value = value.strip()
    if not value or len(value) > maximum or "\x00" in value:
        raise InvalidInputError(f"invalid {field_name.replace('_', ' ')}", field_name=field_name)
    return value


def optional_text(value: str | None, field_name: str) -> str:
    value = (value or "").strip()
    return required_text(value, field_name) if value else ""


def line_amount(line: LineInput, field_name: str) -> Decimal:
    if line.unit not in ("rial", "toman") or line.side not in ("debit", "credit"):
        raise InvalidInputError("invalid line unit or side", field_name=field_name)
    if not _AMOUNT.fullmatch(line.amount):
        raise InvalidInputError("invalid exact amount", field_name=field_name)
    if line.unit == "rial" and "." in line.amount:
        raise InvalidInputError("rial amounts must be whole", field_name=field_name)
    amount = Decimal(line.amount)
    if amount <= 0:
        raise InvalidInputError("line amount must be positive", field_name=field_name)
    with localcontext() as context:
        context.prec = 40
        return amount * 10 if line.unit == "toman" else amount


def money(value: Decimal | int) -> str:
    result = format(value, "f")
    if "." in result:
        result = result.rstrip("0").rstrip(".")
    return "0" if value == 0 else result


def line_totals(lines: Iterable[tuple[str, Decimal]]) -> tuple[Decimal, Decimal]:
    with localcontext() as context:
        context.prec = 45
        debit = credit = Decimal(0)
        for side, amount in lines:
            if side == "debit":
                debit += amount
            else:
                credit += amount
        return debit, credit

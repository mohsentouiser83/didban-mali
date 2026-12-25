"""Structured evidence for reviewed period adjustments."""

from __future__ import annotations

from typing import Literal

AdjustmentKind = Literal[
    "expense_accrual",
    "income_accrual",
    "provision",
    "period_adjustment",
    "prepayment_recognition",
]
OPERATION = "period_adjustment"


def from_operation(operation: dict | None) -> dict | None:
    if operation and operation.get("workflow") == OPERATION:
        return operation
    return None

"""Structured evidence for reviewed period adjustments."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Literal

from didban.errors import InvalidInputError
from didban.ledger.journal_inputs import required_text

AdjustmentKind = Literal[
    "expense_accrual",
    "income_accrual",
    "provision",
    "period_adjustment",
    "prepayment_recognition",
]
OPERATION = "period_adjustment"


@dataclass(frozen=True, slots=True)
class Evidence:
    kind: AdjustmentKind
    source_reference: str
    basis: str
    reason: str
    covered_from: date
    covered_through: date
    source_journal_id: uuid.UUID | None
    source_version: int | None
    source_position: int | None

    def material(self, document_date: date) -> dict[str, object]:
        if not self.covered_from <= self.covered_through <= document_date:
            raise InvalidInputError(
                "coverage dates must be ordered and end by the journal date",
                field_name="covered_through",
            )
        if (self.source_journal_id is None) != (self.source_version is None):
            raise InvalidInputError(
                "provide the source journal and its posted version",
                field_name="source_version",
            )
        if self.kind == "prepayment_recognition":
            if self.source_journal_id is None or self.source_position is None:
                raise InvalidInputError(
                    "provide the posted prepayment debit line",
                    field_name="source_position",
                )
        elif self.source_position is not None:
            raise InvalidInputError(
                "a source position applies to prepayments",
                field_name="source_position",
            )
        return {
            "workflow": OPERATION,
            "kind": self.kind,
            "source_reference": required_text(
                self.source_reference,
                "source_reference",
                maximum=120,
            ),
            "basis": required_text(self.basis, "basis"),
            "reason": required_text(self.reason, "reason"),
            "covered_from": self.covered_from.isoformat(),
            "covered_through": self.covered_through.isoformat(),
            "source_journal_id": str(self.source_journal_id) if self.source_journal_id else None,
            "source_version": self.source_version,
        }


def from_operation(operation: dict | None) -> dict | None:
    if operation and operation.get("workflow") == OPERATION:
        return operation
    return None

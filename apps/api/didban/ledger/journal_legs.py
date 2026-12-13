"""Build whole-rial journal lines for aggregate account and detail balances."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Final

from didban.ledger.journal_inputs import LineInput, Side
from didban.persistence.journal_models import JournalLine

_MAX_JOURNAL_LINE_RIAL: Final = 10**24 - 1


@dataclass(frozen=True)
class LedgerLeg:
    account_id: uuid.UUID
    detail1_id: uuid.UUID | None
    detail2_id: uuid.UUID | None
    project_id: uuid.UUID | None = None
    cost_center_id: uuid.UUID | None = None
    sales_channel_id: uuid.UUID | None = None

    @classmethod
    def from_line(cls, line: JournalLine) -> LedgerLeg:
        return cls(
            line.account_id,
            line.detail1_id,
            line.detail2_id,
            line.project_id,
            line.cost_center_id,
            line.sales_channel_id,
        )

    def whole_rial_lines(self, value: int, side: Side) -> list[LineInput]:
        result = []
        while value > 0:
            amount = min(value, _MAX_JOURNAL_LINE_RIAL)
            result.append(
                LineInput(
                    account_id=self.account_id,
                    side=side,
                    amount=str(amount),
                    unit="rial",
                    detail1_id=self.detail1_id,
                    detail2_id=self.detail2_id,
                    project_id=self.project_id,
                    cost_center_id=self.cost_center_id,
                    sales_channel_id=self.sales_channel_id,
                )
            )
            value -= amount
        return result

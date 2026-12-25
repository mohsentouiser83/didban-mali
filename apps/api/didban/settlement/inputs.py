"""Shared validation for normal and assistant-initiated settlement drafts."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from didban.settlement import service

WholeRial = Annotated[str, Field(strict=True, pattern=service.VALUE_PATTERN)]
FxAmount = Annotated[str, Field(strict=True, pattern=service.FX_VALUE_PATTERN)]
Version = Annotated[int, Field(strict=True, ge=1)]
Reference = Annotated[
    str,
    StringConstraints(
        strict=True, strip_whitespace=True, min_length=1, max_length=service.MAX_REFERENCE
    ),
]


def _require_iso_date(value: object) -> date:
    if isinstance(value, str):
        parsed = date.fromisoformat(value)
        if value == parsed.isoformat():
            return parsed
    raise ValueError("use an ISO date in YYYY-MM-DD format")


ISODate = Annotated[date, BeforeValidator(_require_iso_date)]


class CreateSettlementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    settlement_date: ISODate
    branch_id: uuid.UUID | None = None
    counterparty_id: uuid.UUID
    purchase_order_id: uuid.UUID | None = None
    sales_order_id: uuid.UUID | None = None
    instrument_kind: service.InstrumentKind
    instrument_id: uuid.UUID
    amount_irr: WholeRial
    bank_fee_irr: WholeRial | None = None
    currency_code: Annotated[str | None, Field(default=None, pattern=r"^[A-Za-z]{3}$")]
    original_amount: FxAmount | None = None
    settlement_rate_effective_date: ISODate | None = None
    settlement_rate_version: Version | None = None
    settlement_rate_irr: FxAmount | None = None
    settlement_rate_source: str | None = Field(default=None, max_length=120)
    reference: Reference

    def values(self, direction: service.Direction) -> service.SettlementInput:
        return service.SettlementInput(
            direction=direction,
            settlement_date=self.settlement_date,
            branch_id=self.branch_id,
            counterparty_id=self.counterparty_id,
            purchase_order_id=self.purchase_order_id,
            sales_order_id=self.sales_order_id,
            instrument_kind=self.instrument_kind,
            instrument_id=self.instrument_id,
            amount_irr=self.amount_irr,
            bank_fee_irr=self.bank_fee_irr,
            reference=self.reference,
            currency_code=self.currency_code,
            original_amount=self.original_amount,
            settlement_rate_effective_date=self.settlement_rate_effective_date,
            settlement_rate_version=self.settlement_rate_version,
            settlement_rate_irr=self.settlement_rate_irr,
            settlement_rate_source=self.settlement_rate_source,
        )

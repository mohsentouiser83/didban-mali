from typing import Literal

from pydantic import Field

from .accounting_schemas import AccountFields, StrictInput


class AccountingModeInput(StrictInput):
    mode: Literal["analysis", "primary"]
    default_notes_receivable_account_id: str | None = Field(default=None, max_length=36)
    default_notes_payable_account_id: str | None = Field(default=None, max_length=36)


class ChartAccountInput(AccountFields):
    code: str = Field(min_length=1, max_length=100)
    parent_code: str | None = Field(default=None, min_length=1, max_length=100)


class ChartPreviewInput(StrictInput):
    rows: list[ChartAccountInput] = Field(min_length=1, max_length=20000)


class ChartImportInput(StrictInput):
    preview_id: str = Field(min_length=1, max_length=36)

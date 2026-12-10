from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from .module_access import Action, Module


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


Password = Annotated[str, StringConstraints(strip_whitespace=False)]


class LoginInput(InputModel):
    email: str = Field(min_length=3, max_length=254)
    password: Password = Field(min_length=1, max_length=200)

    @field_validator("password")
    @classmethod
    def required_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("رمز عبور را وارد کنید.")
        return value


_COMPANY_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def is_valid_legal_national_id(code: str) -> bool:
    """Iranian legal-entity national ID (11 digits, weighted checksum)."""
    if len(code) != 11 or not code.isascii() or not code.isdigit():
        return False
    shift = int(code[9]) + 2
    weights = (29, 27, 23, 19, 17, 29, 27, 23, 19, 17)
    remainder = sum((int(code[i]) + shift) * weights[i] for i in range(10)) % 11
    return (0 if remainder == 10 else remainder) == int(code[10])


class CompanyInput(InputModel):
    name: str = Field(min_length=1, max_length=120)
    business_mode: Literal["trading", "service"] = "trading"
    allow_negative_inventory: bool = False
    # Omitted fields keep their stored value; empty string clears.
    national_id: str | None = Field(default=None, max_length=20)
    economic_code: str | None = Field(default=None, max_length=20)
    # data:image/... base64 upload, or "remove"/empty to clear.
    logo: str | None = Field(default=None, max_length=800_000)

    @field_validator("national_id")
    @classmethod
    def valid_national_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.translate(_COMPANY_DIGITS).strip()
        if value and not is_valid_legal_national_id(value):
            raise ValueError("شناسهٔ ملی شرکت باید ۱۱ رقم معتبر باشد.")
        return value

    @field_validator("economic_code")
    @classmethod
    def valid_economic_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.translate(_COMPANY_DIGITS).strip()
        if value and (not value.isascii() or not value.isdigit() or len(value) not in (12, 14)):
            raise ValueError("کد اقتصادی باید ۱۲ یا ۱۴ رقم باشد.")
        return value


class UserInput(InputModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: Password = Field(min_length=8, max_length=200)

    @field_validator("password")
    @classmethod
    def required_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("رمز عبور را وارد کنید.")
        return value


class MemberInput(InputModel):
    user_id: str
    role: Literal["owner", "finance_manager", "advisor", "viewer"] = "viewer"
    role_id: str | None = None


class MemberPatch(InputModel):
    role: Literal["owner", "finance_manager", "advisor", "viewer"] | None = None
    role_id: str | None = None
    active: bool | None = None
    approve_financial_report: bool | None = None
    module_access: dict[Module, dict[Action, bool]] | None = None


class RoleInput(InputModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=240)
    module_access: dict[Module, dict[Action, bool]] = Field(default_factory=dict)


class RolePatch(RoleInput):
    pass


class PeriodInput(InputModel):
    name: str = Field(min_length=1, max_length=120)
    start: date
    end: date
    payroll_rates: dict[str, object] | None = None

    @model_validator(mode="after")
    def dates(self):
        if self.end < self.start:
            raise ValueError("پایان دوره باید پس از آغاز باشد.")
        return self


class RecalculateInput(InputModel):
    parent_id: str
    period_id: str


class AnswerInput(InputModel):
    value: str | dict[str, object]
    expected_version: int = Field(ge=1)


class ExpectedVersion(InputModel):
    expected_version: int = Field(ge=1)


class PlanInput(InputModel):
    label: str = Field(min_length=1, max_length=120)
    amount: str = Field(min_length=1, max_length=80)
    due_date: date
    obligation_id: str = Field(min_length=1, max_length=100)
    invoice_reference: str | None = Field(default=None, max_length=100)


class AllocationInput(InputModel):
    bank_id: str
    invoice_id: str
    amount: str = Field(min_length=1, max_length=80)


class ReversalInput(ExpectedVersion):
    reason: str = Field(min_length=1, max_length=500)


class NotificationInput(InputModel):
    read: bool


class BudgetInput(InputModel):
    cap: str = Field(min_length=1, max_length=80)
    period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class AssistantMessage(InputModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=12000)


class AssistantInput(InputModel):
    manifest_id: str | None = Field(default=None, min_length=1, max_length=36)
    native_statement_id: str | None = Field(default=None, min_length=1, max_length=36)
    context_type: Literal["imported_manifest", "native_statement"] | None = None
    question: str = Field(min_length=1, max_length=1000)
    history: list[AssistantMessage] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def exclusive_context(self):
        if self.manifest_id and self.native_statement_id:
            raise ValueError("Select one report context")
        if (self.context_type == "native_statement" and self.manifest_id) or (
            self.context_type == "imported_manifest" and self.native_statement_id
        ):
            raise ValueError("Report context and identifier differ")
        return self

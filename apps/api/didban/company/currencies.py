"""Functional currency and versioned default source configuration (D20)."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final, Literal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError
from didban.persistence.master_data_models import CompanyCurrency

_CURRENCY_CODE: Final = re.compile(r"[A-Za-z]{3}")


@dataclass(frozen=True)
class FunctionalCurrency:
    code: str = "IRR"
    name: str = "ریال ایران"
    default_rate_source: None = None
    version: int = 0


def currency_code(code: str, *, field_name: str = "currency_code") -> str:
    code = code.strip()
    if _CURRENCY_CODE.fullmatch(code) is None:
        raise InvalidInputError("a three-letter currency code is required", field_name=field_name)
    return code.upper()


def require_currency(session: Session, company_id: uuid.UUID, code: str) -> None:
    if code != "IRR" and session.get(CompanyCurrency, (company_id, code)) is None:
        raise InvalidInputError("currency is not configured", field_name="currency_code")


def list_currencies(
    session: Session, access: CompanyAccess, *, permission: Literal["view", "export"] = "view"
) -> list[CompanyCurrency | FunctionalCurrency]:
    access.require("company_settings", permission)
    configs = session.scalars(
        select(CompanyCurrency)
        .where(CompanyCurrency.company_id == access.company_id)
        .order_by(CompanyCurrency.code)
    )
    return [FunctionalCurrency(), *configs]


def _label(value: str, *, field_name: str, limit: int) -> str:
    value = value.strip()
    if not value or len(value) > limit or "\x00" in value:
        raise InvalidInputError(
            f"{field_name} must be 1 to {limit} characters", field_name=field_name
        )
    return value


def set_currency(
    session: Session,
    access: CompanyAccess,
    *,
    code: str,
    name: str,
    default_rate_source: str,
    version: int,
) -> CompanyCurrency:
    access.require("company_settings", "edit")
    code = currency_code(code, field_name="code")
    if code == "IRR":
        raise InvalidInputError("the functional currency is fixed", field_name="code")
    name = _label(name, field_name="name", limit=100)
    source = _label(default_rate_source, field_name="default_rate_source", limit=120)
    if version == 0:
        config = session.scalar(
            insert(CompanyCurrency)
            .values(
                company_id=access.company_id,
                code=code,
                name=name,
                default_rate_source=source,
                version=1,
                updated_by=access.actor.user_id,
            )
            .on_conflict_do_nothing(index_elements=["company_id", "code"])
            .returning(CompanyCurrency)
        )
        if config is None:
            raise ConflictError("the currency is already configured", field_name="code")
    else:
        config = session.get(CompanyCurrency, (access.company_id, code), with_for_update=True)
        if config is None or config.version != version:
            raise ConflictError("the currency settings were changed", field_name="version")
        if (config.name, config.default_rate_source) == (name, source):
            return config
        config.name = name
        config.default_rate_source = source
        config.version += 1
        config.updated_by = access.actor.user_id
        config.updated_at = datetime.now(UTC)
        session.flush()
    record_audit(
        session,
        access,
        event="company_settings.currency_changed",
        detail={"code": config.code, "version": config.version},
    )
    return config

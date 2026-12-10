"""Company-scoped accounting capability checks (extracted from accounting_service)."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .accounting_models import AccountingPermission
from .accounting_setup_models import CompanyAccountingSetup
from .security import has_request_write_grant, may_manage_accounts, membership


def capabilities(db: Session, company: str, user: m.User) -> dict[str, Any]:
    member = membership(db, company, user, "read")
    permission = db.scalar(
        select(AccountingPermission).where(
            AccountingPermission.company_id == company, AccountingPermission.membership_id == member.id
        )
    )
    setup = db.get(CompanyAccountingSetup, company)
    primary = setup is not None and setup.mode == "primary"
    scoped_write = has_request_write_grant(db, company, user)
    return {
        "can_prepare": scoped_write or member.role in ("owner", "finance_manager", "advisor"),
        "can_manage_accounts": scoped_write or may_manage_accounts(member),
        "can_manage_permissions": member.role == "owner",
        "can_post": member.role == "finance_manager"
        or (member.role in ("owner", "advisor") and bool(permission and permission.post_journal)),
        "can_reopen": member.role == "finance_manager"
        or (member.role in ("owner", "advisor") and bool(permission and permission.reopen_period)),
        "can_view_payroll": member.role == "finance_manager"
        or (member.role in ("owner", "advisor") and bool(permission and permission.view_payroll)),
        "can_manage_payroll_rates": member.role == "finance_manager"
        or (member.role in ("owner", "advisor") and bool(permission and permission.manage_payroll_rates)),
        "posting_available": primary,
        "posting_reason": None if primary else "primary_accounting_required",
    }

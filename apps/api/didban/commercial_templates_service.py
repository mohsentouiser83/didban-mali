"""Reusable commercial discount, addition/surcharge, and description templates."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .accounting_models import Account
from .commercial_models import (
    CommercialAdditionTemplate,
    CommercialDescriptionTemplate,
    CommercialDiscountTemplate,
)
from .errors import DomainError, require
from .money_type import canonical_money
from .security import membership
from .services import check_version, get_entity
from .workflow import audit, serialize_fact

_TEMPLATE_MODELS = {
    "discount": CommercialDiscountTemplate,
    "addition": CommercialAdditionTemplate,
}
_TEMPLATE_LABELS = {
    "discount": "الگوی تخفیف",
    "addition": "الگوی اضافات",
}


def _parse_pct(value: object) -> Decimal:
    try:
        pct = Decimal(str(value if value is not None and str(value).strip() != "" else "0"))
    except (InvalidOperation, ValueError) as err:
        raise DomainError("invalid_percentage", "درصد باید عدد معتبر باشد.", 422) from err
    require(Decimal(0) <= pct <= Decimal(100), "invalid_percentage", "درصد باید بین ۰ تا ۱۰۰ باشد.", 422)
    return pct


def _validate_template_account(db: Session, company: str, account_id: str | None) -> str | None:
    if not account_id:
        return None
    acc = db.scalar(
        select(Account).where(
            Account.company_id == company,
            Account.id == account_id,
            Account.active.is_(True),
        )
    )
    require(acc is not None, "account_not_found", "حساب انتخاب‌شده در کدینگ شرکت فعال نیست.", 422)
    return acc.id


def _serialize_template(db: Session, company: str, row: CommercialDiscountTemplate | CommercialAdditionTemplate) -> dict:
    data = serialize_fact(row)
    account_name = None
    if row.account_id:
        acc = db.scalar(
            select(Account).where(Account.company_id == company, Account.id == row.account_id)
        )
        account_name = f"{acc.code} — {acc.name}" if acc else None
    data["account_name"] = account_name
    return data


def list_commercial_templates(
    db: Session,
    company: str,
    user: m.User,
    kind: str,
    *,
    scope: str | None = None,
    active_only: bool = False,
) -> dict:
    membership(db, company, user, "read", scope=("commercial", "view"))
    model = _TEMPLATE_MODELS[kind]
    stmt = select(model).where(model.company_id == company)
    if active_only:
        stmt = stmt.where(model.active.is_(True))
    if scope in ("sale", "purchase"):
        stmt = stmt.where(model.scope.in_([scope, "both"]))
    elif scope == "both":
        stmt = stmt.where(model.scope == "both")
    rows = db.scalars(stmt.order_by(model.title.asc())).all()
    return {"total": len(rows), "items": [_serialize_template(db, company, r) for r in rows]}


def create_commercial_template(db: Session, company: str, user: m.User, kind: str, data: dict) -> dict:
    membership(db, company, user, "write", scope=("commercial", "create"))
    model = _TEMPLATE_MODELS[kind]
    label = _TEMPLATE_LABELS[kind]
    title = (data.get("title") or "").strip()
    require(bool(title), "title_required", f"عنوان {label} الزامی است.", 422)
    dup = db.scalar(select(model).where(model.company_id == company, model.title == title))
    require(dup is None, "duplicate_template_title", f"{label} با این عنوان قبلاً ثبت شده است.", 409)

    calc_type = data.get("calc_type", "percent")
    currency = data.get("currency", "IRR")
    factor = Decimal(10) if currency == "TOMAN" else Decimal(1)
    if calc_type == "percent":
        pct = _parse_pct(data.get("rate_pct", 0))
        rate_pct_str = str(pct.normalize() if pct != 0 else "0")
        amount_irr_str = "0"
    else:
        amt = Decimal(canonical_money(data.get("amount", 0))) * factor
        require(amt >= 0 and amt == amt.to_integral_value(), "invalid_amount", "مبلغ الگو باید عدد صحیح نامنفی باشد.", 422)
        rate_pct_str = "0"
        amount_irr_str = canonical_money(amt)

    account_id = _validate_template_account(db, company, data.get("account_id"))
    row = model(
        company_id=company,
        title=title,
        scope=data.get("scope", "both"),
        calc_type=calc_type,
        rate_pct=rate_pct_str,
        amount_irr=amount_irr_str,
        account_id=account_id,
        active=bool(data.get("active", True)),
        description=(data.get("description") or "").strip()[:300],
        actor_id=user.id,
    )
    db.add(row)
    db.flush()
    audit(db, company, user.id, f"commercial.{kind}_template_created", row.id)
    return _serialize_template(db, company, row)


def update_commercial_template(
    db: Session,
    company: str,
    user: m.User,
    kind: str,
    template_id: str,
    data: dict,
    version: int | None = None,
) -> dict:
    membership(db, company, user, "write", scope=("commercial", "edit"))
    model = _TEMPLATE_MODELS[kind]
    label = _TEMPLATE_LABELS[kind]
    row = get_entity(db, model, company, template_id)
    if version is not None:
        check_version(row, version)
    if data.get("title") is not None:
        title = data["title"].strip()
        require(bool(title), "title_required", f"عنوان {label} الزامی است.", 422)
        dup = db.scalar(select(model).where(model.company_id == company, model.title == title, model.id != row.id))
        require(dup is None, "duplicate_template_title", f"{label} با این عنوان قبلاً ثبت شده است.", 409)
        row.title = title
    if data.get("scope") is not None:
        row.scope = data["scope"]
    calc_type = data.get("calc_type") or row.calc_type
    row.calc_type = calc_type
    currency = data.get("currency", "IRR")
    factor = Decimal(10) if currency == "TOMAN" else Decimal(1)
    if calc_type == "percent":
        if data.get("rate_pct") is not None or data.get("calc_type") == "percent":
            pct = _parse_pct(data.get("rate_pct", row.rate_pct))
            row.rate_pct = str(pct.normalize() if pct != 0 else "0")
        row.amount_irr = "0"
    else:
        if data.get("amount") is not None or data.get("calc_type") == "fixed":
            amt = (
                Decimal(canonical_money(data["amount"])) * factor
                if data.get("amount") is not None
                else Decimal(row.amount_irr)
            )
            require(amt >= 0 and amt == amt.to_integral_value(), "invalid_amount", "مبلغ الگو باید عدد صحیح نامنفی باشد.", 422)
            row.amount_irr = canonical_money(amt)
        row.rate_pct = "0"
    if "account_id" in data:
        row.account_id = _validate_template_account(db, company, data.get("account_id"))
    if data.get("active") is not None:
        row.active = bool(data["active"])
    if data.get("description") is not None:
        row.description = data["description"].strip()[:300]
    row.version += 1
    db.flush()
    audit(db, company, user.id, f"commercial.{kind}_template_updated", row.id)
    return _serialize_template(db, company, row)


def delete_commercial_template(
    db: Session,
    company: str,
    user: m.User,
    kind: str,
    template_id: str,
    version: int | None = None,
) -> dict:
    membership(db, company, user, "write", scope=("commercial", "delete"))
    model = _TEMPLATE_MODELS[kind]
    row = get_entity(db, model, company, template_id)
    if version is not None:
        check_version(row, version)
    audit(db, company, user.id, f"commercial.{kind}_template_deleted", row.id)
    db.delete(row)
    db.flush()
    return {"deleted": True, "id": row.id}


def compute_additions(
    db: Session,
    company: str,
    additions_in: list[dict],
    *,
    base_amount_irr: Decimal,
    currency: str,
    direction: str,
) -> tuple[list[dict], Decimal]:
    """Resolve addition items (from templates or custom values) into canonical IRR amounts."""
    factor = Decimal(10) if currency == "TOMAN" else Decimal(1)
    normalized: list[dict] = []
    total_irr = Decimal(0)
    for item in additions_in or []:
        tpl: CommercialAdditionTemplate | None = None
        tpl_id = item.get("template_id")
        if tpl_id:
            tpl = db.scalar(
                select(CommercialAdditionTemplate).where(
                    CommercialAdditionTemplate.company_id == company,
                    CommercialAdditionTemplate.id == tpl_id,
                    CommercialAdditionTemplate.active.is_(True),
                )
            )
            require(tpl is not None, "addition_template_not_found", "الگوی اضافات انتخاب‌شده معتبر یا فعال نیست.", 422)
            require(
                tpl.scope in (direction, "both"),
                "addition_template_scope_mismatch",
                "دامنه الگوی اضافات با نوع سند همخوانی ندارد.",
                422,
            )
        title = (item.get("title") or (tpl.title if tpl else "")).strip()
        require(bool(title), "addition_title_required", "عنوان ردیف اضافات الزامی است.", 422)
        calc_type = item.get("calc_type") or (tpl.calc_type if tpl else "fixed")
        account_id = item.get("account_id") if item.get("account_id") is not None else (tpl.account_id if tpl else None)
        account_id = _validate_template_account(db, company, account_id)

        if calc_type == "percent":
            raw_pct = item.get("rate_pct") if item.get("rate_pct") is not None else (tpl.rate_pct if tpl else "0")
            pct = _parse_pct(raw_pct)
            amount_irr = (base_amount_irr * pct / Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            rate_str = str(pct.normalize() if pct != 0 else "0")
        else:
            raw_amt = item.get("amount")
            if raw_amt is not None and str(raw_amt).strip() != "":
                amount_irr = Decimal(canonical_money(raw_amt)) * factor
            elif tpl is not None:
                amount_irr = Decimal(tpl.amount_irr)
            else:
                amount_irr = Decimal(0)
            require(
                amount_irr >= 0 and amount_irr == amount_irr.to_integral_value(),
                "invalid_addition_amount",
                "مبلغ اضافات باید عدد صحیح نامنفی باشد.",
                422,
            )
            rate_str = "0"
        total_irr += amount_irr
        normalized.append(
            {
                "template_id": tpl.id if tpl else tpl_id,
                "title": title[:150],
                "calc_type": calc_type,
                "rate_pct": rate_str,
                "amount_irr": canonical_money(amount_irr),
                "account_id": account_id,
            }
        )
    return normalized, total_irr


def list_description_templates(
    db: Session,
    company: str,
    user: m.User,
    *,
    active_only: bool = False,
) -> dict:
    membership(db, company, user)
    stmt = select(CommercialDescriptionTemplate).where(CommercialDescriptionTemplate.company_id == company)
    if active_only:
        stmt = stmt.where(CommercialDescriptionTemplate.active.is_(True))
    rows = list(db.scalars(stmt.order_by(CommercialDescriptionTemplate.title)))
    return {"total": len(rows), "items": [serialize_fact(r) for r in rows]}


def create_description_template(db: Session, company: str, user: m.User, data: dict) -> dict:
    membership(db, company, user, "manage_accounts", scope=("commercial", "create"))
    title = data["title"].strip()
    require(
        db.scalar(
            select(CommercialDescriptionTemplate.id).where(
                CommercialDescriptionTemplate.company_id == company,
                CommercialDescriptionTemplate.title == title,
            )
        )
        is None,
        "duplicate_template_title",
        "الگوی توضیحات با این عنوان قبلاً ثبت شده است.",
        409,
    )
    row = CommercialDescriptionTemplate(
        company_id=company,
        title=title,
        body=data["body"].strip(),
        active=data.get("active", True),
        actor_id=user.id,
    )
    db.add(row)
    db.flush()
    audit(db, company, user.id, "commercial.description_template_created", row.id)
    return serialize_fact(row)


def update_description_template(
    db: Session, company: str, user: m.User, template_id: str, data: dict, version: int | None = None
) -> dict:
    membership(db, company, user, "manage_accounts", scope=("commercial", "edit"))
    row = get_entity(db, CommercialDescriptionTemplate, company, template_id)
    if version is not None:
        check_version(row, version)
    if "title" in data and data["title"] is not None:
        title = data["title"].strip()
        if title != row.title:
            require(
                db.scalar(
                    select(CommercialDescriptionTemplate.id).where(
                        CommercialDescriptionTemplate.company_id == company,
                        CommercialDescriptionTemplate.title == title,
                    )
                )
                is None,
                "duplicate_template_title",
                "الگوی توضیحات با این عنوان قبلاً ثبت شده است.",
                409,
            )
            row.title = title
    if "body" in data and data["body"] is not None:
        row.body = data["body"].strip()
    if "active" in data and data["active"] is not None:
        row.active = bool(data["active"])
    row.version += 1
    db.flush()
    audit(db, company, user.id, "commercial.description_template_updated", row.id)
    return serialize_fact(row)


def delete_description_template(
    db: Session, company: str, user: m.User, template_id: str, version: int | None = None
) -> dict:
    membership(db, company, user, "manage_accounts", scope=("commercial", "delete"))
    row = get_entity(db, CommercialDescriptionTemplate, company, template_id)
    if version is not None:
        check_version(row, version)
    db.delete(row)
    db.flush()
    audit(db, company, user.id, "commercial.description_template_deleted", template_id)
    return {"deleted": True, "id": template_id}

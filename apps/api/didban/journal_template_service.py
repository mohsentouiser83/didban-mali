"""Company-defined reusable journal templates."""

from decimal import Decimal, ROUND_HALF_UP, InvalidOperation, localcontext

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .accounting_models import Account, AccountHierarchy
from .accounting_service import save_draft
from .errors import require
from .money_type import canonical_money
from .operation_models import JournalTemplate
from .security import membership
from .services import check_version, get_entity
from .workflow import audit

AMOUNT_MODES = ("base", "percent_of_base", "balance", "fixed")


def _decimal(value: str | int | Decimal, code: str, message: str) -> Decimal:
    try:
        dec = Decimal(str(value).strip() or "0")
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(message) from exc
    require(dec.is_finite(), code, message)
    return dec


def _normalize_lines(db: Session, company: str, raw_lines: list[dict]) -> list[dict]:
    require(2 <= len(raw_lines) <= 20, "journal_template_lines", "الگو باید بین ۲ تا ۲۰ ردیف داشته باشد.")
    account_ids = {str(line.get("account_id") or "").strip() for line in raw_lines}
    require("" not in account_ids, "journal_template_account", "حساب تمام ردیف‌ها را انتخاب کنید.")
    accounts = {
        acc.id: acc
        for acc in db.scalars(
            select(Account).where(Account.company_id == company, Account.id.in_(account_ids))
        )
    }
    hierarchies = {
        row.account_id: row
        for row in db.scalars(
            select(AccountHierarchy).where(
                AccountHierarchy.company_id == company,
                AccountHierarchy.account_id.in_(account_ids),
            )
        )
    }
    child_parents = set(
        db.scalars(
            select(AccountHierarchy.parent_id).where(
                AccountHierarchy.company_id == company,
                AccountHierarchy.parent_id.in_(account_ids),
            )
        )
    )
    normalized: list[dict] = []
    sides: set[str] = set()
    balance_count = 0
    for line in raw_lines:
        acc_id = str(line["account_id"]).strip()
        acc = accounts.get(acc_id)
        require(acc is not None, "journal_template_account", "حساب انتخاب‌شده در این شرکت یافت نشد.")
        require(acc.active, "inactive_account", f"حساب «{acc.name}» غیرفعال است.")
        hierarchy = hierarchies.get(acc_id)
        require(
            acc_id not in child_parents
            and (hierarchy is None or hierarchy.level not in ("group", "general")),
            "non_postable_account",
            f"حساب «{acc.name}» قابلیت ثبت سند ندارد.",
        )
        side = str(line.get("side") or "")
        require(side in ("debit", "credit"), "journal_template_side", "ماهیت ردیف باید بدهکار یا بستانکار باشد.")
        sides.add(side)
        mode = str(line.get("amount_mode") or "base")
        require(mode in AMOUNT_MODES, "journal_template_mode", "نوع محاسبه مبلغ ردیف معتبر نیست.")
        if mode == "balance":
            balance_count += 1
        rate_pct = "0"
        fixed_amount = "0"
        if mode == "percent_of_base":
            rate = _decimal(line.get("rate_pct", "0"), "invalid_rate", "درصد ردیف معتبر نیست.")
            require(Decimal(0) <= rate <= Decimal(100), "invalid_rate", "درصد ردیف باید بین ۰ تا ۱۰۰ باشد.")
            rate_pct = str(rate.normalize() if rate != 0 else "0")
        elif mode == "fixed":
            fixed = _decimal(line.get("fixed_amount", "0"), "invalid_amount", "مبلغ ثابت معتبر نیست.")
            require(fixed >= 0, "invalid_amount", "مبلغ ثابت نمی‌تواند منفی باشد.")
            fixed_amount = canonical_money(fixed)
        normalized.append(
            {
                "account_id": acc_id,
                "side": side,
                "amount_mode": mode,
                "rate_pct": rate_pct,
                "fixed_amount": fixed_amount,
                "description": str(line.get("description") or "").strip()[:500],
            }
        )
    require(sides == {"debit", "credit"}, "journal_template_sides", "الگو باید حداقل یک ردیف بدهکار و یک ردیف بستانکار داشته باشد.")
    require(balance_count <= 1, "journal_template_balance", "در هر الگو حداکثر یک ردیف ترازکننده مجاز است.")
    return normalized


def _serialize(row: JournalTemplate) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "active": row.active,
        "lines": row.lines or [],
        "version": row.version,
    }


def list_templates(db: Session, company: str, *, active_only: bool = False) -> dict:
    stmt = select(JournalTemplate).where(JournalTemplate.company_id == company)
    if active_only:
        stmt = stmt.where(JournalTemplate.active.is_(True))
    rows = list(db.scalars(stmt.order_by(JournalTemplate.name.asc())))
    return {"items": [_serialize(row) for row in rows]}


def create_template(db: Session, company: str, user: m.User, data: dict) -> dict:
    membership(db, company, user, "write", scope=("accounting", "create"))
    name = str(data.get("name") or "").strip()
    require(bool(name), "journal_template_name", "نام الگو را وارد کنید.")
    existing = db.scalar(
        select(JournalTemplate.id).where(JournalTemplate.company_id == company, JournalTemplate.name == name)
    )
    require(existing is None, "journal_template_duplicate_name", "الگویی با این نام قبلاً ثبت شده است.", 409)
    lines = _normalize_lines(db, company, data.get("lines") or [])
    row = JournalTemplate(
        company_id=company,
        name=name,
        description=str(data.get("description") or "").strip()[:500],
        active=bool(data.get("active", True)),
        lines=lines,
    )
    db.add(row)
    db.flush()
    audit(db, company, user.id, "accounting.journal_template_created", row.id, {"name": row.name})
    return _serialize(row)


def update_template(db: Session, company: str, user: m.User, template_id: str, data: dict) -> dict:
    membership(db, company, user, "write", scope=("accounting", "edit"))
    row = get_entity(db, JournalTemplate, company, template_id)
    check_version(row, data["expected_version"])
    row.version += 1
    if "name" in data and data["name"] is not None:
        name = str(data["name"]).strip()
        require(bool(name), "journal_template_name", "نام الگو را وارد کنید.")
        duplicate = db.scalar(
            select(JournalTemplate.id).where(
                JournalTemplate.company_id == company,
                JournalTemplate.name == name,
                JournalTemplate.id != row.id,
            )
        )
        require(duplicate is None, "journal_template_duplicate_name", "الگویی با این نام قبلاً ثبت شده است.", 409)
        row.name = name
    if "description" in data and data["description"] is not None:
        row.description = str(data["description"]).strip()[:500]
    if "active" in data and data["active"] is not None:
        row.active = bool(data["active"])
    if "lines" in data and data["lines"] is not None:
        row.lines = _normalize_lines(db, company, data["lines"])
    db.flush()
    audit(db, company, user.id, "accounting.journal_template_updated", row.id, {"name": row.name, "version": row.version})
    return _serialize(row)


def delete_template(db: Session, company: str, user: m.User, template_id: str) -> dict:
    membership(db, company, user, "write", scope=("accounting", "delete"))
    row = get_entity(db, JournalTemplate, company, template_id)
    name = row.name
    db.delete(row)
    db.flush()
    audit(db, company, user.id, "accounting.journal_template_deleted", template_id, {"name": name})
    return {"deleted": True, "id": template_id}


def build_lines_from_template(template: JournalTemplate, base_amount: Decimal, party_id: str) -> list[dict]:
    require(base_amount > 0, "operation_positive", "مبلغ پایه باید مثبت باشد.")
    computed: list[tuple[dict, Decimal]] = []
    balance_line: dict | None = None
    debit_total = Decimal(0)
    credit_total = Decimal(0)
    with localcontext() as ctx:
        ctx.prec = 60
        for line in template.lines:
            mode = line["amount_mode"]
            if mode == "balance":
                balance_line = line
                continue
            if mode == "base":
                amt = base_amount
            elif mode == "percent_of_base":
                amt = (base_amount * Decimal(line.get("rate_pct") or "0") / Decimal(100)).quantize(
                    Decimal("1"), rounding=ROUND_HALF_UP
                )
            else:
                amt = Decimal(canonical_money(line.get("fixed_amount") or "0"))
            if amt == 0:
                continue
            if line["side"] == "debit":
                debit_total += amt
            else:
                credit_total += amt
            computed.append((line, amt))
    if balance_line is not None:
        diff = credit_total - debit_total if balance_line["side"] == "debit" else debit_total - credit_total
        require(diff > 0, "journal_template_unbalanced", "ردیف ترازکننده با مبالغ سایر ردیف‌ها تراز نمی‌شود.")
        computed.append((balance_line, diff))
    entries = []
    for line, amt in computed:
        canonical = canonical_money(amt)
        entry = {
            "account_id": line["account_id"],
            "party_id": party_id,
            "debit": canonical if line["side"] == "debit" else "0",
            "credit": canonical if line["side"] == "credit" else "0",
        }
        if line.get("description"):
            entry["description"] = line["description"]
        entries.append(entry)
    return entries


def create_draft_from_template(
    db: Session, company: str, user: m.User, template_id: str, data: dict
) -> dict:
    membership(db, company, user, "write", scope=("accounting", "create"))
    template = get_entity(db, JournalTemplate, company, template_id)
    require(template.active, "journal_template_inactive", "این الگوی سند غیرفعال است.", 409)
    base_amount = Decimal(canonical_money(data["base_amount"]))
    party_id = str(data.get("party_id") or "").strip()
    lines = build_lines_from_template(template, base_amount, party_id)
    description = str(data.get("description") or "").strip() or template.description or template.name
    draft = save_draft(
        db,
        company,
        user,
        {
            "period_id": data["period_id"],
            "date": data["date"],
            "description": description[:500],
            "unit": data["unit"],
            "lines": lines,
        },
        scope=("accounting", "create"),
    )
    audit(
        db,
        company,
        user.id,
        "accounting.journal_template_draft_created",
        draft["id"],
        {"template_id": template.id, "template_name": template.name},
    )
    return {"draft": draft, "template_id": template.id}

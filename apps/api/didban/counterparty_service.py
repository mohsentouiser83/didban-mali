"""Counterparty master records, roles, identity validation, and employee profile synchronization."""

from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from . import models as m
from .commercial_models import CommercialCounterparty, CommercialCounterpartyRole
from .errors import DomainError, require
from .ingestion import DIGITS
from .money_type import canonical_money
from .numbering_service import allocate_number
from .security import membership
from .services import check_version, get_entity
from .workflow import audit, serialize_fact


def _normalize_roles(data: dict, fallback: str = "other") -> tuple[list[str], str]:
    valid_roles = {"supplier", "customer", "employee", "other"}
    raw_roles = data.get("roles")
    if raw_roles is not None:
        roles = []
        for r in raw_roles:
            require(r in valid_roles, "invalid_counterparty_type", "نقش طرف‌حساب معتبر نیست.")
            if r not in roles:
                roles.append(r)
        require(bool(roles), "invalid_counterparty_type", "حداقل یک نقش برای طرف‌حساب انتخاب کنید.")
    else:
        t = data.get("type") or fallback
        require(t in valid_roles, "invalid_counterparty_type", "نوع طرف‌حساب معتبر نیست.")
        roles = [t]
    primary_type = data.get("type") if data.get("type") in valid_roles else (roles[0] if len(roles) == 1 else "other")
    return roles, primary_type


def _sync_counterparty_roles(db: Session, company: str, cp: CommercialCounterparty, roles: list[str]) -> None:
    existing = list(
        db.scalars(
            select(CommercialCounterpartyRole).where(
                CommercialCounterpartyRole.company_id == company,
                CommercialCounterpartyRole.counterparty_id == cp.id,
            )
        )
    )
    existing_map = {row.role: row for row in existing}
    for role in list(existing_map):
        if role not in roles:
            db.delete(existing_map[role])
    for role in roles:
        if role not in existing_map:
            db.add(CommercialCounterpartyRole(company_id=company, counterparty_id=cp.id, role=role))
    db.flush()


def is_valid_iranian_national_id(code: str) -> bool:
    normalized = code.translate(DIGITS).strip()
    if not normalized.isascii() or not normalized.isdigit() or len(normalized) != 10:
        return False
    if len(set(normalized)) == 1:
        return False
    total = sum(int(normalized[i]) * (10 - i) for i in range(9))
    rem = total % 11
    check = rem if rem < 2 else 11 - rem
    return int(normalized[9]) == check


def _identity_values(data: dict, entity_kind: str, current: CommercialCounterparty | None = None) -> dict:
    stored_kind = "other" if entity_kind == "partnership" else entity_kind
    require(
        stored_kind in {"natural_person", "legal_entity", "other"},
        "invalid_entity_kind",
        "نوع شخصیت معتبر نیست.",
    )
    values = {
        field: (data[field] or "").translate(DIGITS).strip() or None
        for field in ("national_id", "economic_code", "postal_code")
        if field in data
    }
    prior_national = current.national_id if current else None
    national = values.get("national_id", prior_national)
    kind_changed = not current or current.entity_kind != stored_kind
    if national and (kind_changed or national != prior_national):
        length, label = {
            "natural_person": (10, "کد ملی"),
            "legal_entity": (11, "شناسه ملی"),
        }.get(entity_kind, (None, "شناسه/کد ملی"))
        require(
            entity_kind != "partnership",
            "invalid_national_id",
            "برای مشارکت، شناسه اقتصادی را ثبت کنید.",
        )
        require(
            national.isascii() and national.isdigit() and (len(national) == length if length else 8 <= len(national) <= 12),
            "invalid_national_id",
            f"{label} باید {length} رقم باشد." if length else "شناسه یا کد ملی باید ۸ تا ۱۲ رقم باشد.",
        )
        if entity_kind == "natural_person":
            require(
                is_valid_iranian_national_id(national),
                "invalid_national_id",
                "کد ملی واردشده معتبر نیست.",
            )
    prior_economic = current.economic_code if current else None
    economic = values.get("economic_code", prior_economic)
    if entity_kind == "partnership" or (stored_kind == "other" and prior_economic):
        require(bool(economic), "economic_code_required", "شناسه اقتصادی مشارکت را وارد کنید.")
    if economic and (economic != prior_economic or entity_kind == "partnership"):
        require(
            economic.isascii() and economic.isdigit() and 8 <= len(economic) <= 16,
            "invalid_economic_code",
            "شناسه اقتصادی باید ۸ تا ۱۶ رقم باشد.",
        )
    postal = values.get("postal_code")
    if postal and (not current or postal != current.postal_code):
        require(postal.isascii() and postal.isdigit() and len(postal) == 10, "invalid_postal_code", "کد پستی باید ۱۰ رقم باشد.")
    return {"entity_kind": stored_kind, **values}


def _serialize_counterparty(cp: CommercialCounterparty, emp: Any | None = None) -> dict:
    data = serialize_fact(cp)
    data["roles"] = list(cp.roles) if cp.roles else [cp.type]
    if emp is not None:
        data["personnel"] = {
            "employee_id": emp.id,
            "employee_code": emp.employee_code,
            "first_name": emp.first_name,
            "last_name": emp.last_name,
            "identity_type": emp.identity_type,
            "father_name": emp.father_name,
            "birth_date": emp.birth_date.isoformat() if emp.birth_date else None,
            "hire_date": emp.hire_date.isoformat() if emp.hire_date else None,
            "insurance_number": emp.insurance_number,
            "iban": emp.iban,
            "bank_name": emp.bank_name,
            "account_number": emp.account_number,
            "job_title": emp.job_title,
            "department": emp.department,
            "marital_status": emp.marital_status,
            "children_count": emp.children_count,
            "is_veteran_or_child": emp.is_veteran_or_child,
            "is_foreign_national": emp.is_foreign_national,
            "is_science_park_staff": emp.is_science_park_staff,
            "has_disability_charge": emp.has_disability_charge,
            "is_underdeveloped_region": emp.is_underdeveloped_region,
            "is_retired": emp.is_retired,
        }
    else:
        data["personnel"] = None
    return data


def _sync_counterparty_employee(
    db: Session,
    company: str,
    cp: CommercialCounterparty,
    roles: list[str],
    personnel: dict | None,
) -> Any | None:
    from .payroll_models import Employee

    emp = db.scalar(
        select(Employee).where(Employee.company_id == company, Employee.counterparty_id == cp.id)
    )
    if emp is None and cp.national_id:
        emp = db.scalar(
            select(Employee).where(Employee.company_id == company, Employee.national_id == cp.national_id)
        )
        if emp is not None and emp.counterparty_id is None:
            emp.counterparty_id = cp.id
    if "employee" not in roles and not personnel:
        return emp
    p = personnel or {}
    parts = cp.name.strip().split(" ", 1)
    first_name = (p.get("first_name") or parts[0] or cp.name).strip()
    last_name = (p.get("last_name") or (parts[1] if len(parts) > 1 else "-")).strip()
    if emp is None:
        emp_code = (p.get("employee_code") or "").strip() or cp.code
        if db.scalar(
            select(Employee.id).where(Employee.company_id == company, Employee.employee_code == emp_code)
        ) is not None:
            emp_code = f"{cp.code}-{cp.id[:4]}"
        emp = Employee(
            company_id=company,
            counterparty_id=cp.id,
            employee_code=emp_code,
            first_name=first_name,
            last_name=last_name,
            identity_type=p.get("identity_type") or "national_id",
            national_id=cp.national_id,
            phone=cp.phone,
            active=cp.active,
        )
        db.add(emp)
    else:
        emp.counterparty_id = cp.id
        if p.get("first_name"):
            emp.first_name = first_name
        if p.get("last_name"):
            emp.last_name = last_name
        if cp.national_id is not None:
            emp.national_id = cp.national_id
        if cp.phone is not None:
            emp.phone = cp.phone
        emp.active = cp.active
    for field in (
        "identity_type",
        "father_name",
        "birth_date",
        "hire_date",
        "insurance_number",
        "iban",
        "bank_name",
        "account_number",
        "job_title",
        "department",
        "marital_status",
        "children_count",
        "is_veteran_or_child",
        "is_foreign_national",
        "is_science_park_staff",
        "has_disability_charge",
        "is_underdeveloped_region",
        "is_retired",
    ):
        if field in p and p[field] is not None:
            setattr(emp, field, p[field])
    db.flush()
    return emp


def add_counterparty(db: Session, company: str, user: m.User, data: dict) -> dict:
    membership(db, company, user, "manage_accounts", scope=("commercial", "create"))
    roles, primary_type = _normalize_roles(data)
    identity = _identity_values(data, data.get("entity_kind") or "other")
    limit = canonical_money(data["credit_limit_irr"]) if data.get("credit_limit_irr") else None
    row = CommercialCounterparty(
        company_id=company,
        code=allocate_number(db, company, "counterparty", CommercialCounterparty, "code"),
        name=data["name"],
        type=primary_type,
        **identity,
        roles=roles,
        registration_number=data.get("registration_number"),
        email=data.get("email"),
        phone=data.get("phone"),
        address=data.get("address"),
        credit_limit_irr=limit,
        active=data.get("active", True),
    )
    db.add(row)
    db.flush()
    _sync_counterparty_roles(db, company, row, roles)
    emp = _sync_counterparty_employee(db, company, row, roles, data.get("personnel"))
    audit(db, company, user.id, "commercial.counterparty_created", row.id)
    return _serialize_counterparty(row, emp)


def update_counterparty(
    db: Session, company: str, user: m.User, counterparty_id: str, data: dict, version: int | None = None
) -> dict:
    membership(db, company, user, "manage_accounts", scope=("commercial", "edit"))
    cp = get_entity(db, CommercialCounterparty, company, counterparty_id)
    if version is not None:
        check_version(cp, version)
    identity = _identity_values(data, data.get("entity_kind") or cp.entity_kind, cp)
    if "roles" in data or "type" in data:
        roles, primary_type = _normalize_roles(data, fallback=cp.type)
        cp.type = primary_type
        cp.roles = roles
        _sync_counterparty_roles(db, company, cp, roles)
    if data.get("name") is not None:
        cp.name = data["name"]
    for field, value in identity.items():
        setattr(cp, field, value)
    for field in ("registration_number", "email", "phone", "address"):
        if field in data:
            setattr(cp, field, data[field])
    if "credit_limit_irr" in data:
        cp.credit_limit_irr = (
            canonical_money(data["credit_limit_irr"]) if data["credit_limit_irr"] is not None else None
        )
    if "active" in data and data["active"] is not None:
        cp.active = bool(data["active"])
    cp.version += 1
    db.flush()
    roles_now = list(cp.roles) if cp.roles else [cp.type]
    emp = _sync_counterparty_employee(db, company, cp, roles_now, data.get("personnel"))
    audit(db, company, user.id, "commercial.counterparty_updated", cp.id)
    return _serialize_counterparty(cp, emp)


def list_counterparties(
    db: Session,
    company: str,
    user: m.User,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
    active_only: bool = False,
    counterparty_type: str | None = None,
    entity_kind: str | None = None,
    name: str | None = None,
    code: str | None = None,
) -> dict:
    membership(db, company, user)
    stmt = select(CommercialCounterparty).where(CommercialCounterparty.company_id == company)
    if active_only:
        stmt = stmt.where(CommercialCounterparty.active.is_(True))
    if entity_kind and entity_kind != "all":
        stored_kind = "other" if entity_kind == "partnership" else entity_kind
        stmt = stmt.where(CommercialCounterparty.entity_kind == stored_kind)
    if counterparty_type and counterparty_type != "all":
        assigned = select(CommercialCounterpartyRole.counterparty_id).where(
            CommercialCounterpartyRole.company_id == company,
        )
        stmt = stmt.where(
            or_(
                CommercialCounterparty.id.in_(assigned.where(CommercialCounterpartyRole.role == counterparty_type)),
                and_(
                    CommercialCounterparty.type == counterparty_type,
                    CommercialCounterparty.id.not_in(assigned),
                ),
            )
        )
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(CommercialCounterparty.name.ilike(term), CommercialCounterparty.code.ilike(term))
        )
    for field, value in ((CommercialCounterparty.name, name), (CommercialCounterparty.code, code)):
        if value and (term := value.strip()):
            stmt = stmt.where(field.icontains(term, autoescape=True))
    total = len(list(db.scalars(stmt)))
    rows = list(db.scalars(stmt.order_by(CommercialCounterparty.code).offset(offset).limit(limit)))
    from .payroll_models import Employee

    cp_ids = [row.id for row in rows]
    emp_by_cp = (
        {
            emp.counterparty_id: emp
            for emp in db.scalars(
                select(Employee).where(Employee.company_id == company, Employee.counterparty_id.in_(cp_ids))
            )
            if emp.counterparty_id
        }
        if cp_ids
        else {}
    )
    return {
        "total": total,
        "items": [_serialize_counterparty(row, emp_by_cp.get(row.id)) for row in rows],
    }


def get_counterparty(db: Session, company: str, counterparty_id: str) -> dict:
    from .payroll_models import Employee

    cp = get_entity(db, CommercialCounterparty, company, counterparty_id)
    emp = db.scalar(
        select(Employee).where(Employee.company_id == company, Employee.counterparty_id == cp.id)
    )
    return _serialize_counterparty(cp, emp)


def resolve_counterparty(
    db: Session, company: str, party_id: str, *, require_active: bool = True
) -> CommercialCounterparty | None:
    if not party_id:
        return None
    by_id = db.scalar(
        select(CommercialCounterparty).where(
            CommercialCounterparty.company_id == company,
            CommercialCounterparty.id == party_id,
        )
    )
    by_code = db.scalar(
        select(CommercialCounterparty).where(
            CommercialCounterparty.company_id == company,
            CommercialCounterparty.code == party_id,
        )
    )
    if by_id and by_code and by_id.id != by_code.id:
        raise DomainError(
            "ambiguous_counterparty_reference",
            "شناسه طرف‌حساب مبهم است (تطابق هم‌زمان با کد و شناسه متفاوت).",
            409,
        )
    cp = by_id or by_code
    if cp and require_active:
        require(cp.active, "inactive_counterparty", "طرف‌حساب غیرفعال است.", 409)
    return cp


def resolve_counterparty_id(db: Session, company: str, party_ref: str | None) -> str | None:
    if not party_ref:
        return None
    cp = resolve_counterparty(db, company, party_ref, require_active=False)
    return cp.id if cp else party_ref


def counterparty_snapshot(cp: CommercialCounterparty | None, raw_ref: str = "") -> dict | None:
    if cp is None:
        return {"raw_party_id": raw_ref} if raw_ref else None
    return {
        "id": cp.id,
        "code": cp.code,
        "name": cp.name,
        "type": cp.type,
        "entity_kind": cp.entity_kind,
        "roles": list(cp.roles) if cp.roles else [cp.type],
        "national_id": cp.national_id,
        "economic_code": cp.economic_code,
        "phone": cp.phone,
        "address": cp.address,
        "version": cp.version,
    }

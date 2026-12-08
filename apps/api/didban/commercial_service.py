"""Commercial operations: counterparties, credit controls, proforma lifecycle and printing."""

import io
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
from typing import Any
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, aliased

from . import models as m
from .accounting_models import Account, Draft
from .accounting_service import capabilities, validate_lines
from .commercial_models import (
    CommercialAdditionTemplate,
    CommercialCounterparty,
    CommercialCounterpartyRole,
    CommercialDescriptionTemplate,
    CommercialDiscountTemplate,
    ProformaInvoice,
)
from .errors import DomainError, require
from .exports import (
    BRAND,
    FONT_BOLD,
    FONT_MEDIUM,
    FONT_REGULAR,
    INK,
    LINE,
    MUTED,
    SOFT,
    RTLText,
    _table,
    display_date,
    localized,
    register_fonts,
    shaped,
)
from .ingestion import DIGITS
from .inventory_models import InventoryItem
from .money_type import aggregate_money, canonical_money
from .native_invoice_models import NativeInvoice, NativeInvoiceSourceRevision
from .numbering_service import allocate_number
from .operation_models import OperationDraft
from .posting_models import NativeJournal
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


def sale_credit_amount(data: dict, amount: str) -> str:
    settlement_type = data.get("settlement_type", "on_account")
    if settlement_type == "cash":
        return "0"
    if settlement_type == "mixed":
        amount = data.get("on_account_amount")
        if amount is None:
            amount = data.get("amounts", {}).get("on_account_amount", "0")
    with localcontext() as context:
        context.prec = 60
        return canonical_money(Decimal(canonical_money(amount)) * (10 if data.get("unit") == "TOMAN" else 1))


def check_credit_limit(
    db: Session,
    company: str,
    user: m.User,
    party_id: str,
    additional_amount_irr: str,
    *,
    allow_override: bool = False,
    override_reason: str = "",
    audit_override: bool = True,
) -> None:
    cp = resolve_counterparty(db, company, party_id)
    if cp is None or cp.credit_limit_irr is None or Decimal(canonical_money(additional_amount_irr)) == 0:
        return

    # Calculate current unpaid exposure for this party from native invoices
    from .native_invoice_evidence import _today
    from .native_invoice_service import current as current_invoices

    today = _today(db, company)
    invoices_data = current_invoices(db, company, user, as_of=today, direction="sale")
    party_identifiers = (cp.code, cp.id)
    previous_reversal = aliased(NativeJournal)
    unlinked = db.scalars(
        select(OperationDraft)
        .join(NativeJournal, (NativeJournal.company_id == company) & (NativeJournal.draft_id == OperationDraft.draft_id))
        .where(
            OperationDraft.company_id == company,
            OperationDraft.kind.in_(("sale_goods", "sale_service")),
            OperationDraft.payload["party_id"].as_string().in_(party_identifiers),
            NativeJournal.date <= today,
            ~select(NativeInvoice.id).where(
                NativeInvoice.company_id == company, NativeInvoice.operation_id == OperationDraft.id
            ).exists(),
            ~select(NativeInvoiceSourceRevision.id).where(
                NativeInvoiceSourceRevision.company_id == company,
                NativeInvoiceSourceRevision.journal_id == NativeJournal.id,
                NativeInvoiceSourceRevision.effective_date <= today,
            ).exists(),
            ~select(previous_reversal.id).where(
                previous_reversal.company_id == company,
                previous_reversal.reversal_of == NativeJournal.id,
                previous_reversal.date <= today,
            ).exists(),
        )
    )
    with localcontext() as context:
        context.prec = 60
        current_exposure = sum(
            (Decimal(inv["remaining"] if inv["remaining"] is not None else inv["amount"])
             for inv in invoices_data.get("items", [])
             if inv.get("party_id") in party_identifiers and inv.get("reason") != "native_invoice_source_reversed"),
            Decimal(0),
        )
        current_exposure += sum(
            (Decimal(sale_credit_amount(origin.payload, origin.payload["amounts"]["amount"])) for origin in unlinked),
            Decimal(0),
        )
        projected = current_exposure + Decimal(canonical_money(additional_amount_irr))
        max_allowed = Decimal(cp.credit_limit_irr)

    if projected > max_allowed:
        if allow_override and bool(override_reason.strip()) and capabilities(db, company, user)["can_post"]:
            if audit_override:
                audit(
                    db,
                    company,
                    user.id,
                    "commercial.credit_limit_overridden",
                    cp.id,
                    {
                        "credit_limit_irr": cp.credit_limit_irr,
                        "current_exposure_irr": str(current_exposure),
                        "projected_exposure_irr": str(projected),
                        "override_reason": override_reason,
                    },
                )
            return
        raise DomainError(
            "credit_limit_exceeded",
            f"مجموع مطالبات از سقف اعتباری مشتری ({aggregate_money(max_allowed)} ریال) بیشتر می‌شود.",
            409,
        )


def validate_posting_credit(db: Session, company: str, user: m.User, drafts: list[Draft]) -> None:
    draft_ids = [draft.id for draft in drafts]
    sales = {
        sale.draft_id: sale
        for sale in db.scalars(
            select(OperationDraft).where(
                OperationDraft.company_id == company,
                OperationDraft.draft_id.in_(draft_ids),
                OperationDraft.kind.in_(("sale_goods", "sale_service", "commercial_sale")),
            )
        )
    }
    batch_amounts: dict[str, Decimal] = {}
    with localcontext() as context:
        context.prec = 60
        for draft in drafts:
            sale = sales.get(draft.id)
            if not sale:
                continue
            payload = sale.payload
            party_id = payload.get("party_id")
            if not party_id:
                # Earlier operation records may lack the structured party and amounts.
                line_parties = {line["party_id"] for line in draft.lines if line.get("party_id")}
                for line_party in line_parties:
                    registered = resolve_counterparty(db, company, line_party)
                    require(
                        registered is None or registered.credit_limit_irr is None,
                        "sale_credit_evidence_missing",
                        "برای کنترل سقف اعتبار، پیش‌نویس فروش را از عملیات فروش دوباره تهیه کنید.",
                        409,
                    )
                continue
            party = resolve_counterparty(db, company, party_id)
            if party is None or party.credit_limit_irr is None:
                continue
            require(
                payload.get("amounts", {}).get("amount") is not None and payload.get("unit"),
                "sale_credit_evidence_missing",
                "برای کنترل سقف اعتبار، پیش‌نویس فروش را از عملیات فروش دوباره تهیه کنید.",
                409,
            )
            if sale.kind == "sale_service":
                from .operation_service import build

                expected = validate_lines(db, company, {"unit": payload["unit"], "lines": build(payload)})
                require(draft.lines == expected, "sale_draft_changed", "محتوای سند با عملیات فروش یکسان نیست.", 409)
            addition = Decimal(
                payload["amounts"].get("on_account_amount_irr")
                if sale.kind == "commercial_sale"
                else sale_credit_amount(
                    payload,
                    str(
                        Decimal(payload["amounts"]["amount"])
                        + Decimal(payload["amounts"].get("vat_amount") or 0)
                    ),
                )
            )
            if not addition:
                continue
            total = batch_amounts.get(party.id, Decimal(0)) + addition
            override_reason = payload.get("credit_override_reason", "")
            check_credit_limit(
                db, company, user, party.id, aggregate_money(total),
                allow_override=bool(override_reason), override_reason=override_reason, audit_override=False,
            )
            batch_amounts[party.id] = total


def _process_lines(
    lines_in: list[dict], currency: str, invoice_discount: str | int | Decimal = 0
) -> tuple[list[dict], str, str, str]:
    factor = 10 if currency == "TOMAN" else 1
    subtotal = Decimal(0)
    processed = []
    with localcontext() as context:
        context.prec = 60
        for idx, line in enumerate(lines_in):
            qty = line["quantity"]
            price = Decimal(canonical_money(line["unit_price"]))
            discount = Decimal(canonical_money(line.get("discount", 0)))
            require(price > 0, "invalid_proforma_price", "قیمت واحد باید مثبت باشد.", 422)
            require(discount >= 0, "invalid_proforma_discount", "تخفیف نمی‌تواند منفی باشد.", 422)
            line_total = (price * qty) - discount
            require(line_total >= 0, "negative_line_total", "مبلغ ردیف نمی‌تواند منفی باشد.", 422)
            unit_price_irr = price * factor
            line_total_irr = line_total * factor
            subtotal += line_total
            processed.append(
                {
                    "line_id": str(idx + 1),
                    "line_kind": line.get("line_kind") or ("goods" if line.get("item_id") else "goods"),
                    "unit": line.get("unit"),
                    "item_id": line.get("item_id"),
                    "warehouse_id": line.get("warehouse_id"),
                    "description": (line.get("description") or "").strip(),
                    "quantity": qty,
                    "unit_price": canonical_money(price),
                    "unit_price_irr": canonical_money(unit_price_irr),
                    "discount": canonical_money(discount),
                    "vat_rate_pct": str(line.get("vat_rate_pct", 0)),
                    "total": canonical_money(line_total),
                    "total_irr": canonical_money(line_total_irr),
                }
            )
        inv_disc = Decimal(canonical_money(invoice_discount or 0))
        require(inv_disc >= 0, "invalid_proforma_discount", "تخفیف کل نمی‌تواند منفی باشد.", 422)
        require(inv_disc <= subtotal, "invoice_discount_exceeds_total", "تخفیف کل از جمع پیش‌فاکتور بیشتر است.", 422)
        total = subtotal - inv_disc
        total_irr = total * factor
    return processed, canonical_money(total), canonical_money(total_irr), canonical_money(inv_disc)


def _validate_proforma(db: Session, company: str, data: dict) -> None:
    require(data.get("direction", "sale") == "sale", "proforma_sale_only", "صدور پیش‌فاکتور فقط برای فروش است.", 422)
    expiry = data.get("expiry_date")
    require(not expiry or expiry >= data["date"], "invalid_proforma_expiry", "اعتبار پیش‌فاکتور نباید قبل از تاریخ صدور باشد.", 422)
    require(
        resolve_counterparty(db, company, data["party_id"]) is not None,
        "proforma_counterparty_required",
        "طرف‌حساب معتبر را انتخاب کنید.",
        422,
    )

    item_ids = {line["item_id"] for line in data.get("lines", []) if line.get("item_id")}
    if item_ids:
        active_items = set(db.scalars(
            select(InventoryItem.id).where(
                InventoryItem.company_id == company, InventoryItem.id.in_(item_ids), InventoryItem.active.is_(True)
            )
        ))
        require(active_items == item_ids, "invalid_proforma_item", "کالای معتبر و فعال را انتخاب کنید.", 422)


def create_proforma(db: Session, company: str, user: m.User, data: dict) -> dict:
    membership(db, company, user, "write", scope=("commercial", "create"))
    _validate_proforma(db, company, data)
    currency = data.get("currency", "IRR")
    lines, total, total_irr, inv_disc = _process_lines(data["lines"], currency, data.get("invoice_discount", 0))
    additions_list, additions_total_irr = compute_additions(
        db,
        company,
        data.get("additions") or [],
        base_amount_irr=Decimal(total_irr),
        currency=currency,
        direction="sale",
    )
    factor = Decimal(10) if currency == "TOMAN" else Decimal(1)
    final_total_irr = Decimal(total_irr) + additions_total_irr
    final_total = Decimal(total) + (additions_total_irr / factor)
    row = ProformaInvoice(
        company_id=company,
        number=allocate_number(db, company, "proforma_invoice", ProformaInvoice, "number"),
        direction="sale",
        date=data["date"],
        expiry_date=data.get("expiry_date"),
        party_id=data["party_id"],
        currency=currency,
        lines=lines,
        total_amount=canonical_money(final_total),
        total_amount_irr=canonical_money(final_total_irr),
        invoice_discount=inv_disc,
        additions_total_irr=canonical_money(additions_total_irr),
        additions=additions_list,
        terms=data.get("terms"),
        status="issued",
        actor_id=user.id,
    )
    db.add(row)
    db.flush()
    audit(db, company, user.id, "commercial.proforma_created", row.id)
    return _serialize_proforma(db, company, row)


def update_proforma(
    db: Session, company: str, user: m.User, proforma_id: str, data: dict, version: int | None = None
) -> dict:
    membership(db, company, user, "write", scope=("commercial", "edit"))
    pf = get_entity(db, ProformaInvoice, company, proforma_id)
    if version is not None:
        check_version(pf, version)
    require(pf.status in ("draft", "issued"), "proforma_not_editable", "پیش‌فاکتور قابل ویرایش نیست.", 409)
    require(pf.direction == "sale", "proforma_sale_only", "پیش‌فاکتور خرید فقط قابل مشاهده است.", 409)
    _validate_proforma(
        db,
        company,
        {"direction": pf.direction, "date": pf.date, "expiry_date": pf.expiry_date, "party_id": pf.party_id} | data,
    )
    inv_disc_in = data.get("invoice_discount", pf.invoice_discount)
    if "lines" in data or "invoice_discount" in data or "additions" in data:
        lines, total, total_irr, inv_disc = _process_lines(data.get("lines", pf.lines), pf.currency, inv_disc_in)
        additions_in = data["additions"] if "additions" in data else [
            {
                "template_id": item.get("template_id"),
                "title": item.get("title", ""),
                "calc_type": item.get("calc_type", "fixed"),
                "rate_pct": item.get("rate_pct", "0"),
                "amount": (
                    str(int(Decimal(item.get("amount_irr", "0")) // Decimal(10)))
                    if pf.currency == "TOMAN"
                    else item.get("amount_irr", "0")
                ),
                "account_id": item.get("account_id"),
            }
            for item in (pf.additions or [])
        ]
        additions_list, additions_total_irr = compute_additions(
            db,
            company,
            additions_in,
            base_amount_irr=Decimal(total_irr),
            currency=pf.currency,
            direction="sale",
        )
        factor = Decimal(10) if pf.currency == "TOMAN" else Decimal(1)
        final_total_irr = Decimal(total_irr) + additions_total_irr
        final_total = Decimal(total) + (additions_total_irr / factor)
        pf.lines = lines
        pf.total_amount = canonical_money(final_total)
        pf.total_amount_irr = canonical_money(final_total_irr)
        pf.invoice_discount = inv_disc
        pf.additions_total_irr = canonical_money(additions_total_irr)
        pf.additions = additions_list
    if "date" in data:
        pf.date = data["date"]
    if "expiry_date" in data:
        pf.expiry_date = data["expiry_date"]
    if "party_id" in data:
        pf.party_id = data["party_id"]
    if "terms" in data:
        pf.terms = data["terms"]
    pf.version += 1
    db.flush()
    audit(db, company, user.id, "commercial.proforma_updated", pf.id)
    return serialize_fact(pf)


def cancel_proforma(
    db: Session, company: str, user: m.User, proforma_id: str, reason: str, version: int | None = None
) -> dict:
    membership(db, company, user, "write", scope=("commercial", "delete"))
    pf = get_entity(db, ProformaInvoice, company, proforma_id)
    if version is not None:
        check_version(pf, version)
    require(pf.status in ("draft", "issued"), "proforma_not_cancellable", "پیش‌فاکتور قابل لغو نیست.", 409)
    pf.status = "cancelled"
    pf.version += 1
    db.flush()
    audit(db, company, user.id, "commercial.proforma_cancelled", pf.id, {"reason": reason})
    return serialize_fact(pf)


def delete_proforma(
    db: Session, company: str, user: m.User, proforma_id: str, version: int | None = None
) -> dict:
    from .commercial_doc_models import CommercialDocument

    membership(db, company, user, "write", scope=("commercial", "delete"))
    pf = get_entity(db, ProformaInvoice, company, proforma_id)
    if version is not None:
        check_version(pf, version)
    deletable_statuses = ("draft", "issued", "expired", "cancelled")
    has_linked_doc = (
        db.scalar(
            select(CommercialDocument.id).where(
                CommercialDocument.company_id == company,
                CommercialDocument.proforma_id == pf.id,
            )
        )
        is not None
    )
    require(
        pf.status in deletable_statuses and not pf.converted_operation_id and not has_linked_doc,
        "proforma_not_deletable",
        "پیش‌فاکتور تبدیل‌شده یا در انتظار ثبت سند قابل حذف نیست.",
        409,
    )
    audit(
        db,
        company,
        user.id,
        "commercial.proforma_deleted",
        pf.id,
        {"number": pf.number, "status": pf.status},
    )
    db.delete(pf)
    db.flush()
    return {"deleted": True, "id": pf.id}


def _serialize_proforma(db: Session, company: str, pf: ProformaInvoice) -> dict:
    from .commercial_doc_models import CommercialDocument

    data = serialize_fact(pf)
    cp = resolve_counterparty(db, company, pf.party_id, require_active=False)
    data["party_name"] = cp.name if cp else None
    data["party_code"] = cp.code if cp else None
    converted_draft_id = None
    converted_document_id = None
    converted_document_number = None
    converted_document_status = None
    if pf.converted_operation_id:
        op = db.get(OperationDraft, pf.converted_operation_id)
        if op and op.company_id == company:
            converted_draft_id = op.draft_id
        doc = db.scalar(
            select(CommercialDocument).where(
                CommercialDocument.company_id == company,
                or_(
                    CommercialDocument.proforma_id == pf.id,
                    CommercialDocument.operation_id == pf.converted_operation_id,
                ),
            )
        )
        if doc:
            converted_document_id = doc.id
            converted_document_number = doc.number
            converted_document_status = doc.status
            if not converted_draft_id:
                converted_draft_id = doc.draft_id
    data["converted_draft_id"] = converted_draft_id
    data["converted_document_id"] = converted_document_id
    data["converted_document_number"] = converted_document_number
    data["converted_document_status"] = converted_document_status
    return data


def get_proforma(db: Session, company: str, proforma_id: str) -> dict:
    pf = get_entity(db, ProformaInvoice, company, proforma_id)
    return _serialize_proforma(db, company, pf)


def list_proformas(db: Session, company: str, user: m.User, limit: int = 50, offset: int = 0) -> dict:
    membership(db, company, user)
    stmt = select(ProformaInvoice).where(ProformaInvoice.company_id == company)
    total = len(list(db.scalars(stmt)))
    rows = list(
        db.scalars(
            stmt.order_by(ProformaInvoice.date.desc(), ProformaInvoice.id.desc()).offset(offset).limit(limit)
        )
    )
    return {
        "total": total,
        "items": [_serialize_proforma(db, company, row) for row in rows],
    }


def convert_proforma(
    db: Session,
    company: str,
    user: m.User,
    proforma_id: str,
    expected_version: int,
    data: dict,
) -> dict:
    pf = get_entity(db, ProformaInvoice, company, proforma_id)
    check_version(pf, expected_version)
    require(
        pf.status == "issued", "proforma_not_convertible", "فقط پیش‌فاکتورهای صادرشده قابل تبدیل هستند.", 409
    )
    require(
        pf.converted_operation_id is None,
        "proforma_already_converted",
        "این پیش‌فاکتور قبلاً تبدیل شده است.",
        409,
    )

    today = datetime.now(ZoneInfo(db.get(m.Company, company).timezone)).date()
    if pf.expiry_date and pf.expiry_date < today:
        raise DomainError("proforma_expired", "مهلت اعتبار این پیش‌فاکتور منقضی شده است.", 409)

    settlement_type = data.get("settlement_type", "on_account")
    require(
        settlement_type in ("on_account", "cash", "mixed"),
        "invalid_settlement_type",
        "نوع تسویه باید on_account، cash یا mixed باشد.",
    )

    require(pf.direction == "sale", "proforma_sale_only", "پیش‌فاکتور خرید قابل تبدیل نیست.", 409)
    _validate_proforma(
        db, company, {"direction": pf.direction, "party_id": pf.party_id, "date": pf.date, "expiry_date": pf.expiry_date}
    )

    from .commercial_doc_service import create_commercial_document_draft

    doc_lines = []
    for idx, line in enumerate(pf.lines):
        l_kind = line.get("line_kind") or ("goods" if line.get("item_id") else "service")
        if l_kind == "goods":
            require(line.get("item_id"), "item_required", "شناسه کالا در پیش‌فاکتور موجود نیست.", 422)
        desc = (line.get("description") or "").strip() or f"ردیف {idx + 1} پیش‌فاکتور {pf.number}"
        doc_lines.append(
            {
                "line_kind": l_kind,
                "item_id": line.get("item_id"),
                "warehouse_id": line.get("warehouse_id"),
                "description": desc,
                "unit": line.get("unit"),
                "quantity": line["quantity"],
                "unit_price": line["unit_price"],
                "line_discount": line.get("discount", "0"),
                "vat_rate_pct": line.get("vat_rate_pct", "0"),
            }
        )

    doc_additions = data.get("additions")
    if doc_additions is None:
        factor = Decimal(10) if pf.currency == "TOMAN" else Decimal(1)
        doc_additions = [
            {
                "template_id": item.get("template_id"),
                "title": item.get("title", ""),
                "calc_type": item.get("calc_type", "fixed"),
                "rate_pct": item.get("rate_pct", "0"),
                "amount": (
                    str(int(Decimal(item.get("amount_irr", "0")) // factor))
                    if factor > 1
                    else item.get("amount_irr", "0")
                ),
                "account_id": item.get("account_id"),
            }
            for item in (pf.additions or [])
        ]

    doc_payload = {
        "direction": "sale",
        "period_id": data["period_id"],
        "issue_date": data.get("issue_date") or data.get("date") or today,
        "party_id": pf.party_id,
        "warehouse_id": data.get("warehouse_id"),
        "currency": pf.currency,
        "invoice_discount": data.get("invoice_discount") if data.get("invoice_discount") is not None else pf.invoice_discount,
        "additions": doc_additions,
        "lines": doc_lines,
        "description": f"تبدیل پیش‌فاکتور {pf.number}",
        "source_reference": data.get("source_reference") or f"proforma:{pf.id}",
        "settlement_type": settlement_type,
        "cash_amount": data.get("cash_amount"),
        "cheque_amount": data.get("cheque_amount"),
        "on_account_amount": data.get("on_account_amount"),
        "counterparty_account_id": data.get("counterparty_account_id"),
        "revenue_account_id": data.get("revenue_account_id"),
        "service_revenue_account_id": data.get("service_revenue_account_id"),
        "discount_account_id": data.get("discount_account_id"),
        "cost_account_id": data.get("cost_account_id"),
        "cash_account_id": data.get("cash_account_id"),
        "cheque_account_id": data.get("cheque_account_id"),
        "cheque_number": data.get("cheque_number"),
        "cheque_due_date": data.get("cheque_due_date"),
        "cheque_sayad_id": data.get("cheque_sayad_id"),
        "cheque_bank_name": data.get("cheque_bank_name"),
        "cheque_branch_name": data.get("cheque_branch_name"),
        "cheque_issuer_name": data.get("cheque_issuer_name"),
        "cheque_chequebook_id": data.get("cheque_chequebook_id"),
    }
    res = create_commercial_document_draft(
        db,
        company,
        user,
        doc_payload,
        proforma=pf,
        allow_credit_override=data.get("allow_credit_override", False),
        credit_override_reason=data.get("credit_override_reason", ""),
    )

    pf.status = "conversion_pending"
    pf.converted_operation_id = res["operation_id"]
    pf.version += 1
    db.flush()
    audit(
        db,
        company,
        user.id,
        "commercial.proforma_converted",
        pf.id,
        {"operation_id": res["operation_id"], "proforma_number": pf.number, "document_id": res["document"]["id"]},
    )
    return {
        "proforma_id": pf.id,
        "proforma_status": pf.status,
        "operation_id": res["operation_id"],
        "document": res["document"],
        "draft": res["draft"],
        "financial_effect": False,
    }


_PROFORMA_STATUS_LABELS = {
    "draft": "پیش‌نویس",
    "issued": "صادرشده",
    "conversion_pending": "در انتظار ثبت سند",
    "converted": "تبدیل‌شده",
    "expired": "منقضی",
    "cancelled": "لغوشده",
}
_CURRENCY_LABELS = {"IRR": "ریال", "TOMAN": "تومان"}
_CANVAS_BG = colors.HexColor("#F6F7FC")
_ZEBRA_BG = colors.HexColor("#FAFBFD")


class _DidbanBrandLockup(Flowable):
    """Draw the Didban Mali rounded-square chart icon next to its Persian brand title."""

    def __init__(self, width: float = 115, height: float = 26):
        super().__init__()
        self.width = width
        self.height = height

    def draw(self) -> None:
        c = self.canv
        c.saveState()
        badge = 22
        y0 = (self.height - badge) / 2
        c.setFillColor(BRAND)
        c.roundRect(0, y0, badge, badge, 5, stroke=0, fill=1)

        # Upward chart line matching ChartLineUpIcon in the web shell
        c.setStrokeColor(colors.white)
        c.setLineWidth(1.6)
        c.setLineCap(1)
        c.setLineJoin(1)
        p = c.beginPath()
        p.moveTo(5.0, y0 + 6.5)
        p.lineTo(9.5, y0 + 11.0)
        p.lineTo(12.8, y0 + 8.5)
        p.lineTo(17.2, y0 + 14.8)
        c.drawPath(p, stroke=1, fill=0)

        arrow = c.beginPath()
        arrow.moveTo(14.0, y0 + 14.8)
        arrow.lineTo(17.2, y0 + 14.8)
        arrow.lineTo(17.2, y0 + 11.6)
        c.drawPath(arrow, stroke=1, fill=0)

        c.setFillColor(INK)
        c.setFont(FONT_MEDIUM, 10.5)
        c.drawString(badge + 7, y0 + 7.2, shaped("دیدبان مالی"))
        c.restoreState()


def pdf_commercial_document(document: dict, *, company_name: str, doc_type: str = "پیش‌فاکتور فروش") -> bytes:
    register_fonts()
    output = io.BytesIO()
    doc = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"{doc_type} {document.get('number', '')}",
        lang="fa-IR",
    )
    width = doc.width
    currency_code = str(document.get("currency", "IRR"))
    currency_label = _CURRENCY_LABELS.get(currency_code, currency_code)

    # Top brand header (software logo on the left, company & document type on the right)
    title_stack = Table(
        [
            [RTLText(company_name, 14, FONT_MEDIUM, color=INK)],
            [RTLText(doc_type, 10.5, FONT_MEDIUM, color=BRAND)],
        ],
        colWidths=[width - 44 * mm],
    )
    title_stack.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    header_table = Table(
        [[_DidbanBrandLockup(), title_stack]],
        colWidths=[44 * mm, width - 44 * mm],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (0, 0), "LEFT"),
                ("LINEBELOW", (0, 0), (-1, -1), 1.2, BRAND),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )

    party_name = document.get("party_name")
    party_code = document.get("party_code") or document.get("party_id") or "-"
    party_display = f"{party_name} ({party_code})" if party_name else str(party_code)
    status_label = _PROFORMA_STATUS_LABELS.get(str(document.get("status", "")), str(document.get("status", "—")))
    expiry_display = display_date(document.get("expiry_date")) if document.get("expiry_date") else "—"

    meta_rows = [
        [
            RTLText(f"شماره: {localized(document.get('number', '-'))}", 9.5, FONT_MEDIUM),
            RTLText(f"طرف حساب: {party_display}", 9.5, FONT_MEDIUM),
        ],
        [
            RTLText(f"تاریخ صدور: {display_date(document.get('date'))}", 9, color=INK),
            RTLText(f"وضعیت: {status_label}", 9, color=INK),
        ],
        [
            RTLText(f"اعتبار تا: {expiry_display}", 9, color=MUTED),
            RTLText(f"واحد مبالغ: {currency_label}", 9, color=MUTED),
        ],
    ]
    meta_table = Table(meta_rows, colWidths=[width * 0.44, width * 0.56])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), _CANVAS_BG),
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )

    story: list[Any] = [
        header_table,
        Spacer(1, 5 * mm),
        meta_table,
        Spacer(1, 5 * mm),
    ]

    headers = [
        RTLText("جمع ردیف", 9, FONT_MEDIUM, color=INK),
        RTLText("تخفیف", 9, FONT_MEDIUM, color=INK),
        RTLText("قیمت واحد", 9, FONT_MEDIUM, color=INK),
        RTLText("تعداد", 9, FONT_MEDIUM, color=INK),
        RTLText("شرح کالا / خدمات", 9, FONT_MEDIUM, color=INK),
        RTLText("ردیف", 9, FONT_MEDIUM, color=INK),
    ]
    rows = [headers]
    line_subtotal = Decimal(0)
    for idx, line in enumerate(document.get("lines", [])):
        line_total = Decimal(str(line.get("total", 0) or 0))
        line_subtotal += line_total
        desc = (line.get("description") or "").strip() or "—"
        rows.append(
            [
                RTLText(localized(line_total, amount=True), 8.5, FONT_MEDIUM),
                RTLText(localized(line.get("discount", 0), amount=True), 8.5, color=MUTED),
                RTLText(localized(line.get("unit_price", 0), amount=True), 8.5),
                RTLText(localized(line.get("quantity", 0)), 8.5),
                RTLText(desc, 8.5),
                RTLText(localized(idx + 1), 8.5, color=MUTED),
            ]
        )

    col_widths = [width * 0.20, width * 0.14, width * 0.18, width * 0.10, width * 0.29, width * 0.09]
    items_table = Table(rows, colWidths=col_widths, repeatRows=1, hAlign="RIGHT")
    items_style = [
        ("BACKGROUND", (0, 0), (-1, 0), SOFT),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("LINEBELOW", (0, 0), (-1, 0), 0.9, BRAND),
        ("LINEBELOW", (0, 1), (-1, -2), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]
    for r_idx in range(2, len(rows), 2):
        items_style.append(("BACKGROUND", (0, r_idx), (-1, r_idx), _ZEBRA_BG))
    items_table.setStyle(TableStyle(items_style))
    story.append(items_table)
    story.append(Spacer(1, 5 * mm))

    inv_discount = Decimal(str(document.get("invoice_discount", 0) or 0))
    total_rows = [
        [
            RTLText(f"{localized(line_subtotal, amount=True)} {currency_label}", 9, FONT_MEDIUM),
            RTLText("جمع ردیف‌ها", 9, color=MUTED),
        ]
    ]
    if inv_discount > 0:
        total_rows.append(
            [
                RTLText(f"{localized(inv_discount, amount=True)} {currency_label}", 9, FONT_MEDIUM),
                RTLText("تخفیف کل پیش‌فاکتور", 9, color=MUTED),
            ]
        )
    additions_total_irr = Decimal(str(document.get("additions_total_irr") or 0))
    if additions_total_irr > 0:
        add_display = additions_total_irr / (Decimal(10) if currency == "TOMAN" else Decimal(1))
        total_rows.append(
            [
                RTLText(f"{localized(add_display, amount=True)} {currency_label}", 9, FONT_MEDIUM),
                RTLText("جمع اضافات", 9, color=MUTED),
            ]
        )
    total_rows.append(
        [
            RTLText(f"{localized(document.get('total_amount', 0), amount=True)} {currency_label}", 10.5, FONT_MEDIUM, color=BRAND),
            RTLText("مبلغ کل", 10.5, FONT_MEDIUM, color=INK),
        ]
    )
    totals_table = Table(total_rows, colWidths=[width * 0.30, width * 0.22], hAlign="LEFT")
    totals_table.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                ("LINEABOVE", (0, -1), (-1, -1), 0.8, BRAND),
                ("BACKGROUND", (0, -1), (-1, -1), SOFT),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(totals_table)

    if document.get("terms"):
        story.append(Spacer(1, 5 * mm))
        terms_table = Table(
            [
                [RTLText("شرایط و توضیحات", 9, FONT_MEDIUM, color=INK)],
                [RTLText(document["terms"], 8.5, color=MUTED)],
            ],
            colWidths=[width],
        )
        terms_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), _CANVAS_BG),
                    ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                    ("LEFTPADDING", (0, 0), (-1, -1), 10),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(terms_table)

    doc.build(story)
    return output.getvalue()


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
    except (InvalidOperation, ValueError):
        raise DomainError("invalid_percentage", "درصد باید عدد معتبر باشد.", 422)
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

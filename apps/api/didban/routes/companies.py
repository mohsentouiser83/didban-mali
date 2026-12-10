"""Companies HTTP routes."""

from uuid import uuid4

from fastapi import APIRouter, Request
from sqlalchemy import select

from .. import models as m
from .. import schemas as s
from .. import services as service
from ..db import engine
from ..errors import require
from ..http import C, P, access, expected, installation_mutate, mutate
from ..workflow import (
    audit,
    serialize_fact,
)

router = APIRouter()


def _logo_value(raw: str) -> str | None:
    """Validate an uploaded data URL and store it as a normalized PNG data URL."""
    import base64
    import binascii

    from ..export_branding import LogoError, normalize_logo

    value = raw.strip()
    if not value or value == "remove":
        return None
    require(value.startswith("data:image/") and ";base64," in value, "invalid_logo_format", "قالب لوگو معتبر نیست.", 400)
    try:
        data = base64.b64decode(value.split(";base64,", 1)[1], validate=True)
    except (binascii.Error, ValueError):
        require(False, "invalid_logo_format", "قالب لوگو معتبر نیست.", 400)
    try:
        png = normalize_logo(data)
    except LogoError as exc:
        require(False, "invalid_logo", str(exc), 400)
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def _apply_identity(company, data: s.CompanyInput) -> dict:
    """Apply optional letterhead fields; omitted fields keep stored values."""
    changes: dict = {}
    if data.national_id is not None:
        company.national_id = data.national_id or None
        changes["national_id"] = company.national_id
    if data.economic_code is not None:
        company.economic_code = data.economic_code or None
        changes["economic_code"] = company.economic_code
    if data.logo is not None:
        company.logo = _logo_value(data.logo)
        changes["logo"] = "set" if company.logo else "removed"
    return changes


@router.get(P + "/companies")
def companies(request: Request):
    with access(request) as (db, user, _member):
        rows = db.execute(
            select(m.Company, m.Membership)
            .join(m.Membership, m.Membership.company_id == m.Company.id)
            .where(m.Membership.user_id == user.id, m.Membership.active.is_(True))
            .order_by(m.Company.created_at)
        ).all()
        return {
            "items": [
                serialize_fact(c)
                | {
                    "role": member.role,
                    "approve_financial_report": member.approve_financial_report,
                    "module_access": member.module_access,
                }
                for c, member in rows
            ]
        }


@router.post(P + "/companies", status_code=201)
def create_company(data: s.CompanyInput, request: Request):
    # A company ID is reserved before opening the tenant transaction.
    company_id = str(uuid4())

    def apply(db, user):
        if engine.dialect.name == "postgresql":
            from sqlalchemy import text

            db.execute(
                text("SELECT set_config('didban.company_id', :company, true)"), {"company": company_id}
            )
        company = m.Company(
            id=company_id,
            name=data.name,
            business_mode=data.business_mode,
            allow_negative_inventory=data.allow_negative_inventory,
        )
        _apply_identity(company, data)
        db.add(company)
        db.flush()
        db.add(
            m.Membership(company_id=company.id, user_id=user.id, role="owner", approve_financial_report=False)
        )
        from ..payroll_rate_seed import seed_company_payroll_rates

        seed_company_payroll_rates(db, company.id, user.id)
        audit(db, company.id, user.id, "company.created", company.id)
        return serialize_fact(company) | {"role": "owner", "approve_financial_report": False}

    return installation_mutate(request, data.model_dump(), apply)


@router.get(C)
def company_detail(company_id: str, request: Request):
    with access(request, company_id) as (db, _user, member):
        return serialize_fact(db.get(m.Company, company_id)) | {
            "role": member.role,
            "approve_financial_report": member.approve_financial_report,
            "module_access": member.module_access,
        }


@router.patch(C)
def update_company(company_id: str, data: s.CompanyInput, request: Request):
    def apply(db, user):
        company = db.get(m.Company, company_id)
        service.check_version(company, expected(request))
        company.name = data.name
        company.business_mode = data.business_mode
        company.allow_negative_inventory = data.allow_negative_inventory
        identity_changes = _apply_identity(company, data)
        company.version = company.version + 1
        audit(
            db,
            company_id,
            user.id,
            "company.updated",
            company.id,
            {
                "name": data.name,
                "business_mode": data.business_mode,
                "allow_negative_inventory": data.allow_negative_inventory,
            }
            | identity_changes,
        )
        return serialize_fact(company)

    return mutate(request, company_id, data.model_dump(), "owner", apply)


@router.get(C + "/members")
def members(company_id: str, request: Request):
    with access(request, company_id, "owner") as (db, _user, _member):
        rows = db.execute(
            select(m.Membership, m.User)
            .join(m.User, m.User.id == m.Membership.user_id)
            .where(m.Membership.company_id == company_id)
        ).all()
        return {
        "items": [
        serialize_fact(member)
        | {
            "name": user.name,
            "email": user.email,
            "role_name": db.scalar(
                select(m.CustomRole.name).where(
                    m.CustomRole.company_id == company_id,
                    m.CustomRole.id == member.role_id,
                )
            )
            if member.role_id
            else None,
        }
        for member, user in rows
    ]
        }


@router.get(C + "/roles")
def roles(company_id: str, request: Request):
    with access(request, company_id, "owner") as (db, _user, _member):
        return {
            "items": [
                serialize_fact(role)
                for role in db.scalars(
                    select(m.CustomRole)
                    .where(m.CustomRole.company_id == company_id, m.CustomRole.active.is_(True))
                    .order_by(m.CustomRole.name)
                )
            ]
        }


@router.post(C + "/roles", status_code=201)
def create_role(company_id: str, data: s.RoleInput, request: Request):
    def apply(db, user):
        role = m.CustomRole(
            company_id=company_id,
            name=data.name,
            description=data.description,
            module_access=data.module_access,
        )
        db.add(role)
        db.flush()
        audit(db, company_id, user.id, "role.created", role.id, data.model_dump())
        return serialize_fact(role)

    return mutate(request, company_id, data.model_dump(), "owner", apply)


@router.patch(C + "/roles/{role_id}")
def update_role(company_id: str, role_id: str, data: s.RolePatch, request: Request):
    def apply(db, user):
        role = service.get_entity(db, m.CustomRole, company_id, role_id)
        service.check_version(role, expected(request))
        role.name = data.name
        role.description = data.description
        role.module_access = data.module_access
        role.version += 1
        audit(db, company_id, user.id, "role.changed", role.id, data.model_dump())
        return serialize_fact(role)

    return mutate(request, company_id, data.model_dump(), "owner", apply)


@router.post(C + "/members", status_code=201)
def create_member(company_id: str, data: s.MemberInput, request: Request):
    def apply(db, user):
        recipient = db.get(m.User, data.user_id)
        require(recipient is not None and recipient.active, "user_not_found", "حساب کاربر پیدا نشد.", 404)
        if data.role_id:
            require(
                db.scalar(
                    select(m.CustomRole).where(
                        m.CustomRole.company_id == company_id,
                        m.CustomRole.id == data.role_id,
                        m.CustomRole.active.is_(True),
                    )
                )
                is not None,
                "role_not_found",
                "نقش پیدا نشد.",
                404,
            )
        item = m.Membership(
            company_id=company_id,
            user_id=data.user_id,
            role=data.role,
            role_id=data.role_id,
            approve_financial_report=False,
        )
        db.add(item)
        db.flush()
        audit(db, company_id, user.id, "membership.created", item.id, data.model_dump())
        return serialize_fact(item)

    return mutate(request, company_id, data.model_dump(), "owner", apply)


@router.patch(C + "/members/{member_id}")
def update_member(company_id: str, member_id: str, data: s.MemberPatch, request: Request):
    def apply(db, user):
        member = service.get_entity(db, m.Membership, company_id, member_id)
        service.check_version(member, expected(request))
        return service.change_member(db, company_id, user, member, data.model_dump(exclude_none=True))

    return mutate(request, company_id, data.model_dump(exclude_none=True), "owner", apply)

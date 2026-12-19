"""Setup, authentication, users, companies, branches, members, and access audit.

Routes validate input, open one transaction, call the access services, and
shape responses. Every company route rechecks current membership and permissions.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from didban.access import service
from didban.access.permissions import CATALOG, ROLES, Role
from didban.access.service import Actor, CompanyAccess
from didban.http.errors import ApiError
from didban.http.security import (
    SESSION_COOKIE,
    CurrentActor,
    clear_session_cookie,
    set_session_cookie,
)
from didban.persistence.database import transaction


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Schemas ------------------------------------------------------------------


class SetupStatus(BaseModel):
    initialized: bool


class SetupRequest(BaseModel):
    organization_name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(min_length=1, max_length=120)
    passphrase: str = Field(min_length=1, max_length=256)


class LoginRequest(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    passphrase: str = Field(min_length=1, max_length=256)


class UserOut(_Out):
    user_id: uuid.UUID
    email: str
    display_name: str
    is_installation_admin: bool


class CompanyOut(_Out):
    company_id: uuid.UUID
    name: str
    profile: str
    role: Role | None


class MeOut(BaseModel):
    user: UserOut
    companies: list[CompanyOut]


class CreateUserRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(min_length=1, max_length=120)
    passphrase: str = Field(min_length=1, max_length=256)
    is_installation_admin: bool = False


class CreateCompanyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    profile: Literal["commercial", "manufacturing"]


class PermissionOut(BaseModel):
    module: str
    action: str


class AccessOut(BaseModel):
    company_id: uuid.UUID
    membership_id: uuid.UUID | None
    role: Role | None
    branch_scope: str
    branch_ids: list[uuid.UUID]
    is_installation_admin: bool
    permissions: list[PermissionOut]


class CatalogModuleOut(BaseModel):
    module: str
    actions: list[str]


class CatalogOut(BaseModel):
    roles: list[str]
    modules: list[CatalogModuleOut]


class BranchOut(_Out):
    id: uuid.UUID
    code: str
    name: str
    is_active: bool
    version: int


class CreateBranchRequest(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=200)


class UpdateBranchRequest(BaseModel):
    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    is_active: bool | None = None


class MemberOut(_Out):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    display_name: str
    role: Role
    branch_scope: str
    is_active: bool
    version: int


class PermissionEntryOut(_Out):
    module: str
    action: str
    role_default: bool
    override: str | None
    effective: bool


class MemberDetailOut(_Out):
    member: MemberOut
    branch_ids: list[uuid.UUID]
    permissions: list[PermissionEntryOut]


class AddMemberRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    role: Role
    branch_scope: Literal["all", "selected"] = "all"
    branch_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)


class UpdateMemberRequest(BaseModel):
    version: int = Field(ge=1)
    role: Role | None = None
    branch_scope: Literal["all", "selected"] | None = None
    branch_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)
    is_active: bool | None = None


class OverrideRequest(BaseModel):
    version: int = Field(ge=1)
    effect: Literal["allow", "deny", "inherit"]


class AuditOut(_Out):
    event_id: uuid.UUID
    event: str
    actor_email: str | None
    subject_email: str | None
    detail: dict[str, object]
    created_at: datetime


# --- Helpers ------------------------------------------------------------------


@contextmanager
def company_scope(
    actor: Actor, company_id: uuid.UUID, *, consistent_snapshot: bool = False
) -> Iterator[tuple[Session, CompanyAccess]]:
    with transaction(consistent_snapshot=consistent_snapshot) as session:
        yield session, service.load_access(session, actor, company_id)


def _user_out(actor: Actor) -> UserOut:
    return UserOut.model_validate(actor)


def _login(response: Response, email: str, passphrase: str) -> UserOut:
    with transaction() as session:
        result = service.authenticate(session, email=email, passphrase=passphrase)
    if result.status == "locked":
        raise ApiError(status.HTTP_429_TOO_MANY_REQUESTS, "too_many_attempts", "try again later")
    if result.status != "ok" or result.token is None or result.actor is None:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED, "invalid_credentials", "email or passphrase is wrong"
        )
    assert result.expires_at is not None  # noqa: S101 - set with every issued token
    set_session_cookie(response, result.token, result.expires_at)
    return _user_out(result.actor)


# --- Setup and authentication -------------------------------------------------

setup_router = APIRouter(prefix="/api/setup", tags=["setup"])
auth_router = APIRouter(prefix="/api/auth", tags=["auth"])


@setup_router.get("/status", response_model=SetupStatus)
def setup_status() -> SetupStatus:
    with transaction() as session:
        return SetupStatus(initialized=service.is_initialized(session))


@setup_router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def setup(body: SetupRequest, response: Response) -> UserOut:
    with transaction() as session:
        service.bootstrap(
            session,
            organization_name=body.organization_name,
            email=body.email,
            display_name=body.display_name,
            passphrase=body.passphrase,
        )
    return _login(response, body.email, body.passphrase)


@auth_router.post("/login", response_model=UserOut)
def login(body: LoginRequest, response: Response) -> UserOut:
    return _login(response, body.email, body.passphrase)


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
    with transaction() as session:
        actor = service.resolve_session(session, token)
        if actor is not None:
            service.revoke_session(session, actor)
    response.status_code = status.HTTP_204_NO_CONTENT
    clear_session_cookie(response)
    return response


@auth_router.get("/me", response_model=MeOut)
def me(actor: CurrentActor) -> MeOut:
    with transaction() as session:
        companies = service.list_companies(session, actor)
    return MeOut(user=_user_out(actor), companies=[CompanyOut.model_validate(c) for c in companies])


# --- Installation administration ----------------------------------------------

admin_router = APIRouter(prefix="/api", tags=["administration"])


@admin_router.get("/users", response_model=list[UserOut])
def list_users(actor: CurrentActor) -> list[UserOut]:
    with transaction() as session:
        return [_user_out(u) for u in service.list_users(session, actor)]


@admin_router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(body: CreateUserRequest, actor: CurrentActor) -> UserOut:
    with transaction() as session:
        user = service.create_user(
            session,
            actor,
            email=body.email,
            display_name=body.display_name,
            passphrase=body.passphrase,
            is_installation_admin=body.is_installation_admin,
        )
    return _user_out(user)


@admin_router.get("/companies", response_model=list[CompanyOut])
def list_companies(actor: CurrentActor) -> list[CompanyOut]:
    with transaction() as session:
        return [CompanyOut.model_validate(c) for c in service.list_companies(session, actor)]


@admin_router.post("/companies", response_model=CompanyOut, status_code=status.HTTP_201_CREATED)
def create_company(body: CreateCompanyRequest, actor: CurrentActor) -> CompanyOut:
    with transaction() as session:
        company = service.create_company(session, actor, name=body.name, profile=body.profile)
    return CompanyOut.model_validate(company)


@admin_router.get("/permissions/catalog", response_model=CatalogOut)
def permission_catalog(_actor: CurrentActor) -> CatalogOut:
    return CatalogOut(
        roles=list(ROLES),
        modules=[
            CatalogModuleOut(module=module, actions=sorted(actions))
            for module, actions in CATALOG.items()
        ],
    )


# --- Company access -----------------------------------------------------------

company_router = APIRouter(prefix="/api/companies/{company_id}", tags=["company access"])


@company_router.get("/access", response_model=AccessOut)
def my_access(company_id: uuid.UUID, actor: CurrentActor) -> AccessOut:
    with company_scope(actor, company_id) as (_session, access):
        return AccessOut(
            company_id=access.company_id,
            membership_id=access.membership_id,
            role=access.role,
            branch_scope=access.branch_scope,
            branch_ids=sorted(access.branch_ids),
            is_installation_admin=actor.is_installation_admin,
            permissions=[PermissionOut(module=m, action=a) for m, a in sorted(access.permissions)],
        )


@company_router.get("/branches", response_model=list[BranchOut])
def list_branches(company_id: uuid.UUID, actor: CurrentActor) -> list[BranchOut]:
    with company_scope(actor, company_id) as (session, access):
        return [BranchOut.model_validate(b) for b in service.list_branches(session, access)]


@company_router.post("/branches", response_model=BranchOut, status_code=status.HTTP_201_CREATED)
def create_branch(
    company_id: uuid.UUID, body: CreateBranchRequest, actor: CurrentActor
) -> BranchOut:
    with company_scope(actor, company_id) as (session, access):
        branch = service.create_branch(session, access, code=body.code, name=body.name)
        return BranchOut.model_validate(branch)


@company_router.patch("/branches/{branch_id}", response_model=BranchOut)
def update_branch(
    company_id: uuid.UUID, branch_id: uuid.UUID, body: UpdateBranchRequest, actor: CurrentActor
) -> BranchOut:
    with company_scope(actor, company_id) as (session, access):
        branch = service.update_branch(
            session,
            access,
            branch_id,
            version=body.version,
            name=body.name,
            is_active=body.is_active,
        )
        return BranchOut.model_validate(branch)


@company_router.get("/members", response_model=list[MemberOut])
def list_members(company_id: uuid.UUID, actor: CurrentActor) -> list[MemberOut]:
    with company_scope(actor, company_id) as (session, access):
        return [MemberOut.model_validate(m) for m in service.list_members(session, access)]


@company_router.post(
    "/members", response_model=MemberDetailOut, status_code=status.HTTP_201_CREATED
)
def add_member(
    company_id: uuid.UUID, body: AddMemberRequest, actor: CurrentActor
) -> MemberDetailOut:
    with company_scope(actor, company_id) as (session, access):
        detail = service.add_member(
            session,
            access,
            email=body.email,
            role=body.role,
            branch_scope=body.branch_scope,
            branch_ids=body.branch_ids,
        )
        return MemberDetailOut.model_validate(detail)


@company_router.get("/members/{membership_id}", response_model=MemberDetailOut)
def get_member(
    company_id: uuid.UUID, membership_id: uuid.UUID, actor: CurrentActor
) -> MemberDetailOut:
    with company_scope(actor, company_id) as (session, access):
        return MemberDetailOut.model_validate(service.get_member(session, access, membership_id))


@company_router.patch("/members/{membership_id}", response_model=MemberDetailOut)
def update_member(
    company_id: uuid.UUID,
    membership_id: uuid.UUID,
    body: UpdateMemberRequest,
    actor: CurrentActor,
) -> MemberDetailOut:
    with company_scope(actor, company_id) as (session, access):
        detail = service.update_member(
            session,
            access,
            membership_id,
            version=body.version,
            role=body.role,
            branch_scope=body.branch_scope,
            branch_ids=body.branch_ids,
            is_active=body.is_active,
        )
        return MemberDetailOut.model_validate(detail)


@company_router.put(
    "/members/{membership_id}/permissions/{module}/{action}", response_model=MemberDetailOut
)
def set_member_permission(
    company_id: uuid.UUID,
    membership_id: uuid.UUID,
    module: str,
    action: str,
    body: OverrideRequest,
    actor: CurrentActor,
) -> MemberDetailOut:
    with company_scope(actor, company_id) as (session, access):
        detail = service.set_override(
            session,
            access,
            membership_id,
            version=body.version,
            module=module,
            action=action,
            effect=body.effect,
        )
        return MemberDetailOut.model_validate(detail)


@company_router.get("/access-audit", response_model=list[AuditOut])
def access_audit(
    company_id: uuid.UUID,
    actor: CurrentActor,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AuditOut]:
    with company_scope(actor, company_id) as (session, access):
        events = service.list_audit(session, access, limit=limit)
        return [AuditOut.model_validate(e) for e in events]


ROUTERS = (setup_router, auth_router, admin_router, company_router)

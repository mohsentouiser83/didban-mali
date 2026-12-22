"""Effective-dated VAT classifications reviewed independently from invoice posting."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger.journal_inputs import digest, money, required_text
from didban.persistence.tax_models import VatRuleApproval, VatRuleVersion
from didban.trade.orders import OrderKind, lock_current_membership

Treatment = Literal["taxable", "exempt", "zero_rated"]
RuleRecord = tuple[VatRuleVersion, VatRuleApproval | None]


@dataclass(frozen=True, slots=True)
class RuleInput:
    previous_version: int
    effective_from: date
    effective_through: date
    treatment: Treatment
    rate_percent: Decimal
    source_authority: str
    source_reference: str
    source_issued_on: date
    scope_evidence: str


def _lock(
    session: Session, company_id: uuid.UUID, item_id: uuid.UUID, direction: OrderKind
) -> None:
    key = f"vat-rules:{company_id}:{item_id}:{direction}"
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))


def _rule_versions(company_id: uuid.UUID, item_id: uuid.UUID, direction: OrderKind):
    rule, approval = VatRuleVersion, VatRuleApproval
    return (
        select(rule, approval)
        .outerjoin(
            approval, and_(approval.company_id == rule.company_id, approval.rule_id == rule.id)
        )
        .where(rule.company_id == company_id, rule.item_id == item_id, rule.direction == direction)
    )


def _approved(company_id: uuid.UUID, item_ids: set[uuid.UUID], direction: OrderKind):
    rule, approval = VatRuleVersion, VatRuleApproval
    return (
        select(rule.id, rule.item_id, rule.effective_from, rule.effective_through, rule.version)
        .join(approval, and_(approval.company_id == rule.company_id, approval.rule_id == rule.id))
        .where(
            rule.company_id == company_id, rule.item_id.in_(item_ids), rule.direction == direction
        )
        .distinct(rule.item_id, rule.effective_from)
        .order_by(rule.item_id, rule.effective_from, rule.version.desc())
        .subquery()
    )


def applicable(
    session: Session,
    company_id: uuid.UUID,
    item_ids: set[uuid.UUID],
    direction: OrderKind,
    day: date,
) -> dict[uuid.UUID, VatRuleVersion]:
    active = _approved(company_id, item_ids, direction)
    rows = session.scalars(
        select(VatRuleVersion)
        .join(active, active.c.id == VatRuleVersion.id)
        .where(
            VatRuleVersion.company_id == company_id,
            active.c.effective_from <= day,
            active.c.effective_through >= day,
        )
    )
    return {rule.item_id: rule for rule in rows}


def applicable_for_posting(
    session: Session, company_id: uuid.UUID, item_ids: set[uuid.UUID],
    direction: OrderKind, day: date,
) -> dict[uuid.UUID, VatRuleVersion]:
    for item in sorted(item_ids):
        _lock(session, company_id, item, direction)
    return applicable(session, company_id, item_ids, direction, day)


def _item(session: Session, access: CompanyAccess, item_id: uuid.UUID, *, write: bool) -> None:
    master_data.require_reference(
        session,
        access,
        record_id=item_id,
        kind="item",
        field_name="item_id",
        allow_inactive=not write,
    )


def revise(
    session: Session,
    access: CompanyAccess,
    item_id: uuid.UUID,
    direction: OrderKind,
    value: RuleInput,
) -> RuleRecord:
    access = lock_current_membership(session, access)
    access.require("vat_rules", "create" if value.previous_version == 0 else "edit")
    _item(session, access, item_id, write=True)
    if value.effective_through < value.effective_from:
        raise InvalidInputError("invalid effective interval", field_name="effective_through")
    if not Decimal(0) <= value.rate_percent <= Decimal(100):
        raise InvalidInputError(
            "rate must be between zero and one hundred", field_name="rate_percent"
        )
    if (value.rate_percent > 0) != (value.treatment == "taxable"):
        raise InvalidInputError("rate contradicts tax treatment", field_name="rate_percent")

    material = asdict(value)
    del material["previous_version"]
    for field, maximum in (
        ("source_authority", 160),
        ("source_reference", 240),
        ("scope_evidence", 500),
    ):
        material[field] = required_text(material[field], field, maximum=maximum)
    material["rate_percent"] = money(value.rate_percent)
    version = value.previous_version + 1
    checksum = digest((access.company_id, item_id, direction, version, material))
    _lock(session, access.company_id, item_id, direction)
    query = _rule_versions(access.company_id, item_id, direction).where(
        VatRuleVersion.effective_from == value.effective_from,
    )
    replay = session.execute(query.where(VatRuleVersion.version == version)).tuples().one_or_none()
    if (
        replay is not None
        and replay[0].digest == checksum
        and replay[0].created_by == access.actor.user_id
    ):
        return replay
    latest = session.scalar(query.with_only_columns(func.max(VatRuleVersion.version))) or 0
    if latest != value.previous_version:
        raise ConflictError("VAT rule version changed", field_name="previous_version")

    row = VatRuleVersion(
        company_id=access.company_id,
        id=uuid.uuid4(),
        item_id=item_id,
        direction=direction,
        version=version,
        digest=checksum,
        created_by=access.actor.user_id,
        **{**material, "rate_percent": value.rate_percent},
    )
    session.add(row)
    record_audit(
        session,
        access,
        event="vat_rule.version_created",
        detail={
            "rule_id": str(row.id),
            "version": version,
            "digest": checksum,
        },
    )
    session.flush()
    return row, None


def approve(
    session: Session,
    access: CompanyAccess,
    rule_id: uuid.UUID,
    approved_digest: str,
) -> RuleRecord:
    access = lock_current_membership(session, access)
    access.require("vat_rules", "approve")
    rule = session.get(VatRuleVersion, (access.company_id, rule_id))
    if rule is None:
        raise NotFoundError("VAT rule not found")
    _item(session, access, rule.item_id, write=True)
    _lock(session, access.company_id, rule.item_id, rule.direction)
    if rule.digest != approved_digest:
        raise ConflictError("VAT rule version changed", field_name="digest")
    saved = session.get(VatRuleApproval, (access.company_id, rule.id))
    if saved is not None:
        return rule, saved
    active = _approved(access.company_id, {rule.item_id}, rule.direction)
    conflict = session.scalar(
        select(active.c.id)
        .where(
            (active.c.effective_from == rule.effective_from) & (active.c.version > rule.version)
            | (active.c.effective_from != rule.effective_from)
            & (active.c.effective_from <= rule.effective_through)
            & (active.c.effective_through >= rule.effective_from)
        )
        .limit(1)
    )
    if conflict is not None:
        raise ConflictError(
            "VAT rule overlaps another approved interval or superseded version",
            field_name="effective_from",
        )
    approval = VatRuleApproval(
        company_id=access.company_id,
        rule_id=rule.id,
        approved_by=access.actor.user_id,
    )
    session.add(approval)
    record_audit(
        session,
        access,
        event="vat_rule.approved",
        detail={
            "rule_id": str(rule.id),
            "version": rule.version,
            "digest": rule.digest,
        },
    )
    session.flush()
    return rule, approval


def versions(
    session: Session,
    access: CompanyAccess,
    item_id: uuid.UUID,
    direction: OrderKind,
    *,
    offset: int,
    limit: int,
) -> list[RuleRecord]:
    access.require("vat_rules", "view")
    _item(session, access, item_id, write=False)
    return list(
        session.execute(
            _rule_versions(access.company_id, item_id, direction)
            .order_by(VatRuleVersion.effective_from.desc(), VatRuleVersion.version.desc())
            .offset(offset)
            .limit(limit)
        ).tuples()
    )


def all_versions(
    session: Session, access: CompanyAccess, *, offset: int, limit: int,
) -> list[RuleRecord]:
    access.require("vat_rules", "view")
    item_ids = [row.id for row in master_data.list_records(session, access, kind="item")
                if row.branch_id is None]
    rule, approval = VatRuleVersion, VatRuleApproval
    query = (
        select(rule, approval)
        .outerjoin(
            approval, and_(approval.company_id == rule.company_id, approval.rule_id == rule.id)
        )
        .where(rule.company_id == access.company_id, rule.item_id.in_(item_ids))
        .order_by(
            rule.item_id, rule.direction, rule.effective_from.desc(), rule.version.desc(), rule.id
        )
        .offset(offset).limit(limit)
    )
    return list(session.execute(query).tuples())


def get(session: Session, access: CompanyAccess, rule_id: uuid.UUID) -> RuleRecord:
    access.require("vat_rules", "view")
    rule = session.get(VatRuleVersion, (access.company_id, rule_id))
    if rule is None:
        raise NotFoundError("VAT rule not found")
    _item(session, access, rule.item_id, write=False)
    return rule, session.get(VatRuleApproval, (access.company_id, rule.id))

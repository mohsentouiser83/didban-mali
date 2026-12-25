"""Prepare and post evidenced changes in recoverable value for individual assets."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.fixed_assets import depreciation, impairment_basis, register
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, LineInput, digest, money, required_text
from didban.ledger.journal_references import get_accounts
from didban.persistence.fixed_asset_models import (
    FixedAsset,
    FixedAssetCategory,
    FixedAssetImpairment,
)
from didban.persistence.journal_models import Journal
from didban.persistence.models import FiscalMonth
from didban.trade.orders import lock_current_membership


@dataclass(frozen=True)
class AssessmentInput:
    effective_on: date
    recoverable_irr: str
    residual_irr: str
    contra_account_id: uuid.UUID
    result_account_id: uuid.UUID
    evidence: str
    reason: str


@dataclass(frozen=True)
class Basis:
    accumulated: Decimal
    directly_posted: Decimal
    carrying_before: Decimal
    carrying_after: Decimal
    prior_loss: Decimal

    @property
    def change(self) -> Decimal:
        return self.carrying_before - self.carrying_after


def _basis(
    session: Session, asset: FixedAsset, values: AssessmentInput, recoverable: Decimal,
) -> Basis:
    day = values.effective_on
    if register.posted_retirement(session, asset) is not None:
        raise ConflictError("the asset has been retired")
    period = session.scalar(select(FiscalMonth).where(
        FiscalMonth.company_id == asset.company_id,
        FiscalMonth.start_date <= day, FiscalMonth.end_date >= day,
    ))
    if period is None or day < asset.recognized_on:
        raise InvalidInputError(
            "select a fiscal date on or after recognition", field_name="effective_on",
        )
    prior = impairment_basis.latest(session, asset)
    if prior is not None and prior.effective_on >= day:
        raise ConflictError("assessments follow the posted date order", field_name="effective_on")
    if prior is not None and prior.contra_account_id != values.contra_account_id:
        raise InvalidInputError(
            "use the asset's impairment account", field_name="contra_account_id",
        )
    prior_end = period.start_date - timedelta(days=1)
    service = register.commissioning(session, asset)
    posted_before = depreciation.accumulated(session, asset, through_date=prior_end)
    posted_at_date = depreciation.accumulated(session, asset, through_date=day)
    expected = depreciation.expected_accumulated(session, asset, service, day)
    if (
        posted_before != depreciation.expected_accumulated(session, asset, service, prior_end)
        or posted_at_date > expected or depreciation.accumulated(session, asset) != posted_at_date
    ):
        raise ConflictError(
            "complete prior depreciation and review later posted amounts",
            field_name="effective_on",
        )
    prior_loss = prior.impairment_irr if prior is not None else Decimal(0)
    carrying = asset.cost_irr - expected - prior_loss
    unimpaired_depreciation = (
        depreciation.unimpaired_target(session, asset, service, day) if service is not None else 0
    )
    unimpaired_carrying = asset.cost_irr - asset.opening_accumulated_irr - unimpaired_depreciation
    if recoverable < carrying:
        after = recoverable
    else:
        after = max(carrying, min(recoverable, unimpaired_carrying, carrying + prior_loss))
    return Basis(expected, expected - posted_at_date, carrying, after, prior_loss)


def _journal_lines(
    session: Session, access: CompanyAccess, asset: FixedAsset, values: AssessmentInput,
    basis: Basis,
) -> tuple[tuple[LineInput, ...], dict[str, int]]:
    contra, result = values.contra_account_id, values.result_account_id
    if session.scalar(select(FixedAssetCategory.id).where(
        FixedAssetCategory.company_id == asset.company_id,
        or_(
            FixedAssetCategory.cost_account_id == contra,
            FixedAssetCategory.accumulated_account_id == contra,
        ),
    ).limit(1)) is not None:
        raise InvalidInputError(
            "select a dedicated impairment allowance account", field_name="contra_account_id",
        )
    category = register.category(session, access, asset.category_id)
    ids = {contra, result}
    expense, accumulated = category.expense_account_id, category.accumulated_account_id
    if basis.directly_posted:
        if expense is None or accumulated is None:
            raise InvalidInputError("configure asset depreciation accounts", field_name="asset_id")
        ids.update((expense, accumulated))
    chart.lock_chart(session, access.company_id, for_posting=True)
    accounts = get_accounts(session, access, ids)
    register._require_account(
        accounts, contra, "credit", ("2",), "contra_account_id", detail_free=True,
    )
    register._require_account(
        accounts, result, "debit", ("7", "8"), "result_account_id", detail_free=True,
    )
    change = money(abs(basis.change))
    lines = [
        LineInput(result, "debit" if basis.change > 0 else "credit", change, "rial"),
        LineInput(contra, "credit" if basis.change > 0 else "debit", change, "rial"),
    ]
    if basis.directly_posted:
        register._require_account(
            accounts, expense, "debit", ("7", "8"), "expense_account_id", detail_free=True,
        )
        register._require_account(
            accounts, accumulated, "credit", ("2",), "accumulated_account_id", detail_free=True,
        )
        lines.extend((
            LineInput(expense, "debit", money(basis.directly_posted), "rial"),
            LineInput(accumulated, "credit", money(basis.directly_posted), "rial"),
        ))
    versions = {str(account_id): account.version for account_id, account in accounts.items()}
    return tuple(lines), versions


def _plan(
    session: Session, access: CompanyAccess, asset: FixedAsset, values: AssessmentInput,
) -> tuple[DraftInput, dict[str, object]]:
    recoverable = register._rial(values.recoverable_irr, "recoverable_irr")
    residual = register._rial(values.residual_irr, "residual_irr")
    basis = _basis(session, asset, values, recoverable)
    if basis.change == 0:
        raise InvalidInputError("no impairment or reversal is due", field_name="recoverable_irr")
    if residual > basis.carrying_after:
        raise InvalidInputError(
            "residual exceeds the new carrying amount", field_name="residual_irr",
        )
    evidence = required_text(values.evidence, "evidence", maximum=240)
    reason = required_text(values.reason, "reason", maximum=240)
    lines, accounts = _journal_lines(session, access, asset, values, basis)
    operation = {
        "workflow": impairment_basis.WORKFLOW,
        "asset_id": str(asset.id),
        "effective_on": values.effective_on.isoformat(),
        "recoverable_irr": money(recoverable),
        "residual_irr": money(residual),
        "contra_account_id": str(values.contra_account_id),
        "result_account_id": str(values.result_account_id),
        "evidence": evidence,
        "reason": reason,
        "carrying_before_irr": money(basis.carrying_before),
        "carrying_irr": money(basis.carrying_after),
        "change_irr": money(basis.change),
        "impairment_irr": money(basis.prior_loss + basis.change),
        "accumulated_depreciation_irr": money(basis.accumulated),
        "current_depreciation_irr": money(basis.directly_posted),
        "account_versions": accounts,
        "source_journal_id": str(asset.source_journal_id),
        "source_version": asset.source_version,
        "request_digest": digest(asdict(values)),
    }
    return DraftInput(
        values.effective_on, asset.branch_id, f"ارزیابی کاهش ارزش دارایی {asset.code}", lines,
    ), operation


def _find(
    session: Session, access: CompanyAccess, asset: FixedAsset, journal_id: uuid.UUID,
) -> journals.JournalRecord:
    record = journals.journal_detail(session, access, journal_id)
    operation = record.revision.operation
    if not impairment_basis.managed(operation) or operation["asset_id"] != str(asset.id):
        raise NotFoundError("impairment assessment not found")
    return record


def get(
    session: Session, access: CompanyAccess, asset_id: uuid.UUID, journal_id: uuid.UUID,
) -> journals.JournalRecord:
    return _find(session, access, register.asset(session, access, asset_id), journal_id)


def list_posted(
    session: Session, access: CompanyAccess, asset_id: uuid.UUID, *, limit: int, offset: int,
) -> list[journals.JournalRecord]:
    asset = register.asset(session, access, asset_id)
    access.require("journals", "view")
    entry = FixedAssetImpairment
    query = (
        select(entry.journal_id)
        .where(entry.company_id == asset.company_id, entry.asset_id == asset.id)
        .order_by(entry.effective_on.desc())
        .limit(limit)
        .offset(offset)
    )
    return [_find(session, access, asset, journal_id) for journal_id in session.scalars(query)]


def prepare(
    session: Session, access: CompanyAccess, asset_id: uuid.UUID, *,
    request_key: str, values: AssessmentInput,
) -> journals.JournalRecord:
    access = lock_current_membership(session, access)
    access.require("asset_impairment", "create")
    access.require("journals", "create")
    asset = register.asset(session, access, asset_id)
    register.lock(session, f"didban.fixed_asset.activity:{asset.company_id}:{asset.id}")
    request_key = required_text(request_key, "idempotency_key", maximum=120)
    internal_key = f"system:asset:impairment:{digest((asset.id, request_key))}"
    saved = session.scalar(select(Journal).where(
        Journal.company_id == asset.company_id, Journal.request_key == internal_key,
    ))
    if saved is not None:
        record = _find(session, access, asset, saved.id)
        if (
            saved.created_by != access.actor.user_id
            or record.revision.operation["request_digest"] != digest(asdict(values))
        ):
            raise ConflictError(
                "assessment request is already in use", field_name="idempotency_key",
            )
        return record
    draft, operation = _plan(session, access, asset, values)
    return journals.create_controlled_draft(
        session, access, request_key=internal_key, draft=draft, operation=operation,
    )


def post(
    session: Session, access: CompanyAccess, asset_id: uuid.UUID, journal_id: uuid.UUID, *,
    version: int, approved_digest: str,
) -> journals.JournalRecord:
    access = lock_current_membership(session, access)
    access.require("asset_impairment", "approve")
    asset = register.asset(session, access, asset_id)
    register.lock(session, f"didban.fixed_asset.activity:{asset.company_id}:{asset.id}")
    current = _find(session, access, asset, journal_id)
    posted = journals.post(
        session, access, journal_id=journal_id, version=version, approved_digest=approved_digest,
        impairment_asset_id=asset.id,
    )
    if session.get(FixedAssetImpairment, (access.company_id, journal_id)) is not None:
        return posted
    saved = current.revision.operation
    values = AssessmentInput(
        effective_on=date.fromisoformat(saved["effective_on"]),
        recoverable_irr=saved["recoverable_irr"], residual_irr=saved["residual_irr"],
        contra_account_id=uuid.UUID(saved["contra_account_id"]),
        result_account_id=uuid.UUID(saved["result_account_id"]),
        evidence=saved["evidence"], reason=saved["reason"],
    )
    try:
        _, checked = _plan(session, access, asset, values)
    except InvalidInputError as exc:
        raise ConflictError(
            "the impairment assessment basis changed", field_name="version",
        ) from exc
    if {k: v for k, v in checked.items() if k != "request_digest"} != {
        k: v for k, v in saved.items() if k != "request_digest"
    }:
        raise ConflictError("the impairment assessment basis changed", field_name="version")
    session.add(FixedAssetImpairment(
        company_id=asset.company_id, journal_id=posted.id, journal_version=posted.version,
        asset_id=asset.id, effective_on=values.effective_on,
        contra_account_id=values.contra_account_id,
        change_irr=Decimal(saved["change_irr"]), impairment_irr=Decimal(saved["impairment_irr"]),
        current_depreciation_irr=Decimal(saved["current_depreciation_irr"]),
        accumulated_depreciation_irr=Decimal(saved["accumulated_depreciation_irr"]),
        carrying_irr=Decimal(saved["carrying_irr"]), residual_irr=Decimal(saved["residual_irr"]),
    ))
    session.flush()
    record_audit(session, access, event="fixed_assets.impairment_posted", detail={
        "asset_id": str(asset.id), "journal_id": str(posted.id), "version": version,
    })
    return posted

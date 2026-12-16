"""Approved derecognition of fixed assets retired without proceeds."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.fixed_assets import depreciation, register
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, LineInput, money, required_text
from didban.ledger.journal_references import get_accounts
from didban.persistence.fixed_asset_models import FixedAsset, FixedAssetRetirement
from didban.persistence.models import ChartAccountRole, FiscalMonth
from didban.trade.orders import lock_current_membership

_LOSS_ROLE = "asset_disposal_loss"


@dataclass(frozen=True)
class RetirementInput:
    version: int | None
    retired_on: date
    reason: str
    evidence: str


@dataclass(frozen=True)
class RetirementRecord:
    item: FixedAssetRetirement
    journal: journals.JournalRecord


def _entry(session: Session, row: FixedAsset) -> FixedAssetRetirement | None:
    return session.scalar(
        select(FixedAssetRetirement).where(
            FixedAssetRetirement.company_id == row.company_id,
            FixedAssetRetirement.asset_id == row.id,
        )
    )


def _amounts(
    session: Session,
    access: CompanyAccess,
    row: FixedAsset,
    item: FixedAssetRetirement,
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    month = session.scalar(
        select(FiscalMonth).where(
            FiscalMonth.company_id == access.company_id,
            FiscalMonth.start_date <= item.retired_on,
            FiscalMonth.end_date >= item.retired_on,
        )
    )
    if month is None or item.retired_on < row.recognized_on:
        raise InvalidInputError(
            "select a fiscal retirement date on or after recognition", field_name="retired_on"
        )
    custody = register.current_custody(session, row)
    if custody is not None and custody.moved_on > item.retired_on:
        raise ConflictError(
            "the retirement predates a recorded custody change", field_name="retired_on"
        )
    prior_end = month.start_date - timedelta(days=1)
    prior = depreciation.accumulated(session, row, through_date=prior_end)
    service = register.commissioning(session, row)
    expected_prior = row.opening_accumulated_irr
    expected_final = expected_prior
    if service is not None:
        expected_prior += depreciation._target(row, service, prior_end)
        expected_final += depreciation._target(row, service, item.retired_on - timedelta(days=1))
    if prior != expected_prior or depreciation.accumulated(session, row) != prior:
        raise ConflictError(
            "complete prior periods and review overlapping depreciation", field_name="retired_on"
        )
    last_charge = expected_final - prior
    loss = row.cost_irr - expected_final
    if service is None and row.opening_accumulated_irr:
        raise InvalidInputError("record the asset service evidence first", field_name="evidence")
    return prior, last_charge, expected_final, loss


def _plan(
    session: Session,
    access: CompanyAccess,
    row: FixedAsset,
    item: FixedAssetRetirement,
) -> tuple[DraftInput, dict[str, object]]:
    prior, last_charge, expected_final, loss = _amounts(session, access, row, item)
    category = register.category(session, access, row.category_id)
    source = journals.journal_detail(
        session, access, row.source_journal_id, version=row.source_version
    )
    original = next(entry for entry in source.lines if entry.position == row.cost_position)
    chart.lock_chart(session, access.company_id, for_posting=True)
    loss_mapping = session.get(ChartAccountRole, (access.company_id, _LOSS_ROLE)) if loss else None
    if loss and loss_mapping is None:
        raise InvalidInputError(
            "configure the asset disposal loss account", field_name="account_mapping"
        )
    ids = {category.cost_account_id}
    contra, expense = category.accumulated_account_id, category.expense_account_id
    if expected_final and contra is not None:
        ids.add(contra)
    if last_charge and expense is not None:
        ids.add(expense)
    if loss_mapping is not None:
        ids.add(loss_mapping.account_id)
    accounts = get_accounts(session, access, ids)
    register._require_account(
        accounts, category.cost_account_id, "debit", ("2",), "cost_account_id"
    )

    lines = []
    if expected_final:
        if contra is None:
            raise InvalidInputError("configure accumulated depreciation", field_name="category_id")
        register._require_account(
            accounts, contra, "credit", ("2",), "accumulated_account_id", detail_free=True
        )
        if last_charge:
            if expense is None:
                raise InvalidInputError("configure depreciation expense", field_name="category_id")
            register._require_account(
                accounts, expense, "debit", ("7", "8"), "expense_account_id", detail_free=True
            )
            lines.extend(
                (
                    LineInput(expense, "debit", money(last_charge), "rial"),
                    LineInput(contra, "credit", money(last_charge), "rial"),
                )
            )
        lines.append(LineInput(contra, "debit", money(expected_final), "rial"))
    if loss_mapping is not None:
        register._require_account(
            accounts,
            loss_mapping.account_id,
            "debit",
            ("7", "8"),
            "loss_account_id",
            detail_free=True,
        )
        lines.append(LineInput(loss_mapping.account_id, "debit", money(loss), "rial"))
    lines.append(
        LineInput(
            original.account_id,
            "credit",
            money(row.cost_irr),
            "rial",
            original.detail1_id,
            original.detail2_id,
            original.project_id,
            original.cost_center_id,
            original.sales_channel_id,
        )
    )
    operation = {
        "retirement_id": str(item.id),
        "asset_id": str(row.id),
        "retired_on": item.retired_on.isoformat(),
        "reason": item.reason,
        "evidence": item.evidence,
        "cost_irr": money(row.cost_irr),
        "prior_accumulated_irr": money(prior),
        "final_depreciation_irr": money(last_charge),
        "accumulated_at_retirement_irr": money(expected_final),
        "loss_irr": money(loss),
        "accounts": {str(account_id): account.version for account_id, account in accounts.items()},
        "source_journal_id": str(source.id),
        "source_version": source.version,
    }
    return DraftInput(
        item.retired_on, row.branch_id, f"خروج بدون عواید دارایی {row.code}", tuple(lines)
    ), operation


def get(session: Session, access: CompanyAccess, asset_id: uuid.UUID) -> RetirementRecord:
    row = register.asset(session, access, asset_id)
    item = _entry(session, row)
    journal = journals.fixed_asset_retirement_detail(session, access, item.id) if item else None
    if item is None or journal is None:
        raise NotFoundError("asset retirement not found")
    return RetirementRecord(item, journal)


def prepare(
    session: Session,
    access: CompanyAccess,
    asset_id: uuid.UUID,
    values: RetirementInput,
) -> RetirementRecord:
    access = lock_current_membership(session, access)
    access.require("fixed_assets", "create")
    row = register.asset(session, access, asset_id)
    register.lock(session, f"didban.fixed_asset.activity:{access.company_id}:{row.id}")
    item = _entry(session, row)
    reason = required_text(values.reason, "reason", maximum=240)
    evidence = required_text(values.evidence, "evidence", maximum=240)
    if item is None:
        item = FixedAssetRetirement(
            id=uuid.uuid4(),
            company_id=row.company_id,
            asset_id=row.id,
            retired_on=values.retired_on,
            reason=reason,
            evidence=evidence,
            recorded_by=access.actor.user_id,
        )
        session.add(item)
    else:
        access.require("fixed_assets", "edit")
        existing = journals.fixed_asset_retirement_detail(session, access, item.id)
        if existing.journal.posted_at is not None:
            raise ConflictError("asset retirement is already posted")
        if existing.version != values.version:
            raise ConflictError("asset retirement version changed", field_name="version")
        item.retired_on, item.reason, item.evidence = values.retired_on, reason, evidence
    session.flush()
    draft, operation = _plan(session, access, row, item)
    journal = journals.prepare_fixed_asset_retirement(
        session,
        access,
        retirement_id=item.id,
        draft=draft,
        operation=operation,
        expected_version=values.version,
    )
    return RetirementRecord(item, journal)


def post(
    session: Session,
    access: CompanyAccess,
    asset_id: uuid.UUID,
    *,
    version: int,
    digest: str,
) -> RetirementRecord:
    access = lock_current_membership(session, access)
    access.require("fixed_assets", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    row = register.asset(session, access, asset_id)
    register.lock(session, f"didban.fixed_asset.activity:{access.company_id}:{row.id}")
    current = get(session, access, asset_id)
    if current.journal.version != version or current.journal.digest != digest:
        raise ConflictError("asset retirement version changed", field_name="version")
    if current.journal.journal.posted_at is not None:
        return current
    posted = journals.post(
        session,
        access,
        journal_id=current.journal.id,
        version=version,
        approved_digest=digest,
        fixed_asset_retirement_id=current.item.id,
    )
    _, operation = _plan(session, access, row, current.item)
    if operation != current.journal.revision.operation:
        raise ConflictError(
            "prepare the retirement with current cost and depreciation", field_name="version"
        )
    record_audit(
        session,
        access,
        event="fixed_assets.retired",
        detail={"asset_id": str(row.id), "journal_id": str(posted.id)},
    )
    return RetirementRecord(current.item, posted)

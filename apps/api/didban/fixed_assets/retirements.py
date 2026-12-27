"""Approved derecognition of fixed assets with or without sale proceeds."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.fixed_assets import depreciation, impairment_basis, register
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, LineInput, money, required_text
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import get_accounts
from didban.persistence.fixed_asset_models import FixedAsset, FixedAssetRetirement
from didban.persistence.journal_models import Journal
from didban.persistence.models import ChartAccountRole, FiscalMonth
from didban.trade.orders import lock_current_membership

_RESULT_ROLE = {"loss": "asset_disposal_loss", "gain": "asset_disposal_gain"}
InstrumentKind = Literal["cash_box", "bank_account"]


@dataclass(frozen=True)
class RetirementInput:
    version: int | None
    retired_on: date
    reason: str
    evidence: str
    proceeds_irr: str = "0"
    instrument_kind: InstrumentKind | None = None
    instrument_id: uuid.UUID | None = None


@dataclass(frozen=True)
class RetirementRecord:
    item: FixedAssetRetirement
    journal: journals.JournalRecord


@dataclass(frozen=True)
class SaleRow:
    asset_id: uuid.UUID
    branch_id: uuid.UUID | None
    code: str
    name: str
    retired_on: date | None
    proceeds_irr: str | None
    status: Literal["draft", "posted"] | None


def list_sales(
    session: Session, access: CompanyAccess, *, available: bool, offset: int, limit: int,
) -> list[SaleRow]:
    access.require("asset_register", "view")
    access.require("asset_retirement", "view")
    if available:
        access.require("asset_retirement", "create")
        access.require("treasury", "create")
    entry = FixedAssetRetirement
    query = register.scoped_assets(access).outerjoin(
        entry, and_(entry.company_id == FixedAsset.company_id, entry.asset_id == FixedAsset.id),
    )
    if available:
        assets = session.scalars(
            query.where(entry.id.is_(None)).order_by(FixedAsset.code).offset(offset).limit(limit)
        )
        return [
            SaleRow(asset.id, asset.branch_id, asset.code, asset.name, None, None, None)
            for asset in assets
        ]
    sales = query.add_columns(entry, Journal.posted_at).join(
        Journal, and_(
            Journal.company_id == entry.company_id,
            Journal.fixed_asset_retirement_id == entry.id,
        ),
    ).where(entry.proceeds_irr > 0).order_by(entry.retired_on.desc(), entry.id.desc())
    return [
        SaleRow(
            asset.id, asset.branch_id, asset.code, asset.name, sale.retired_on,
            money(sale.proceeds_irr), "posted" if posted_at else "draft",
        )
        for asset, sale, posted_at in session.execute(sales.offset(offset).limit(limit))
    ]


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
    components = session.scalars(select(FixedAsset).where(
        FixedAsset.company_id == access.company_id, FixedAsset.parent_asset_id == row.id,
    ))
    for component in components:
        retirement = register.posted_retirement(session, component)
        if retirement is None or retirement > item.retired_on:
            raise ConflictError("record disposal of the linked asset components first")
    prior_end = month.start_date - timedelta(days=1)
    through = item.retired_on - timedelta(days=1)
    posted_before_month = depreciation.accumulated(session, row, through_date=prior_end)
    prior = depreciation.accumulated(session, row, through_date=through)
    service = register.commissioning(session, row)
    expected_prior = depreciation.expected_accumulated(session, row, service, prior_end)
    expected_final = depreciation.expected_accumulated(session, row, service, through)
    assessment = impairment_basis.latest(session, row)
    if (
        posted_before_month != expected_prior or prior > expected_final
        or depreciation.accumulated(session, row) != prior
        or (assessment is not None and assessment.effective_on >= item.retired_on)
    ):
        raise ConflictError(
            "complete prior periods and review overlapping depreciation", field_name="retired_on"
        )
    last_charge = expected_final - prior
    carrying = row.cost_irr - expected_final - (assessment.impairment_irr if assessment else 0)
    if service is None and row.opening_accumulated_irr:
        raise InvalidInputError("record the asset service evidence first", field_name="evidence")
    return prior, last_charge, expected_final, carrying


def _sale_leg(
    session: Session, access: CompanyAccess, row: FixedAsset, item: FixedAssetRetirement,
) -> tuple[LedgerLeg, int]:
    kind = item.instrument_kind
    instrument = master_data.require_reference(
        session, access, kind=kind, record_id=item.instrument_id, field_name="instrument_id",
        branch_id=row.branch_id,
    )
    if instrument.currency_code != "IRR":
        raise InvalidInputError("select a rial cash or bank instrument", field_name="instrument_id")
    role = "cash" if kind == "cash_box" else "bank"
    mapping = session.get(ChartAccountRole, (access.company_id, role), populate_existing=True)
    if mapping is None:
        raise InvalidInputError("map the sale collection instrument", field_name="instrument_id")
    account = get_accounts(session, access, {mapping.account_id}).get(mapping.account_id)
    if account is None or kind not in (account.detail1_type, account.detail2_type):
        raise InvalidInputError("map the sale collection instrument", field_name="instrument_id")
    return LedgerLeg(
        account.id, instrument.id if account.detail1_type == kind else None,
        instrument.id if account.detail2_type == kind else None,
    ), account.version


def _plan(
    session: Session,
    access: CompanyAccess,
    row: FixedAsset,
    item: FixedAssetRetirement,
) -> tuple[DraftInput, dict[str, object]]:
    prior, last_charge, expected_final, carrying = _amounts(session, access, row, item)
    category = register.category(session, access, row.category_id)
    source = journals.journal_detail(
        session, access, row.source_journal_id, version=row.source_version
    )
    original = next(entry for entry in source.lines if entry.position == row.cost_position)
    chart.lock_chart(session, access.company_id, for_posting=True)
    gain = item.proceeds_irr - carrying
    result_role = _RESULT_ROLE["loss" if gain < 0 else "gain"]
    result = session.get(ChartAccountRole, (access.company_id, result_role)) if gain else None
    if gain and result is None:
        raise InvalidInputError(
            "configure the asset disposal gain or loss account", field_name="account_mapping"
        )
    ids = {category.cost_account_id}
    assessment = impairment_basis.latest(session, row)
    impairment = assessment.impairment_irr if assessment is not None else Decimal(0)
    if impairment:
        ids.add(assessment.contra_account_id)
    contra, expense = category.accumulated_account_id, category.expense_account_id
    if expected_final and contra is not None:
        ids.add(contra)
    if last_charge and expense is not None:
        ids.add(expense)
    if result is not None:
        ids.add(result.account_id)
    accounts = get_accounts(session, access, ids)
    register._require_account(
        accounts, category.cost_account_id, "debit", ("2",), "cost_account_id"
    )

    lines = (
        [LineInput(assessment.contra_account_id, "debit", money(impairment), "rial")]
        if impairment else []
    )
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
    if result is not None:
        side = "debit" if gain < 0 else "credit"
        register._require_account(
            accounts,
            result.account_id,
            side,
            ("7", "8") if gain < 0 else ("6",),
            "disposal_account_id",
            detail_free=True,
        )
        lines.append(LineInput(result.account_id, side, money(abs(gain)), "rial"))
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
        "loss_irr": money(max(-gain, Decimal(0))),
        "accounts": {str(account_id): account.version for account_id, account in accounts.items()},
        "source_journal_id": str(source.id),
        "source_version": source.version,
    }
    if impairment:
        operation["impairment_irr"] = money(impairment)
    if item.proceeds_irr:
        leg, account_version = _sale_leg(session, access, row, item)
        lines.extend(leg.whole_rial_lines(int(item.proceeds_irr), "debit"))
        operation.update(
            proceeds_irr=money(item.proceeds_irr), gain_irr=money(max(gain, Decimal(0))),
            instrument_kind=item.instrument_kind, instrument_id=str(item.instrument_id),
            instrument_account_id=str(leg.account_id), instrument_account_version=account_version,
        )
    title = "فروش دارایی" if item.proceeds_irr else "خروج بدون عواید دارایی"
    return DraftInput(
        item.retired_on, row.branch_id, f"{title} {row.code}", tuple(lines)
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
    access.require("asset_retirement", "create")
    row = register.asset(session, access, asset_id)
    register.lock(session, f"didban.fixed_asset.activity:{access.company_id}:{row.id}")
    item = _entry(session, row)
    reason = required_text(values.reason, "reason", maximum=240)
    evidence = required_text(values.evidence, "evidence", maximum=240)
    proceeds = register._rial(values.proceeds_irr, "proceeds_irr")
    if bool(proceeds) != (values.instrument_kind is not None and values.instrument_id is not None):
        raise InvalidInputError(
            "provide the proceeds and collection instrument", field_name="instrument_id",
        )
    if not proceeds and (values.instrument_kind is not None or values.instrument_id is not None):
        raise InvalidInputError(
            "enter proceeds for the collection instrument", field_name="proceeds_irr",
        )
    if proceeds:
        access.require("treasury", "create")
    if item is None:
        item = FixedAssetRetirement(
            id=uuid.uuid4(),
            company_id=row.company_id,
            asset_id=row.id,
            retired_on=values.retired_on,
            reason=reason,
            evidence=evidence,
            proceeds_irr=proceeds,
            instrument_kind=values.instrument_kind,
            instrument_id=values.instrument_id,
            recorded_by=access.actor.user_id,
        )
        session.add(item)
    else:
        access.require("asset_retirement", "edit")
        existing = journals.fixed_asset_retirement_detail(session, access, item.id)
        if existing.journal.posted_at is not None:
            raise ConflictError("asset retirement is already posted")
        if existing.version != values.version:
            raise ConflictError("asset retirement version changed", field_name="version")
        item.retired_on, item.reason, item.evidence = values.retired_on, reason, evidence
        item.proceeds_irr, item.instrument_kind, item.instrument_id = (
            proceeds, values.instrument_kind, values.instrument_id,
        )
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
    access.require("asset_retirement", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    row = register.asset(session, access, asset_id)
    register.lock(session, f"didban.fixed_asset.activity:{access.company_id}:{row.id}")
    current = get(session, access, asset_id)
    if current.item.proceeds_irr:
        access.require("treasury", "approve")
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

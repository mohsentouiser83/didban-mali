"""Fixed asset categories, capitalization evidence and commissioning."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final, Literal

from sqlalchemy import Select, and_, func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.fixed_assets import impairment_basis, schedule
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import required_text
from didban.ledger.journal_references import get_accounts, require_branch
from didban.persistence.fixed_asset_models import (
    FixedAsset,
    FixedAssetCategory,
    FixedAssetCustody,
    FixedAssetPurchaseUnit,
    FixedAssetRetirement,
    FixedAssetService,
)
from didban.persistence.journal_models import Journal
from didban.persistence.models import ChartAccount
from didban.trade.orders import lock_current_membership

Basis = Literal["acquired", "opening"]
DepreciationMethod = Literal[
    "straight_line", "declining_balance", "double_declining", "sum_of_years", "units_of_production"
]
Method = DepreciationMethod | Literal["nondepreciable"]
RIAL_PATTERN: Final = r"^[0-9]{1,24}$"
_RIAL = re.compile(RIAL_PATTERN)
MAX_LIFE_DAYS: Final = 365250


@dataclass(frozen=True)
class CategoryInput:
    code: str
    name: str
    cost_account_id: uuid.UUID
    accumulated_account_id: uuid.UUID | None
    expense_account_id: uuid.UUID | None
    life_days: int | None = None
    depreciation_method: DepreciationMethod | None = None


@dataclass(frozen=True)
class AssetInput:
    code: str
    name: str
    category_id: uuid.UUID
    serial_number: str | None
    location: str
    custodian: str | None
    acquired_on: date
    basis: Basis
    source_journal_id: uuid.UUID
    cost_position: int
    cost_irr: str
    accumulated_position: int | None
    opening_accumulated_irr: str
    evidence: str
    parent_asset_id: uuid.UUID | None = None


@dataclass(frozen=True)
class CommissioningInput:
    in_service_on: date
    method: Method
    life_days: int | None
    residual_irr: str
    evidence: str
    expected_units: str | None = None


@dataclass(frozen=True)
class CustodyInput:
    version: int
    moved_on: date
    location: str
    custodian: str | None
    evidence: str


def _rial(value: str, field: str, *, positive: bool = False) -> Decimal:
    if not _RIAL.fullmatch(value) or (positive and Decimal(value) == 0):
        raise InvalidInputError("provide a supported whole rial amount", field_name=field)
    return Decimal(value)


def lock(session: Session, key: str) -> None:
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))


def category(session: Session, access: CompanyAccess, category_id: uuid.UUID) -> FixedAssetCategory:
    access.require("asset_categories", "view")
    row = session.scalar(
        select(FixedAssetCategory).where(
            FixedAssetCategory.company_id == access.company_id,
            FixedAssetCategory.id == category_id,
        )
    )
    if row is None:
        raise NotFoundError("fixed asset category not found")
    return row


def categories(
    session: Session,
    access: CompanyAccess,
    *,
    offset: int,
    limit: int,
) -> list[FixedAssetCategory]:
    access.require("asset_categories", "view")
    return list(
        session.scalars(
            select(FixedAssetCategory)
            .where(
                FixedAssetCategory.company_id == access.company_id,
            )
            .order_by(FixedAssetCategory.code)
            .offset(offset)
            .limit(limit)
        )
    )


def _require_account(
    accounts: dict[uuid.UUID, ChartAccount],
    identifier: uuid.UUID,
    side: str,
    groups: tuple[str, ...],
    field: str,
    *,
    detail_free: bool = False,
) -> None:
    account = accounts.get(identifier)
    if (
        account is None
        or account.level != "subsidiary"
        or not account.is_active
        or account.normal_balance != side
        or not account.code.startswith(groups)
        or (detail_free and (account.detail1_required or account.detail2_required))
    ):
        raise InvalidInputError(
            "select an active posting account compatible with this asset role",
            field_name=field,
        )


def create_category(
    session: Session,
    access: CompanyAccess,
    values: CategoryInput,
) -> FixedAssetCategory:
    access = lock_current_membership(session, access)
    access.require("asset_categories", "view")
    access.require("asset_categories", "create")
    access.require("chart_of_accounts", "view")
    code = required_text(values.code, "code", maximum=40)
    name = required_text(values.name, "name", maximum=200)
    lock(session, f"didban.fixed_asset.category:{access.company_id}:{code}")
    if (
        session.scalar(
            select(FixedAssetCategory.id).where(
                FixedAssetCategory.company_id == access.company_id,
                FixedAssetCategory.code == code,
            )
        )
        is not None
    ):
        raise ConflictError("asset category code is already registered", field_name="code")
    accumulated, expense = values.accumulated_account_id, values.expense_account_id
    if (accumulated is None) != (expense is None):
        raise InvalidInputError(
            "provide both depreciation accounts for a depreciable category",
            field_name="expense_account_id",
        )
    if (values.life_days is None) != (values.depreciation_method is None):
        raise InvalidInputError(
            "provide both useful life and depreciation method",
            field_name="life_days" if values.life_days is None else "depreciation_method",
        )
    if values.depreciation_method and expense is None:
        raise InvalidInputError(
            "provide both depreciation accounts for a depreciable category",
            field_name="accumulated_account_id",
        )
    chart.lock_chart(session, access.company_id, for_posting=True)
    ids = {
        account_id for account_id in (values.cost_account_id, accumulated, expense) if account_id
    }
    accounts = get_accounts(session, access, ids)
    _require_account(accounts, values.cost_account_id, "debit", ("2",), "cost_account_id")
    if accumulated is not None and expense is not None:
        _require_account(
            accounts, accumulated, "credit", ("2",), "accumulated_account_id", detail_free=True
        )
        _require_account(
            accounts, expense, "debit", ("7", "8"), "expense_account_id", detail_free=True
        )
    row = FixedAssetCategory(
        id=uuid.uuid4(),
        company_id=access.company_id,
        code=code,
        name=name,
        cost_account_id=values.cost_account_id,
        accumulated_account_id=accumulated,
        expense_account_id=expense,
        life_days=values.life_days,
        depreciation_method=values.depreciation_method,
        created_by=access.actor.user_id,
    )
    session.add(row)
    session.flush()
    record_audit(
        session, access, event="fixed_assets.category_created", detail={"category_id": str(row.id)}
    )
    return row


def scoped_assets(access: CompanyAccess) -> Select:
    query = select(FixedAsset).where(FixedAsset.company_id == access.company_id)
    if access.branch_scope != "all":
        query = query.where(FixedAsset.branch_id.in_(access.branch_ids))
    return query


def asset(session: Session, access: CompanyAccess, asset_id: uuid.UUID) -> FixedAsset:
    access.require("asset_register", "view")
    row = session.scalar(scoped_assets(access).where(FixedAsset.id == asset_id))
    if row is None:
        raise NotFoundError("fixed asset not found")
    return row


def assets(
    session: Session,
    access: CompanyAccess,
    *,
    offset: int,
    limit: int,
    scope: Literal["all", "opening", "depreciation"] = "all",
) -> list[FixedAsset]:
    access.require("asset_register", "view")
    query = scoped_assets(access)
    if scope == "opening":
        query = query.where(FixedAsset.basis == "opening")
    elif scope == "depreciation":
        access.require("asset_depreciation", "view")
        query = query.join(
            FixedAssetService,
            and_(
                FixedAssetService.company_id == FixedAsset.company_id,
                FixedAssetService.asset_id == FixedAsset.id,
            ),
        ).where(
            FixedAssetService.method != "nondepreciable",
            ~_posted_retirement().where(
                FixedAssetRetirement.company_id == FixedAsset.company_id,
                FixedAssetRetirement.asset_id == FixedAsset.id,
            ).exists(),
        )
    return list(session.scalars(query.order_by(FixedAsset.code).offset(offset).limit(limit)))


def commissioning(session: Session, row: FixedAsset) -> FixedAssetService | None:
    return session.get(FixedAssetService, (row.company_id, row.id))


def _posted_retirement() -> Select:
    return (
        select(FixedAssetRetirement.retired_on)
        .join(
            Journal,
            and_(
                Journal.company_id == FixedAssetRetirement.company_id,
                Journal.fixed_asset_retirement_id == FixedAssetRetirement.id,
            ),
        )
        .where(
            Journal.posted_at.is_not(None),
        )
    )


def posted_retirement(session: Session, row: FixedAsset) -> date | None:
    return session.scalar(_posted_retirement().where(
        FixedAssetRetirement.company_id == row.company_id,
        FixedAssetRetirement.asset_id == row.id,
    ))


def _custody(row: FixedAsset) -> Select:
    return (
        select(FixedAssetCustody)
        .where(
            FixedAssetCustody.company_id == row.company_id,
            FixedAssetCustody.asset_id == row.id,
        )
        .order_by(FixedAssetCustody.version.desc())
    )


def current_custody(
    session: Session,
    row: FixedAsset,
    as_of: date | None = None,
) -> FixedAssetCustody | None:
    query = _custody(row)
    if as_of is not None:
        query = query.where(FixedAssetCustody.moved_on <= as_of)
    return session.scalar(query.limit(1))


def custody_history(
    session: Session,
    access: CompanyAccess,
    asset_id: uuid.UUID,
    *,
    offset: int,
    limit: int,
) -> list[FixedAssetCustody]:
    row = asset(session, access, asset_id)
    return list(session.scalars(_custody(row).offset(offset).limit(limit)))


def move_custody(
    session: Session,
    access: CompanyAccess,
    asset_id: uuid.UUID,
    values: CustodyInput,
) -> FixedAssetCustody:
    access = lock_current_membership(session, access)
    access.require("asset_custody", "edit")
    row = asset(session, access, asset_id)
    lock(session, f"didban.fixed_asset.activity:{access.company_id}:{row.id}")
    prior = current_custody(session, row)
    version = prior.version if prior else 0
    if values.version != version:
        raise ConflictError("asset custody has changed", field_name="version")
    retired_on = posted_retirement(session, row)
    if retired_on is not None and values.moved_on >= retired_on:
        raise ConflictError("the asset has been retired", field_name="moved_on")
    if values.moved_on < (prior.moved_on if prior else row.recognized_on):
        raise InvalidInputError(
            "the move precedes the last recorded custody", field_name="moved_on"
        )
    saved = FixedAssetCustody(
        company_id=access.company_id,
        asset_id=row.id,
        version=version + 1,
        moved_on=values.moved_on,
        location=required_text(values.location, "location", maximum=200),
        custodian=(
            required_text(values.custodian, "custodian", maximum=200)
            if values.custodian is not None
            else None
        ),
        evidence=required_text(values.evidence, "evidence", maximum=240),
        recorded_by=access.actor.user_id,
    )
    session.add(saved)
    session.flush()
    record_audit(
        session,
        access,
        event="fixed_assets.custody_changed",
        detail={"asset_id": str(row.id), "version": saved.version},
    )
    return saved


def _locked_source(
    session: Session,
    access: CompanyAccess,
    source_id: uuid.UUID,
) -> journals.JournalRecord:
    access.require("journals", "view")
    journal = session.scalar(
        select(Journal)
        .where(Journal.company_id == access.company_id, Journal.id == source_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if journal is None:
        raise NotFoundError("capitalization journal not found")
    source = journals.journal_detail(session, access, source_id)
    if source.revision.is_confidential:
        raise InvalidInputError(
            "use a dedicated capitalization journal for asset registration",
            field_name="source_journal_id",
        )
    if (
        source.journal.posted_at is None
        or source.journal.reverses_id is not None
        or source.links.reversal_id
    ):
        raise InvalidInputError(
            "select an effective posted journal", field_name="source_journal_id"
        )
    require_branch(session, access, source.revision.branch_id, allow_inactive=True)
    return source


def _require_capacity(
    session: Session,
    access: CompanyAccess,
    source: journals.JournalRecord,
    position: int,
    account_id: uuid.UUID | None,
    amount: Decimal,
    *,
    accumulated: bool = False,
) -> None:
    line = next((entry for entry in source.lines if entry.position == position), None)
    column = FixedAsset.accumulated_position if accumulated else FixedAsset.cost_position
    claimed = FixedAsset.opening_accumulated_irr if accumulated else FixedAsset.cost_irr
    allocated = session.scalar(
        select(func.coalesce(func.sum(claimed), 0)).where(
            FixedAsset.company_id == access.company_id,
            FixedAsset.source_journal_id == source.id,
            column == position,
        )
    )
    if (
        line is None
        or line.account_id != account_id
        or line.side != ("credit" if accumulated else "debit")
        or amount + allocated > line.amount_irr
    ):
        raise InvalidInputError(
            "the selected source line cannot cover this amount",
            field_name="accumulated_position" if accumulated else "cost_position",
        )


def _require_register_action(
    access: CompanyAccess, action: Literal["create", "edit", "import"]
) -> None:
    if action == "import":
        access.require("fixed_assets", "create")
        access.require("asset_register", "view")
    else:
        access.require("asset_register", action)


def register(
    session: Session,
    access: CompanyAccess,
    values: AssetInput,
    *,
    action: Literal["create", "import"] = "create",
) -> FixedAsset:
    access = lock_current_membership(session, access)
    _require_register_action(access, action)
    classification = category(session, access, values.category_id)
    source = _locked_source(session, access, values.source_journal_id)
    if source.journal.purchase_invoice_id and session.scalar(
        select(FixedAssetPurchaseUnit.unit_number).where(
            FixedAssetPurchaseUnit.company_id == access.company_id,
            FixedAssetPurchaseUnit.source_journal_id == source.id,
            FixedAssetPurchaseUnit.cost_position == values.cost_position,
        ).limit(1)
    ):
        raise InvalidInputError(
            "complete the asset records from the purchase invoice", field_name="cost_position"
        )
    return register_from_source(session, access, values, classification, source)


def register_from_source(
    session: Session,
    access: CompanyAccess,
    values: AssetInput,
    classification: FixedAssetCategory,
    source: journals.JournalRecord,
    *,
    unit: FixedAssetPurchaseUnit | None = None,
) -> FixedAsset:
    if values.parent_asset_id is not None:
        parent = asset(session, access, values.parent_asset_id)
        lock(session, f"didban.fixed_asset.activity:{access.company_id}:{parent.id}")
        if parent.branch_id != source.revision.branch_id or (
            parent.recognized_on > source.revision.document_date
        ) or posted_retirement(session, parent) is not None:
            raise InvalidInputError(
                "select an active parent asset in the same branch", field_name="parent_asset_id"
            )
    code = required_text(values.code, "code", maximum=40)
    lock(session, f"didban.fixed_asset.code:{access.company_id}:{code}")
    if (
        session.scalar(
            select(FixedAsset.id).where(
                FixedAsset.company_id == access.company_id,
                FixedAsset.code == code,
            )
        )
        is not None
    ):
        raise ConflictError("asset code is already registered", field_name="code")
    cost = _rial(values.cost_irr, "cost_irr", positive=True)
    accumulated = _rial(values.opening_accumulated_irr, "opening_accumulated_irr")
    recognized_on = source.revision.document_date
    is_opening = values.basis == "opening"
    if source.revision.is_opening != is_opening:
        raise InvalidInputError("select the matching recognition basis", field_name="basis")
    if values.acquired_on > recognized_on or (
        not is_opening and values.acquired_on != recognized_on
    ):
        raise InvalidInputError(
            "the acquisition date does not match the posted evidence", field_name="acquired_on"
        )
    if accumulated > cost or (not is_opening and accumulated):
        raise InvalidInputError(
            "invalid opening accumulated depreciation", field_name="opening_accumulated_irr"
        )
    if bool(accumulated) != (values.accumulated_position is not None):
        raise InvalidInputError(
            "select the opening depreciation line for its amount", field_name="accumulated_position"
        )
    _require_capacity(
        session, access, source, values.cost_position, classification.cost_account_id, cost
    )
    if values.accumulated_position is not None:
        _require_capacity(
            session,
            access,
            source,
            values.accumulated_position,
            classification.accumulated_account_id,
            accumulated,
            accumulated=True,
        )
    row = FixedAsset(
        id=uuid.uuid4(),
        company_id=access.company_id,
        category_id=classification.id,
        purchase_line_id=unit.invoice_line_id if unit else None,
        purchase_unit=unit.unit_number if unit else None,
        parent_asset_id=values.parent_asset_id,
        code=code,
        name=required_text(values.name, "name", maximum=200),
        serial_number=required_text(values.serial_number, "serial_number", maximum=120)
        if values.serial_number is not None
        else None,
        location=required_text(values.location, "location", maximum=200),
        custodian=required_text(values.custodian, "custodian", maximum=200)
        if values.custodian is not None
        else None,
        branch_id=source.revision.branch_id,
        acquired_on=values.acquired_on,
        recognized_on=recognized_on,
        basis=values.basis,
        source_journal_id=source.id,
        source_version=source.version,
        cost_position=values.cost_position,
        accumulated_position=values.accumulated_position,
        cost_irr=cost,
        opening_accumulated_irr=accumulated,
        evidence=required_text(values.evidence, "evidence", maximum=240),
        created_by=access.actor.user_id,
    )
    session.add(row)
    session.flush()
    record_audit(session, access, event="fixed_assets.registered", detail={"asset_id": str(row.id)})
    return row


def _capacity(values: CommissioningInput) -> Decimal | None:
    if values.method == "units_of_production":
        return _rial(values.expected_units or "", "expected_units", positive=True)
    if values.expected_units is not None:
        raise InvalidInputError("unexpected production capacity", field_name="expected_units")
    return None


def commission(
    session: Session,
    access: CompanyAccess,
    asset_id: uuid.UUID,
    values: CommissioningInput,
    *,
    action: Literal["edit", "import"] = "edit",
) -> FixedAssetService:
    access = lock_current_membership(session, access)
    _require_register_action(access, action)
    row = asset(session, access, asset_id)
    lock(session, f"didban.fixed_asset.activity:{access.company_id}:{row.id}")
    if posted_retirement(session, row) is not None:
        raise ConflictError("a retired asset cannot be commissioned")
    if commissioning(session, row) is not None:
        raise ConflictError("commissioning evidence is already recorded")
    if values.in_service_on < row.acquired_on or (
        row.opening_accumulated_irr and values.in_service_on >= row.recognized_on
    ):
        raise InvalidInputError(
            "the in-service date conflicts with the source evidence", field_name="in_service_on"
        )
    residual = _rial(values.residual_irr, "residual_irr")
    carrying = row.cost_irr - row.opening_accumulated_irr
    assessment = impairment_basis.latest(session, row)
    if assessment is not None:
        if values.in_service_on <= assessment.effective_on:
            raise ConflictError(
                "the in-service date overlaps a posted assessment", field_name="in_service_on",
            )
        carrying -= assessment.impairment_irr
    if residual > carrying:
        raise InvalidInputError(
            "residual value exceeds the starting carrying amount", field_name="residual_irr"
        )
    expected_units = _capacity(values)
    if values.method != "nondepreciable":
        if values.life_days is None or not 1 <= values.life_days <= MAX_LIFE_DAYS:
            raise InvalidInputError(
                "enter the approved useful life in days", field_name="life_days"
            )
        if values.method in ("declining_balance", "double_declining", "sum_of_years"):
            schedule.validate_life(max(values.in_service_on, row.recognized_on), values.life_days)
        classification = category(session, access, row.category_id)
        if classification.expense_account_id is None:
            raise InvalidInputError(
                "the category requires depreciation accounts", field_name="method"
            )
    elif values.life_days is not None or residual != carrying:
        raise InvalidInputError(
            "record the carrying amount as residual for a nondepreciable asset",
            field_name="residual_irr",
        )
    saved = FixedAssetService(
        company_id=access.company_id,
        asset_id=row.id,
        in_service_on=values.in_service_on,
        method=values.method,
        life_days=values.life_days,
        expected_units=expected_units,
        residual_irr=residual,
        evidence=required_text(values.evidence, "evidence", maximum=240),
        recorded_by=access.actor.user_id,
    )
    session.add(saved)
    session.flush()
    record_audit(
        session, access, event="fixed_assets.commissioned", detail={"asset_id": str(row.id)}
    )
    return saved

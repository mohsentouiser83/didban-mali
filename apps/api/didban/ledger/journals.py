"""Versioned draft preparation, exact approval, and atomic journal posting."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, fields, replace
from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import String, and_, case, cast, func, or_, select, text, tuple_
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, lock_current_membership
from didban.company import service as company_settings
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.fixed_assets import impairment_basis
from didban.fx_rates import carrying, instrument_revaluation, revaluation
from didban.fx_rates import service as rates
from didban.inventory import (
    allowances,
    branch_transfer_evidence,
    linked_purchase_cost_evidence,
    promotional_evidence,
    purchase_cost_reclassification_evidence,
    purchase_transit_evidence,
)
from didban.inventory import opening as opening_inventory
from didban.ledger import (
    adjustment_evidence,
    chart,
    fiscal_carryforward,
    journal_range_locks,
    opening_inputs,
    periods,
    prepayment_recognition,
)
from didban.ledger.journal_inputs import (
    POLICY_VERSION,
    DraftInput,
    DraftKind,
    ManualDraftKind,
    ReplacementInput,
    digest,
    line_amount,
    line_totals,
    money,
    optional_text,
    required_text,
)
from didban.ledger.journal_inputs import (
    LineInput as LineInput,  # noqa: PLC0414 - workbook draft value
)
from didban.ledger.journal_references import (
    ResolvedLine,
    branch_visible,
    get_accounts,
    input_from_line,
    require_branch,
    resolve_branch_lines,
    resolve_lines,
    resolved_from_line,
)
from didban.payroll import loan_evidence, remittances
from didban.persistence.check_models import TreasuryCheck
from didban.persistence.fiscal_close_models import FiscalCarryforward
from didban.persistence.fixed_asset_models import FixedAsset
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.models import (
    ChartAccount,
    ChartAccountRole,
    CompanySettings,
    FiscalMonth,
    FiscalPeriod,
    WorkbookImport,
)
from didban.persistence.reconciliation_models import (
    ReconciliationMatch,
    ReconciliationMatchReversal,
)
from didban.persistence.settlement_models import (
    OpeningInvoice,
    Settlement,
    SettlementAllocation,
    SettlementPosting,
)
from didban.persistence.stage2_models import InventoryStocktake
from didban.persistence.trade_document_models import TradeDocument
from didban.persistence.trade_models import TradeOrder
from didban.persistence.treasury_models import (
    TreasuryChannelReceipt,
    TreasuryChannelReceiptVoid,
    TreasuryDocument,
    TreasuryTransfer,
)
from didban.settlement import adjustments
from didban.trade import sales_commissions

PriorYearTreatment = Literal["prior_period_adjustments", "current_profit_loss"]
PRIOR_PERIOD_ROLE = "prior_period_adjustments"
PURCHASE_RECEIPT_PREFIX = "system:purchase-receipt:"
PURCHASE_INVOICE_PREFIX = "system:purchase-invoice:"
SALES_DISPATCH_PREFIX = "system:sales-dispatch:"
SALES_INVOICE_PREFIX = "system:sales-invoice:"
SALES_RETURN_PREFIX = "system:sales-return:"
PURCHASE_RETURN_PREFIX = "system:purchase-return:"
SETTLEMENT_PREFIX = "system:settlement:"
ADVANCE_APPLICATION_PREFIX = "system:supplier-advance:"
PURCHASE_COST_PREFIX = "system:purchase-cost:"
STOCKTAKE_SHORTAGE_PREFIX = "system:stocktake-shortage:"
TREASURY_DISPATCH_PREFIX = "system:treasury:dispatch:"
TREASURY_RECEIPT_PREFIX = "system:treasury:receipt:"
TreasuryStage = Literal["dispatch", "receipt"]
_TREASURY_STAGES = {
    "dispatch": (TREASURY_DISPATCH_PREFIX, Journal.treasury_dispatch_id),
    "receipt": (TREASURY_RECEIPT_PREFIX, Journal.treasury_receipt_id),
}
OperationalJournalSource = Literal[
    "purchase_receipt", "purchase_invoice", "purchase_cost", "sales_dispatch", "sales_invoice",
    "stocktake", "sales_return", "purchase_return", "advance_application", "payroll_slip",
    "payroll_payment", "fixed_asset_depreciation", "fixed_asset_retirement",
]
_OPERATIONAL_JOURNAL_SOURCES = {
    "purchase_receipt": (PURCHASE_RECEIPT_PREFIX, Journal.purchase_receipt_id),
    "purchase_invoice": (PURCHASE_INVOICE_PREFIX, Journal.purchase_invoice_id),
    "purchase_cost": (PURCHASE_COST_PREFIX, Journal.purchase_cost_id),
    "sales_dispatch": (SALES_DISPATCH_PREFIX, Journal.sales_dispatch_id),
    "sales_invoice": (SALES_INVOICE_PREFIX, Journal.sales_invoice_id),
    "sales_return": (SALES_RETURN_PREFIX, Journal.sales_return_id),
    "purchase_return": (PURCHASE_RETURN_PREFIX, Journal.purchase_return_id),
    "stocktake": (STOCKTAKE_SHORTAGE_PREFIX, Journal.stocktake_id),
    "advance_application": (ADVANCE_APPLICATION_PREFIX, Journal.advance_application_id),
    "payroll_slip": ("system:payroll:accrual:", Journal.payroll_slip_id),
    "payroll_payment": ("system:payroll:payment:", Journal.payroll_payment_id),
    "fixed_asset_depreciation": ("system:asset:depreciation:", Journal.fixed_asset_depreciation_id),
    "fixed_asset_retirement": ("system:asset:retirement:", Journal.fixed_asset_retirement_id),
}
# Groups 6-8 of the commercial chart (D25) hold income, cost of sales, and expenses.
_PROFIT_LOSS_GROUPS = fiscal_carryforward.PROFIT_LOSS_GROUPS
_TEHRAN = ZoneInfo("Asia/Tehran")
_LOCAL_DIGITS = "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩"
_ASCII_DIGITS = "01234567890123456789"
_OPENING_DATE_ERROR = "an opening journal is dated on the first day of its fiscal year"


def _require_single_opening(
    session: Session, access: CompanyAccess, journal: Journal, revision: JournalVersion
) -> None:
    """D31: a fiscal year has at most one effective posted opening journal."""
    if journal.kind != "opening":
        return
    fiscal_carryforward.opening_slot(session, access.company_id, revision.fiscal_year)
    fiscal_carryforward.opening_available(session, access.company_id, revision.fiscal_year)
    fiscal_carryforward.require_unreserved_opening(
        session, access.company_id, revision.fiscal_year, journal.id,
    )


@dataclass(frozen=True)
class PostingLinks:
    reversal_id: uuid.UUID | None = None
    replacement_id: uuid.UUID | None = None


@dataclass(frozen=True)
class AssetPosting:
    module: Literal["asset_depreciation", "asset_impairment", "asset_retirement"]
    asset_id: uuid.UUID
    fiscal_year: int | None = None
    month: int | None = None


@dataclass(frozen=True)
class JournalRecord:
    journal: Journal
    revision: JournalVersion
    lines: tuple[JournalLine, ...]
    replacement_lines: tuple[JournalLine, ...]
    links: PostingLinks
    source_kind: str | None = None
    can_post: bool = False
    asset_posting: AssetPosting | None = None

    @property
    def id(self) -> uuid.UUID:
        return self.journal.id

    @property
    def version(self) -> int:
        return self.revision.version

    @property
    def digest(self) -> str:
        return self.revision.digest


@dataclass(frozen=True)
class PreparedRevision:
    document_date: date
    fiscal_year: int
    branch_id: uuid.UUID | None
    description: str
    correction_reason: str | None
    replacement_description: str | None
    is_opening: bool
    is_confidential: bool
    display_unit: str
    settings_version: int
    template: dict[str, object]
    lines: tuple[ResolvedLine, ...]
    replacement_lines: tuple[ResolvedLine, ...] = ()
    prior_year_treatment: PriorYearTreatment | None = None
    treatment_reason: str | None = None
    operation: dict[str, object] | None = None
    currency_code: str | None = None
    rate_effective_date: date | None = None
    rate_version: int | None = None
    rate_irr: Decimal | None = None
    rate_source: str | None = None
    original_currency_amount: Decimal | None = None


def _write_access(session: Session, access: CompanyAccess, *actions: str) -> CompanyAccess:
    current = lock_current_membership(session, access)
    for action in actions:
        current.require("journals", action)
    return current


def _visible_revision(access: CompanyAccess, revision: JournalVersion) -> bool:
    return branch_visible(access, revision.branch_id) and (
        not revision.is_confidential or access.can("payroll", "view")
    )


def allowed_revisions(access: CompanyAccess, *, lines: bool = False) -> tuple:
    conditions = []
    if access.branch_scope != "all":
        branch = fiscal_carryforward.line_branch() if lines else JournalVersion.branch_id
        conditions.append(branch.in_(access.branch_ids))
    if not access.can("payroll", "view"):
        conditions.append(JournalVersion.is_confidential.is_(False))
    return tuple(conditions)


def current_revision_join() -> object:
    return and_(
        JournalVersion.company_id == Journal.company_id,
        JournalVersion.journal_id == Journal.id,
        JournalVersion.version == Journal.current_version,
    )


def _get_revision(
    session: Session,
    access: CompanyAccess,
    journal: Journal,
    version: int | None = None,
) -> JournalVersion:
    revision = session.get(
        JournalVersion,
        (
            access.company_id,
            journal.id,
            version if version is not None else journal.current_version,
        ),
    )
    if revision is None or not _visible_revision(access, revision):
        raise NotFoundError("journal not found")
    return revision


def _get_journal(
    session: Session, access: CompanyAccess, journal_id: uuid.UUID, *, lock: bool = False
) -> Journal:
    journal = session.get(Journal, journal_id, with_for_update=lock or None, populate_existing=lock)
    if journal is None or journal.company_id != access.company_id:
        raise NotFoundError("journal not found")
    return journal


def _lines(session: Session, revision: JournalVersion) -> tuple[JournalLine, ...]:
    return tuple(
        session.scalars(
            select(JournalLine)
            .where(
                JournalLine.company_id == revision.company_id,
                JournalLine.journal_id == revision.journal_id,
                JournalLine.version == revision.version,
            )
            .order_by(JournalLine.is_replacement, JournalLine.position)
        )
    )


def _links(session: Session, access: CompanyAccess, journal: Journal) -> PostingLinks:
    original_id = journal.reverses_id or journal.id
    rows = session.execute(
        select(Journal.id, Journal.kind)
        .join(JournalVersion, current_revision_join())
        .where(
            Journal.company_id == access.company_id,
            Journal.posted_at.is_not(None),
            (Journal.reverses_id == original_id) | (Journal.replaces_id == original_id),
            *allowed_revisions(access),
        )
    )
    links = {kind: journal_id for journal_id, kind in rows}
    return PostingLinks(links.get("reversal"), links.get("replacement"))


def _record(
    session: Session,
    access: CompanyAccess,
    journal: Journal,
    revision: JournalVersion | None = None,
    *,
    include_links: bool = True,
    lines: tuple[JournalLine, ...] | None = None,
) -> JournalRecord:
    revision = revision or _get_revision(session, access, journal)
    saved = _lines(session, revision) if lines is None else lines
    source_kind = None
    if journal.source_id is not None:
        source_kind = session.scalar(select(WorkbookImport.kind).where(
            WorkbookImport.company_id == access.company_id,
            WorkbookImport.id == journal.source_id,
        ))
    can_post, asset_posting = _posting_options(access, journal, revision)
    return JournalRecord(
        journal,
        revision,
        tuple(line for line in saved if not line.is_replacement),
        tuple(line for line in saved if line.is_replacement),
        _links(session, access, journal) if include_links else PostingLinks(),
        source_kind,
        can_post,
        asset_posting,
    )


def journal_detail(
    session: Session,
    access: CompanyAccess,
    journal_id: uuid.UUID,
    *,
    version: int | None = None,
) -> JournalRecord:
    access.require("journals", "view")
    journal = _get_journal(session, access, journal_id)
    current = _get_revision(session, access, journal)
    revision = _get_revision(session, access, journal, version) if version is not None else current
    return _record(session, access, journal, revision)


def lock_opening_source(
    session: Session, access: CompanyAccess, journal_id: uuid.UUID,
) -> JournalRecord:
    access.require("journals", "view")
    journal = _get_journal(session, access, journal_id, lock=True)
    record = _record(session, access, journal)
    if (
        not record.revision.is_opening or record.revision.is_confidential
        or journal.posted_at is None or journal.reverses_id is not None
        or record.links.reversal_id is not None
    ):
        raise InvalidInputError(
            "select an effective posted opening journal", field_name="source_journal_id"
        )
    return record


def journal_versions(session: Session, access: CompanyAccess, journal_id: uuid.UUID) -> list[int]:
    access.require("journals", "view")
    journal = _get_journal(session, access, journal_id)
    _get_revision(session, access, journal)
    return list(
        session.scalars(
            select(JournalVersion.version)
            .where(
                JournalVersion.company_id == access.company_id,
                JournalVersion.journal_id == journal.id,
                *allowed_revisions(access),
            )
            .order_by(JournalVersion.version.desc())
        )
    )


def _current_lines():
    return (
        JournalLine.company_id == JournalVersion.company_id,
        JournalLine.journal_id == JournalVersion.journal_id,
        JournalLine.version == JournalVersion.version,
    )


def _detail_labels():
    pair = func.json_build_array(JournalLine.detail1_label, JournalLine.detail2_label)
    ordered = aggregate_order_by(pair, JournalLine.is_replacement, JournalLine.position)
    return (
        select(func.json_agg(ordered))
        .where(*_current_lines())
        .correlate(JournalVersion)
        .scalar_subquery()
    )


def _distinct_labels(pairs: list[list[str | None]] | None) -> list[str]:
    return list(dict.fromkeys(label for pair in pairs or [] for label in pair if label))


def _query_journal_list(
    access: CompanyAccess,
    *,
    fiscal_year: int | None,
    status: Literal["draft", "posted"] | None,
    search: str | None = None,
    detail: str | None = None,
    detail_exact: bool = False,
):
    statement = (
        select(Journal, JournalVersion)
        .join(JournalVersion, current_revision_join())
        .where(Journal.company_id == access.company_id, *allowed_revisions(access))
        .order_by(JournalVersion.document_date.desc(), Journal.created_at.desc(), Journal.id.desc())
    )
    if fiscal_year is not None:
        statement = statement.where(JournalVersion.fiscal_year == fiscal_year)
    if status is not None:
        statement = statement.where(
            Journal.posted_at.is_not(None) if status == "posted" else Journal.posted_at.is_(None)
        )
    if search and (term := search.strip()):
        identifier_term = term.translate(str.maketrans(_LOCAL_DIGITS, _ASCII_DIGITS))
        statement = statement.where(
            or_(
                Journal.number.icontains(identifier_term, autoescape=True),
                ("D-" + cast(Journal.id, String)).icontains(identifier_term, autoescape=True),
                JournalVersion.description.icontains(term, autoescape=True),
            )
        )
    if detail and (label := detail.strip()):
        source = _LOCAL_DIGITS + "يك"
        target = _ASCII_DIGITS + "یک"
        label = label.translate(str.maketrans(source, target))
        columns = (
            func.translate(column, source, target)
            for column in (JournalLine.detail1_label, JournalLine.detail2_label)
        )
        matches = [
            column == label if detail_exact else column.icontains(label, autoescape=True)
            for column in columns
        ]
        statement = statement.where(
            select(1).where(*_current_lines(), or_(*matches)).correlate(JournalVersion).exists()
        )
    return statement


def _posting_sources(journal: Journal, revision: JournalVersion) -> dict[str, uuid.UUID | None]:
    """Sources that require their own posting workflow and dependent effects."""
    return {
        "purchase receipt": journal.purchase_receipt_id,
        "purchase invoice": journal.purchase_invoice_id,
        "purchase cost": journal.purchase_cost_id,
        "stocktake": journal.stocktake_id,
        "sales dispatch": journal.sales_dispatch_id,
        "sales invoice": journal.sales_invoice_id,
        "sales return": journal.sales_return_id,
        "purchase return": journal.purchase_return_id,
        "settlement": journal.settlement_id,
        "advance application": journal.advance_application_id,
        "treasury dispatch": journal.treasury_dispatch_id,
        "treasury receipt": journal.treasury_receipt_id,
        "treasury document": journal.treasury_document_id,
        "payroll slip": journal.payroll_slip_id,
        "payroll payment": journal.payroll_payment_id,
        "fixed asset depreciation": journal.fixed_asset_depreciation_id,
        "fixed asset retirement": journal.fixed_asset_retirement_id,
        "fixed asset impairment": (
            uuid.UUID(revision.operation["asset_id"])
            if impairment_basis.managed(revision.operation) else None
        ),
        "employee loan": (
            uuid.UUID(revision.operation["loan_id"])
            if loan_evidence.managed(revision.operation) else None
        ),
        "branch inventory transfer": (
            uuid.UUID(revision.operation["transfer_id"])
            if branch_transfer_evidence.managed(revision.operation) else None
        ),
        "promotional inventory issue": (
            uuid.UUID(revision.operation["issue_id"])
            if promotional_evidence.managed(revision.operation) else None
        ),
        "purchase transit arrival": (
            uuid.UUID(revision.operation["arrival_id"])
            if purchase_transit_evidence.managed(revision.operation) else None
        ),
        "linked purchase cost": (
            uuid.UUID(revision.operation["correction_id"])
            if linked_purchase_cost_evidence.managed(revision.operation) else None
        ),
        "purchase cost reclassification": (
            uuid.UUID(revision.operation["source_id"])
            if purchase_cost_reclassification_evidence.managed(revision.operation) else None
        ),
        "sales commission": (
            uuid.UUID(revision.operation["invoice_id"])
            if sales_commissions.managed(revision.operation) else None
        ),
    }


@dataclass(frozen=True)
class JournalSummary:
    id: uuid.UUID
    provisional_number: str
    number: str | None
    status: Literal["draft", "posted"]
    kind: str
    document_date: date
    display_unit: str
    total_debit_irr: str
    detail_labels: list[str]
    version: int
    digest: str
    can_post: bool
    asset_posting: AssetPosting | None


def _posting_options(
    access: CompanyAccess, journal: Journal, revision: JournalVersion,
) -> tuple[bool, AssetPosting | None]:
    if (
        journal.posted_at is not None or revision.version != journal.current_version
        or not access.can("journals", "approve") or not access.can("journals", "post")
    ):
        return False, None
    sources = _posting_sources(journal, revision)
    if not any(sources.values()):
        return True, None
    if not access.can("asset_register", "view"):
        return False, None
    operation = revision.operation or {}
    if journal.fixed_asset_depreciation_id:
        quote = operation["quote"]
        target = AssetPosting(
            "asset_depreciation", uuid.UUID(quote["asset_id"]),
            quote["fiscal_year"], quote["month"],
        )
    elif sources["fixed asset impairment"]:
        target = AssetPosting("asset_impairment", uuid.UUID(operation["asset_id"]))
    elif journal.fixed_asset_retirement_id and (
        not operation.get("proceeds_irr") or access.can("treasury", "approve")
    ):
        target = AssetPosting("asset_retirement", uuid.UUID(operation["asset_id"]))
    else:
        return False, None
    if not access.can(target.module, "view") or not access.can(target.module, "approve"):
        return False, None
    return True, target


def list_summaries(
    session: Session, access: CompanyAccess, *, fiscal_year: int | None,
    status: Literal["draft", "posted"] | None, search: str | None, offset: int, limit: int,
    detail: str | None = None, detail_exact: bool = False,
) -> list[JournalSummary]:
    access.require("journals", "view")
    debit = select(func.coalesce(func.sum(JournalLine.amount_irr), 0)).where(
        *_current_lines(),
        JournalLine.is_replacement.is_(False),
        JournalLine.side == "debit",
    ).correlate(JournalVersion).scalar_subquery()
    statement = _query_journal_list(
        access, fiscal_year=fiscal_year, status=status, search=search,
        detail=detail, detail_exact=detail_exact,
    ).with_only_columns(
        Journal, JournalVersion, debit, _detail_labels(),
    ).offset(offset).limit(limit)
    summaries = []
    for journal, revision, amount, pairs in session.execute(statement):
        can_post, asset_posting = _posting_options(access, journal, revision)
        summaries.append(JournalSummary(
            id=journal.id,
            provisional_number=f"D-{journal.id}",
            number=journal.number if journal.posted_at else None,
            status="posted" if journal.posted_at else "draft",
            kind=journal.kind,
            document_date=revision.document_date,
            display_unit=revision.display_unit,
            total_debit_irr=money(amount),
            detail_labels=_distinct_labels(pairs),
            version=revision.version,
            digest=revision.digest,
            can_post=can_post,
            asset_posting=asset_posting,
        ))
    return summaries


def list_journals(
    session: Session,
    access: CompanyAccess,
    *,
    fiscal_year: int | None,
    status: Literal["draft", "posted"] | None,
    search: str | None = None,
    offset: int,
    limit: int,
) -> list[JournalRecord]:
    access.require("journals", "view")
    statement = _query_journal_list(access, fiscal_year=fiscal_year, status=status, search=search)
    statement = statement.offset(offset).limit(limit)
    entries = session.execute(statement).all()
    if not entries:
        return []
    combined = session.scalars(
        select(JournalLine)
        .where(
            JournalLine.company_id == access.company_id,
            tuple_(JournalLine.journal_id, JournalLine.version).in_(
                [(journal.id, revision.version) for journal, revision in entries]
            ),
        )
        .order_by(JournalLine.is_replacement, JournalLine.position)
    )
    by_revision: dict[tuple[uuid.UUID, int], list[JournalLine]] = {}
    for line in combined:
        by_revision.setdefault((line.journal_id, line.version), []).append(line)
    return [
        _record(
            session,
            access,
            journal,
            revision,
            include_links=False,
            lines=tuple(by_revision.get((journal.id, revision.version), ())),
        )
        for journal, revision in entries
    ]


def journal_export_rows(
    session: Session,
    access: CompanyAccess,
    *,
    fiscal_year: int | None,
    status: Literal["draft", "posted"] | None,
    search: str | None = None,
    detail: str | None = None,
    detail_exact: bool = False,
) -> list[tuple[Journal, JournalVersion, Decimal, Decimal, list[str]]]:
    access.require("journals", "export")
    statement = _query_journal_list(
        access, fiscal_year=fiscal_year, status=status, search=search,
        detail=detail, detail_exact=detail_exact,
    )
    statement = (
        statement.add_columns(
            func.sum(case((JournalLine.side == "debit", JournalLine.amount_irr), else_=0)),
            func.sum(case((JournalLine.side == "credit", JournalLine.amount_irr), else_=0)),
            _detail_labels(),
        )
        .join(
            JournalLine,
            and_(
                *_current_lines(),
                JournalLine.is_replacement.is_(False),
            ),
        )
        .group_by(
            Journal.id, JournalVersion.company_id, JournalVersion.journal_id, JournalVersion.version
        )
    )
    return [
        (journal, revision, debit, credit, _distinct_labels(pairs))
        for journal, revision, debit, credit, pairs in session.execute(statement)
    ]


def _period_for_date(session: Session, company_id: uuid.UUID, day: date) -> FiscalPeriod:
    statement = select(FiscalPeriod).where(
        FiscalPeriod.company_id == company_id,
        FiscalPeriod.start_date <= day,
        FiscalPeriod.end_date >= day,
    )
    period = session.scalar(statement)
    if period is None:
        raise InvalidInputError("create a fiscal period for this date", field_name="document_date")
    # A closed period blocks posting only; drafts stay preparable (financial rules, D30).
    return period


def _currency_evidence(
    session: Session,
    access: CompanyAccess,
    value: DraftInput,
    lines: tuple[ResolvedLine, ...],
    day: date,
) -> tuple[str | None, date | None, int | None, Decimal | None, str | None, Decimal | None]:
    if value.currency_code is None:
        if any((value.rate_effective_date, value.rate_version, value.rate_irr, value.rate_source)):
            raise InvalidInputError("rate evidence requires a currency", field_name="currency_code")
        return None, None, None, None, None, None
    if value.currency_code.upper() == "IRR" or not all(
        (value.rate_effective_date, value.rate_version, value.rate_irr, value.rate_source)
    ):
        raise InvalidInputError(
            "complete exchange rate evidence is required", field_name="rate_version"
        )
    rate = rates.require_stored_rate(
        session, access.company_id, value.currency_code.upper(),
        value.rate_effective_date, value.rate_version, rate_irr=value.rate_irr,
        source=value.rate_source, target_date=day, field_name="rate_version",
    )
    with localcontext(prec=65):
        original = sum((Decimal(line.value.amount_currency or "0") for line in lines), Decimal(0))
    if original >= Decimal("1e20"):
        raise InvalidInputError("journal exceeds the original currency limit", field_name="lines")
    return (
        rate.currency_code,
        rate.effective_date,
        rate.version,
        rate.rate_irr,
        rate.source,
        original,
    )


def _prepare(
    session: Session,
    access: CompanyAccess,
    kind: DraftKind,
    value: DraftInput,
    *,
    line_branches: tuple[uuid.UUID | None, ...] = (),
    zero_opening: bool = False,
) -> PreparedRevision:
    day = value.document_date or datetime.now(_TEHRAN).date()
    period = _period_for_date(session, access.company_id, day)
    if kind == "opening" and day != period.start_date:
        raise InvalidInputError(_OPENING_DATE_ERROR, field_name="document_date")
    require_branch(session, access, value.branch_id)
    description = optional_text(value.description, "description")
    if zero_opening:
        lines, is_confidential = (), False
    elif line_branches:
        lines, is_confidential = resolve_branch_lines(session, access, value.lines, line_branches)
    else:
        lines, is_confidential = resolve_lines(session, access, value.lines, value.branch_id)
    currency_code, rate_date, rate_version, rate_irr, rate_source, original = _currency_evidence(
        session, access, value, lines, day,
    )
    settings = company_settings.ensure_settings(session, access)
    if currency_code is None:
        if any(line.value.amount_currency or line.value.currency_code for line in lines):
            raise InvalidInputError(
                "currency amount requires currency evidence", field_name="currency_code"
            )
    else:
        if rate_irr is None:
            raise InvalidInputError("confirmed rate is required", field_name="rate_version")
        normalized: list[ResolvedLine] = []
        for index, line in enumerate(lines):
            if line.value.amount_currency is None:
                raise InvalidInputError(
                    "currency amount is required on every foreign-currency line",
                    field_name=f"lines.{index}.amount_currency",
                )
            amount_currency = Decimal(line.value.amount_currency)
            with localcontext(prec=65):
                matches_rate = (
                    0 < amount_currency < Decimal("1e20")
                    and amount_currency == amount_currency.quantize(Decimal("1e-10"))
                    and amount_currency * rate_irr == line.amount_irr
                )
            if not matches_rate:
                raise InvalidInputError(
                    "currency amount and IRR amount do not match the confirmed rate",
                    field_name=f"lines.{index}.amount_currency",
                )
            if line.value.currency_code and line.value.currency_code.upper() != currency_code:
                raise InvalidInputError(
                    "the line must use the journal currency",
                    field_name=f"lines.{index}.currency_code",
                )
            normalized.append(
                replace(
                    line,
                    value=replace(line.value, currency_code=currency_code),
                    amount_currency=amount_currency,
                    currency_code=currency_code,
                )
            )
        lines = tuple(normalized)
    return PreparedRevision(
        document_date=day,
        fiscal_year=period.fiscal_year,
        branch_id=value.branch_id,
        description=description,
        correction_reason=None,
        replacement_description=None,
        is_opening=kind == "opening",
        is_confidential=is_confidential,
        display_unit=settings.display_unit,
        settings_version=settings.version,
        template={},
        lines=lines,
        currency_code=currency_code,
        rate_effective_date=rate_date,
        rate_version=rate_version,
        rate_irr=rate_irr,
        rate_source=rate_source,
        original_currency_amount=original,
    )


def _revision_digest(journal: Journal, version: int, material: dict[str, object]) -> str:
    return digest(
        (
            journal.company_id,
            journal.id,
            journal.kind,
            journal.source_id
            or journal.purchase_receipt_id
            or journal.purchase_invoice_id
            or journal.purchase_cost_id
            or journal.stocktake_id
            or journal.sales_dispatch_id
            or journal.sales_invoice_id
            or journal.sales_return_id
            or journal.purchase_return_id
            or journal.settlement_id
            or journal.advance_application_id
            or journal.treasury_dispatch_id
            or journal.treasury_receipt_id
            or journal.treasury_document_id
            or journal.payroll_slip_id
            or journal.payroll_payment_id
            or journal.fixed_asset_depreciation_id
            or journal.fixed_asset_retirement_id,
            journal.template_origin_id,
            journal.reverses_id,
            journal.replaces_id,
            version,
            POLICY_VERSION,
            material,
        )
    )


def _revision_material(prepared: PreparedRevision) -> dict[str, object]:
    material = asdict(prepared)
    if prepared.operation is None:
        del material["operation"]
    return material


def _save_revision(
    session: Session,
    access: CompanyAccess,
    *,
    journal: Journal,
    version: int,
    prepared: PreparedRevision,
) -> JournalVersion:
    material = _revision_material(prepared)
    approval_digest = _revision_digest(journal, version, material)
    data = {
        name: value
        for name, value in material.items()
        if name not in ("lines", "replacement_lines")
    }
    revision = JournalVersion(
        company_id=access.company_id,
        journal_id=journal.id,
        version=version,
        digest=approval_digest,
        policy_version=POLICY_VERSION,
        created_by=access.actor.user_id,
        **data,
    )
    session.add(revision)
    session.flush()
    for is_replacement, lines in ((False, prepared.lines), (True, prepared.replacement_lines)):
        for line in lines:
            values = {
                field.name: getattr(line, field.name)
                for field in fields(line)
                if field.name not in ("value", "amount_currency", "currency_code")
            }
            line_values = asdict(line.value)
            line_values.pop("amount_currency", None)
            line_values.pop("currency_code", None)
            session.add(
                JournalLine(
                    company_id=access.company_id,
                    journal_id=journal.id,
                    version=version,
                    is_replacement=is_replacement,
                    **values,
                    **line_values,
                    amount_currency=line.amount_currency,
                    currency_code=line.currency_code,
                )
            )
    session.flush()
    return revision


def _request(
    session: Session, access: CompanyAccess, request_key: str, request_hash: str,
    *, allow_system: bool = False,
) -> tuple[str, Journal | None]:
    key = required_text(request_key, "request_key", maximum=120)
    if key.startswith("system:") and not allow_system:
        raise InvalidInputError("reserved request identity", field_name="request_key")
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:request, 0))"),
        {"request": f"didban.journals:{access.company_id}:{key}"},
    )
    saved = session.scalar(
        select(Journal).where(
            Journal.company_id == access.company_id,
            Journal.request_key == key,
        )
    )
    if saved is not None and (
        saved.request_digest != request_hash or saved.created_by != access.actor.user_id
    ):
        raise ConflictError("journal request is already in use", field_name="request_key")
    return key, saved


def _insert_draft(
    session: Session,
    access: CompanyAccess,
    *,
    request_key: str,
    request_hash: str,
    kind: str,
    prepared: PreparedRevision,
    source_id: uuid.UUID | None = None,
    purchase_receipt_id: uuid.UUID | None = None,
    purchase_invoice_id: uuid.UUID | None = None,
    purchase_cost_id: uuid.UUID | None = None,
    stocktake_id: uuid.UUID | None = None,
    sales_dispatch_id: uuid.UUID | None = None,
    sales_invoice_id: uuid.UUID | None = None,
    sales_return_id: uuid.UUID | None = None,
    purchase_return_id: uuid.UUID | None = None,
    settlement_id: uuid.UUID | None = None,
    advance_application_id: uuid.UUID | None = None,
    treasury_dispatch_id: uuid.UUID | None = None,
    treasury_receipt_id: uuid.UUID | None = None,
    treasury_document_id: uuid.UUID | None = None,
    payroll_slip_id: uuid.UUID | None = None,
    payroll_payment_id: uuid.UUID | None = None,
    fixed_asset_depreciation_id: uuid.UUID | None = None,
    fixed_asset_retirement_id: uuid.UUID | None = None,
    template_origin_id: uuid.UUID | None = None,
    reverses_id: uuid.UUID | None = None,
    replaces_id: uuid.UUID | None = None,
) -> tuple[Journal, JournalVersion]:
    journal = Journal(
        id=uuid.uuid4(),
        company_id=access.company_id,
        request_key=request_key,
        request_digest=request_hash,
        kind=kind,
        current_version=1,
        source_id=source_id,
        purchase_receipt_id=purchase_receipt_id,
        purchase_invoice_id=purchase_invoice_id,
        purchase_cost_id=purchase_cost_id,
        stocktake_id=stocktake_id,
        sales_dispatch_id=sales_dispatch_id,
        sales_invoice_id=sales_invoice_id,
        sales_return_id=sales_return_id,
        purchase_return_id=purchase_return_id,
        settlement_id=settlement_id,
        advance_application_id=advance_application_id,
        treasury_dispatch_id=treasury_dispatch_id,
        treasury_receipt_id=treasury_receipt_id,
        treasury_document_id=treasury_document_id,
        payroll_slip_id=payroll_slip_id,
        payroll_payment_id=payroll_payment_id,
        fixed_asset_depreciation_id=fixed_asset_depreciation_id,
        fixed_asset_retirement_id=fixed_asset_retirement_id,
        template_origin_id=template_origin_id,
        reverses_id=reverses_id,
        replaces_id=replaces_id,
        created_by=access.actor.user_id,
    )
    revision = _save_revision(session, access, journal=journal, version=1, prepared=prepared)
    session.add(journal)
    session.flush()
    return journal, revision


def _create_draft(
    session: Session,
    access: CompanyAccess,
    *,
    request_key: str,
    kind: DraftKind,
    draft: DraftInput,
    source_id: uuid.UUID | None = None,
    template_origin_id: uuid.UUID | None = None,
    operation: dict[str, object] | None = None,
    allow_system: bool = False,
    confidential: bool = False,
) -> JournalRecord:
    material = (kind, source_id, template_origin_id, asdict(draft))
    request_hash = digest(material if operation is None else (*material, operation))
    key, saved = _request(session, access, request_key, request_hash, allow_system=allow_system)
    if saved is not None:
        return _record(session, access, saved)
    if kind == "opening":
        day = draft.document_date or datetime.now(_TEHRAN).date()
        period = _period_for_date(session, access.company_id, day)
        fiscal_carryforward.opening_slot(session, access.company_id, period.fiscal_year)
    normal = _prepare(
        session, access, kind, draft,
        zero_opening=kind == "opening" and bool((operation or {}).get("zero_opening")),
    )
    if kind == "opening":
        if (operation or {}).get("zero_opening") and opening_inputs.has_nonzero(
            session, access.company_id, normal.fiscal_year,
        ):
            raise ConflictError("nonzero opening inputs exist", field_name=opening_inputs.SOURCE)
        fiscal_carryforward.require_unreserved_opening(
            session, access.company_id, normal.fiscal_year,
        )
    prepared = replace(
        normal, operation=operation, is_confidential=normal.is_confidential or confidential,
    )
    journal, revision = _insert_draft(
        session,
        access,
        request_key=key,
        request_hash=request_hash,
        kind=kind,
        prepared=prepared,
        source_id=source_id,
        template_origin_id=template_origin_id,
    )
    return _record(session, access, journal, revision)


def create_draft(
    session: Session,
    access: CompanyAccess,
    *,
    request_key: str,
    kind: ManualDraftKind,
    draft: DraftInput,
) -> JournalRecord:
    access = _write_access(session, access, "create")
    return _create_draft(
        session, access, request_key=request_key, kind=kind, draft=draft, source_id=None
    )


def _require_balanced_opening(balances: DraftInput) -> None:
    debit, credit = line_totals(
        (line.side, line_amount(line, f"lines.{index}.amount"))
        for index, line in enumerate(balances.lines)
    )
    if debit != credit:
        raise InvalidInputError("opening balances must balance", field_name="lines")


def create_initial_opening(
    session: Session,
    access: CompanyAccess,
    *,
    fiscal_year: int,
    request_key: str,
    balances: DraftInput,
    zero_balance_confirmed: bool = False,
    opening_inputs_token: str | None = None,
    opening_line_branches: tuple[uuid.UUID | None, ...] | None = None,
) -> JournalRecord:
    access = _write_access(session, access, "create")
    period = fiscal_carryforward.period_for_year(session, access.company_id, fiscal_year)
    if balances.document_date is not None and balances.document_date != period.start_date:
        raise InvalidInputError(_OPENING_DATE_ERROR, field_name="document_date")
    if opening_inputs_token is not None:
        if zero_balance_confirmed:
            raise InvalidInputError(
                "select one opening input method", field_name=opening_inputs.SOURCE,
            )
        return _create_opening_from_records(
            session, access, fiscal_year, request_key, balances, opening_inputs_token,
            opening_line_branches,
        )
    if opening_line_branches is not None:
        raise InvalidInputError(
            "branch allocations require reviewed opening inputs", field_name="lines"
        )
    if zero_balance_confirmed:
        if access.branch_scope != "all":
            raise PermissionDeniedError("zero opening requires all-branch scope")
        if balances.lines or balances.branch_id is not None or balances.currency_code is not None:
            raise InvalidInputError(
                "zero opening must be company-wide and have no lines", field_name="lines",
            )
        if any((balances.rate_effective_date, balances.rate_version,
                balances.rate_irr, balances.rate_source)):
            raise InvalidInputError(
                "zero opening cannot have currency evidence", field_name="currency_code",
            )
    else:
        _require_balanced_opening(balances)
    default_description = (
        "افتتاحیهٔ بدون مانده" if zero_balance_confirmed else "مانده‌های افتتاحیه اولیه"
    )
    draft = replace(
        balances, document_date=period.start_date,
        description=balances.description or default_description,
    )
    return _create_draft(
        session, access, request_key=request_key, kind="opening", draft=draft,
        operation={"zero_opening": True} if zero_balance_confirmed else None,
    )


def _create_opening_from_records(
    session: Session, access: CompanyAccess, fiscal_year: int,
    request_key: str, balances: DraftInput, token: str,
    manual_branches: tuple[uuid.UUID | None, ...] | None,
) -> JournalRecord:
    if balances.currency_code or any(line.amount_currency for line in balances.lines):
        raise InvalidInputError("use rial amounts for opening inputs", field_name="currency_code")
    if access.branch_scope != "all":
        raise PermissionDeniedError("opening from records requires all-branch scope")
    if manual_branches is None:
        manual_branches = (balances.branch_id,) * len(balances.lines)
    if len(manual_branches) != len(balances.lines):
        raise InvalidInputError("each opening row needs a branch allocation", field_name="lines")
    material = digest(
        (opening_inputs.SOURCE, fiscal_year, token, asdict(balances), manual_branches)
    )
    key, saved = _request(session, access, request_key, material)
    if saved is not None:
        return _record(session, access, saved)
    period = opening_inputs.lock_available(session, access, fiscal_year)
    chart.lock_chart(session, access.company_id, for_posting=True)
    rows = opening_inputs.require_review(session, access, fiscal_year, token)
    sourced = [(row.branch_id, row.line) for row in rows if row.line is not None]
    source_keys = {
        (line.account_id, line.detail1_id, line.detail2_id) for _, line in sourced
    }
    if any(
        (line.account_id, line.detail1_id, line.detail2_id) in source_keys
        for line in balances.lines
    ):
        raise InvalidInputError("an opening input is already included", field_name="lines")
    branches = manual_branches + tuple(branch for branch, _ in sourced)
    draft = replace(
        balances, document_date=period.start_date, branch_id=None,
        description=balances.description or "مانده‌های شروع کار",
        lines=balances.lines + tuple(line for _, line in sourced),
    )
    _require_balanced_opening(draft)
    opening_inputs.require_balanced_branches(draft.lines, branches)
    prepared = _prepare(
        session, access, "opening", draft,
        line_branches=branches,
    )
    prepared = replace(prepared, operation={
        opening_inputs.SOURCE: token, **fiscal_carryforward.branch_evidence(branches),
    })
    journal, revision = _insert_draft(
        session, access, request_key=key, request_hash=material,
        kind="opening", prepared=prepared,
    )
    return _record(session, access, journal, revision)


def _fiscal_assessment(session: Session, access: CompanyAccess, year: int) -> dict:
    # Year-end controls use the ledger's read services.
    from didban.ledger import fiscal_close_controls  # noqa: PLC0415

    return fiscal_close_controls.assessment(session, access, year)


def prepare_fiscal_close(
    session: Session,
    access: CompanyAccess,
    *,
    year: int,
    request_key: str,
    reason: str,
) -> JournalRecord:
    access = _write_access(session, access, "view", "create")
    fiscal_carryforward.require_access(access)
    reason = required_text(reason, "reason")
    request_hash = digest((fiscal_carryforward.CLOSE, year, reason))
    key, saved = _request(session, access, request_key, request_hash)
    if saved is not None:
        return _record(session, access, saved)

    period = fiscal_carryforward.period_for_year(session, access.company_id, year)
    following = fiscal_carryforward.next_period(session, period)
    if fiscal_carryforward.active_close(session, access.company_id, year) is not None:
        raise ConflictError("a year-end closing journal is already effective")
    plan = fiscal_carryforward.plan(session, access, period)
    prepared = _prepare(
        session, access, "closing",
        DraftInput(period.end_date, plan.branch_id, reason, plan.closing_lines),
        line_branches=plan.closing_branches,
    )
    prepared = replace(
        prepared, is_confidential=prepared.is_confidential or plan.confidential,
        operation={
            "workflow": fiscal_carryforward.CLOSE,
            "source_year": year, "target_year": following.fiscal_year,
            "source_basis_digest": plan.checksum, "reason": reason,
            "reconciliation": _fiscal_assessment(session, access, year),
            **fiscal_carryforward.branch_evidence(plan.closing_branches),
            **({"foreign_currency_basis": plan.foreign_currency_basis}
               if plan.foreign_currency_basis is not None else {}),
        },
    )
    journal, revision = _insert_draft(
        session, access, request_key=key, request_hash=request_hash, kind="closing",
        prepared=prepared,
    )
    return _record(session, access, journal, revision)


def _prepare_carryforward_opening(
    session: Session, access: CompanyAccess, record: JournalRecord, period: FiscalPeriod,
) -> PreparedRevision | None:
    plan = fiscal_carryforward.plan(session, access, period)
    if plan.checksum != record.revision.operation["source_basis_digest"]:
        raise ConflictError("the year-end ledger basis changed", field_name="version")
    reviewed = _fiscal_assessment(session, access, period.fiscal_year)
    if digest(reviewed) != digest(record.revision.operation["reconciliation"]):
        raise ConflictError("the year-end reconciliation evidence changed", field_name="version")
    target = fiscal_carryforward.next_period(session, period)
    fiscal_carryforward.opening_slot(session, access.company_id, target.fiscal_year)
    fiscal_carryforward.opening_available(session, access.company_id, target.fiscal_year)
    if not plan.opening_lines and not target.requires_opening_sequence:
        return None
    prepared = _prepare(
        session, access, "opening",
        DraftInput(target.start_date, plan.branch_id, f"افتتاحیه از اختتامیهٔ {period.fiscal_year}",
                   plan.opening_lines),
        line_branches=plan.opening_branches, zero_opening=not plan.opening_lines,
    )
    return replace(
        prepared, is_confidential=prepared.is_confidential or plan.confidential,
        operation={
            "workflow": fiscal_carryforward.OPENING,
            **({"zero_opening": True} if not plan.opening_lines else {}),
            "source_year": period.fiscal_year, "closing_journal_id": str(record.id),
            "closing_version": record.version, "closing_digest": record.digest,
            "source_basis_digest": plan.checksum,
            **fiscal_carryforward.branch_evidence(plan.opening_branches),
            **({"foreign_currency_basis": plan.foreign_currency_basis}
               if plan.foreign_currency_basis is not None else {}),
        },
    )


def _save_carryforward(
    session: Session, access: CompanyAccess, closing: JournalRecord,
    opening: PreparedRevision | None,
) -> None:
    opening_id = None
    if opening is not None:
        result, _ = _insert_draft(
            session, access, request_key=f"system:fiscal-opening:{closing.id}",
            request_hash=closing.digest, kind="opening", prepared=opening,
        )
        opening_id = result.id
    row = FiscalCarryforward(
        company_id=access.company_id, closing_journal_id=closing.id, opening_journal_id=opening_id,
        source_year=closing.revision.fiscal_year, target_year=closing.revision.fiscal_year + 1,
    )
    session.add(row)
    session.flush()


def is_purchase_receipt_journal(journal: Journal) -> bool:
    return journal.purchase_receipt_id is not None


def _operational_journal(
    session: Session,
    access: CompanyAccess,
    document_id: uuid.UUID,
    source: OperationalJournalSource,
    *,
    lock: bool = False,
) -> Journal | None:
    _, column = _OPERATIONAL_JOURNAL_SOURCES[source]
    query = select(Journal).where(
        Journal.company_id == access.company_id,
        column == document_id,
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return session.scalar(query)


def purchase_receipt_detail(
    session: Session, access: CompanyAccess, receipt_id: uuid.UUID
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = _operational_journal(session, access, receipt_id, "purchase_receipt")
    return _record(session, access, journal) if journal is not None else None


def purchase_invoice_detail(
    session: Session, access: CompanyAccess, invoice_id: uuid.UUID
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = _operational_journal(session, access, invoice_id, "purchase_invoice")
    return _record(session, access, journal) if journal is not None else None


def sales_dispatch_detail(
    session: Session, access: CompanyAccess, dispatch_id: uuid.UUID
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = _operational_journal(session, access, dispatch_id, "sales_dispatch")
    return _record(session, access, journal) if journal is not None else None


def sales_invoice_detail(
    session: Session, access: CompanyAccess, invoice_id: uuid.UUID
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = _operational_journal(session, access, invoice_id, "sales_invoice")
    return _record(session, access, journal) if journal is not None else None


def sales_return_detail(
    session: Session, access: CompanyAccess, return_id: uuid.UUID
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = _operational_journal(session, access, return_id, "sales_return")
    return _record(session, access, journal) if journal is not None else None


def purchase_return_detail(
    session: Session, access: CompanyAccess, return_id: uuid.UUID
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = _operational_journal(session, access, return_id, "purchase_return")
    return _record(session, access, journal) if journal is not None else None


def _prepare_operational_journal(
    session: Session,
    access: CompanyAccess,
    *,
    document_id: uuid.UUID,
    source: OperationalJournalSource,
    expected_version: int | None,
    draft: DraftInput,
    operation: dict[str, object],
) -> JournalRecord:
    """Append an operational journal revision under its workflow lock."""
    access = _write_access(session, access, "view", "create")
    journal = _operational_journal(session, access, document_id, source, lock=True)
    prepared = replace(_prepare(session, access, "manual", draft), operation=operation)
    if source in {"payroll_slip", "payroll_payment"}:
        prepared = replace(prepared, is_confidential=True)
    if journal is None:
        if expected_version is not None:
            raise ConflictError("journal version changed", field_name="version")
        prefix, _ = _OPERATIONAL_JOURNAL_SOURCES[source]
        journal, revision = _insert_draft(
            session,
            access,
            request_key=f"{prefix}{document_id}",
            request_hash=digest(operation),
            kind="manual",
            prepared=prepared,
            purchase_receipt_id=document_id if source == "purchase_receipt" else None,
            purchase_invoice_id=document_id if source == "purchase_invoice" else None,
            purchase_cost_id=document_id if source == "purchase_cost" else None,
            stocktake_id=document_id if source == "stocktake" else None,
            sales_dispatch_id=document_id if source == "sales_dispatch" else None,
            sales_invoice_id=document_id if source == "sales_invoice" else None,
            sales_return_id=document_id if source == "sales_return" else None,
            purchase_return_id=document_id if source == "purchase_return" else None,
            advance_application_id=document_id if source == "advance_application" else None,
            payroll_slip_id=document_id if source == "payroll_slip" else None,
            payroll_payment_id=document_id if source == "payroll_payment" else None,
            fixed_asset_depreciation_id=(
                document_id if source == "fixed_asset_depreciation" else None
            ),
            fixed_asset_retirement_id=document_id if source == "fixed_asset_retirement" else None,
        )
        return _record(session, access, journal, revision)

    current = _get_revision(session, access, journal)
    if journal.posted_at is not None:
        raise ConflictError(f"{source.replace('_', ' ')} is already posted")
    if current.digest == _revision_digest(journal, current.version, _revision_material(prepared)):
        return _record(session, access, journal, current)
    if expected_version is None:
        raise ConflictError("journal version changed", field_name="version")
    _check_version(current, expected_version)
    access.require("journals", "edit")
    return _save_edit(session, access, journal, prepared)


def fixed_asset_depreciation_detail(
    session: Session, access: CompanyAccess, depreciation_id: uuid.UUID,
) -> JournalRecord | None:
    access.require("asset_depreciation", "view")
    access.require("journals", "view")
    journal = _operational_journal(session, access, depreciation_id, "fixed_asset_depreciation")
    return _record(session, access, journal) if journal is not None else None


def prepare_fixed_asset_depreciation(
    session: Session, access: CompanyAccess, *, depreciation_id: uuid.UUID, draft: DraftInput,
    operation: dict[str, object], expected_version: int | None,
) -> JournalRecord:
    access.require("asset_depreciation", "view")
    access.require("asset_depreciation", "create")
    return _prepare_operational_journal(
        session, access, document_id=depreciation_id, source="fixed_asset_depreciation",
        expected_version=expected_version, draft=draft, operation=operation,
    )


def fixed_asset_retirement_detail(
    session: Session, access: CompanyAccess, retirement_id: uuid.UUID,
) -> JournalRecord | None:
    access.require("asset_retirement", "view")
    access.require("journals", "view")
    journal = _operational_journal(session, access, retirement_id, "fixed_asset_retirement")
    return _record(session, access, journal) if journal is not None else None


def prepare_fixed_asset_retirement(
    session: Session, access: CompanyAccess, *, retirement_id: uuid.UUID, draft: DraftInput,
    operation: dict[str, object], expected_version: int | None,
) -> JournalRecord:
    access.require("asset_retirement", "view")
    access.require("asset_retirement", "create")
    return _prepare_operational_journal(
        session, access, document_id=retirement_id, source="fixed_asset_retirement",
        expected_version=expected_version, draft=draft, operation=operation,
    )


def payroll_detail(
    session: Session, access: CompanyAccess, slip_id: uuid.UUID
) -> JournalRecord | None:
    access.require("payroll", "view")
    access.require("journals", "view")
    journal = _operational_journal(session, access, slip_id, "payroll_slip")
    return _record(session, access, journal) if journal is not None else None


def prepare_payroll(
    session: Session, access: CompanyAccess, *, slip_id: uuid.UUID, draft: DraftInput,
    operation: dict[str, object], expected_version: int | None,
) -> JournalRecord:
    access.require("payroll", "view")
    access.require("payroll", "create")
    return _prepare_operational_journal(
        session, access, document_id=slip_id, source="payroll_slip",
        expected_version=expected_version, draft=draft, operation=operation,
    )


def payroll_payment_detail(
    session: Session, access: CompanyAccess, payment_id: uuid.UUID,
) -> JournalRecord | None:
    access.require("payroll", "view")
    access.require("journals", "view")
    journal = _operational_journal(session, access, payment_id, "payroll_payment")
    return _record(session, access, journal) if journal is not None else None


def prepare_payroll_payment(
    session: Session, access: CompanyAccess, *, payment_id: uuid.UUID, draft: DraftInput,
    operation: dict[str, object], expected_version: int | None,
) -> JournalRecord:
    access.require("payroll", "view")
    access.require("payroll", "create")
    return _prepare_operational_journal(
        session, access, document_id=payment_id, source="payroll_payment",
        expected_version=expected_version, draft=draft, operation=operation,
    )


def purchase_cost_detail(
    session: Session, access: CompanyAccess, cost_id: uuid.UUID
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = _operational_journal(session, access, cost_id, "purchase_cost")
    return _record(session, access, journal) if journal is not None else None


def prepare_sales_return(
    session: Session, access: CompanyAccess, *, return_id: uuid.UUID,
    expected_version: int | None, draft: DraftInput, operation: dict[str, object],
) -> JournalRecord:
    return _prepare_operational_journal(
        session, access, document_id=return_id, source="sales_return",
        expected_version=expected_version, draft=draft, operation=operation,
    )


def prepare_purchase_return(
    session: Session, access: CompanyAccess, *, return_id: uuid.UUID,
    expected_version: int | None, draft: DraftInput, operation: dict[str, object],
) -> JournalRecord:
    return _prepare_operational_journal(
        session, access, document_id=return_id, source="purchase_return",
        expected_version=expected_version, draft=draft, operation=operation,
    )


def advance_application_detail(
    session: Session, access: CompanyAccess, application_id: uuid.UUID,
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = _operational_journal(session, access, application_id, "advance_application")
    return _record(session, access, journal) if journal is not None else None


def prepare_advance_application(
    session: Session,
    access: CompanyAccess,
    *,
    application_id: uuid.UUID,
    draft: DraftInput,
    operation: dict[str, object],
) -> JournalRecord:
    return _prepare_operational_journal(
        session, access, document_id=application_id, source="advance_application",
        expected_version=None, draft=draft, operation=operation,
    )


def prepare_purchase_cost(
    session: Session,
    access: CompanyAccess,
    *,
    cost_id: uuid.UUID,
    expected_version: int | None,
    draft: DraftInput,
    operation: dict[str, object],
) -> JournalRecord:
    return _prepare_operational_journal(
        session,
        access,
        document_id=cost_id,
        source="purchase_cost",
        expected_version=expected_version,
        draft=draft,
        operation=operation,
    )


def stocktake_detail(
    session: Session, access: CompanyAccess, stocktake_id: uuid.UUID
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = _operational_journal(session, access, stocktake_id, "stocktake")
    return _record(session, access, journal) if journal is not None else None


def prepare_stocktake_shortage(
    session: Session,
    access: CompanyAccess,
    *,
    stocktake_id: uuid.UUID,
    expected_version: int | None,
    draft: DraftInput,
    operation: dict[str, object],
) -> JournalRecord:
    return _prepare_operational_journal(
        session,
        access,
        document_id=stocktake_id,
        source="stocktake",
        expected_version=expected_version,
        draft=draft,
        operation=operation,
    )


def prepare_purchase_receipt(
    session: Session,
    access: CompanyAccess,
    *,
    receipt_id: uuid.UUID,
    expected_version: int | None,
    draft: DraftInput,
    operation: dict[str, object],
) -> JournalRecord:
    return _prepare_operational_journal(
        session,
        access,
        document_id=receipt_id,
        source="purchase_receipt",
        expected_version=expected_version,
        draft=draft,
        operation=operation,
    )


def prepare_purchase_invoice(
    session: Session,
    access: CompanyAccess,
    *,
    invoice_id: uuid.UUID,
    expected_version: int | None,
    draft: DraftInput,
    operation: dict[str, object],
) -> JournalRecord:
    return _prepare_operational_journal(
        session,
        access,
        document_id=invoice_id,
        source="purchase_invoice",
        expected_version=expected_version,
        draft=draft,
        operation=operation,
    )


def prepare_sales_dispatch(
    session: Session,
    access: CompanyAccess,
    *,
    dispatch_id: uuid.UUID,
    expected_version: int | None,
    draft: DraftInput,
    operation: dict[str, object],
) -> JournalRecord:
    return _prepare_operational_journal(
        session,
        access,
        document_id=dispatch_id,
        source="sales_dispatch",
        expected_version=expected_version,
        draft=draft,
        operation=operation,
    )


def prepare_sales_invoice(
    session: Session,
    access: CompanyAccess,
    *,
    invoice_id: uuid.UUID,
    expected_version: int | None,
    draft: DraftInput,
    operation: dict[str, object],
) -> JournalRecord:
    return _prepare_operational_journal(
        session,
        access,
        document_id=invoice_id,
        source="sales_invoice",
        expected_version=expected_version,
        draft=draft,
        operation=operation,
    )


def _settlement_journal(
    session: Session, access: CompanyAccess, settlement_id: uuid.UUID, *, lock: bool = False
) -> Journal | None:
    query = select(Journal).where(
        Journal.company_id == access.company_id, Journal.settlement_id == settlement_id
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return session.scalar(query)


def settlement_detail(
    session: Session, access: CompanyAccess, settlement_id: uuid.UUID
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = _settlement_journal(session, access, settlement_id)
    return _record(session, access, journal) if journal is not None else None


def prepare_settlement(
    session: Session,
    access: CompanyAccess,
    *,
    settlement_id: uuid.UUID,
    expected_version: int | None,
    draft: DraftInput,
    operation: dict[str, object],
) -> JournalRecord:
    """Append a settlement journal revision while the caller holds the settlement lock."""
    access = _write_access(session, access, "view", "create")
    journal = _settlement_journal(session, access, settlement_id, lock=True)
    prepared = replace(_prepare(session, access, "manual", draft), operation=operation)
    if journal is None:
        if expected_version is not None:
            raise ConflictError("journal version changed", field_name="version")
        journal, revision = _insert_draft(
            session,
            access,
            request_key=f"{SETTLEMENT_PREFIX}{settlement_id}",
            request_hash=digest(operation),
            kind="manual",
            prepared=prepared,
            settlement_id=settlement_id,
        )
        return _record(session, access, journal, revision)

    current = _get_revision(session, access, journal)
    if journal.posted_at is not None:
        raise ConflictError("settlement is already posted")
    if current.digest == _revision_digest(journal, current.version, _revision_material(prepared)):
        return _record(session, access, journal, current)
    if expected_version is None:
        raise ConflictError("journal version changed", field_name="version")
    _check_version(current, expected_version)
    access.require("journals", "edit")
    return _save_edit(session, access, journal, prepared)


def _treasury_journal(
    session: Session,
    access: CompanyAccess,
    transfer_id: uuid.UUID,
    stage: TreasuryStage,
    *,
    lock: bool = False,
) -> Journal | None:
    column = _TREASURY_STAGES[stage][1]
    query = select(Journal).where(Journal.company_id == access.company_id, column == transfer_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return session.scalar(query)


def treasury_detail(
    session: Session, access: CompanyAccess, transfer_id: uuid.UUID, stage: TreasuryStage
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = _treasury_journal(session, access, transfer_id, stage)
    return _record(session, access, journal) if journal is not None else None


def prepare_treasury(
    session: Session,
    access: CompanyAccess,
    *,
    transfer_id: uuid.UUID,
    stage: TreasuryStage,
    expected_version: int | None,
    draft: DraftInput,
    operation: dict[str, object],
) -> JournalRecord:
    """Append a treasury stage revision while the caller holds the transfer lock (D39)."""
    access = _write_access(session, access, "view", "create")
    journal = _treasury_journal(session, access, transfer_id, stage, lock=True)
    prepared = replace(_prepare(session, access, "manual", draft), operation=operation)
    if journal is None:
        if expected_version is not None:
            raise ConflictError("journal version changed", field_name="version")
        journal, revision = _insert_draft(
            session,
            access,
            request_key=f"{_TREASURY_STAGES[stage][0]}{transfer_id}",
            request_hash=digest(operation),
            kind="manual",
            prepared=prepared,
            treasury_dispatch_id=transfer_id if stage == "dispatch" else None,
            treasury_receipt_id=transfer_id if stage == "receipt" else None,
        )
        return _record(session, access, journal, revision)

    current = _get_revision(session, access, journal)
    if journal.posted_at is not None:
        raise ConflictError(f"treasury {stage} is already posted")
    if current.digest == _revision_digest(journal, current.version, _revision_material(prepared)):
        return _record(session, access, journal, current)
    if expected_version is None:
        raise ConflictError("journal version changed", field_name="version")
    _check_version(current, expected_version)
    access.require("journals", "edit")
    return _save_edit(session, access, journal, prepared)


def treasury_document_detail(
    session: Session, access: CompanyAccess, document_id: uuid.UUID
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = session.scalar(
        select(Journal).where(
            Journal.company_id == access.company_id, Journal.treasury_document_id == document_id
        )
    )
    return _record(session, access, journal) if journal is not None else None


def prepare_treasury_document(
    session: Session,
    access: CompanyAccess,
    *,
    document_id: uuid.UUID,
    draft: DraftInput,
    operation: dict[str, object],
    expected_version: int | None,
    is_confidential: bool = False,
) -> JournalRecord:
    access = _write_access(session, access, "view", "create")
    current = treasury_document_detail(session, access, document_id)
    normal = _prepare(session, access, "manual", draft)
    prepared = replace(
        normal, operation=operation, is_confidential=normal.is_confidential or is_confidential
    )
    if current is None:
        if expected_version is not None:
            raise ConflictError("journal version changed", field_name="version")
        journal, revision = _insert_draft(
            session, access, request_key=f"system:treasury:document:{document_id}",
            request_hash=digest(operation), kind="manual", prepared=prepared,
            treasury_document_id=document_id,
        )
        return _record(session, access, journal, revision)
    journal = _get_journal(session, access, current.id, lock=True)
    revision = _get_revision(session, access, journal)
    if journal.posted_at is not None:
        raise ConflictError("treasury document is already posted")
    if revision.digest == _revision_digest(journal, revision.version, _revision_material(prepared)):
        return _record(session, access, journal, revision)
    if expected_version is None:
        raise ConflictError("journal version changed", field_name="version")
    _check_version(revision, expected_version)
    access.require("journals", "edit")
    return _save_edit(session, access, journal, prepared)


def copy_as_template(
    session: Session,
    access: CompanyAccess,
    *,
    journal_id: uuid.UUID,
    request_key: str,
    document_date: date | None,
) -> JournalRecord:
    """Start an editable draft with the lines of a visible, posted journal."""
    access = _write_access(session, access, "create", "view")
    source = journal_detail(session, access, journal_id)
    if source.revision.currency_code is not None:
        raise ConflictError("prepare a new foreign-currency journal with its own rate evidence")
    if source.journal.payroll_slip_id is not None or source.journal.payroll_payment_id is not None:
        raise ConflictError("use the payroll workflow to prepare a payroll journal")
    if prepayment_recognition.recognition(source.revision.operation) is not None:
        raise ConflictError("prepare a new scheduled prepayment adjustment")
    if fiscal_carryforward.workflow(source.revision) in fiscal_carryforward.MANAGED:
        raise ConflictError("prepare a new year-end journal from the fiscal period")
    if (
        allowances.managed(source.revision.operation)
        or adjustments.managed(source.revision.operation)
        or revaluation.managed(source.revision.operation)
        or instrument_revaluation.managed(source.revision.operation)
        or impairment_basis.managed(source.revision.operation)
        or loan_evidence.managed(source.revision.operation)
        or sales_commissions.managed(source.revision.operation)
        or branch_transfer_evidence.managed(source.revision.operation)
        or promotional_evidence.managed(source.revision.operation)
        or purchase_transit_evidence.managed(source.revision.operation)
        or linked_purchase_cost_evidence.managed(source.revision.operation)
        or purchase_cost_reclassification_evidence.managed(source.revision.operation)
        or remittances.managed(source.revision.operation)
        or opening_inventory.rows(source.revision.operation)
    ):
        raise ConflictError("prepare a new journal from its originating workflow")
    if source.journal.posted_at is None or source.journal.reverses_id is not None:
        raise ConflictError("a posted journal is required as a template source")
    return _create_draft(
        session,
        access,
        request_key=request_key,
        kind="template",
        draft=DraftInput(
            document_date,
            source.revision.branch_id,
            source.revision.description,
            tuple(input_from_line(line) for line in source.lines),
        ),
        template_origin_id=source.journal.id,
    )


def validate_import_draft(
    session: Session,
    access: CompanyAccess,
    *,
    kind: Literal["opening", "manual"],
    draft: DraftInput,
) -> None:
    access.require("journals", "create")
    if kind == "opening":
        _require_balanced_opening(draft)
    prepared = _prepare(session, access, kind, draft)
    if kind == "opening":
        fiscal_carryforward.require_unreserved_opening(
            session, access.company_id, prepared.fiscal_year,
        )
    if prepared.is_confidential:
        access.require("payroll", "view")


def create_import_draft(
    session: Session,
    access: CompanyAccess,
    *,
    request_key: str,
    kind: Literal["opening", "manual"],
    draft: DraftInput,
    source_id: uuid.UUID,
    operation: dict[str, object] | None = None,
) -> JournalRecord:
    access = _write_access(session, access, "create")
    if kind == "opening":
        _require_balanced_opening(draft)
    return _create_draft(
        session,
        access,
        request_key=request_key,
        kind=kind,
        draft=draft,
        source_id=source_id,
        operation=operation,
    )


def create_controlled_draft(
    session: Session, access: CompanyAccess, *, request_key: str,
    draft: DraftInput, operation: dict[str, object],
    confidential: bool = False,
) -> JournalRecord:
    access = _write_access(session, access, "create")
    return _create_draft(
        session, access, request_key=request_key, kind="manual", draft=draft, operation=operation,
        allow_system=True, confidential=confidential,
    )


def _check_version(
    revision: JournalVersion, version: int, approved_digest: str | None = None
) -> None:
    if revision.version != version or (
        approved_digest is not None and revision.digest != approved_digest
    ):
        raise ConflictError("journal version changed", field_name="version")


def _save_edit(
    session: Session, access: CompanyAccess, journal: Journal, prepared: PreparedRevision
) -> JournalRecord:
    revision = _save_revision(
        session,
        access,
        journal=journal,
        version=journal.current_version + 1,
        prepared=prepared,
    )
    journal.current_version = revision.version
    session.flush()
    return _record(session, access, journal, revision)


def update_draft(
    session: Session,
    access: CompanyAccess,
    *,
    journal_id: uuid.UUID,
    version: int,
    draft: DraftInput,
) -> JournalRecord:
    access = _write_access(session, access, "edit")
    journal = _get_journal(session, access, journal_id, lock=True)
    current = _get_revision(session, access, journal)
    _check_version(current, version)
    if journal.posted_at is not None or journal.reverses_id or journal.replaces_id:
        raise ConflictError("journal draft cannot be edited here")
    if is_purchase_receipt_journal(journal):
        raise ConflictError("edit this journal from its purchase receipt")
    if journal.purchase_invoice_id is not None:
        raise ConflictError("edit this journal from its purchase invoice")
    if journal.sales_dispatch_id is not None:
        raise ConflictError("edit this journal from its sales dispatch")
    if journal.sales_invoice_id is not None:
        raise ConflictError("edit this journal from its sales invoice")
    if journal.sales_return_id is not None or journal.purchase_return_id is not None:
        raise ConflictError("edit this journal from its merchandise return")
    if journal.settlement_id is not None:
        raise ConflictError("edit this journal from its settlement")
    if journal.advance_application_id is not None:
        raise ConflictError("edit this journal from its advance application")
    if journal.stocktake_id is not None:
        raise ConflictError("edit this journal from its stocktake")
    if journal.treasury_dispatch_id is not None or journal.treasury_receipt_id is not None:
        raise ConflictError("edit this journal from its treasury transfer")
    if (
        journal.treasury_document_id is not None
        or journal.payroll_slip_id is not None
        or journal.payroll_payment_id is not None
        or journal.fixed_asset_depreciation_id is not None
        or journal.fixed_asset_retirement_id is not None
        or (current.operation or {}).get("zero_opening")
        or opening_inputs.SOURCE in (current.operation or {})
        or adjustment_evidence.from_operation(current.operation) is not None
        or allowances.managed(current.operation)
        or adjustments.managed(current.operation)
        or revaluation.managed(current.operation)
        or instrument_revaluation.managed(current.operation)
        or impairment_basis.managed(current.operation)
        or loan_evidence.managed(current.operation)
        or sales_commissions.managed(current.operation)
        or branch_transfer_evidence.managed(current.operation)
        or promotional_evidence.managed(current.operation)
        or purchase_transit_evidence.managed(current.operation)
        or linked_purchase_cost_evidence.managed(current.operation)
        or purchase_cost_reclassification_evidence.managed(current.operation)
        or remittances.managed(current.operation)
        or fiscal_carryforward.workflow(current) in fiscal_carryforward.MANAGED
    ):
        raise ConflictError("edit this journal from its originating workflow")
    if journal.source_id is not None:
        raise ConflictError("workbook draft preserves the confirmed imported rows")
    prepared = _prepare(session, access, journal.kind, draft)
    return _save_edit(session, access, journal, prepared)


def _check_controlled_correction(
    session: Session, access: CompanyAccess, original: JournalRecord, day: date,
    replacement: ReplacementInput | None,
) -> None:
    operation = original.revision.operation
    if replacement is not None and (
        opening_inventory.rows(operation) or adjustments.managed(operation)
        or revaluation.managed(operation) or remittances.managed(operation)
        or instrument_revaluation.managed(operation)
        or original.revision.currency_code is not None
    ):
        raise ConflictError(
            "reverse the journal and prepare a new draft in its originating workflow"
        )
    if opening_inventory.rows(operation):
        access.require("inventory", "view")
    adjustments.require_reversible(session, access, original, day)
    revaluation.require_reversible(session, access, original, day)
    remittances.lock_effect(session, access, operation)


def _prepare_correction(
    session: Session,
    access: CompanyAccess,
    original: JournalRecord,
    *,
    document_date: date | None,
    reason: str,
    replacement: ReplacementInput | None,
    treatment: PriorYearTreatment | None = None,
    treatment_reason: str | None = None,
) -> PreparedRevision:
    day = document_date or datetime.now(_TEHRAN).date()
    if original.revision.is_opening:
        # D31: an opening correction stays on the first day of the same fiscal year.
        day = document_date or original.revision.document_date
        if day != original.revision.document_date:
            raise InvalidInputError(_OPENING_DATE_ERROR, field_name="document_date")
    _check_controlled_correction(session, access, original, day, replacement)
    fiscal_kind = fiscal_carryforward.workflow(original.revision)
    if fiscal_kind in (fiscal_carryforward.CLOSE, fiscal_carryforward.OPENING):
        fiscal_carryforward.require_access(access)
        if replacement is not None:
            raise ConflictError("reverse the year-end journal and prepare a new close")
        day = document_date or original.revision.document_date
    operation = fiscal_carryforward.reverse_operation(
        original.revision.operation, day, original.revision.document_date,
    )
    if opening_inputs.SOURCE in (original.revision.operation or {}):
        if replacement is not None:
            raise ConflictError(
                "reverse the opening journal and prepare a new draft from the reviewed inputs"
            )
        operation = {
            opening_inputs.REVERSAL: True,
            fiscal_carryforward.LINE_BRANCHES: original.revision.operation[
                fiscal_carryforward.LINE_BRANCHES
            ],
        }
    if (original.revision.operation or {}).get("zero_opening"):
        operation = {**(operation or {}), "zero_opening_reversal": True}
    if day < original.revision.document_date:
        raise InvalidInputError(
            "correction date precedes the original journal", field_name="document_date"
        )
    period = _period_for_date(session, access.company_id, day)
    branch_id = original.revision.branch_id
    require_branch(session, access, branch_id, allow_inactive=replacement is None)
    clean_reason = required_text(reason, "reason")
    replacement_lines: tuple[ResolvedLine, ...] = ()
    replacement_description = None
    replacement_confidential = False
    if replacement is not None:
        replacement_description = optional_text(replacement.description, "replacement.description")
        replacement_lines, replacement_confidential = resolve_lines(
            session, access, replacement.lines, branch_id, prefix="replacement.lines"
        )
    chosen, clean_treatment_reason = _treatment(
        period.fiscal_year > original.revision.fiscal_year, treatment, treatment_reason
    )
    reversed_lines = _prior_year_lines(
        session,
        access,
        tuple(resolved_from_line(line, reverse=True) for line in original.lines),
        chosen,
    )
    source = original.revision
    reversed_lines = tuple(
        replace(line, amount_currency=base.amount_currency, currency_code=base.currency_code)
        for line, base in zip(reversed_lines, original.lines, strict=True)
    )
    settings = company_settings.ensure_settings(session, access)
    return PreparedRevision(
        prior_year_treatment=chosen,
        treatment_reason=clean_treatment_reason,
        document_date=day,
        fiscal_year=period.fiscal_year,
        branch_id=branch_id,
        description=clean_reason,
        correction_reason=clean_reason,
        replacement_description=replacement_description,
        is_opening=original.revision.is_opening
        and period.fiscal_year == original.revision.fiscal_year,
        is_confidential=original.revision.is_confidential or replacement_confidential,
        display_unit=settings.display_unit,
        settings_version=settings.version,
        template={},
        lines=reversed_lines,
        replacement_lines=replacement_lines,
        operation=operation,
        currency_code=source.currency_code,
        rate_effective_date=source.rate_effective_date,
        rate_version=source.rate_version,
        rate_irr=source.rate_irr,
        rate_source=source.rate_source,
        original_currency_amount=source.original_currency_amount,
    )


def _treatment(
    prior_year: bool, treatment: PriorYearTreatment | None, reason: str | None
) -> tuple[PriorYearTreatment | None, str | None]:
    """D28: resolve the treatment of income and expense lines in a correction."""
    if not prior_year:
        if treatment is not None or (reason or "").strip():
            raise InvalidInputError(
                "the treatment applies only to prior-year corrections",
                field_name="prior_year_treatment",
            )
        return None, None
    chosen = treatment or PRIOR_PERIOD_ROLE
    if chosen == "current_profit_loss":
        return chosen, required_text(reason or "", "treatment_reason")
    if (reason or "").strip():
        raise InvalidInputError(
            "a treatment reason is recorded only for current-year profit or loss",
            field_name="treatment_reason",
        )
    return chosen, None


def _prior_year_lines(
    session: Session,
    access: CompanyAccess,
    lines: tuple[ResolvedLine, ...],
    treatment: PriorYearTreatment | None,
) -> tuple[ResolvedLine, ...]:
    """Move income and expense lines to the prior period adjustments account (D28)."""
    if treatment != PRIOR_PERIOD_ROLE:
        return lines
    mapping = session.get(ChartAccountRole, (access.company_id, PRIOR_PERIOD_ROLE))
    account = session.get(ChartAccount, mapping.account_id) if mapping is not None else None
    if (
        account is None
        or account.company_id != access.company_id
        or account.level != "subsidiary"
        or not account.is_active
    ):
        raise InvalidInputError(
            "map the prior period adjustments role to an active subsidiary account",
            field_name="prior_year_treatment",
        )
    moved = []
    for original in lines:
        line = original
        if original.account_code.startswith(_PROFIT_LOSS_GROUPS):
            line = replace(
                original,
                value=replace(line.value, account_id=account.id, detail1_id=None, detail2_id=None),
                account_code=account.code,
                account_title=account.title,
                normal_balance=account.normal_balance or "either",
                detail1_label=None,
                detail2_label=None,
            )
        moved.append(line)
    return tuple(moved)


def _correction_original(
    session: Session,
    access: CompanyAccess,
    journal_id: uuid.UUID,
    *,
    settlement_reversal_id: uuid.UUID | None = None,
    treasury_transfer_id: uuid.UUID | None = None,
    treasury_document_reversal_id: uuid.UUID | None = None,
) -> JournalRecord:
    original_journal = _get_journal(session, access, journal_id, lock=True)
    original = _record(session, access, original_journal, include_links=False)
    if (allowances.managed(original.revision.operation)
            or sales_commissions.managed(original.revision.operation)
            or branch_transfer_evidence.managed(original.revision.operation)
            or promotional_evidence.managed(original.revision.operation)
        or purchase_transit_evidence.managed(original.revision.operation)
        or linked_purchase_cost_evidence.managed(original.revision.operation)
        or purchase_cost_reclassification_evidence.managed(original.revision.operation)):
        raise ConflictError("correct this journal from its originating workflow")
    if is_purchase_receipt_journal(original_journal):
        raise ConflictError("purchase receipt correction requires an inventory reversal")
    if (
        original_journal.purchase_invoice_id is not None
        or original_journal.purchase_return_id is not None
    ):
        raise ConflictError("purchase document correction requires its linked reversal")
    if original_journal.sales_dispatch_id is not None:
        raise ConflictError("sales dispatch correction requires an inventory and revenue reversal")
    if (
        original_journal.sales_invoice_id is not None
        or original_journal.sales_return_id is not None
    ):
        raise ConflictError("sales document correction requires its linked reversal")
    if original_journal.settlement_id != settlement_reversal_id:
        raise ConflictError("settlement correction requires a settlement reversal")
    if original_journal.advance_application_id is not None:
        raise ConflictError("advance correction requires its own reversal")
    if original_journal.stocktake_id is not None:
        raise ConflictError("stocktake correction requires an inventory reversal")
    if (
        original_journal.payroll_slip_id is not None
        or original_journal.payroll_payment_id is not None
        or loan_evidence.managed(original.revision.operation)
    ):
        raise ConflictError("payroll correction requires a dedicated payroll adjustment")
    if (
        original_journal.fixed_asset_depreciation_id is not None
        or original_journal.fixed_asset_retirement_id is not None
        or impairment_basis.managed(original.revision.operation)
        or session.scalar(
        select(FixedAsset.id).where(
            FixedAsset.company_id == access.company_id, FixedAsset.source_journal_id == journal_id,
        ).limit(1)
        ) is not None
    ):
        raise ConflictError("fixed asset correction requires a linked asset adjustment")
    _check_treasury_correction(
        session, original_journal, treasury_transfer_id, treasury_document_reversal_id
    )
    _require_opening_checks_released(session, access, original_journal)
    _require_opening_invoices_released(session, access, original_journal)
    if original.journal.posted_at is None or original.journal.kind == "reversal":
        raise ConflictError("only a posted original or replacement can be corrected")
    if (
        session.scalar(
            select(Journal.id).where(
                Journal.company_id == access.company_id,
                Journal.reverses_id == original_journal.id,
                Journal.posted_at.is_not(None),
            )
        )
        is not None
    ):
        raise ConflictError("journal already has a posted reversal")
    return original


def _require_opening_checks_released(
    session: Session, access: CompanyAccess, source: Journal,
) -> None:
    check_ids = list(session.scalars(select(TreasuryCheck.id).where(
        TreasuryCheck.company_id == access.company_id,
        TreasuryCheck.opening_journal_id == source.id,
    ).order_by(TreasuryCheck.id)))
    if not check_ids:
        return
    access.require("treasury", "approve")
    reversal = Journal.__table__.alias("check_bank_reversal")
    for check_id in check_ids:
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"didban.treasury.check:{access.company_id}:{check_id}"},
        )
    if session.scalar(select(Journal.id).join(
        TreasuryDocument, and_(
            Journal.company_id == TreasuryDocument.company_id,
            Journal.treasury_document_id == TreasuryDocument.id,
        ),
    ).where(
        Journal.company_id == access.company_id, Journal.posted_at.is_not(None),
        TreasuryDocument.scope_id.in_(check_ids),
        TreasuryDocument.kind.in_(("check_presentment", "check_clearance")),
        ~select(reversal.c.id).where(
            reversal.c.company_id == access.company_id,
            reversal.c.reverses_id == Journal.id, reversal.c.posted_at.is_not(None),
        ).exists(),
    ).limit(1)) is not None:
        raise ConflictError("reverse posted bank stages before reversing the opening check balance")


def _require_opening_invoices_released(
    session: Session, access: CompanyAccess, source: Journal,
) -> None:
    ids = list(session.scalars(select(OpeningInvoice.id).where(
        OpeningInvoice.company_id == access.company_id,
        OpeningInvoice.source_journal_id == source.id,
    ).order_by(OpeningInvoice.id)))
    if not ids:
        return
    access.require("settlements", "approve")
    for invoice in ids:
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"didban.settlement.invoice:{access.company_id}:{invoice}"},
        )
    if session.scalar(select(carrying.timeline.invoice_id).where(
        carrying.timeline.company_id == access.company_id, carrying.timeline.invoice_id.in_(ids),
        carrying.timeline.reversal_date.is_(None),
    ).limit(1)) is not None:
        raise ConflictError("reverse active revaluations before reversing the opening balance")
    if session.scalar(select(SettlementAllocation.position).join(
        SettlementPosting, and_(
            SettlementPosting.company_id == SettlementAllocation.company_id,
            SettlementPosting.settlement_id == SettlementAllocation.settlement_id,
        ),
    ).where(
        SettlementAllocation.company_id == access.company_id,
        SettlementAllocation.opening_invoice_id.in_(ids),
        ~select(Journal.id).where(
            Journal.company_id == access.company_id,
            Journal.reverses_id == SettlementPosting.journal_id, Journal.posted_at.is_not(None),
        ).exists(),
    ).limit(1)) is not None:
        raise ConflictError(
            "reverse active allocations before reversing the opening invoice balance"
        )


def _check_prepayment_post(
    session: Session,
    access: CompanyAccess,
    record: JournalRecord,
    original: JournalRecord | None,
) -> dict | None:
    release = prepayment_recognition.recognition(record.revision.operation)
    day = record.revision.document_date
    if release is not None:
        source = _get_journal(session, access, uuid.UUID(release["source_journal_id"]), lock=True)
        _get_revision(session, access, source)
        prepayment_recognition.check_capacity(session, source, release, day)
    if original is not None:
        if prepayment_recognition.has_active_releases(session, access.company_id, original.id, day):
            raise ConflictError("reverse posted recognition before correcting the prepayment")
        reversed_release = prepayment_recognition.recognition(original.revision.operation)
        if reversed_release is not None:
            if record.replacement_lines:
                raise ConflictError(
                    "reverse the recognition and prepare a new scheduled adjustment",
                )
            source_id = uuid.UUID(reversed_release["source_journal_id"])
            _get_journal(session, access, source_id, lock=True)
    return release


def _check_treasury_correction(
    session: Session,
    journal: Journal,
    transfer_id: uuid.UUID | None,
    document_id: uuid.UUID | None,
) -> None:
    if journal.treasury_document_id != document_id:
        raise ConflictError("treasury document correction requires a treasury reversal")
    if (journal.treasury_dispatch_id or journal.treasury_receipt_id) != transfer_id:
        raise ConflictError("treasury transfer correction requires a transfer reversal")
    receipt = session.scalar(
        select(TreasuryChannelReceipt.id)
        .outerjoin(
            TreasuryChannelReceiptVoid,
            and_(
                TreasuryChannelReceiptVoid.company_id == TreasuryChannelReceipt.company_id,
                TreasuryChannelReceiptVoid.receipt_id == TreasuryChannelReceipt.id,
            ),
        )
        .where(
            TreasuryChannelReceipt.company_id == journal.company_id,
            TreasuryChannelReceipt.journal_id == journal.id,
            TreasuryChannelReceiptVoid.receipt_id.is_(None),
        )
        .limit(1)
    )
    if receipt is not None:
        raise ConflictError("void the channel receipt before correcting its journal")
    if transfer_id is not None or document_id is not None:
        _require_treasury_reconciliation_released(session, journal.company_id, journal.id)


def _require_treasury_reconciliation_released(
    session: Session, company_id: uuid.UUID, journal_id: uuid.UUID
) -> None:
    # Reconciliation adds and releases allocations under these same journal line locks.
    for line in session.scalars(
        select(JournalLine).where(
            JournalLine.company_id == company_id,
            JournalLine.journal_id == journal_id,
            JournalLine.is_replacement.is_(False),
        ).order_by(JournalLine.version, JournalLine.position)
    ):
        key = (
            f"didban.reconciliation.line:{company_id}:{journal_id}:{line.version}:{line.position}"
        )
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key}
        )
    if session.scalar(
        select(ReconciliationMatch.position)
        .outerjoin(ReconciliationMatchReversal, and_(
            ReconciliationMatchReversal.company_id == ReconciliationMatch.company_id,
            ReconciliationMatchReversal.statement_line_id == ReconciliationMatch.statement_line_id,
            ReconciliationMatchReversal.position == ReconciliationMatch.position,
        ))
        .where(
            ReconciliationMatch.company_id == company_id,
            ReconciliationMatch.journal_id == journal_id,
            ReconciliationMatchReversal.position.is_(None),
        ).limit(1)
    ) is not None:
        raise ConflictError("reverse the active bank reconciliation before correcting this journal")


def create_correction(
    session: Session,
    access: CompanyAccess,
    *,
    journal_id: uuid.UUID,
    request_key: str,
    version: int,
    approved_digest: str,
    document_date: date | None,
    reason: str,
    replacement: ReplacementInput | None,
    treatment: PriorYearTreatment | None = None,
    treatment_reason: str | None = None,
) -> JournalRecord:
    access = _write_access(session, access, "create")
    request_hash = digest(
        (
            journal_id,
            version,
            approved_digest,
            document_date,
            reason,
            asdict(replacement) if replacement else None,
            treatment,
            treatment_reason,
        )
    )
    key, saved = _request(session, access, request_key, request_hash)
    if saved is not None:
        return _record(session, access, saved)
    original = _correction_original(session, access, journal_id)
    _check_version(original.revision, version, approved_digest)
    prepared = _prepare_correction(
        session,
        access,
        original,
        document_date=document_date,
        reason=reason,
        replacement=replacement,
        treatment=treatment,
        treatment_reason=treatment_reason,
    )
    journal, revision = _insert_draft(
        session,
        access,
        request_key=key,
        request_hash=request_hash,
        kind="reversal",
        prepared=prepared,
        reverses_id=journal_id,
    )
    return _record(session, access, journal, revision)


def prepare_settlement_reversal(
    session: Session,
    access: CompanyAccess,
    *,
    settlement_id: uuid.UUID,
    original_id: uuid.UUID,
    document_date: date,
    reason: str,
    request_key: str,
) -> JournalRecord:
    access = _write_access(session, access, "view", "create")
    request_hash = digest((settlement_id, original_id, document_date, reason))
    key, saved = _request(
        session,
        access,
        f"system:settlement:reverse:{original_id}:{digest(request_key)[:32]}",
        request_hash,
        allow_system=True,
    )
    if saved is not None:
        return _record(session, access, saved)
    original = _correction_original(
        session, access, original_id, settlement_reversal_id=settlement_id
    )
    prepared = _prepare_correction(
        session, access, original, document_date=document_date, reason=reason, replacement=None
    )
    journal, revision = _insert_draft(
        session,
        access,
        request_key=key,
        request_hash=request_hash,
        kind="reversal",
        prepared=prepared,
        reverses_id=original_id,
    )
    return _record(session, access, journal, revision)


def prepare_treasury_reversal(
    session: Session,
    access: CompanyAccess,
    *,
    transfer_id: uuid.UUID | None = None,
    document_id: uuid.UUID | None = None,
    original_id: uuid.UUID,
    document_date: date,
    reason: str,
    request_key: str | None = None,
) -> JournalRecord:
    access = _write_access(session, access, "view", "create")
    request_hash = digest((transfer_id, document_id, original_id, document_date, reason))
    suffix = digest(request_key)[:32] if request_key else uuid.uuid4()
    key = f"system:treasury:reverse:{original_id}:{suffix}"
    saved = session.scalar(select(Journal).where(
        Journal.company_id == access.company_id, Journal.request_key == key
    ))
    if saved is not None:
        if saved.request_digest != request_hash or saved.created_by != access.actor.user_id:
            raise ConflictError(
                "treasury reversal request is already in use", field_name="request_key"
            )
        return _record(session, access, saved)
    original = _correction_original(
        session, access, original_id, treasury_transfer_id=transfer_id,
        treasury_document_reversal_id=document_id,
    )
    prepared = _prepare_correction(
        session, access, original, document_date=document_date, reason=reason, replacement=None
    )
    journal, revision = _insert_draft(
        session,
        access,
        request_key=key,
        request_hash=request_hash,
        kind="reversal",
        prepared=prepared,
        reverses_id=original_id,
    )
    return _record(session, access, journal, revision)


def update_correction(
    session: Session,
    access: CompanyAccess,
    *,
    journal_id: uuid.UUID,
    version: int,
    document_date: date | None,
    reason: str,
    replacement: ReplacementInput | None,
    treatment: PriorYearTreatment | None = None,
    treatment_reason: str | None = None,
) -> JournalRecord:
    access = _write_access(session, access, "edit")
    journal = _get_journal(session, access, journal_id, lock=True)
    current = _get_revision(session, access, journal)
    _check_version(current, version)
    if journal.posted_at is not None or journal.reverses_id is None:
        raise ConflictError("journal is not an editable correction draft")
    original = _correction_original(session, access, journal.reverses_id)
    prepared = _prepare_correction(
        session,
        access,
        original,
        document_date=document_date or current.document_date,
        reason=reason,
        replacement=replacement,
        treatment=treatment,
        treatment_reason=treatment_reason,
    )
    return _save_edit(session, access, journal, prepared)


def _number_posted_source(  # noqa: PLR0911, PLR0912 - distinct document source types
    session: Session, access: CompanyAccess, journal: Journal, revision: JournalVersion,
) -> str | None:
    if journal.reverses_id is not None or journal.replaces_id is not None:
        return None
    direct = (
        ("purchase_receipt", journal.purchase_receipt_id),
        ("sales_dispatch", journal.sales_dispatch_id),
        ("sales_invoice", journal.sales_invoice_id),
        ("purchase_return", journal.purchase_return_id),
        ("sales_return", journal.sales_return_id),
        ("purchase_cost", journal.purchase_cost_id),
        ("advance_application", journal.advance_application_id),
        ("payroll_slip", journal.payroll_slip_id),
        ("payroll_payment", journal.payroll_payment_id),
        ("fixed_asset_depreciation", journal.fixed_asset_depreciation_id),
        ("fixed_asset_retirement", journal.fixed_asset_retirement_id),
    )
    for kind, source_id in direct:
        if source_id is not None:
            return company_settings.issue_document_number(
                session, access, kind, source_id, revision.document_date
            )
    for kind, source_id, model, date_field in (
        ("stocktake", journal.stocktake_id, InventoryStocktake, "count_date"),
        ("treasury_transfer", journal.treasury_dispatch_id, TreasuryTransfer, "transfer_date"),
    ):
        if source_id is not None:
            source = session.get(model, source_id)
            if source is None:
                raise RuntimeError("numbered document source is missing")
            return company_settings.issue_document_number(
                session, access, kind, source_id, getattr(source, date_field)
            )
    if journal.purchase_invoice_id is not None:
        invoice = session.get(TradeDocument, journal.purchase_invoice_id)
        order = session.get(TradeOrder, invoice.order_id) if invoice else None
        kind = ("service_purchase_invoice" if order is not None and order.is_service
                else "purchase_invoice")
        return company_settings.issue_document_number(
            session, access, kind, journal.purchase_invoice_id, revision.document_date
        )
    if journal.settlement_id is not None:
        settlement = session.get(Settlement, journal.settlement_id)
        if settlement is None:
            raise RuntimeError("settlement source is missing")
        kind = "customer_receipt" if settlement.direction == "receipt" else "supplier_payment"
        return company_settings.issue_document_number(
            session, access, kind, settlement.id, revision.document_date
        )
    if journal.treasury_document_id is not None:
        document = session.get(TreasuryDocument, journal.treasury_document_id)
        if document is None:
            raise RuntimeError("treasury source is missing")
        return company_settings.issue_document_number(
            session, access, document.kind, document.id, revision.document_date
        )
    if journal.treasury_receipt_id is not None:
        return company_settings.document_number(
            session, access.company_id, "treasury_transfer", journal.treasury_receipt_id
        )
    # Managed workflows may have several distinct posting events for one asset or loan.
    workflow = (revision.operation or {}).get("workflow")
    if workflow in company_settings.NUMBERED_TYPES:
        return company_settings.issue_document_number(
            session, access, workflow, journal.id, revision.document_date
        )
    return None


def _post_header(
    session: Session,
    access: CompanyAccess,
    journal: Journal,
    revision: JournalVersion,
    period: FiscalPeriod,
    month: FiscalMonth,
    approval: dict[str, object],
    posted_at: datetime,
) -> None:
    number = company_settings.issue_number(session, access, "journal", revision.document_date)
    if period.requires_opening_sequence and not revision.is_opening:
        if number.sequence == 1 or not fiscal_carryforward.has_effective_opening(
            session, access.company_id, revision.fiscal_year,
        ):
            raise ConflictError("post the fiscal year opening before other journals")
    journal_range_locks.ensure_unlocked(
        session, access, year=revision.fiscal_year, day=revision.document_date,
        sequence=number.sequence,
    )
    source_number = _number_posted_source(session, access, journal, revision)
    journal.number = number.text
    journal.sequence = number.sequence
    journal.approval = {"version": revision.version, "digest": revision.digest, **approval,
                        **({"source_number": source_number} if source_number else {})}
    journal.posted_period_version = period.version
    journal.posted_month_version = month.version
    journal.posted_by = access.actor.user_id
    journal.posted_at = posted_at
    session.flush()


def _posting_separation(
    session: Session, access: CompanyAccess, journal: Journal
) -> CompanySettings:
    """Apply D27 and return the settings version the posting is made under."""
    company_settings.ensure_settings(session, access)
    # A shared row lock makes a concurrent settings change wait for this posting.
    settings = session.get(
        CompanySettings,
        access.company_id,
        with_for_update={"read": True},
        populate_existing=True,
    )
    if settings is None:
        raise RuntimeError("company settings were not created")
    if not settings.separate_posting_approval:
        return settings
    actor = access.actor.user_id
    prepared_by_actor = journal.created_by == actor or (
        session.scalar(
            select(JournalVersion.version)
            .where(
                JournalVersion.company_id == access.company_id,
                JournalVersion.journal_id == journal.id,
                JournalVersion.created_by == actor,
            )
            .limit(1)
        )
        is not None
    )
    if prepared_by_actor:
        raise PermissionDeniedError("the preparer of a journal cannot approve and post it")
    return settings


def _posting_currency_evidence(
    session: Session, revision: JournalVersion, original: JournalRecord | None,
) -> dict[str, object]:
    if original is not None:
        if revision.currency_code != original.revision.currency_code:
            raise ConflictError(
                "prepare the reversal with its original currency", field_name="version",
            )
        confirmation = (original.journal.approval or {}).get("currency_confirmation", {})
        return {"currency_confirmation": confirmation} if confirmation else {}
    if revision.currency_code is None:
        return {}
    rate = rates.require_stored_rate(
        session, revision.company_id, revision.currency_code,
        revision.rate_effective_date, revision.rate_version, rate_irr=revision.rate_irr,
        source=revision.rate_source, target_date=revision.document_date, field_name="rate_version",
    )
    confirmation = rates.confirmation_evidence(rates.rate_confirmation(
        session, rate, revision.document_date, field_name="rate_version",
    ))
    return {"currency_confirmation": confirmation} if confirmation else {}


def _year_end_posting_context(
    session: Session, access: CompanyAccess, journal: Journal, revision: JournalVersion,
    fiscal_kind: str | None,
) -> tuple[FiscalPeriod, FiscalMonth]:
    if fiscal_kind in fiscal_carryforward.MANAGED:
        fiscal_carryforward.require_access(access)
    if fiscal_kind in (fiscal_carryforward.OPENING, fiscal_carryforward.OPENING_REVERSAL):
        fiscal_carryforward.require_opening_source(
            session, access.company_id, journal.reverses_id or journal.id, revision.operation,
        )
    period, month = periods.require_open_for_commit(
        session, access, year=revision.fiscal_year, document_date=revision.document_date,
        exclusive_year=fiscal_kind in (
            fiscal_carryforward.CLOSE, fiscal_carryforward.CLOSE_REVERSAL,
        ),
    )
    previous_close = fiscal_carryforward.active_close(
        session, access.company_id, period.fiscal_year,
    )
    if previous_close is not None:
        if fiscal_kind != fiscal_carryforward.CLOSE_REVERSAL:
            raise ConflictError(
                "reverse the effective year-end closing before posting in this year",
            )
        fiscal_carryforward.require_unused_opening(session, previous_close)
    _require_single_opening(session, access, journal, revision)
    if fiscal_kind == fiscal_carryforward.CLOSE:
        # Reserve the opening slot before acquiring the chart lock, as opening posting does.
        fiscal_carryforward.opening_slot(session, access.company_id, period.fiscal_year + 1)
    return period, month


def _lock_dependent_posting(
    session: Session, access: CompanyAccess, record: JournalRecord, original: JournalRecord | None,
):
    revision = record.revision
    if original is not None:
        adjustments.require_reversible(session, access, original, revision.document_date)
        revaluation.require_reversible(session, access, original, revision.document_date)
        remittances.lock_effect(session, access, original.revision.operation)
    remittances.lock_effect(session, access, revision.operation)
    opening_inventory.lock_for_posting(
        session, access.company_id, revision.branch_id, revision.operation,
        original.revision.operation if original is not None else None,
    )
    effects = (
        allowances.before_post(session, access, record.id, revision.operation),
        adjustments.before_post(session, access, record),
        revaluation.verify_posting(session, access, record),
    )
    instrument_revaluation.lock_posting(session, access, record, original)
    return effects


def _check_opening_inputs_for_posting(
    session: Session, access: CompanyAccess, record: JournalRecord,
) -> None:
    revision = record.revision
    if (
        record.journal.kind != "opening"
        or fiscal_carryforward.workflow(revision) == fiscal_carryforward.OPENING
    ):
        return
    rows, _ = opening_inputs.review(session, access, revision.fiscal_year, for_posting=True)
    source_token = (revision.operation or {}).get(opening_inputs.SOURCE)
    if source_token is not None:
        if opening_inputs.review_token(rows) != source_token:
            raise ConflictError(
                "opening inputs changed; create a new draft before posting", field_name="version",
            )
        return
    for row in rows:
        if row.amount_irr == "0":
            continue
        if row.line is None or not any(
            line.account_id == row.line.account_id
            and line.detail1_id == row.line.detail1_id
            and line.detail2_id == row.line.detail2_id
            and line.side == row.line.side
            and line.amount_irr == Decimal(row.line.amount)
            and fiscal_carryforward.branch_at(revision, line.position) == row.branch_id
            for line in record.lines
        ):
            raise ConflictError(
                "the opening journal omits a reviewed balance", field_name="version"
            )


def _require_manual_description(record: JournalRecord) -> None:
    if not record.revision.description and not all(line.description for line in record.lines):
        raise InvalidInputError(
            "describe the journal and its supporting document or each line",
            field_name="description",
        )


def _check_posted_line_references(
    session: Session, access: CompanyAccess, record: JournalRecord,
) -> tuple[tuple[ResolvedLine, ...], bool]:
    revision = record.revision
    lines = record.replacement_lines if record.journal.reverses_id is not None else record.lines
    if not lines:
        return (), False
    inputs = tuple(input_from_line(line) for line in lines)
    if fiscal_carryforward.LINE_BRANCHES in (revision.operation or {}):
        branches = tuple(fiscal_carryforward.branch_at(revision, line.position) for line in lines)
        resolved, confidential = resolve_branch_lines(session, access, inputs, branches, lock=True)
    else:
        resolved, confidential = resolve_lines(
            session, access, inputs, revision.branch_id,
            prefix="replacement.lines" if record.replacement_lines else "lines", lock=True,
        )
    if resolved != tuple(resolved_from_line(line) for line in lines):
        raise ConflictError(
            "journal references changed since the draft was prepared", field_name="version",
        )
    return resolved, confidential


def post(
    session: Session,
    access: CompanyAccess,
    *,
    journal_id: uuid.UUID,
    version: int,
    approved_digest: str,
    purchase_receipt_id: uuid.UUID | None = None,
    purchase_invoice_id: uuid.UUID | None = None,
    purchase_cost_id: uuid.UUID | None = None,
    stocktake_id: uuid.UUID | None = None,
    sales_dispatch_id: uuid.UUID | None = None,
    sales_invoice_id: uuid.UUID | None = None,
    sales_return_id: uuid.UUID | None = None,
    purchase_return_id: uuid.UUID | None = None,
    settlement_id: uuid.UUID | None = None,
    advance_application_id: uuid.UUID | None = None,
    settlement_reversal_id: uuid.UUID | None = None,
    treasury_dispatch_id: uuid.UUID | None = None,
    treasury_receipt_id: uuid.UUID | None = None,
    treasury_reversal_id: uuid.UUID | None = None,
    treasury_document_id: uuid.UUID | None = None,
    treasury_document_reversal_id: uuid.UUID | None = None,
    payroll_slip_id: uuid.UUID | None = None,
    payroll_payment_id: uuid.UUID | None = None,
    fixed_asset_depreciation_id: uuid.UUID | None = None,
    fixed_asset_retirement_id: uuid.UUID | None = None,
    impairment_asset_id: uuid.UUID | None = None,
    employee_loan_id: uuid.UUID | None = None,
    commission_invoice_id: uuid.UUID | None = None,
    branch_transfer_id: uuid.UUID | None = None,
    promotional_issue_id: uuid.UUID | None = None,
    purchase_transit_arrival_id: uuid.UUID | None = None,
    linked_purchase_cost_id: uuid.UUID | None = None,
    purchase_cost_reclassification_id: uuid.UUID | None = None,
) -> JournalRecord:
    access = _write_access(session, access, "approve", "post")
    journal = _get_journal(session, access, journal_id, lock=True)
    record = _record(session, access, journal, include_links=False)
    revision = record.revision
    posting_sources = _posting_sources(journal, revision)
    requested_sources = {
        "purchase receipt": purchase_receipt_id,
        "purchase invoice": purchase_invoice_id,
        "purchase cost": purchase_cost_id,
        "stocktake": stocktake_id,
        "sales dispatch": sales_dispatch_id,
        "sales invoice": sales_invoice_id,
        "sales return": sales_return_id,
        "purchase return": purchase_return_id,
        "settlement": settlement_id,
        "advance application": advance_application_id,
        "treasury dispatch": treasury_dispatch_id,
        "treasury receipt": treasury_receipt_id,
        "treasury document": treasury_document_id,
        "payroll slip": payroll_slip_id,
        "payroll payment": payroll_payment_id,
        "fixed asset depreciation": fixed_asset_depreciation_id,
        "fixed asset retirement": fixed_asset_retirement_id,
        "fixed asset impairment": impairment_asset_id,
        "employee loan": employee_loan_id,
        "branch inventory transfer": branch_transfer_id,
        "promotional inventory issue": promotional_issue_id,
        "purchase transit arrival": purchase_transit_arrival_id,
        "linked purchase cost": linked_purchase_cost_id,
        "purchase cost reclassification": purchase_cost_reclassification_id,
        "sales commission": commission_invoice_id,
    }
    for label, recorded in posting_sources.items():
        requested = requested_sources[label]
        if recorded != requested:
            if recorded is not None:
                raise ConflictError(f"post this journal from its {label}")
            raise ConflictError(f"journal does not belong to this {label}")
    _check_version(revision, version, approved_digest)
    if journal.posted_at is not None:
        return _record(session, access, journal, revision)
    settings = _posting_separation(session, access, journal)
    if (
        journal.kind == "manual"
        and journal.source_id is None
        and revision.operation is None
        and not any(posting_sources.values())
    ):
        _require_manual_description(record)
    original = (
        _correction_original(
            session,
            access,
            journal.reverses_id,
            settlement_reversal_id=settlement_reversal_id,
            treasury_transfer_id=treasury_reversal_id,
            treasury_document_reversal_id=treasury_document_reversal_id,
        )
        if journal.reverses_id is not None
        else None
    )
    prepayment = _check_prepayment_post(session, access, record, original)
    valuation_action, adjustment_action, fx_rows = _lock_dependent_posting(
        session, access, record, original,
    )
    fiscal_kind = fiscal_carryforward.workflow(revision)
    period, month = _year_end_posting_context(session, access, journal, revision, fiscal_kind)
    chart.lock_chart(session, access.company_id, for_posting=True)
    instrument_revaluation.verify_revaluation(session, access, record)
    opening = (
        _prepare_carryforward_opening(session, access, record, period)
        if fiscal_kind == fiscal_carryforward.CLOSE else None
    )
    if prepayment is not None:
        prepayment_recognition.check_mapping(session, access.company_id, prepayment)
    require_branch(
        session,
        access,
        revision.branch_id,
        lock=True,
        allow_inactive=journal.reverses_id is not None and not record.replacement_lines,
    )
    accounts = get_accounts(
        session,
        access,
        {line.account_id for line in record.lines + record.replacement_lines},
        lock=True,
    )
    has_replacement = bool(record.replacement_lines)
    prepared_lines, confidential = _check_posted_line_references(session, access, record)
    _check_opening_inputs_for_posting(session, access, record)

    sources = {}
    for action in ("approve", "post"):
        sources[action] = access.permission_provenance.get(
            ("journals", action), {"source": "access_profile"},
        )["source"]
    approval: dict[str, object] = {
        "membership_id": str(access.membership_id),
        "permission_sources": sources,
        "permission_provenance": {
            action: access.permission_provenance.get(("journals", action), {})
            for action in ("approve", "post")
        },
        "settings_version": settings.version,
        "separate_posting_approval": settings.separate_posting_approval,
        **_posting_currency_evidence(session, revision, original),
    }
    posted_at = datetime.now(UTC)
    for account in accounts.values():
        account.has_postings = True
    _post_header(session, access, journal, revision, period, month, approval, posted_at)
    opening_inventory.apply_posting(
        session, access, journal_id=journal.id, branch_id=revision.branch_id,
        day=revision.document_date, operation=revision.operation,
        correction=(original.id, original.revision.operation) if original is not None else None,
    )
    allowances.apply_post(session, access, record, valuation_action)
    adjustments.apply_post(session, access, record, adjustment_action)
    revaluation.apply_post(session, access, record, fx_rows)
    remittances.record_post(session, access, record)
    if fiscal_kind == fiscal_carryforward.CLOSE:
        _save_carryforward(session, access, record, opening)

    if has_replacement:
        prepared = PreparedRevision(
            document_date=revision.document_date,
            fiscal_year=revision.fiscal_year,
            branch_id=revision.branch_id,
            description=revision.replacement_description or "",
            correction_reason=revision.correction_reason,
            replacement_description=None,
            is_opening=revision.is_opening,
            is_confidential=confidential
            or (original is not None and original.revision.is_confidential),
            display_unit=revision.display_unit,
            settings_version=revision.settings_version,
            template=revision.template,
            lines=prepared_lines,
        )
        replacement, replacement_revision = _insert_draft(
            session,
            access,
            request_key=f"system:replacement:{journal.id}",
            request_hash=revision.digest,
            kind="replacement",
            prepared=prepared,
            replaces_id=journal.reverses_id,
        )
        approval = {
            **approval,
            "approval_journal_id": str(journal.id),
            "approval_journal_digest": revision.digest,
        }
        _post_header(
            session,
            access,
            replacement,
            replacement_revision,
            period,
            month,
            approval,
            posted_at,
        )
    return _record(session, access, journal, revision)


def totals(lines: tuple[JournalLine, ...]) -> tuple[str, str]:
    debit, credit = line_totals((line.side, line.amount_irr) for line in lines)
    return money(debit), money(credit)

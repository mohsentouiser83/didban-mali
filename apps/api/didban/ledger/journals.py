"""Versioned draft preparation, exact approval, and atomic journal posting."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, fields, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import and_, case, exists, func, select, text, tuple_
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess, load_access
from didban.company import service as company_settings
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger import chart, periods
from didban.ledger.journal_inputs import (
    POLICY_VERSION,
    DraftInput,
    DraftKind,
    ReplacementInput,
    digest,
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
    resolve_lines,
    resolved_from_line,
)
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.models import (
    ChartAccount,
    ChartAccountRole,
    CompanySettings,
    DocumentTemplate,
    FiscalMonth,
    FiscalPeriod,
    Membership,
    PermissionOverride,
    User,
)

PriorYearTreatment = Literal["prior_period_adjustments", "current_profit_loss"]
PRIOR_PERIOD_ROLE = "prior_period_adjustments"
PURCHASE_RECEIPT_PREFIX = "system:purchase-receipt:"
PURCHASE_INVOICE_PREFIX = "system:purchase-invoice:"
SALES_DISPATCH_PREFIX = "system:sales-dispatch:"
SALES_INVOICE_PREFIX = "system:sales-invoice:"
SETTLEMENT_PREFIX = "system:settlement:"
TradeDocumentSource = Literal[
    "purchase_receipt", "purchase_invoice", "sales_dispatch", "sales_invoice"
]
_TRADE_DOCUMENT_SOURCES = {
    "purchase_receipt": (PURCHASE_RECEIPT_PREFIX, Journal.purchase_receipt_id),
    "purchase_invoice": (PURCHASE_INVOICE_PREFIX, Journal.purchase_invoice_id),
    "sales_dispatch": (SALES_DISPATCH_PREFIX, Journal.sales_dispatch_id),
    "sales_invoice": (SALES_INVOICE_PREFIX, Journal.sales_invoice_id),
}
# Groups 6-8 of the commercial chart (D25) hold income, cost of sales, and expenses.
_PROFIT_LOSS_GROUPS = ("6", "7", "8")
_TEHRAN = ZoneInfo("Asia/Tehran")
_OPENING_DATE_ERROR = "an opening journal is dated on the first day of its fiscal year"


def _require_single_opening(
    session: Session, access: CompanyAccess, journal: Journal, revision: JournalVersion
) -> None:
    """D31: a fiscal year has at most one effective posted opening journal."""
    if journal.kind != "opening":
        return
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.opening:{access.company_id}:{revision.fiscal_year}"},
    )
    reversal = aliased(Journal)
    effective = session.scalar(
        select(Journal.id)
        .join(JournalVersion, current_revision_join())
        .where(
            Journal.company_id == access.company_id,
            Journal.posted_at.is_not(None),
            Journal.kind.in_(("opening", "replacement")),
            JournalVersion.is_opening.is_(True),
            JournalVersion.fiscal_year == revision.fiscal_year,
            ~exists().where(
                reversal.company_id == Journal.company_id,
                reversal.reverses_id == Journal.id,
                reversal.posted_at.is_not(None),
            ),
        )
        .limit(1)
    )
    if effective is not None:
        raise ConflictError("the fiscal year already has an effective opening journal")


@dataclass(frozen=True)
class PostingLinks:
    reversal_id: uuid.UUID | None = None
    replacement_id: uuid.UUID | None = None


@dataclass(frozen=True)
class JournalRecord:
    journal: Journal
    revision: JournalVersion
    lines: tuple[JournalLine, ...]
    replacement_lines: tuple[JournalLine, ...]
    links: PostingLinks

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


def _write_access(session: Session, access: CompanyAccess, *actions: str) -> CompanyAccess:
    # Access changes update the membership row under an update lock. Hold a
    # shared lock while reviewing and committing the currently allowed effect.
    user = session.get(
        User, access.actor.user_id, with_for_update={"read": True}, populate_existing=True
    )
    if user is None or not user.is_active:
        raise PermissionDeniedError("user is not active")
    if access.membership_id is None:
        raise PermissionDeniedError("journal actions require company membership")
    session.get(
        Membership, access.membership_id, with_for_update={"read": True}, populate_existing=True
    )
    current = load_access(session, access.actor, access.company_id)
    for action in actions:
        current.require("journals", action)
    return current


def _visible_revision(access: CompanyAccess, revision: JournalVersion) -> bool:
    return branch_visible(access, revision.branch_id) and (
        not revision.is_confidential or access.can("payroll", "view")
    )


def allowed_revisions(access: CompanyAccess) -> tuple:
    conditions = []
    if access.branch_scope != "all":
        conditions.append(JournalVersion.branch_id.in_(access.branch_ids))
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
    return JournalRecord(
        journal,
        revision,
        tuple(line for line in saved if not line.is_replacement),
        tuple(line for line in saved if line.is_replacement),
        _links(session, access, journal) if include_links else PostingLinks(),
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


def _query_journal_list(
    access: CompanyAccess,
    *,
    fiscal_year: int | None,
    status: Literal["draft", "posted"] | None,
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
    return statement


def list_journals(
    session: Session,
    access: CompanyAccess,
    *,
    fiscal_year: int | None,
    status: Literal["draft", "posted"] | None,
    offset: int,
    limit: int,
) -> list[JournalRecord]:
    access.require("journals", "view")
    statement = _query_journal_list(access, fiscal_year=fiscal_year, status=status)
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
) -> list[tuple[Journal, JournalVersion, Decimal, Decimal]]:
    access.require("journals", "export")
    statement = _query_journal_list(access, fiscal_year=fiscal_year, status=status)
    statement = (
        statement.add_columns(
            func.sum(case((JournalLine.side == "debit", JournalLine.amount_irr), else_=0)),
            func.sum(case((JournalLine.side == "credit", JournalLine.amount_irr), else_=0)),
        )
        .join(
            JournalLine,
            and_(
                JournalLine.company_id == JournalVersion.company_id,
                JournalLine.journal_id == JournalVersion.journal_id,
                JournalLine.version == JournalVersion.version,
                JournalLine.is_replacement.is_(False),
            ),
        )
        .group_by(
            Journal.id, JournalVersion.company_id, JournalVersion.journal_id, JournalVersion.version
        )
    )
    return [
        (journal, revision, debit, credit)
        for journal, revision, debit, credit in session.execute(statement)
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


def _template_snapshot(session: Session, company_id: uuid.UUID) -> dict[str, object]:
    template = session.get(DocumentTemplate, (company_id, "journal"))
    if template is None:
        name = company_settings.DOCUMENT_TYPES["journal"].label
        return {
            "title": name,
            "show_logo": True,
            "show_tax_identity": True,
            "footer": None,
            "version": 0,
        }
    return {
        "title": template.title,
        "show_logo": template.show_logo,
        "show_tax_identity": template.show_tax_identity,
        "footer": template.footer,
        "version": template.version,
    }


def _prepare(
    session: Session,
    access: CompanyAccess,
    kind: DraftKind,
    value: DraftInput,
) -> PreparedRevision:
    day = value.document_date or datetime.now(_TEHRAN).date()
    period = _period_for_date(session, access.company_id, day)
    if kind == "opening" and day != period.start_date:
        raise InvalidInputError(_OPENING_DATE_ERROR, field_name="document_date")
    require_branch(session, access, value.branch_id)
    description = optional_text(value.description, "description")
    lines, is_confidential = resolve_lines(session, access, value.lines, value.branch_id)
    settings = company_settings.ensure_settings(session, access)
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
        template=_template_snapshot(session, access.company_id),
        lines=lines,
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
            or journal.sales_dispatch_id
            or journal.sales_invoice_id
            or journal.settlement_id,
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
                if field.name != "value"
            }
            session.add(
                JournalLine(
                    company_id=access.company_id,
                    journal_id=journal.id,
                    version=version,
                    is_replacement=is_replacement,
                    **values,
                    **asdict(line.value),
                )
            )
    session.flush()
    return revision


def _request(
    session: Session, access: CompanyAccess, request_key: str, request_hash: str
) -> tuple[str, Journal | None]:
    key = required_text(request_key, "request_key", maximum=120)
    if key.startswith("system:"):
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
    sales_dispatch_id: uuid.UUID | None = None,
    sales_invoice_id: uuid.UUID | None = None,
    settlement_id: uuid.UUID | None = None,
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
        sales_dispatch_id=sales_dispatch_id,
        sales_invoice_id=sales_invoice_id,
        settlement_id=settlement_id,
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
) -> JournalRecord:
    request_hash = digest((kind, source_id, template_origin_id, asdict(draft)))
    key, saved = _request(session, access, request_key, request_hash)
    if saved is not None:
        return _record(session, access, saved)
    prepared = _prepare(session, access, kind, draft)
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
    kind: DraftKind,
    draft: DraftInput,
) -> JournalRecord:
    access = _write_access(session, access, "create")
    return _create_draft(
        session, access, request_key=request_key, kind=kind, draft=draft, source_id=None
    )


def is_purchase_receipt_journal(journal: Journal) -> bool:
    return journal.purchase_receipt_id is not None


def _trade_document_journal(
    session: Session,
    access: CompanyAccess,
    document_id: uuid.UUID,
    source: TradeDocumentSource,
    *,
    lock: bool = False,
) -> Journal | None:
    _, column = _TRADE_DOCUMENT_SOURCES[source]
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
    journal = _trade_document_journal(session, access, receipt_id, "purchase_receipt")
    return _record(session, access, journal) if journal is not None else None


def purchase_invoice_detail(
    session: Session, access: CompanyAccess, invoice_id: uuid.UUID
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = _trade_document_journal(session, access, invoice_id, "purchase_invoice")
    return _record(session, access, journal) if journal is not None else None


def sales_dispatch_detail(
    session: Session, access: CompanyAccess, dispatch_id: uuid.UUID
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = _trade_document_journal(session, access, dispatch_id, "sales_dispatch")
    return _record(session, access, journal) if journal is not None else None


def sales_invoice_detail(
    session: Session, access: CompanyAccess, invoice_id: uuid.UUID
) -> JournalRecord | None:
    access.require("journals", "view")
    journal = _trade_document_journal(session, access, invoice_id, "sales_invoice")
    return _record(session, access, journal) if journal is not None else None


def _prepare_trade_document(
    session: Session,
    access: CompanyAccess,
    *,
    document_id: uuid.UUID,
    source: TradeDocumentSource,
    expected_version: int | None,
    draft: DraftInput,
    operation: dict[str, object],
) -> JournalRecord:
    """Append a trade document revision while the caller holds its order lock."""
    access = _write_access(session, access, "view", "create")
    journal = _trade_document_journal(session, access, document_id, source, lock=True)
    prepared = replace(_prepare(session, access, "manual", draft), operation=operation)
    if journal is None:
        if expected_version is not None:
            raise ConflictError("journal version changed", field_name="version")
        prefix, _ = _TRADE_DOCUMENT_SOURCES[source]
        journal, revision = _insert_draft(
            session,
            access,
            request_key=f"{prefix}{document_id}",
            request_hash=digest(operation),
            kind="manual",
            prepared=prepared,
            purchase_receipt_id=document_id if source == "purchase_receipt" else None,
            purchase_invoice_id=document_id if source == "purchase_invoice" else None,
            sales_dispatch_id=document_id if source == "sales_dispatch" else None,
            sales_invoice_id=document_id if source == "sales_invoice" else None,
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


def prepare_purchase_receipt(
    session: Session,
    access: CompanyAccess,
    *,
    receipt_id: uuid.UUID,
    expected_version: int | None,
    draft: DraftInput,
    operation: dict[str, object],
) -> JournalRecord:
    return _prepare_trade_document(
        session, access, document_id=receipt_id, source="purchase_receipt",
        expected_version=expected_version, draft=draft, operation=operation,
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
    return _prepare_trade_document(
        session, access, document_id=invoice_id, source="purchase_invoice",
        expected_version=expected_version, draft=draft, operation=operation,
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
    return _prepare_trade_document(
        session, access, document_id=dispatch_id, source="sales_dispatch",
        expected_version=expected_version, draft=draft, operation=operation,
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
    return _prepare_trade_document(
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
    for action in ("import", "create"):
        access.require("journals", action)
    prepared = _prepare(session, access, kind, draft)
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
) -> JournalRecord:
    access = _write_access(session, access, "import", "create")
    return _create_draft(
        session,
        access,
        request_key=request_key,
        kind=kind,
        draft=draft,
        source_id=source_id,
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
    if journal.settlement_id is not None:
        raise ConflictError("edit this journal from its settlement")
    if journal.source_id is not None:
        raise ConflictError("workbook draft preserves the confirmed imported rows")
    prepared = _prepare(session, access, journal.kind, draft)
    return _save_edit(session, access, journal, prepared)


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
        template=_template_snapshot(session, access.company_id),
        lines=reversed_lines,
        replacement_lines=replacement_lines,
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
    session: Session, access: CompanyAccess, journal_id: uuid.UUID
) -> JournalRecord:
    original_journal = _get_journal(session, access, journal_id, lock=True)
    original = _record(session, access, original_journal, include_links=False)
    if is_purchase_receipt_journal(original_journal):
        raise ConflictError("purchase receipt correction requires an inventory reversal")
    if original_journal.purchase_invoice_id is not None:
        raise ConflictError("purchase invoice correction requires a payable reversal")
    if original_journal.sales_dispatch_id is not None:
        raise ConflictError("sales dispatch correction requires an inventory and revenue reversal")
    if original_journal.sales_invoice_id is not None:
        raise ConflictError("sales invoice correction requires a receivable reversal")
    if original_journal.settlement_id is not None:
        raise ConflictError("settlement correction requires a settlement reversal")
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
    journal.number = number.text
    journal.sequence = number.sequence
    journal.approval = {"version": revision.version, "digest": revision.digest, **approval}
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


def post(
    session: Session,
    access: CompanyAccess,
    *,
    journal_id: uuid.UUID,
    version: int,
    approved_digest: str,
    purchase_receipt_id: uuid.UUID | None = None,
    purchase_invoice_id: uuid.UUID | None = None,
    sales_dispatch_id: uuid.UUID | None = None,
    sales_invoice_id: uuid.UUID | None = None,
    settlement_id: uuid.UUID | None = None,
) -> JournalRecord:
    access = _write_access(session, access, "approve", "post")
    journal = _get_journal(session, access, journal_id, lock=True)
    record = _record(session, access, journal, include_links=False)
    revision = record.revision
    for label, recorded, requested in (
        ("purchase receipt", journal.purchase_receipt_id, purchase_receipt_id),
        ("purchase invoice", journal.purchase_invoice_id, purchase_invoice_id),
        ("sales dispatch", journal.sales_dispatch_id, sales_dispatch_id),
        ("sales invoice", journal.sales_invoice_id, sales_invoice_id),
        ("settlement", journal.settlement_id, settlement_id),
    ):
        if recorded != requested:
            if recorded is not None:
                raise ConflictError(f"post this journal from its {label}")
            raise ConflictError(f"journal does not belong to this {label}")
    _check_version(revision, version, approved_digest)
    if journal.posted_at is not None:
        return _record(session, access, journal, revision)
    settings = _posting_separation(session, access, journal)
    original = (
        _correction_original(session, access, journal.reverses_id)
        if journal.reverses_id is not None
        else None
    )
    period, month = periods.require_open_for_commit(
        session, access, year=revision.fiscal_year, document_date=revision.document_date
    )
    _require_single_opening(session, access, journal, revision)
    chart.lock_chart(session, access.company_id, for_posting=True)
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
    checked_lines = record.replacement_lines if journal.reverses_id is not None else record.lines
    prepared_lines: tuple[ResolvedLine, ...] = ()
    confidential = False
    if checked_lines:
        prepared_lines, confidential = resolve_lines(
            session,
            access,
            tuple(input_from_line(line) for line in checked_lines),
            revision.branch_id,
            prefix="replacement.lines" if has_replacement else "lines",
            lock=True,
        )
        if prepared_lines != tuple(resolved_from_line(line) for line in checked_lines):
            raise ConflictError(
                "journal references changed since the draft was prepared", field_name="version"
            )

    sources = {}
    for action in ("approve", "post"):
        override = session.get(PermissionOverride, (access.membership_id, "journals", action))
        sources[action] = "member_override" if override is not None else "role_default"
    approval: dict[str, object] = {
        "membership_id": str(access.membership_id),
        "role": access.role,
        "permission_sources": sources,
        "settings_version": settings.version,
        "separate_posting_approval": settings.separate_posting_approval,
    }
    posted_at = datetime.now(UTC)
    for account in accounts.values():
        account.has_postings = True
    _post_header(session, access, journal, revision, period, month, approval, posted_at)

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
            session, access, replacement, replacement_revision,
            period, month, approval, posted_at,
        )
    return _record(session, access, journal, revision)


def totals(lines: tuple[JournalLine, ...]) -> tuple[str, str]:
    debit, credit = line_totals((line.side, line.amount_irr) for line in lines)
    return money(debit), money(credit)

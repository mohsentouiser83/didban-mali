"""Compare normalized fiscal workspace observations with posted commercial invoices."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, aliased

from didban.access.permissions import TRADE_ORDER_MODULES
from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger.journal_inputs import digest, money, required_text
from didban.ledger.journal_references import require_branch
from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.models import CompanySettingsVersion, FiscalPeriod
from didban.persistence.purchase_invoice_models import PurchaseInvoicePayable
from didban.persistence.sales_invoice_models import SalesInvoiceReceivable
from didban.persistence.tax_models import FiscalInvoiceComparison
from didban.persistence.trade_document_models import TradeDocument
from didban.tax import invoices
from didban.trade.orders import OrderKind, lock_current_membership

Subject = Literal["original", "correction", "cancellation", "return"]
ObservationStatus = Literal["accepted", "rejected", "pending", "unknown"]
ComparisonStatus = Literal["unlinked", "differences", "matched_available_fields"]
FISCAL_ID_PATTERN = r"^[A-Z0-9]{22}$"
ECONOMIC_CODE_PATTERN = r"^[0-9]{10,14}$"
RIAL_PATTERN = r"^[0-9]{1,26}$"


@dataclass(frozen=True, slots=True)
class InvoiceLink:
    order_id: uuid.UUID
    invoice_id: uuid.UUID
    journal_version: int
    journal_digest: str


@dataclass(frozen=True, slots=True)
class Observation:
    report_version: str
    document_date: date
    company_economic_code: str | None
    counterparty_economic_code: str | None
    net_irr: Decimal
    vat_irr: Decimal
    other_levies_irr: Decimal
    gross_irr: Decimal
    observed_status: ObservationStatus
    status_reference: str | None
    reason: str | None


@dataclass(frozen=True, slots=True)
class ComparisonInput:
    direction: OrderKind
    branch_id: uuid.UUID | None
    fiscal_id: str
    subject: Subject
    reference_fiscal_id: str | None
    source_sha256: str
    source_row: int
    observation: Observation
    invoice: InvoiceLink | None


def _lock(session: Session, company_id: uuid.UUID, identity: str) -> None:
    key = f"fiscal-comparison:{company_id}:{identity}"
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))


def lock_source_rows(
    session: Session, company_id: uuid.UUID, source_sha256: str, rows: Iterable[int],
) -> None:
    for row in sorted(set(rows)):
        _lock(session, company_id, f"row:{source_sha256}:{row}")


def _read_access(access: CompanyAccess, direction: OrderKind) -> None:
    access.require("fiscal_comparisons", "view")
    access.require(TRADE_ORDER_MODULES[direction], "view")
    access.require("journals", "view")


def _observed(value: ComparisonInput) -> dict:
    observation = value.observation
    if (
        observation.net_irr + observation.vat_irr + observation.other_levies_irr
        != observation.gross_irr
    ):
        raise InvalidInputError("fiscal amounts do not total to gross", field_name="gross_irr")
    if value.subject == "original":
        if value.reference_fiscal_id is not None or observation.reason is not None:
            raise InvalidInputError(
                "original invoice cannot refer to an earlier one", field_name="subject"
            )
    elif not value.reference_fiscal_id or value.reference_fiscal_id == value.fiscal_id:
        raise InvalidInputError(
            "provide a different reference fiscal identifier", field_name="reference_fiscal_id"
        )
    elif value.invoice is not None:
        raise InvalidInputError(
            "link the original invoice through its own observation", field_name="invoice"
        )
    result = asdict(observation)
    result["report_version"] = required_text(
        observation.report_version, "report_version", maximum=160
    )
    if value.subject != "original":
        result["reason"] = required_text(observation.reason or "", "reason")
    if observation.status_reference is not None:
        result["status_reference"] = required_text(
            observation.status_reference,
            "status_reference",
            maximum=160,
        )
    for name in ("net_irr", "vat_irr", "other_levies_irr", "gross_irr"):
        result[name] = money(result[name])
    result["document_date"] = observation.document_date.isoformat()
    return result


def _identity_found(
    session: Session,
    access: CompanyAccess,
    value: ComparisonInput,
) -> bool | None:
    row = FiscalInvoiceComparison
    related = tuple(
        session.scalars(
            select(row).where(
                row.company_id == access.company_id,
                row.fiscal_id.in_(
                    {
                        identity
                        for identity in (value.fiscal_id, value.reference_fiscal_id)
                        if identity
                    }
                ),
            )
        )
    )
    known_reference = False
    for earlier in related:
        if (earlier.direction, earlier.branch_id) != (value.direction, value.branch_id):
            raise ConflictError(
                "fiscal evidence is recorded under a different scope", field_name="fiscal_id"
            )
        if earlier.fiscal_id == value.reference_fiscal_id:
            known_reference = True
            continue
        if (
            earlier.subject != value.subject
            or earlier.reference_fiscal_id != value.reference_fiscal_id
        ):
            raise ConflictError("fiscal reference or subject changed", field_name="subject")
        if (
            value.invoice
            and earlier.invoice_id is not None
            and earlier.invoice_id != value.invoice.invoice_id
        ):
            raise ConflictError(
                "fiscal identity is already linked to another invoice", field_name="invoice"
            )
    return known_reference if value.reference_fiscal_id else None


def _snapshot(
    session: Session,
    access: CompanyAccess,
    value: ComparisonInput,
    observed: dict,
) -> tuple[dict, invoices.InvoiceSource | None]:
    reference_found = _identity_found(session, access, value)
    if value.invoice is None:
        return {
            "comparison_status": "unlinked",
            "reference_found": reference_found,
            "differences": [],
            "coverage_gaps": ["local_invoice"],
        }, None

    link = value.invoice
    _lock(session, access.company_id, f"invoice:{link.invoice_id}")
    source = invoices.source(session, access, value.direction, link.order_id, link.invoice_id)
    posted = source.posted
    if (
        posted is None
        or posted.version != link.journal_version
        or posted.digest != link.journal_digest
    ):
        raise ConflictError("posted invoice review changed", field_name="invoice")
    if value.branch_id != source.invoice.branch_id:
        raise InvalidInputError("select the invoice branch", field_name="branch_id")

    operation = posted.revision.operation or {}
    account_role, side = (
        ("payable", "credit") if value.direction == "purchase" else ("receivable", "debit")
    )
    account_id = operation.get("account_mappings", {}).get(account_role, {}).get("account_id")
    ledger_lines = [
        line for line in posted.lines if str(line.account_id) == account_id and line.side == side
    ]
    if not ledger_lines or "lines" not in operation:
        raise ConflictError("posted invoice amount evidence is unavailable", field_name="invoice")
    ledger_gross = sum((line.amount_irr for line in ledger_lines), Decimal(0))
    net = sum((Decimal(line["net_irr"]) for line in operation["lines"]), Decimal(0))
    settings = session.get(
        CompanySettingsVersion, (access.company_id, posted.revision.settings_version)
    )
    company_identity = settings.snapshot.get("economic_code") if settings else None
    local = {
        "document_date": source.invoice.document_date.isoformat(),
        "company_economic_code": company_identity,
        "net_irr": money(net),
        "vat_irr": "0" if operation.get("no_vat_confirmed") is True
        else (operation.get("vat") or {}).get("total_irr"),
        "other_levies_irr": None,
        "gross_irr": money(ledger_gross),
    }
    differences = [
        field
        for field, internal in local.items()
        if internal is not None and observed[field] is not None and internal != observed[field]
    ]
    coverage_gaps = ["counterparty_economic_code"]
    coverage_gaps.extend(
        field
        for field, internal in local.items()
        if (internal is None or observed[field] is None)
        and (field != "other_levies_irr" or observed[field] != "0")
    )
    row = FiscalInvoiceComparison
    if (
        session.scalar(
            select(row.id)
            .where(
                row.company_id == access.company_id,
                row.invoice_id == link.invoice_id,
                row.fiscal_id != value.fiscal_id,
            )
            .limit(1)
        )
        is not None
    ):
        differences.append("additional_fiscal_identity")
    return {
        "comparison_status": "differences" if differences else "matched_available_fields",
        "reference_found": reference_found,
        "differences": differences,
        "coverage_gaps": coverage_gaps,
        "local": local,
        "order_id": str(source.order.id),
        "invoice_reference": operation["invoice_reference"],
        "journal_digest": posted.digest,
        "journal_number": posted.journal.number,
        "journal_positions": [line.position for line in ledger_lines],
        "company_settings_version": posted.revision.settings_version,
    }, source


def compare(
    session: Session, access: CompanyAccess, value: ComparisonInput
) -> FiscalInvoiceComparison:
    access = lock_current_membership(session, access)
    _read_access(access, value.direction)
    access.require("fiscal_comparisons", "create")
    if value.invoice is not None:
        access.require("fiscal_comparisons", "approve")
    require_branch(session, access, value.branch_id, allow_inactive=True)
    observed = _observed(value)
    request = digest({**asdict(value), "observation": observed})
    row = FiscalInvoiceComparison
    lock_source_rows(session, access.company_id, value.source_sha256, (value.source_row,))
    existing = session.scalar(
        select(row).where(
            row.company_id == access.company_id,
            row.source_sha256 == value.source_sha256,
            row.source_row == value.source_row,
            row.version == 1,
        )
    )
    if existing is not None:
        if existing.request_digest != request:
            raise ConflictError("fiscal source row is already recorded", field_name="source_row")
        return existing

    return _save(session, access, value, observed, request)


def _save(
    session: Session,
    access: CompanyAccess,
    value: ComparisonInput,
    observed: dict,
    request: str,
    *,
    supersedes_id: uuid.UUID | None = None,
) -> FiscalInvoiceComparison:
    _lock(session, access.company_id, f"tax-id:{value.fiscal_id}")
    snapshot, source = _snapshot(session, access, value, observed)
    posted = source.posted if source is not None else None
    result = FiscalInvoiceComparison(
        company_id=access.company_id,
        id=uuid.uuid4(),
        direction=value.direction,
        branch_id=value.branch_id,
        fiscal_id=value.fiscal_id,
        subject=value.subject,
        reference_fiscal_id=value.reference_fiscal_id,
        source_sha256=value.source_sha256,
        source_row=value.source_row,
        request_digest=request,
        version=2 if supersedes_id else 1,
        supersedes_id=supersedes_id,
        observed=observed,
        invoice_id=source.invoice.id if source else None,
        journal_id=posted.id if posted else None,
        journal_version=posted.version if posted else None,
        snapshot=snapshot,
        created_by=access.actor.user_id,
    )
    session.add(result)
    record_audit(
        session,
        access,
        event="fiscal_invoice.compared",
        detail={
            "comparison_id": str(result.id),
            "comparison_status": snapshot["comparison_status"],
        },
    )
    session.flush()
    return result


def link_invoice(
    session: Session,
    access: CompanyAccess,
    comparison_id: uuid.UUID,
    link: InvoiceLink,
) -> FiscalInvoiceComparison:
    access = lock_current_membership(session, access)
    access.require("fiscal_comparisons", "approve")
    saved = get(session, access, comparison_id)
    if saved.subject != "original" or saved.version != 1 or saved.invoice_id is not None:
        raise ConflictError("select the unlinked original observation", field_name="comparison_id")
    _lock(session, access.company_id, f"row:{saved.source_sha256}:{saved.source_row}")
    request = digest((saved.request_digest, asdict(link)))
    row = FiscalInvoiceComparison
    updated = session.scalar(
        select(row).where(
            row.company_id == access.company_id,
            row.supersedes_id == saved.id,
        )
    )
    if updated is not None:
        if updated.request_digest != request:
            raise ConflictError("observation is already linked to an invoice", field_name="invoice")
        return updated

    data = saved.observed
    observation = Observation(
        **{
            **data,
            "document_date": date.fromisoformat(data["document_date"]),
            **{
                field: Decimal(data[field])
                for field in ("net_irr", "vat_irr", "other_levies_irr", "gross_irr")
            },
        }
    )
    value = ComparisonInput(
        saved.direction,
        saved.branch_id,
        saved.fiscal_id,
        saved.subject,
        saved.reference_fiscal_id,
        saved.source_sha256,
        saved.source_row,
        observation,
        link,
    )
    return _save(session, access, value, data, request, supersedes_id=saved.id)


def history(
    session: Session,
    access: CompanyAccess,
    direction: OrderKind,
    *,
    fiscal_id: str | None,
    comparison_status: ComparisonStatus | None,
    offset: int,
    limit: int,
) -> list[FiscalInvoiceComparison]:
    _read_access(access, direction)
    row = FiscalInvoiceComparison
    newer = aliased(row)
    query = select(row).where(
        row.company_id == access.company_id,
        row.direction == direction,
        ~select(newer.id)
        .where(
            newer.company_id == row.company_id,
            newer.supersedes_id == row.id,
        )
        .exists(),
    )
    if access.branch_scope != "all":
        query = query.where(row.branch_id.in_(access.branch_ids))
    if fiscal_id is not None:
        query = query.where(row.fiscal_id == fiscal_id)
    if comparison_status is not None:
        query = query.where(row.snapshot["comparison_status"].astext == comparison_status)
    return list(
        session.scalars(query.order_by(row.created_at.desc(), row.id).offset(offset).limit(limit))
    )


def get(
    session: Session,
    access: CompanyAccess,
    comparison_id: uuid.UUID,
) -> FiscalInvoiceComparison:
    access.require("fiscal_comparisons", "view")
    row = session.get(FiscalInvoiceComparison, (access.company_id, comparison_id))
    if row is None:
        raise NotFoundError("fiscal comparison not found")
    _read_access(access, row.direction)
    require_branch(session, access, row.branch_id, allow_inactive=True)
    return row


@dataclass(frozen=True, slots=True)
class UnmatchedInvoice:
    invoice_id: uuid.UUID
    order_id: uuid.UUID
    branch_id: uuid.UUID | None
    document_date: date
    invoice_reference: str
    journal_id: uuid.UUID
    journal_version: int
    journal_digest: str
    recorded_gross_irr: Decimal


def unmatched_invoices(
    session: Session,
    access: CompanyAccess,
    direction: OrderKind,
    fiscal_year: int,
    *,
    branch_id: uuid.UUID | None,
    offset: int,
    limit: int,
) -> list[UnmatchedInvoice]:
    """List posted domestic invoices that have no fiscal observation linked to them."""
    _read_access(access, direction)
    if branch_id is not None:
        require_branch(session, access, branch_id, allow_inactive=True)
    period = session.get(FiscalPeriod, (access.company_id, fiscal_year))
    if period is None:
        raise NotFoundError("fiscal period not found", field_name="fiscal_year")
    posting = PurchaseInvoicePayable if direction == "purchase" else SalesInvoiceReceivable
    invoice, revision, comparison = TradeDocument, JournalVersion, FiscalInvoiceComparison
    query = (
        select(
            invoice.id,
            invoice.order_id,
            invoice.branch_id,
            invoice.document_date,
            posting.invoice_reference,
            Journal.id,
            revision.version,
            revision.digest,
            posting.amount_irr,
        )
        .select_from(posting)
        .join(
            invoice,
            and_(invoice.company_id == posting.company_id, invoice.id == posting.invoice_id),
        )
        .join(
            Journal,
            and_(Journal.company_id == posting.company_id, Journal.id == posting.journal_id),
        )
        .join(
            revision,
            and_(
                revision.company_id == Journal.company_id,
                revision.journal_id == Journal.id,
                revision.version == Journal.current_version,
            ),
        )
        .where(
            posting.company_id == access.company_id,
            Journal.posted_at.is_not(None),
            invoice.document_date.between(period.start_date, period.end_date),
            or_(invoice.currency_code.is_(None), invoice.currency_code == "IRR",
                invoice.warehouse_id.is_(None) if direction == "purchase" else False),
            ~select(comparison.id)
            .where(
                comparison.company_id == invoice.company_id,
                comparison.invoice_id == invoice.id,
            )
            .exists(),
        )
        .order_by(invoice.document_date, invoice.id)
        .offset(offset)
        .limit(limit)
    )
    if access.branch_scope != "all":
        query = query.where(invoice.branch_id.in_(access.branch_ids))
    if branch_id is not None:
        query = query.where(invoice.branch_id == branch_id)
    return [UnmatchedInvoice(*row) for row in session.execute(query)]

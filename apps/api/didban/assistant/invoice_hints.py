"""Resolve extracted invoice hints against currently authorized accounting records."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from didban.access.permissions import TRADE_ORDER_MODULES
from didban.access.service import CompanyAccess
from didban.assistant import intake
from didban.company import master_data
from didban.ledger import chart
from didban.ledger.journal_inputs import money
from didban.persistence.purchase_invoice_models import PurchaseInvoicePayable
from didban.persistence.sales_invoice_models import SalesInvoiceReceivable
from didban.persistence.trade_document_models import TradeDocument
from didban.trade.invoice_matching import invoice_reference_key
from didban.trade.orders import OrderKind

_LIMIT = 25


@dataclass(frozen=True)
class Candidate:
    record_id: uuid.UUID
    code: str
    name: str
    evidence: tuple[intake.FieldEvidence, ...]


@dataclass(frozen=True)
class Duplicate:
    invoice_id: uuid.UUID
    counterparty_id: uuid.UUID
    document_date: date
    reference: str
    booked_amount_irr: str
    evidence: tuple[intake.FieldEvidence, ...]
    source_path: str


@dataclass(frozen=True)
class Hints:
    intake_version: int
    intake_digest: str
    counterparties: tuple[Candidate, ...]
    accounts: tuple[Candidate, ...]
    reported_totals: tuple[intake.FieldEvidence, ...]
    possible_duplicates: tuple[Duplicate, ...]
    limitations: tuple[str, ...]


def _index(
    fields: list[intake.FieldEvidence], kind: str,
) -> dict[str, tuple[intake.FieldEvidence, ...]]:
    entries: dict[str, list[intake.FieldEvidence]] = {}
    for field in fields:
        if field.field == kind:
            entries.setdefault(invoice_reference_key(field.value), []).append(field)
    return {key: tuple(value) for key, value in entries.items()}


def _references(
    session: Session, access: CompanyAccess, fields: list[intake.FieldEvidence],
) -> tuple[tuple[Candidate, ...], tuple[Candidate, ...]]:
    parties = _index(fields, "counterparty")
    accounts = _index(fields, "account_hint")
    matched_parties = []
    matched_accounts = []
    if parties and access.can("counterparties", "view"):
        for row in master_data.list_records(session, access, kind="counterparty"):
            evidence = parties.get(invoice_reference_key(row.code)) or parties.get(
                invoice_reference_key(row.name)
            )
            if evidence and row.is_active:
                matched_parties.append(Candidate(row.id, row.code, row.name, evidence))
    if accounts and access.can("chart_of_accounts", "view"):
        for row in chart.list_accounts(session, access):
            evidence = accounts.get(invoice_reference_key(row.code)) or accounts.get(
                invoice_reference_key(row.title)
            )
            if evidence and row.is_active and row.level == "subsidiary":
                matched_accounts.append(Candidate(row.id, row.code, row.title, evidence))
    return tuple(matched_parties[:_LIMIT]), tuple(matched_accounts[:_LIMIT])


def _duplicates(
    session: Session,
    access: CompanyAccess,
    kind: OrderKind,
    party_hints: tuple[Candidate, ...],
    references: dict[str, tuple[intake.FieldEvidence, ...]],
) -> tuple[Duplicate, ...]:
    if not party_hints or not references or not access.can(TRADE_ORDER_MODULES[kind], "view"):
        return ()
    party_evidence = {hint.record_id: hint.evidence for hint in party_hints}
    invoice = SalesInvoiceReceivable if kind == "sale" else PurchaseInvoicePayable
    party = (
        SalesInvoiceReceivable.customer_id if kind == "sale" else PurchaseInvoicePayable.supplier_id
    )
    query = (
        select(invoice, party, TradeDocument.document_date)
        .join(
            TradeDocument,
            and_(
                TradeDocument.id == invoice.invoice_id,
                TradeDocument.company_id == invoice.company_id,
            ),
        )
        .where(
            invoice.company_id == access.company_id, party.in_(tuple(party_evidence)),
            invoice.reference_key.in_(tuple(references)),
        )
        .order_by(TradeDocument.document_date.desc(), invoice.invoice_id)
        .limit(_LIMIT)
    )
    if access.branch_scope != "all":
        query = query.where(TradeDocument.branch_id.in_(access.branch_ids))
    prefix = f"/api/companies/{access.company_id}/trade/{kind}/orders"
    return tuple(
        Duplicate(
            row.invoice_id, party_id, invoice_date, row.invoice_reference, money(row.amount_irr),
            (*party_evidence[party_id], *references[row.reference_key]),
            f"{prefix}/{row.order_id}/documents/invoice/{row.invoice_id}",
        )
        for row, party_id, invoice_date in session.execute(query)
    )


def read(
    session: Session, access: CompanyAccess, source_id: uuid.UUID, version: int,
) -> Hints:
    captured = intake.get(session, access, source_id, version=version)
    raw = captured.snapshot.get("extraction")
    fields = intake.Extraction.model_validate(raw).fields if raw else []
    party, accounts = _references(session, access, fields)
    references = _index(fields, "invoice_reference")
    kind: OrderKind = "sale" if captured.trade_kind == "sale" else "purchase"
    duplicates = _duplicates(session, access, kind, party, references)
    limitations = ["exact_text_candidates_require_review", "reported_totals_unverified"]
    if not raw:
        limitations.append("model_field_evidence_unavailable")
    if any(len(group) >= _LIMIT for group in (party, accounts, duplicates)):
        limitations.append("candidate_limit_reached")
    return Hints(
        captured.version, captured.digest, party, accounts,
        tuple(field for field in fields if field.field == "total"), duplicates, tuple(limitations),
    )

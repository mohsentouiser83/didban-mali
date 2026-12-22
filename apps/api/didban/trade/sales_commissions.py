"""Accrue contractual sales commissions on delivered net invoice amounts."""

from __future__ import annotations

import math
import uuid
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction

from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger import journals
from didban.ledger.journal_inputs import DraftInput, digest, money, required_text
from didban.ledger.journal_references import get_accounts
from didban.persistence.commission_models import SalesCommissionPosting, SalesCommissionTerm
from didban.persistence.journal_models import Journal
from didban.persistence.models import ChartAccountRole
from didban.persistence.sales_dispatch_models import SalesDispatchLine, SalesDispatchPosted
from didban.persistence.sales_invoice_models import SalesInvoiceReceivable, SalesReturnPosting
from didban.persistence.settlement_models import AdvanceApplication
from didban.persistence.stage2_models import CommercialContract, TradeReturn
from didban.persistence.trade_models import TradeOrder
from didban.trade import documents, orders
from didban.trade.delivery_obligations import billed_deliveries
from didban.trade.return_evidence import counterparty_leg

WORKFLOW = "sales_commission"
MAX_RATE_PERCENT = 100
RATE_DECIMAL_PLACES = 4


@dataclass(frozen=True)
class TermInput:
    contract_version: int
    payee_id: uuid.UUID
    liability_account_id: uuid.UUID
    rate_percent: Decimal
    evidence: str


def managed(operation: dict | None) -> bool:
    return bool(operation and operation.get("workflow") == WORKFLOW)


def _liability(session: Session, access: CompanyAccess, account_id: uuid.UUID):
    account = get_accounts(session, access, {account_id}).get(account_id)
    if (
        account is None
        or not account.is_active
        or account.level != "subsidiary"
        or account.normal_balance != "credit"
        or not account.code.startswith("3")
        or "counterparty" not in (account.detail1_type, account.detail2_type)
    ):
        raise InvalidInputError(
            "select an active commission liability with counterparty detail",
            field_name="liability_account_id",
        )
    return account


def set_term(
    session: Session,
    access: CompanyAccess,
    contract_id: uuid.UUID,
    values: TermInput,
) -> SalesCommissionTerm:
    access = orders.lock_current_membership(session, access)
    access.require("sales_commissions", "approve_commission")
    if access.branch_scope != "all":
        raise InvalidInputError(
            "company-wide contract terms require all-branch scope",
            field_name="contract_id",
        )
    contract = session.scalar(
        select(CommercialContract).where(
            CommercialContract.company_id == access.company_id,
            CommercialContract.id == contract_id,
        )
    )
    if contract is None:
        raise NotFoundError("commercial contract not found")
    if contract.version != values.contract_version or contract.status != "active":
        raise ConflictError("the active contract version changed", field_name="contract_version")
    if (
        not values.rate_percent.is_finite()
        or not 0 < values.rate_percent <= MAX_RATE_PERCENT
        or values.rate_percent.as_tuple().exponent < -RATE_DECIMAL_PLACES
    ):
        raise InvalidInputError(
            "provide a supported positive commission rate", field_name="rate_percent"
        )
    master_data.require_reference(
        session,
        access,
        record_id=values.payee_id,
        kind="counterparty",
        field_name="payee_id",
    )
    _liability(session, access, values.liability_account_id)
    evidence = required_text(values.evidence, "evidence", maximum=240)
    key = f"didban.sales.commission.term:{access.company_id}:{contract_id}:{contract.version}"
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": key},
    )
    row = session.get(SalesCommissionTerm, (access.company_id, contract_id, contract.version))
    payload = (values.payee_id, values.liability_account_id, values.rate_percent, evidence)
    if row is not None:
        if (row.payee_id, row.liability_account_id, row.rate_percent, row.evidence) != payload:
            raise ConflictError(
                "approve terms on a new contract version", field_name="contract_version"
            )
        return row
    row = SalesCommissionTerm(
        company_id=access.company_id,
        contract_id=contract_id,
        contract_version=contract.version,
        payee_id=values.payee_id,
        liability_account_id=values.liability_account_id,
        rate_percent=values.rate_percent,
        evidence=evidence,
        approved_by=access.actor.user_id,
    )
    session.add(row)
    session.flush()
    record_audit(
        session,
        access,
        event="sales.commission_terms_approved",
        detail={
            "contract_id": str(contract_id),
            "contract_version": contract.version,
        },
    )
    return row


def _term(session: Session, order: TradeOrder) -> SalesCommissionTerm:
    if order.contract_id is None or order.contract_version is None:
        raise InvalidInputError(
            "select an invoice with an approved contract", field_name="invoice_id"
        )
    term = session.get(
        SalesCommissionTerm, (order.company_id, order.contract_id, order.contract_version)
    )
    if term is None:
        raise InvalidInputError(
            "the invoice contract has no commission terms", field_name="invoice_id"
        )
    return term


def _basis(session: Session, company: uuid.UUID, invoice_id: uuid.UUID, cutoff: date) -> dict:
    billed = billed_deliveries
    delivery = SalesDispatchPosted
    line = SalesDispatchLine
    delivered = list(
        session.execute(
            select(billed.invoice_line_id, billed.dispatch_line_id, billed.net_irr)
            .join(
                line,
                and_(
                    line.company_id == billed.company_id,
                    line.dispatch_line_id == billed.dispatch_line_id,
                ),
            )
            .join(
                delivery,
                and_(
                    delivery.company_id == line.company_id, delivery.dispatch_id == line.dispatch_id
                ),
            )
            .where(
                billed.company_id == company,
                billed.invoice_id == invoice_id,
                delivery.document_date <= cutoff,
            )
            .order_by(billed.invoice_line_id, billed.dispatch_line_id)
        )
    )
    effect, returned = SalesReturnPosting, TradeReturn
    returns = list(
        session.execute(
            select(effect.journal_id, func.coalesce(
                effect.original_sale_value_irr,
                effect.receivable_reduction_irr + effect.customer_credit_irr - effect.vat_irr,
            ))
            .join(
                returned,
                and_(returned.company_id == effect.company_id, returned.id == effect.return_id),
            )
            .where(
                effect.company_id == company,
                effect.invoice_id == invoice_id,
                returned.document_date <= cutoff,
            )
            .order_by(effect.journal_id)
        )
    )
    application = AdvanceApplication
    rate_adjustments = session.execute(
        select(Journal.id, application.amount_irr - application.invoice_reduction_irr)
        .join(Journal, and_(
            Journal.company_id == application.company_id,
            Journal.advance_application_id == application.id,
        ))
        .where(
            application.company_id == company,
            application.sales_invoice_id == invoice_id,
            application.document_date <= cutoff,
            application.delivery_journal_id.is_not(None),
            Journal.posted_at.is_not(None),
        )
        .order_by(Journal.id)
    ).all()
    net = sum(int(amount) for _, _, amount in delivered) - sum(int(amount) for _, amount in returns)
    net += sum(int(amount) for _, amount in rate_adjustments)
    basis = {
        "net_irr": str(net),
        "deliveries": [
            [str(invoice), str(dispatch), money(amount)] for invoice, dispatch, amount in delivered
        ],
        "returns": [[str(journal), money(amount)] for journal, amount in returns],
    }
    if rate_adjustments:
        basis["advance_rate_adjustments"] = [
            [str(journal), money(amount)] for journal, amount in rate_adjustments
        ]
    return basis


def _plan(
    session: Session,
    access: CompanyAccess,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    cutoff: date,
) -> tuple[dict, DraftInput | None]:
    order, invoice = documents.get_document(
        session,
        access,
        kind="sale",
        document_type="invoice",
        order_id=order_id,
        document_id=invoice_id,
    )
    access.require("journals", "view")
    if invoice.document_date > cutoff:
        raise InvalidInputError("select an invoice by the assessment date", field_name="as_of")
    receivable = session.get(SalesInvoiceReceivable, (access.company_id, invoice_id))
    if receivable is None:
        raise ConflictError("post the sales invoice before assessing commission")
    term = _term(session, order)
    basis = _basis(session, access.company_id, invoice_id, cutoff)
    accrued = math.floor(
        Fraction(int(basis["net_irr"])) * Fraction(term.rate_percent) / 100 + Fraction(1, 2)
    )
    postings = list(
        session.scalars(
            select(SalesCommissionPosting)
            .where(
                SalesCommissionPosting.company_id == access.company_id,
                SalesCommissionPosting.invoice_id == invoice_id,
            )
            .order_by(SalesCommissionPosting.as_of, SalesCommissionPosting.journal_id)
        )
    )
    if postings and postings[-1].as_of > cutoff:
        raise ConflictError("the date precedes a recorded commission", field_name="as_of")
    previous = sum(int(item.change_irr) for item in postings)
    change = accrued - previous
    result = {
        **basis,
        "workflow": WORKFLOW,
        "invoice_id": str(invoice_id),
        "contract_id": str(term.contract_id),
        "contract_version": term.contract_version,
        "payee_id": str(term.payee_id),
        "rate_percent": money(term.rate_percent),
        "terms_evidence": term.evidence,
        "as_of": cutoff.isoformat(),
        "accrued_irr": str(accrued),
        "change_irr": str(change),
        "prior_journals": [str(item.journal_id) for item in postings],
    }
    if not change:
        return result, None
    expense = session.get(ChartAccountRole, (access.company_id, "sales_commission"))
    liability = _liability(session, access, term.liability_account_id)
    if expense is None:
        raise InvalidInputError(
            "configure the sales commission expense", field_name="account_mapping"
        )
    cost = get_accounts(session, access, {expense.account_id})[expense.account_id]
    if not cost.is_active or cost.normal_balance != "debit" or not cost.code.startswith(("7", "8")):
        raise InvalidInputError(
            "configure the sales commission expense", field_name="account_mapping"
        )
    result.update(
        expense_version=cost.version,
        expense_role_version=expense.version,
        liability_version=liability.version,
    )
    return result, DraftInput(
        cutoff,
        invoice.branch_id,
        f"کارمزد فروش {receivable.invoice_reference}",
        tuple(
            counterparty_leg(cost, term.payee_id).whole_rial_lines(
                abs(change),
                "debit" if change > 0 else "credit",
            )
            + counterparty_leg(liability, term.payee_id).whole_rial_lines(
                abs(change),
                "credit" if change > 0 else "debit",
            )
        ),
    )


def preview(
    session: Session,
    access: CompanyAccess,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    cutoff: date,
) -> dict:
    material, draft = _plan(session, access, order_id, invoice_id, cutoff)
    return {**material, "digest": digest((material, asdict(draft) if draft is not None else None))}


def prepare(
    session: Session,
    access: CompanyAccess,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    cutoff: date,
    basis_digest: str,
) -> journals.JournalRecord:
    access = orders.lock_current_membership(session, access)
    access.require("sales_commissions", "create")
    documents.lock_order_documents(session, access.company_id, order_id)
    material, draft = _plan(session, access, order_id, invoice_id, cutoff)
    if draft is None or digest((material, asdict(draft))) != basis_digest:
        raise ConflictError("review the current invoice commission basis", field_name="digest")
    return journals.create_controlled_draft(
        session,
        access,
        request_key=f"system:sales:commission:{basis_digest}",
        draft=draft,
        operation=material,
    )


def post(
    session: Session,
    access: CompanyAccess,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    journal_id: uuid.UUID,
    version: int,
    approved_digest: str,
) -> journals.JournalRecord:
    access = orders.lock_current_membership(session, access)
    access.require("sales_commissions", "approve_commission")
    documents.lock_order_documents(session, access.company_id, order_id)
    review = journals.journal_detail(session, access, journal_id)
    saved = review.revision.operation
    if not managed(saved) or saved["invoice_id"] != str(invoice_id):
        raise NotFoundError("commission journal not found")
    documents.get_document(
        session,
        access,
        kind="sale",
        document_type="invoice",
        order_id=order_id,
        document_id=invoice_id,
    )
    record = journals.post(
        session,
        access,
        journal_id=journal_id,
        version=version,
        approved_digest=approved_digest,
        commission_invoice_id=invoice_id,
    )
    if session.get(SalesCommissionPosting, (access.company_id, journal_id)) is not None:
        return record
    cutoff = review.revision.document_date
    current, _ = _plan(session, access, order_id, invoice_id, cutoff)
    if current != saved:
        raise ConflictError("the commission calculation changed", field_name="version")
    session.add(
        SalesCommissionPosting(
            company_id=access.company_id,
            journal_id=journal_id,
            journal_version=record.version,
            invoice_id=invoice_id,
            contract_id=uuid.UUID(saved["contract_id"]),
            contract_version=saved["contract_version"],
            as_of=cutoff,
            change_irr=Decimal(saved["change_irr"]),
            accrued_irr=Decimal(saved["accrued_irr"]),
        )
    )
    session.flush()
    record_audit(
        session,
        access,
        event="sales.commission_posted",
        detail={
            "invoice_id": str(invoice_id),
            "journal_id": str(journal_id),
        },
    )
    return record

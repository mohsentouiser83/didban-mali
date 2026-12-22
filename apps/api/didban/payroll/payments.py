"""Confidential recording of confirmed disbursements against a payslip."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger import journals
from didban.ledger.journal_inputs import DraftInput, LineInput, digest, money, required_text
from didban.payroll import accruals, loan_evidence, personnel
from didban.persistence.journal_models import Journal
from didban.persistence.models import ChartAccount
from didban.persistence.payroll_models import PayrollPayment
from didban.trade.orders import lock_current_membership

InstrumentKind = Literal["cash_box", "bank_account"]


@dataclass(frozen=True)
class PaymentInput:
    payment_date: date
    instrument_kind: InstrumentKind
    instrument_id: uuid.UUID
    amount_irr: str
    reference: str
    evidence: str


@dataclass(frozen=True)
class PaymentRecord:
    payment: PayrollPayment
    journal: journals.JournalRecord


def _payment(
    session: Session, access: CompanyAccess, slip_id: uuid.UUID, payment_id: uuid.UUID
) -> PayrollPayment:
    payment = session.scalar(
        select(PayrollPayment).where(
            PayrollPayment.company_id == access.company_id,
            PayrollPayment.slip_id == slip_id,
            PayrollPayment.id == payment_id,
        )
    )
    if payment is None:
        raise NotFoundError("payroll payment not found")
    return payment


def _journal(
    session: Session, access: CompanyAccess, payment: PayrollPayment
) -> journals.JournalRecord:
    journal = journals.payroll_payment_detail(session, access, payment.id)
    if journal is None:
        raise NotFoundError("payroll payment draft not found")
    return journal


def _require_capacity(
    session: Session,
    current: accruals.PayslipRecord,
    amount: Decimal,
    payment_date: date,
) -> None:
    if current.journal.journal.posted_at is None:
        raise ConflictError("post the payroll accrual before recording payment")
    if payment_date < current.journal.revision.document_date:
        raise InvalidInputError("the payment date precedes accrual", field_name="payment_date")
    slip = current.slip
    already_paid = session.scalar(
        select(func.coalesce(func.sum(PayrollPayment.amount_irr), 0))
        .join(
            Journal,
            and_(
                Journal.company_id == PayrollPayment.company_id,
                Journal.payroll_payment_id == PayrollPayment.id,
            ),
        )
        .where(
            PayrollPayment.company_id == slip.company_id,
            PayrollPayment.slip_id == slip.id,
            Journal.posted_at.is_not(None),
        )
    )
    net = Decimal(current.evidence["amounts"]["net_irr"])
    offsets = loan_evidence.salary_offsets(session, slip.company_id, slip_id=slip.id)
    if amount > net - already_paid - offsets:
        raise InvalidInputError(
            "the payment exceeds the unpaid net salary", field_name="amount_irr"
        )


def _plan(
    session: Session,
    access: CompanyAccess,
    current: accruals.PayslipRecord,
    payment: PayrollPayment,
) -> tuple[DraftInput, dict[str, object]]:
    access.require("treasury", "view")
    slip = current.slip
    instrument = master_data.require_reference(
        session,
        access,
        record_id=payment.instrument_id,
        kind=payment.instrument_kind,
        branch_id=slip.branch_id,
        field_name="instrument_id",
    )
    if instrument.currency_code != "IRR":
        raise InvalidInputError("select a rial cash or bank account", field_name="instrument_id")
    role = "cash" if payment.instrument_kind == "cash_box" else "bank"
    account, role_version = accruals._mappings(session, access, {role})[role]
    original = current.evidence["accounts"]["payroll_payable"]
    payable = session.scalar(
        select(ChartAccount)
        .where(
            ChartAccount.company_id == access.company_id,
            ChartAccount.id == uuid.UUID(original["account_id"]),
        )
        .execution_options(populate_existing=True)
    )
    if payable is None or not payable.is_active or not account.is_active:
        raise InvalidInputError(
            "select active payroll payment accounts", field_name="account_mapping"
        )
    if payment.instrument_kind not in (account.detail1_type, account.detail2_type):
        raise InvalidInputError(
            "the cash account must carry the instrument detail", field_name="instrument_id"
        )
    if "employee" not in (payable.detail1_type, payable.detail2_type):
        raise InvalidInputError(
            "the accrual account must carry employee detail", field_name="account_mapping"
        )
    amount = money(payment.amount_irr)
    lines = (
        LineInput(
            payable.id,
            "debit",
            amount,
            "rial",
            slip.employee_id if payable.detail1_type == "employee" else None,
            slip.employee_id if payable.detail2_type == "employee" else None,
        ),
        LineInput(
            account.id,
            "credit",
            amount,
            "rial",
            instrument.id if account.detail1_type == payment.instrument_kind else None,
            instrument.id if account.detail2_type == payment.instrument_kind else None,
        ),
    )
    operation = {
        "payroll_payment_id": str(payment.id),
        "payroll_slip_id": str(slip.id),
        "accrual_journal_id": str(current.journal.id),
        "accrual_digest": current.journal.digest,
        "payment_date": payment.payment_date.isoformat(),
        "amount_irr": amount,
        "instrument_id": str(instrument.id),
        "instrument_kind": payment.instrument_kind,
        "reference": payment.reference,
        "evidence": payment.evidence,
        "accounts": accruals._mapping_evidence({role: (account, role_version)}),
        "payable_account": {"account_id": str(payable.id), "account_version": payable.version},
    }
    return DraftInput(
        payment.payment_date, slip.branch_id, "پرداخت حقوق و دستمزد", lines
    ), operation


def create(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    year: int,
    month: int,
    *,
    request_key: str,
    values: PaymentInput,
) -> PaymentRecord:
    access = lock_current_membership(session, access)
    access.require("payroll_payments", "create")
    personnel.lock_employee(session, access, employee_id)
    current = accruals.get(session, access, employee_id, year, month)
    key = required_text(request_key, "idempotency_key", maximum=160)
    reference = required_text(values.reference, "reference", maximum=120)
    evidence = required_text(values.evidence, "evidence", maximum=240)
    amount = Decimal(personnel.rial(values.amount_irr, "amount_irr", positive=True))
    signature = digest(
        (
            values.payment_date,
            values.instrument_kind,
            values.instrument_id,
            money(amount),
            reference,
            evidence,
        )
    )
    payment = session.scalar(
        select(PayrollPayment).where(
            PayrollPayment.company_id == access.company_id,
            PayrollPayment.slip_id == current.slip.id,
            PayrollPayment.request_key == key,
        )
    )
    if payment is not None:
        if payment.request_digest != signature or payment.created_by != access.actor.user_id:
            raise ConflictError(
                "payroll payment request already used", field_name="idempotency_key"
            )
        return PaymentRecord(payment, _journal(session, access, payment))
    _require_capacity(session, current, amount, values.payment_date)
    payment = PayrollPayment(
        id=uuid.uuid4(),
        company_id=access.company_id,
        slip_id=current.slip.id,
        instrument_id=values.instrument_id,
        instrument_kind=values.instrument_kind,
        payment_date=values.payment_date,
        amount_irr=amount,
        reference=reference,
        evidence=evidence,
        request_key=key,
        request_digest=signature,
        created_by=access.actor.user_id,
    )
    # Validate instrument and accounts before attempting to persist their references.
    draft, operation = _plan(session, access, current, payment)
    session.add(payment)
    session.flush()
    journal = journals.prepare_payroll_payment(
        session,
        access,
        payment_id=payment.id,
        draft=draft,
        operation=operation,
        expected_version=None,
    )
    return PaymentRecord(payment, journal)


def list_payments(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    year: int,
    month: int,
    *,
    offset: int,
    limit: int | None,
) -> list[PaymentRecord]:
    current = accruals.get(session, access, employee_id, year, month)
    return [
        PaymentRecord(row, _journal(session, access, row))
        for row in session.scalars(
            select(PayrollPayment)
            .where(
                PayrollPayment.company_id == access.company_id,
                PayrollPayment.slip_id == current.slip.id,
            )
            .order_by(PayrollPayment.payment_date, PayrollPayment.id)
            .offset(offset)
            .limit(limit)
        )
    ]


def prepare(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    year: int,
    month: int,
    *,
    payment_id: uuid.UUID,
    version: int,
) -> PaymentRecord:
    access = lock_current_membership(session, access)
    access.require("payroll_payments", "edit")
    personnel.lock_employee(session, access, employee_id)
    current = accruals.get(session, access, employee_id, year, month)
    payment = _payment(session, access, current.slip.id, payment_id)
    _require_capacity(session, current, payment.amount_irr, payment.payment_date)
    draft, operation = _plan(session, access, current, payment)
    return PaymentRecord(
        payment,
        journals.prepare_payroll_payment(
            session,
            access,
            payment_id=payment.id,
            draft=draft,
            operation=operation,
            expected_version=version,
        ),
    )


def post(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    year: int,
    month: int,
    *,
    payment_id: uuid.UUID,
    version: int,
    approved_digest: str,
) -> PaymentRecord:
    access = lock_current_membership(session, access)
    for module, action in (
        ("payroll", "approve"),
        ("payroll", "post"),
        ("treasury", "approve"),
        ("journals", "approve"),
        ("journals", "post"),
    ):
        access.require(module, action)
    personnel.lock_employee(session, access, employee_id)
    current = accruals.get(session, access, employee_id, year, month)
    payment = _payment(session, access, current.slip.id, payment_id)
    review = _journal(session, access, payment)
    if review.version != version or review.digest != approved_digest:
        raise ConflictError("payroll payment version changed", field_name="version")
    if review.journal.posted_at is not None:
        return PaymentRecord(payment, review)
    _require_capacity(session, current, payment.amount_irr, payment.payment_date)
    journal = journals.post(
        session,
        access,
        journal_id=review.id,
        version=version,
        approved_digest=approved_digest,
        payroll_payment_id=payment.id,
    )
    _, operation = _plan(session, access, current, payment)
    if operation != review.revision.operation:
        raise ConflictError(
            "payroll payment requires review of current accounts", field_name="version"
        )
    record_audit(
        session,
        access,
        event="payroll.payment_posted",
        detail={"payment_id": str(payment.id), "journal_id": str(journal.id), "version": version},
    )
    return PaymentRecord(payment, journal)

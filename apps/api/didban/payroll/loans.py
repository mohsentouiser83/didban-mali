"""Confidential staff advances, loan installments, repayments and salary offsets."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from typing import Final, Literal

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger import journals
from didban.ledger.journal_inputs import DraftInput, LineInput, Side, digest, money, required_text
from didban.ledger.journal_references import branch_visible, get_accounts
from didban.payroll import accruals, loan_evidence, payments, personnel
from didban.persistence.journal_models import Journal
from didban.persistence.models import ChartAccount
from didban.persistence.payroll_models import EmployeeLoan, EmployeeLoanEvent
from didban.trade.orders import lock_current_membership

LoanKind = Literal["advance", "loan"]
EventKind = Literal["disbursement", "cash_repayment", "salary_offset"]
MAX_INSTALLMENTS: Final = 120


@dataclass(frozen=True)
class InstallmentInput:
    due_on: date
    principal_irr: str


@dataclass(frozen=True)
class LoanInput:
    kind: LoanKind
    agreed_on: date
    principal_irr: str
    reference: str
    evidence: str
    installments: tuple[InstallmentInput, ...]


@dataclass(frozen=True)
class EventInput:
    kind: EventKind
    document_date: date
    amount_irr: str
    evidence: str
    installment_position: int | None = None
    instrument_kind: payments.InstrumentKind | None = None
    instrument_id: uuid.UUID | None = None
    fiscal_year: int | None = None
    fiscal_month: int | None = None


def _scope(access: CompanyAccess, employee_id: uuid.UUID) -> Select[tuple[EmployeeLoan]]:
    query = select(EmployeeLoan).where(
        EmployeeLoan.company_id == access.company_id,
        EmployeeLoan.employee_id == employee_id,
    )
    if access.branch_scope != "all":
        query = query.where(EmployeeLoan.branch_id.in_(access.branch_ids))
    return query


def _loan(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    loan_id: uuid.UUID,
) -> EmployeeLoan:
    personnel.employee(session, access, employee_id)
    loan = session.scalar(_scope(access, employee_id).where(EmployeeLoan.id == loan_id))
    if loan is None:
        raise NotFoundError("employee loan not found")
    return loan


def _events(session: Session, loan: EmployeeLoan) -> list[EmployeeLoanEvent]:
    entry = EmployeeLoanEvent
    return list(
        session.scalars(
            select(entry)
            .where(
                entry.company_id == loan.company_id,
                entry.loan_id == loan.id,
            )
            .order_by(entry.document_date, entry.journal_id)
        )
    )


def _schedule(values: LoanInput, principal: int) -> list[dict[str, str]]:
    if not 1 <= len(values.installments) <= MAX_INSTALLMENTS:
        raise InvalidInputError("provide the contractual installments", field_name="installments")
    result = []
    total = 0
    previous = values.agreed_on
    for index, row in enumerate(values.installments):
        field = f"installments.{index}"
        if row.due_on < previous or (index and row.due_on == previous):
            raise InvalidInputError(
                "enter distinct due dates in order", field_name=f"{field}.due_on"
            )
        previous = row.due_on
        amount = personnel.rial(row.principal_irr, f"{field}.principal_irr", positive=True)
        total += amount
        result.append({"due_on": row.due_on.isoformat(), "principal_irr": money(amount)})
    if total != principal:
        raise InvalidInputError("installments must total the principal", field_name="installments")
    return result


def register(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    request_key: str,
    values: LoanInput,
) -> EmployeeLoan:
    access = lock_current_membership(session, access)
    access.require("employee_loans", "create")
    personnel.lock_employee(session, access, employee_id)
    worker = personnel.employee(session, access, employee_id, write=True)
    key = required_text(request_key, "idempotency_key", maximum=160)
    reference = required_text(values.reference, "reference", maximum=120)
    evidence = required_text(values.evidence, "evidence", maximum=240)
    request_digest = digest(asdict(values))
    query = select(EmployeeLoan).where(
        EmployeeLoan.company_id == access.company_id,
        EmployeeLoan.employee_id == worker.id,
    )
    saved = session.scalar(query.where(EmployeeLoan.request_key == key))
    if saved is not None:
        if (
            not branch_visible(access, saved.branch_id)
            or saved.request_digest != request_digest
            or saved.created_by != access.actor.user_id
        ):
            raise ConflictError("loan request is already in use", field_name="idempotency_key")
        return saved
    if session.scalar(query.where(EmployeeLoan.reference == reference)) is not None:
        raise ConflictError("loan reference is already in use", field_name="reference")
    principal = personnel.rial(values.principal_irr, "principal_irr", positive=True)
    loan = EmployeeLoan(
        id=uuid.uuid4(),
        company_id=access.company_id,
        employee_id=worker.id,
        branch_id=worker.branch_id,
        kind=values.kind,
        agreed_on=values.agreed_on,
        principal_irr=principal,
        reference=reference,
        evidence=evidence,
        schedule=_schedule(values, principal),
        request_key=key,
        request_digest=request_digest,
        created_by=access.actor.user_id,
    )
    session.add(loan)
    session.flush()
    record_audit(session, access, event="payroll.loan_registered", detail={"loan_id": str(loan.id)})
    return loan


def position(session: Session, loan: EmployeeLoan) -> dict[str, object]:
    history = _events(session, loan)
    disbursed = any(row.kind == "disbursement" for row in history)
    allocations: dict[int, Decimal] = defaultdict(Decimal)
    for row in history:
        if row.installment_position is not None:
            allocations[row.installment_position] += row.amount_irr
    return {
        "id": loan.id,
        "employee_id": loan.employee_id,
        "branch_id": loan.branch_id,
        "kind": loan.kind,
        "agreed_on": loan.agreed_on,
        "principal_irr": money(loan.principal_irr),
        "reference": loan.reference,
        "evidence": loan.evidence,
        "disbursed": disbursed,
        "outstanding_irr": money(
            loan.principal_irr - sum(allocations.values()) if disbursed else 0
        ),
        "installments": [
            {
                **entry,
                "position": i,
                "repaid_irr": money(allocations[i]),
                "remaining_irr": money(Decimal(entry["principal_irr"]) - allocations[i]),
            }
            for i, entry in enumerate(loan.schedule, start=1)
        ],
        "posted_journal_ids": [row.journal_id for row in history],
    }


def get(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    loan_id: uuid.UUID,
) -> dict[str, object]:
    return position(session, _loan(session, access, employee_id, loan_id))


def list_loans(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    *,
    limit: int,
    offset: int,
) -> list[dict[str, object]]:
    personnel.employee(session, access, employee_id)
    query = _scope(access, employee_id).order_by(
        EmployeeLoan.agreed_on.desc(),
        EmployeeLoan.created_at.desc(),
        EmployeeLoan.id.desc(),
    )
    return [position(session, row) for row in session.scalars(query.limit(limit).offset(offset))]


def _check_balance(
    history: list[EmployeeLoanEvent],
    loan: EmployeeLoan,
    values: EventInput,
    amount: Decimal,
) -> EmployeeLoanEvent | None:
    disbursement = next((row for row in history if row.kind == "disbursement"), None)
    if values.document_date < loan.agreed_on:
        raise InvalidInputError("the event precedes the agreement", field_name="document_date")
    if values.kind == "disbursement":
        if disbursement is not None:
            raise ConflictError("the loan has already been disbursed")
        if values.installment_position is not None or amount != loan.principal_irr:
            raise InvalidInputError("disburse the approved principal", field_name="amount_irr")
        return None
    if disbursement is None or values.document_date < disbursement.document_date:
        raise ConflictError("post the disbursement before recording repayments")
    index = values.installment_position
    if index is None or not 1 <= index <= len(loan.schedule):
        raise InvalidInputError("select an agreed installment", field_name="installment_position")
    repaid = sum(
        (row.amount_irr for row in history if row.installment_position == index), Decimal(0)
    )
    if amount > Decimal(loan.schedule[index - 1]["principal_irr"]) - repaid:
        raise ConflictError("repayment exceeds the installment balance", field_name="amount_irr")
    return disbursement


def _line(
    account: ChartAccount,
    detail_kind: str,
    detail_id: uuid.UUID,
    side: Side,
    amount: Decimal,
    *,
    normal_balance: Side,
) -> LineInput:
    first = detail_id if account.detail1_type == detail_kind else None
    second = detail_id if account.detail2_type == detail_kind else None
    if (
        not account.is_active
        or account.normal_balance != normal_balance
        or (first is None and second is None)
    ):
        raise InvalidInputError(
            "configure a compatible ledger detail", field_name="account_mapping"
        )
    return LineInput(account.id, side, money(amount), "rial", first, second)


def _offset(
    session: Session,
    access: CompanyAccess,
    loan: EmployeeLoan,
    values: EventInput,
    amount: Decimal,
) -> tuple[LineInput, dict[str, object]]:
    if values.fiscal_year is None or values.fiscal_month is None:
        raise InvalidInputError("select the payslip period", field_name="fiscal_month")
    if values.instrument_id is not None or values.instrument_kind is not None:
        raise InvalidInputError(
            "select a payslip for salary deductions", field_name="instrument_id"
        )
    slip = accruals.get(
        session,
        access,
        loan.employee_id,
        values.fiscal_year,
        values.fiscal_month,
    )
    if slip.slip.branch_id != loan.branch_id:
        raise InvalidInputError(
            "the payslip and loan belong to different branches", field_name="fiscal_month"
        )
    payments._require_capacity(session, slip, amount, values.document_date)
    account_id = uuid.UUID(slip.evidence["accounts"]["payroll_payable"]["account_id"])
    account = get_accounts(session, access, {account_id})[account_id]
    return _line(account, "employee", loan.employee_id, "debit", amount, normal_balance="credit"), {
        "payroll_slip_id": str(slip.slip.id),
        "accrual_digest": slip.journal.digest,
        "fiscal_year": values.fiscal_year,
        "fiscal_month": values.fiscal_month,
        "counter_account_version": account.version,
    }


def _cash_leg(
    session: Session,
    access: CompanyAccess,
    loan: EmployeeLoan,
    values: EventInput,
    amount: Decimal,
) -> tuple[LineInput, dict[str, object]]:
    access.require("treasury", "view")
    if values.instrument_kind is None or values.instrument_id is None:
        raise InvalidInputError("select a cash or bank instrument", field_name="instrument_id")
    if values.fiscal_year is not None or values.fiscal_month is not None:
        raise InvalidInputError(
            "a cash event cannot use a payroll period", field_name="fiscal_month"
        )
    instrument = master_data.require_reference(
        session,
        access,
        record_id=values.instrument_id,
        kind=values.instrument_kind,
        field_name="instrument_id",
        branch_id=loan.branch_id,
    )
    if instrument.currency_code != "IRR":
        raise InvalidInputError("select a rial cash or bank account", field_name="instrument_id")
    role = "cash" if values.instrument_kind == "cash_box" else "bank"
    account, version = accruals._mappings(session, access, {role})[role]
    side = "credit" if values.kind == "disbursement" else "debit"
    return _line(
        account, values.instrument_kind, instrument.id, side, amount, normal_balance="debit"
    ), {
        "instrument_kind": values.instrument_kind,
        "instrument_id": str(instrument.id),
        "counter_account_version": account.version,
        "instrument_role_version": version,
    }


def _plan(
    session: Session,
    access: CompanyAccess,
    loan: EmployeeLoan,
    values: EventInput,
) -> tuple[DraftInput, dict[str, object]]:
    amount = Decimal(personnel.rial(values.amount_irr, "amount_irr", positive=True))
    source = _check_balance(_events(session, loan), loan, values, amount)
    if source is None:
        account, mapping_version = accruals._mappings(
            session,
            access,
            {"employee_advance"},
        )["employee_advance"]
    else:
        account = get_accounts(session, access, {source.principal_account_id})[
            source.principal_account_id
        ]
        mapping_version = None
    side = "debit" if values.kind == "disbursement" else "credit"
    principal = _line(account, "employee", loan.employee_id, side, amount, normal_balance="debit")
    counter, source_evidence = (
        _offset(session, access, loan, values, amount)
        if values.kind == "salary_offset"
        else _cash_leg(session, access, loan, values, amount)
    )
    if principal.account_id == counter.account_id:
        raise InvalidInputError(
            "select distinct loan and counter accounts", field_name="account_mapping"
        )
    operation = {
        **source_evidence,
        "workflow": loan_evidence.WORKFLOW,
        "loan_id": str(loan.id),
        "kind": values.kind,
        "amount_irr": money(amount),
        "document_date": values.document_date.isoformat(),
        "installment_position": values.installment_position,
        "evidence": required_text(values.evidence, "evidence", maximum=240),
        "principal_account_id": str(account.id),
        "principal_account_version": account.version,
        "principal_role_version": mapping_version,
        "disbursement_journal_id": str(source.journal_id) if source is not None else None,
        "request_digest": digest(asdict(values)),
    }
    return DraftInput(
        values.document_date,
        loan.branch_id,
        "مساعده و وام کارکنان",
        (principal, counter),
    ), operation


def _journal(
    session: Session,
    access: CompanyAccess,
    loan: EmployeeLoan,
    journal_id: uuid.UUID,
) -> journals.JournalRecord:
    review = journals.journal_detail(session, access, journal_id)
    operation = review.revision.operation
    if not loan_evidence.managed(operation) or operation["loan_id"] != str(loan.id):
        raise NotFoundError("employee loan journal not found")
    if operation["kind"] != "salary_offset":
        access.require("treasury", "view")
    return review


def get_event(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    loan_id: uuid.UUID,
    journal_id: uuid.UUID,
) -> journals.JournalRecord:
    return _journal(session, access, _loan(session, access, employee_id, loan_id), journal_id)


def prepare(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    loan_id: uuid.UUID,
    *,
    request_key: str,
    values: EventInput,
) -> journals.JournalRecord:
    access = lock_current_membership(session, access)
    access.require("employee_loans", "create")
    access.require("journals", "create")
    if values.kind != "salary_offset":
        access.require("treasury", "create")
    personnel.lock_employee(session, access, employee_id)
    loan = _loan(session, access, employee_id, loan_id)
    key = required_text(request_key, "idempotency_key", maximum=160)
    internal_key = f"system:payroll:staff-loan:{digest((loan.id, key))}"
    saved = session.scalar(
        select(Journal).where(
            Journal.company_id == access.company_id,
            Journal.request_key == internal_key,
        )
    )
    if saved is not None:
        review = _journal(session, access, loan, saved.id)
        if (
            review.revision.operation["request_digest"] != digest(asdict(values))
            or saved.created_by != access.actor.user_id
        ):
            raise ConflictError("event request is already in use", field_name="idempotency_key")
        return review
    draft, operation = _plan(session, access, loan, values)
    return journals.create_controlled_draft(
        session,
        access,
        request_key=internal_key,
        draft=draft,
        operation=operation,
        confidential=True,
    )


def _from_operation(operation: dict) -> EventInput:
    instrument = operation.get("instrument_id")
    return EventInput(
        kind=operation["kind"],
        amount_irr=operation["amount_irr"],
        evidence=operation["evidence"],
        document_date=date.fromisoformat(operation["document_date"]),
        installment_position=operation["installment_position"],
        instrument_kind=operation.get("instrument_kind"),
        fiscal_year=operation.get("fiscal_year"),
        instrument_id=uuid.UUID(instrument) if instrument is not None else None,
        fiscal_month=operation.get("fiscal_month"),
    )


def post(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    loan_id: uuid.UUID,
    journal_id: uuid.UUID,
    *,
    version: int,
    approved_digest: str,
) -> journals.JournalRecord:
    access = lock_current_membership(session, access)
    access.require("employee_loans", "approve")
    access.require("employee_loans", "post")
    personnel.lock_employee(session, access, employee_id)
    loan = _loan(session, access, employee_id, loan_id)
    review = _journal(session, access, loan, journal_id)
    operation = review.revision.operation
    values = _from_operation(operation)
    if values.kind != "salary_offset":
        access.require("treasury", "approve")
    already_posted = session.get(EmployeeLoanEvent, (loan.company_id, journal_id)) is not None
    posted = journals.post(
        session,
        access,
        journal_id=journal_id,
        version=version,
        approved_digest=approved_digest,
        employee_loan_id=loan.id,
    )
    if already_posted:
        return posted
    _, checked = _plan(session, access, loan, values)
    if {k: v for k, v in checked.items() if k != "request_digest"} != {
        k: v for k, v in operation.items() if k != "request_digest"
    }:
        raise ConflictError("review the current loan repayment basis", field_name="version")
    slip = operation.get("payroll_slip_id")
    session.add(
        EmployeeLoanEvent(
            company_id=loan.company_id,
            journal_id=posted.id,
            journal_version=posted.version,
            loan_id=loan.id,
            kind=values.kind,
            document_date=values.document_date,
            amount_irr=Decimal(values.amount_irr),
            installment_position=values.installment_position,
            payroll_slip_id=uuid.UUID(slip) if slip is not None else None,
            principal_account_id=uuid.UUID(operation["principal_account_id"]),
        )
    )
    session.flush()
    record_audit(
        session,
        access,
        event="payroll.loan_event_posted",
        detail={
            "loan_id": str(loan.id),
            "journal_id": str(posted.id),
            "version": version,
        },
    )
    return posted

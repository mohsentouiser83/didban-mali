"""Cash counts, fees, petty cash and channel payouts against approved journal drafts."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from decimal import Decimal, localcontext
from typing import Any, Literal, TypedDict

from sqlalchemy import case, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.company import service as numbering
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, LineInput, Side, digest, money, required_text
from didban.ledger.journal_references import require_branch
from didban.persistence.commitment_models import LoanInstallment, TreasuryCommitment
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import ChartAccount, ChartAccountRole, FiscalPeriod
from didban.persistence.treasury_models import TreasuryDocument, TreasuryPayoutAllocation
from didban.trade import orders
from didban.treasury import channels, checks, commitments, service

DocumentKind = Literal[
    "cash_count",
    "bank_fee",
    "petty_expense",
    "petty_return",
    "channel_payout",
    "channel_shortage",
    "channel_overage",
    "check_presentment",
    "check_clearance",
    "loan_draw",
    "loan_payment",
    "guarantee_record",
    "guarantee_release",
]
Status = Literal["recorded", "balanced", "draft", "posted", "reversed"]
_PETTY = frozenset({"petty_expense", "petty_return"})
# Historical funding records retain payroll confidentiality and reversal controls.
_RETIRED_FUNDING = "petty_funding"
_CONFIDENTIAL_PETTY = _PETTY | {_RETIRED_FUNDING}
_ALLOCATED_CHANNEL_DOCUMENTS = frozenset({"channel_payout", "channel_shortage"})
_TITLE = {
    "cash_count": "تعدیل شمارش صندوق",
    "bank_fee": "کارمزد بانکی",
    "petty_expense": "هزینه از تنخواه",
    "petty_return": "برگشت مانده تنخواه",
    "channel_payout": "واریز تسویه کانال پرداخت",
    "channel_shortage": "تعدیل کسری تسویه کانال پرداخت",
    "channel_overage": "ثبت اضافه واریز کانال پرداخت",
    "check_presentment": "واگذاری چک به بانک",
    "check_clearance": "وصول یا پرداخت چک",
    "loan_draw": "دریافت تسهیلات",
    "loan_payment": "پرداخت قسط تسهیلات",
    "guarantee_record": "ثبت انتظامی ضمانت‌نامه",
    "guarantee_release": "آزادسازی ضمانت‌نامه",
}


class Operation(TypedDict):
    treasury_document_id: str
    kind: str
    request_digest: str
    counter_account_id: str | None
    comparison: dict[str, str]
    draft_digest: str


@dataclass(frozen=True)
class DocumentInput:
    kind: DocumentKind
    scope_id: uuid.UUID
    branch_id: uuid.UUID | None
    document_date: date
    reference: str
    evidence: str
    amount_irr: str
    instrument_kind: service.InstrumentKind | None = None
    instrument_id: uuid.UUID | None = None
    counter_account_id: uuid.UUID | None = None
    fee_irr: str = "0"
    allocations: dict[str, str] = field(default_factory=dict)
    installment_position: int | None = None
    principal_irr: str = "0"
    interest_irr: str = "0"
    penalty_irr: str = "0"
    interest_account_id: uuid.UUID | None = None
    penalty_account_id: uuid.UUID | None = None


@dataclass(frozen=True)
class DocumentRecord:
    id: uuid.UUID
    kind: str
    scope_id: uuid.UUID
    branch_id: uuid.UUID | None
    document_date: date
    reference: str
    evidence: str
    payload: dict[str, Any]
    status: Status
    journal_id: uuid.UUID | None
    journal_version: int | None
    journal_digest: str | None
    entries: tuple[service.EntryRecord, ...]
    reversal_id: uuid.UUID | None
    number: str | None = None


@dataclass(frozen=True)
class DocumentReversal:
    id: uuid.UUID
    document_id: uuid.UUID
    document_date: date
    reason: str
    version: int
    digest: str
    posted: bool
    entries: tuple[service.EntryRecord, ...]


def _lock(session: Session, company_id: uuid.UUID, key: str) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.treasury.document:{company_id}:{key}"},
    )


def _amount(raw: str, field_name: str, *, allow_zero: bool = False) -> Decimal:
    return service._whole_rial(raw, field_name, allow_zero=allow_zero)


def _role(session: Session, access: CompanyAccess, role: str) -> ChartAccount:
    chart.lock_chart(session, access.company_id, for_posting=True)
    account = session.scalar(
        select(ChartAccount)
        .join(ChartAccountRole, ChartAccountRole.account_id == ChartAccount.id)
        .where(
            ChartAccountRole.company_id == access.company_id,
            ChartAccountRole.role == role,
            ChartAccount.company_id == access.company_id,
            ChartAccount.is_active.is_(True),
            ChartAccount.level == "subsidiary",
        )
    )
    if account is None:
        raise InvalidInputError(f"configure the {role} account", field_name="account_mapping")
    return account


def _reference(
    session: Session,
    access: CompanyAccess,
    *,
    record_id: uuid.UUID,
    kind: str,
    branch_id: uuid.UUID | None,
) -> MasterDataRecord:
    record = master_data.require_reference(
        session,
        access,
        record_id=record_id,
        kind=kind,
        field_name="instrument_id",
        branch_id=branch_id,
    )
    if kind in {"cash_box", "bank_account"} and record.currency_code != "IRR":
        raise InvalidInputError("select a rial instrument", field_name="instrument_id")
    return record


def _instrument_account(
    session: Session,
    access: CompanyAccess,
    kind: str,
    record_id: uuid.UUID,
    branch_id: uuid.UUID | None,
) -> ChartAccount:
    _reference(session, access, record_id=record_id, kind=kind, branch_id=branch_id)
    role = {"cash_box": "cash", "bank_account": "bank", "employee": "petty_cash"}[kind]
    account = _role(session, access, role)
    if kind not in {account.detail1_type, account.detail2_type}:
        raise InvalidInputError(
            "the mapped account needs the instrument as a detail", field_name="account_mapping"
        )
    return account


def _ledger_position(
    session: Session,
    access: CompanyAccess,
    *,
    account_id: uuid.UUID,
    detail_id: uuid.UUID,
    through: date,
    branch_id: uuid.UUID | None,
    exclude_journal_id: uuid.UUID | None,
) -> tuple[Decimal | None, bool]:
    fiscal_year = session.scalar(
        select(FiscalPeriod.fiscal_year).where(
            FiscalPeriod.company_id == access.company_id,
            FiscalPeriod.start_date <= through,
            FiscalPeriod.end_date >= through,
        )
    )
    if fiscal_year is None:
        raise InvalidInputError("create a fiscal period for this date", field_name="document_date")
    query = (
        select(
            func.coalesce(
                func.sum(
                    case(
                        (JournalLine.side == "debit", JournalLine.amount_irr),
                        else_=-JournalLine.amount_irr,
                    )
                ),
                0,
            ),
            func.count().filter(JournalVersion.is_confidential.is_(True)),
        )
        .select_from(JournalLine)
        .join(
            JournalVersion,
            (JournalVersion.company_id == JournalLine.company_id)
            & (JournalVersion.journal_id == JournalLine.journal_id)
            & (JournalVersion.version == JournalLine.version),
        )
        .join(Journal, journals.current_revision_join())
        .where(
            Journal.company_id == access.company_id,
            Journal.posted_at.is_not(None),
            JournalVersion.fiscal_year == fiscal_year,
            JournalVersion.document_date <= through,
            JournalLine.is_replacement.is_(False),
            JournalLine.account_id == account_id,
            or_(JournalLine.detail1_id == detail_id, JournalLine.detail2_id == detail_id),
        )
    )
    if branch_id is not None:
        query = query.where(JournalVersion.branch_id == branch_id)
    if exclude_journal_id is not None:
        query = query.where(Journal.id != exclude_journal_id)
    amount, confidential = session.execute(query).one()
    has_confidential = bool(confidential)
    return (
        None if has_confidential and not access.can("payroll", "view") else amount
    ), has_confidential


def _get(session: Session, access: CompanyAccess, document_id: uuid.UUID) -> TreasuryDocument:
    document = session.scalar(
        select(TreasuryDocument).where(
            TreasuryDocument.company_id == access.company_id, TreasuryDocument.id == document_id
        )
    )
    if (
        document is None
        or (document.branch_id is not None and not access.can_see_branch(document.branch_id))
        or (document.kind in _CONFIDENTIAL_PETTY and not access.can("payroll", "view"))
    ):
        raise NotFoundError("treasury document not found")
    return document


def _record(session: Session, access: CompanyAccess, document: TreasuryDocument) -> DocumentRecord:
    payload = dict(document.payload)
    company_wide = document.branch_id is None and access.branch_scope != "all"
    hide_comparison = document.kind == "cash_count" and (
        company_wide or (payload.get("book_confidential") and not access.can("payroll", "view"))
    )
    journal = None
    if access.can("journals", "view") and not hide_comparison and not company_wide:
        try:
            journal = journals.treasury_document_detail(session, access, document.id)
        except NotFoundError:
            # Treasury access can expose the source while its journal is confidential.
            hide_comparison = document.kind == "cash_count"
    if hide_comparison:
        for field_name in ("book_irr", "difference_irr"):
            payload[field_name] = None
    if journal is not None:
        comparison = (journal.revision.operation or {}).get("comparison", {})
        if comparison:
            payload.update(
                book_irr=comparison["book_irr"], difference_irr=comparison["difference_irr"]
            )
        status: Status = "posted" if journal.journal.posted_at is not None else "draft"
        if journal.links.reversal_id is not None:
            status = "reversed"
    elif document.kind == "cash_count" and payload.get("difference_irr") == "0":
        status = "balanced"
    else:
        status = "recorded"
    return DocumentRecord(
        document.id,
        document.kind,
        document.scope_id,
        document.branch_id,
        document.document_date,
        document.reference,
        document.evidence,
        payload,
        status,
        journal.id if journal else None,
        journal.version if journal else None,
        journal.digest if journal else None,
        tuple(
            service.EntryRecord(
                line.account_code, line.account_title, line.side, money(line.amount_irr)
            )
            for line in journal.lines
        )
        if journal
        else (),
        journal.links.reversal_id if journal else None,
        number=numbering.document_number(session, access.company_id, document.kind, document.id),
    )


def get(session: Session, access: CompanyAccess, document_id: uuid.UUID) -> DocumentRecord:
    access.require("treasury_documents", "view")
    return _record(session, access, _get(session, access, document_id))


def list_documents(
    session: Session, access: CompanyAccess, *, kind: DocumentKind | None = None,
    scope_id: uuid.UUID | None = None,
) -> list[DocumentRecord]:
    access.require("treasury_documents", "view")
    query = select(TreasuryDocument).where(TreasuryDocument.company_id == access.company_id)
    if kind is not None:
        query = query.where(TreasuryDocument.kind == kind)
    if scope_id is not None:
        query = query.where(TreasuryDocument.scope_id == scope_id)
    if access.branch_scope != "all":
        query = query.where(
            or_(
                TreasuryDocument.branch_id.is_(None),
                TreasuryDocument.branch_id.in_(access.branch_ids),
            )
        )
    if not access.can("payroll", "view"):
        query = query.where(TreasuryDocument.kind.not_in(_CONFIDENTIAL_PETTY))
    return [
        _record(session, access, document)
        for document in session.scalars(
            query.order_by(TreasuryDocument.document_date.desc(), TreasuryDocument.id)
        )
    ]


def _payload(
    session: Session,
    access: CompanyAccess,
    values: DocumentInput,
) -> dict[str, Any]:
    amount = _amount(values.amount_irr, "amount_irr", allow_zero=values.kind == "cash_count")
    payload: dict[str, Any] = {"amount_irr": money(amount)}
    if values.kind in checks.CHECK_EVENTS | commitments.EVENTS:
        return _registered_instrument_payload(session, access, values, amount)
    if values.kind == "cash_count":
        box = _reference(
            session, access, record_id=values.scope_id, kind="cash_box", branch_id=values.branch_id
        )
        if box.branch_id != values.branch_id:
            raise InvalidInputError("count the box in its own scope", field_name="branch_id")
        cash = _instrument_account(session, access, "cash_box", box.id, values.branch_id)
        book, confidential = _ledger_position(
            session,
            access,
            account_id=cash.id,
            detail_id=box.id,
            through=values.document_date,
            branch_id=values.branch_id,
            exclude_journal_id=None,
        )
        with localcontext() as context:
            context.prec = 65
            payload.update(
                book_irr=money(book) if book is not None else None,
                difference_irr=money(amount - book) if book is not None else None,
                book_confidential=confidential,
            )
        return payload
    if values.kind == "bank_fee":
        _reference(
            session,
            access,
            record_id=values.scope_id,
            kind="bank_account",
            branch_id=values.branch_id,
        )
        return payload
    if values.kind in _PETTY:
        _reference(
            session, access, record_id=values.scope_id, kind="employee", branch_id=values.branch_id
        )
        if values.kind == "petty_expense":
            payload["counter_account_id"] = str(values.counter_account_id)
            return payload
        if values.instrument_id is None or values.instrument_kind is None:
            raise InvalidInputError("select the return destination", field_name="instrument_id")
        _reference(
            session,
            access,
            record_id=values.instrument_id,
            kind=values.instrument_kind,
            branch_id=values.branch_id,
        )
        payload.update(
            instrument_kind=values.instrument_kind, instrument_id=str(values.instrument_id)
        )
        return payload
    return _channel_payload(session, access, values, amount, payload)


def _channel_payload(
    session: Session,
    access: CompanyAccess,
    values: DocumentInput,
    amount: Decimal,
    payload: dict[str, Any],
) -> dict[str, Any]:
    channel = channels.get(session, access, values.scope_id)
    if channel.branch_id != values.branch_id:
        raise InvalidInputError("use the channel branch", field_name="branch_id")
    if values.kind != "channel_shortage":
        if values.instrument_id is None:
            raise InvalidInputError("select the bank account", field_name="instrument_id")
        _reference(
            session,
            access,
            record_id=values.instrument_id,
            kind="bank_account",
            branch_id=values.branch_id,
        )
        payload["instrument_id"] = str(values.instrument_id)
    if values.kind != "channel_payout":
        payload["counter_account_id"] = str(values.counter_account_id)
    if values.kind == "channel_overage":
        return payload
    fee = _amount(values.fee_irr, "fee_irr", allow_zero=True)
    allocations = {i: money(_amount(v, "allocations")) for i, v in values.allocations.items()}
    with localcontext() as context:
        context.prec = 65
        allocated = sum(map(Decimal, allocations.values()))
        expected = amount + fee
    if allocated != expected:
        raise InvalidInputError(
            "allocate the approved settlement amount exactly", field_name="allocations"
        )
    payload.update(fee_irr=money(fee), allocations=allocations)
    return payload


def create(
    session: Session, access: CompanyAccess, *, request_key: str, values: DocumentInput
) -> DocumentRecord:
    access = orders.lock_current_membership(session, access)
    access.require("treasury_documents", "create")
    if values.kind not in _TITLE:
        raise InvalidInputError("unknown treasury document kind", field_name="kind")
    if values.branch_id is None and access.branch_scope != "all":
        raise PermissionDeniedError("company-wide treasury evidence requires all branches")
    require_branch(session, access, values.branch_id, lock=True)
    key = required_text(request_key, "idempotency_key", maximum=service.MAX_REQUEST_KEY)
    reference = required_text(values.reference, "reference", maximum=service.MAX_REFERENCE)
    evidence = required_text(values.evidence, "evidence", maximum=service.MAX_EVIDENCE_LENGTH)
    identity = digest(asdict(values))
    _lock(session, access.company_id, f"request:{key}")
    saved = session.scalar(
        select(TreasuryDocument).where(
            TreasuryDocument.company_id == access.company_id, TreasuryDocument.request_key == key
        )
    )
    if saved is not None:
        if saved.request_digest != identity or saved.created_by != access.actor.user_id:
            raise ConflictError("treasury request key is in use", field_name="idempotency_key")
        return _record(session, access, _get(session, access, saved.id))
    payload = _payload(session, access, values)
    document = TreasuryDocument(
        id=uuid.uuid4(),
        company_id=access.company_id,
        kind=values.kind,
        scope_id=values.scope_id,
        branch_id=values.branch_id,
        document_date=values.document_date,
        reference=reference,
        evidence=evidence,
        request_key=key,
        request_digest=identity,
        payload=payload,
        created_by=access.actor.user_id,
    )
    try:
        with session.begin_nested():
            session.add(document)
            session.flush()
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) != "23505":
            raise
        raise ConflictError(
            "this treasury reference is already recorded", field_name="reference"
        ) from exc
    if document.kind == "cash_count" and payload.get("difference_irr") == "0":
        numbering.issue_document_number(
            session, access, document.kind, document.id, document.document_date
        )
    record_audit(
        session,
        access,
        event="treasury.document_recorded",
        detail={"document_id": str(document.id)},
    )
    return _record(session, access, document)


def _adjustment_account(
    session: Session, access: CompanyAccess, account_id: uuid.UUID | None, side: Side
) -> ChartAccount:
    account = session.get(ChartAccount, account_id) if account_id is not None else None
    if (
        account is None
        or account.company_id != access.company_id
        or not account.is_active
        or account.level != "subsidiary"
        or account.normal_balance not in {side, "either"}
        or account.code.startswith("9")
        or account.detail1_required
        or account.detail2_required
        or account.detail1_type in {"cash_box", "bank_account", "employee"}
        or account.detail2_type in {"cash_box", "bank_account", "employee"}
    ):
        raise InvalidInputError(
            "select an applicable adjustment account with no required details",
            field_name="counter_account_id",
        )
    return account


def _line(
    document: TreasuryDocument,
    account: ChartAccount,
    side: Side,
    amount: Decimal,
    detail_type: str | None = None,
    detail_id: uuid.UUID | None = None,
) -> LineInput:
    return service._line(
        account,
        side,
        amount,
        detail_type=detail_type,
        detail_id=detail_id,
        description=document.reference,
    )


def _count_lines(
    session: Session,
    access: CompanyAccess,
    document: TreasuryDocument,
    account_id: uuid.UUID | None,
    exclude: uuid.UUID | None,
) -> tuple[tuple[LineInput, ...], dict[str, str]]:
    if document.branch_id is None and access.branch_scope != "all":
        raise PermissionDeniedError("company-wide cash counts require access to all branches")
    cash = _instrument_account(session, access, "cash_box", document.scope_id, document.branch_id)
    book, confidential = _ledger_position(
        session,
        access,
        account_id=cash.id,
        detail_id=document.scope_id,
        through=document.document_date,
        branch_id=document.branch_id,
        exclude_journal_id=exclude,
    )
    if book is None:
        raise PermissionDeniedError("the book balance includes confidential journals")
    if document.payload["book_irr"] not in (None, money(book)):
        raise ConflictError("cash book changed since the count was recorded", field_name="version")
    difference = Decimal(document.payload["amount_irr"]) - book
    comparison = {
        "book_irr": money(book),
        "difference_irr": money(difference),
        "confidential": "yes" if confidential else "no",
    }
    if difference == 0:
        return (), comparison
    side: Side = "debit" if difference > 0 else "credit"
    offset_side: Side = "credit" if difference > 0 else "debit"
    offset = _adjustment_account(session, access, account_id, offset_side)
    if cash.id == offset.id:
        raise InvalidInputError(
            "the count adjustment needs a different account", field_name="counter_account_id"
        )
    return (
        _line(document, cash, side, abs(difference), "cash_box", document.scope_id),
        _line(document, offset, offset_side, abs(difference)),
    ), comparison


def _petty_lines(
    session: Session, access: CompanyAccess, document: TreasuryDocument, exclude: uuid.UUID | None
) -> tuple[LineInput, ...]:
    petty = _instrument_account(session, access, "employee", document.scope_id, document.branch_id)
    amount = Decimal(document.payload["amount_irr"])
    balance, _ = _ledger_position(
        session,
        access,
        account_id=petty.id,
        detail_id=document.scope_id,
        through=document.document_date,
        branch_id=document.branch_id,
        exclude_journal_id=exclude,
    )
    if balance is None or amount > balance:
        raise ConflictError("petty cash does not have enough verified book capacity")
    owner = _line(document, petty, "credit", amount, "employee", document.scope_id)
    if document.kind == "petty_expense":
        expense = _adjustment_account(
            session, access, uuid.UUID(document.payload["counter_account_id"]), "debit"
        )
        if not expense.code.startswith(("7", "8")):
            raise InvalidInputError("select an expense account", field_name="counter_account_id")
        return _line(document, expense, "debit", amount), owner
    instrument_kind = document.payload["instrument_kind"]
    instrument_id = uuid.UUID(document.payload["instrument_id"])
    account = _instrument_account(
        session, access, instrument_kind, instrument_id, document.branch_id
    )
    return owner, _line(document, account, "debit", amount, instrument_kind, instrument_id)


def _bank_lines(
    session: Session, access: CompanyAccess, document: TreasuryDocument
) -> tuple[LineInput, ...]:
    if document.kind != "bank_fee":
        return _channel_lines(session, access, document)
    bank = _instrument_account(
        session, access, "bank_account", document.scope_id, document.branch_id
    )
    amount = Decimal(document.payload["amount_irr"])
    fee_account = _role(session, access, "bank_fees")
    if bank.id == fee_account.id:
        raise InvalidInputError(
            "the fee account must be separate from the bank", field_name="account_mapping"
        )
    return (
        _line(document, fee_account, "debit", amount),
        _line(document, bank, "credit", amount, "bank_account", document.scope_id),
    )


def _channel_lines(
    session: Session, access: CompanyAccess, document: TreasuryDocument
) -> tuple[LineInput, ...]:
    channel = channels.get(session, access, document.scope_id)
    amount = Decimal(document.payload["amount_irr"])
    if document.kind == "channel_overage":
        bank_id = uuid.UUID(document.payload["instrument_id"])
        bank = _instrument_account(session, access, "bank_account", bank_id, document.branch_id)
        offset = _adjustment_account(
            session, access, uuid.UUID(document.payload["counter_account_id"]), "credit"
        )
        return (
            _line(document, bank, "debit", amount, "bank_account", bank_id),
            _line(document, offset, "credit", amount),
        )
    channels.check_allocations(
        session, access, channel, document.document_date, document.payload["allocations"]
    )
    clearing = channels.clearing_account(session, access, channel.clearing_account_id)
    if document.kind == "channel_shortage":
        offset = _adjustment_account(
            session, access, uuid.UUID(document.payload["counter_account_id"]), "debit"
        )
        if offset.id == clearing.id:
            raise InvalidInputError(
                "select a separate adjustment account", field_name="counter_account_id"
            )
        return (
            _line(document, offset, "debit", amount),
            _line(document, clearing, "credit", amount),
        )
    bank_id = uuid.UUID(document.payload["instrument_id"])
    bank = _instrument_account(session, access, "bank_account", bank_id, document.branch_id)
    fee = Decimal(document.payload["fee_irr"])
    fees = (_line(document, _role(session, access, "channel_fees"), "debit", fee),) if fee else ()
    return (
        _line(document, bank, "debit", amount, "bank_account", bank_id),
        *fees,
        _line(document, clearing, "credit", amount + fee),
    )


def _draft(
    session: Session,
    access: CompanyAccess,
    document: TreasuryDocument,
    account_id: uuid.UUID | None,
    *,
    exclude: uuid.UUID | None = None,
) -> tuple[DraftInput, Operation]:
    comparison: dict[str, str] = {}
    with localcontext() as context:
        context.prec = 65
        if document.kind == "cash_count":
            lines, comparison = _count_lines(session, access, document, account_id, exclude)
        elif document.kind in _PETTY:
            lines = _petty_lines(session, access, document, exclude)
        elif document.kind in checks.CHECK_EVENTS:
            lines = _check_lines(session, access, document, exclude)
        elif document.kind in commitments.EVENTS:
            lines = _commitment_lines(session, access, document, exclude)
        else:
            lines = _bank_lines(session, access, document)
    draft = DraftInput(
        document.document_date,
        document.branch_id,
        f"{_TITLE[document.kind]} {document.reference}",
        lines,
    )
    operation: Operation = {
        "treasury_document_id": str(document.id),
        "kind": document.kind,
        "request_digest": document.request_digest,
        "counter_account_id": str(account_id) if account_id else None,
        "comparison": comparison,
        "draft_digest": digest(asdict(draft)),
    }
    return draft, operation


def _check_lines(
    session: Session,
    access: CompanyAccess,
    document: TreasuryDocument,
    exclude: uuid.UUID | None,
) -> tuple[LineInput, ...]:
    check = checks.get_row(session, access, document.scope_id)
    recognition = checks.recognition(session, check)
    if recognition is None or recognition.reversed:
        raise ConflictError("the check requires effective posted recognition")
    chain = checks.stages(session, check, exclude_journal_id=exclude)
    if document.kind in chain or "check_clearance" in chain:
        raise ConflictError("this check stage already posted")
    presenting = document.kind == "check_presentment"
    if presenting and check.direction != "receipt":
        raise InvalidInputError("present an incoming check", field_name="scope_id")
    bank_id = uuid.UUID(document.payload["instrument_id"])
    presentment = chain.get("check_presentment")
    expected_bank = (
        uuid.UUID(presentment.document.payload["instrument_id"])
        if presentment is not None
        else checks.bank(session, access, check)
    )
    if expected_bank is not None and bank_id != expected_bank:
        raise InvalidInputError(
            "use the bank of the earlier check stage", field_name="instrument_id"
        )
    origin = journals.journal_detail(
        session, access, presentment.journal_id if presentment else recognition.journal_id
    )
    if document.document_date < origin.revision.document_date:
        raise InvalidInputError("bank stage date precedes its source", field_name="document_date")
    incoming = check.direction == "receipt"
    if presentment is None and recognition.position is not None:
        previous_line = next(line for line in origin.lines if line.position == recognition.position)
    else:
        previous_line = origin.lines[0] if incoming else origin.lines[-1]
    previous = journals.input_from_line(previous_line)
    released = replace(previous, side="credit" if incoming else "debit")
    if presentment is None and recognition.position is not None:
        released = replace(released, amount=money(check.amount_irr), unit="rial")
    bank = _instrument_account(session, access, "bank_account", bank_id, document.branch_id)
    if presenting:
        collection = _role(session, access, "notes_in_collection")
        if collection.id == previous.account_id or collection.normal_balance != "debit":
            raise InvalidInputError(
                "map a separate collection account", field_name="account_mapping"
            )
        legs = {"counterparty": check.counterparty_id, "bank_account": bank_id}
        if not legs.keys() <= {collection.detail1_type, collection.detail2_type}:
            raise InvalidInputError(
                "the collection account needs counterparty and bank detail",
                field_name="account_mapping",
            )
        awaiting = replace(
            _line(document, collection, "debit", check.amount_irr),
            detail1_id=legs.get(collection.detail1_type),
            detail2_id=legs.get(collection.detail2_type),
        )
        return awaiting, released
    bank_side: Side = "debit" if incoming else "credit"
    bank_line = _line(document, bank, bank_side, check.amount_irr, "bank_account", bank_id)
    return (bank_line, released) if incoming else (released, bank_line)


def _registered_instrument_payload(
    session: Session,
    access: CompanyAccess,
    values: DocumentInput,
    amount: Decimal,
) -> dict[str, Any]:
    if values.kind in commitments.EVENTS:
        return _commitment_payload(session, access, values, amount)
    check = checks.get_row(session, access, values.scope_id)
    if check.branch_id != values.branch_id or check.amount_irr != amount:
        raise InvalidInputError("use the check amount and branch", field_name="scope_id")
    if values.instrument_id is None:
        raise InvalidInputError("select the bank account", field_name="instrument_id")
    _reference(
        session,
        access,
        record_id=values.instrument_id,
        kind="bank_account",
        branch_id=values.branch_id,
    )
    return {"amount_irr": money(amount), "instrument_id": str(values.instrument_id)}


def _commitment_payload(
    session: Session,
    access: CompanyAccess,
    values: DocumentInput,
    amount: Decimal,
) -> dict[str, Any]:
    row = commitments.get_row(session, access, values.scope_id)
    if row.branch_id != values.branch_id or values.document_date < row.document_date:
        raise InvalidInputError("use the commitment branch and valid date", field_name="scope_id")
    if values.kind.startswith("loan_") != (row.kind == "loan"):
        raise InvalidInputError(
            "treasury document does not belong to this commitment", field_name="scope_id"
        )
    if values.kind != "loan_payment":
        if amount != row.amount_irr:
            raise InvalidInputError("use the approved contract amount", field_name="amount_irr")
        return {"amount_irr": money(amount)}
    components = {
        field: service._whole_rial(getattr(values, field), field, allow_zero=True)
        for field in commitments.COMPONENTS
    }
    if sum(components.values()) != amount or values.installment_position is None:
        raise InvalidInputError(
            "payment components must match the installment payment", field_name="amount_irr"
        )
    for component in ("interest", "penalty"):
        if bool(components[f"{component}_irr"]) != bool(getattr(values, f"{component}_account_id")):
            raise InvalidInputError(
                "select the account for the component", field_name=f"{component}_account_id"
            )
    return {
        "amount_irr": money(amount),
        "installment_position": values.installment_position,
        **{field: money(value) for field, value in components.items()},
        "interest_account_id": str(values.interest_account_id)
        if values.interest_account_id
        else None,
        "penalty_account_id": str(values.penalty_account_id) if values.penalty_account_id else None,
    }


def _commitment_lines(
    session: Session,
    access: CompanyAccess,
    document: TreasuryDocument,
    exclude: uuid.UUID | None,
) -> tuple[LineInput, ...]:
    row = commitments.get_row(session, access, document.scope_id)
    if row.branch_id != document.branch_id or document.document_date < row.document_date:
        raise ConflictError("commitment branch or date changed")
    events = commitments.events(session, row, exclude=exclude)
    predecessors = {event.kind: (event, journal_id) for event, journal_id in events}
    if document.kind in predecessors and document.kind != "loan_payment":
        raise ConflictError("this commitment stage already posted")
    if row.kind == "loan":
        return _loan_lines(session, access, document, row, events)
    if document.kind == "guarantee_release":
        previous = predecessors.get("guarantee_record")
        if previous is None or document.document_date < previous[0].document_date:
            raise ConflictError("release requires the earlier memorandum entry")
        posted = journals.journal_detail(session, access, previous[1])
        return tuple(journals.input_from_line(line, reverse=True) for line in posted.lines)
    memorandum = _role(session, access, row.kind)
    offset = _role(session, access, f"{row.kind}_contra")
    if memorandum.id == offset.id or not all(a.code.startswith("9") for a in (memorandum, offset)):
        raise InvalidInputError(
            "map two distinct memorandum accounts", field_name="account_mapping"
        )
    return (
        _line(document, memorandum, "debit", row.amount_irr, "counterparty", row.counterparty_id),
        _line(document, offset, "credit", row.amount_irr, "counterparty", row.counterparty_id),
    )


def _loan_lines(
    session: Session,
    access: CompanyAccess,
    document: TreasuryDocument,
    row: TreasuryCommitment,
    events: list[tuple[TreasuryDocument, uuid.UUID]],
) -> tuple[LineInput, ...]:
    if row.bank_account_id is None:
        raise ConflictError("loan has no disbursement account")
    bank = _instrument_account(session, access, "bank_account", row.bank_account_id, row.branch_id)
    if document.kind == "loan_draw":
        principal = _role(session, access, f"{row.loan_class}_loan")
        if principal.normal_balance != "credit" or principal.id == bank.id:
            raise InvalidInputError("map the loan liability account", field_name="account_mapping")
        return (
            _line(document, bank, "debit", row.amount_irr, "bank_account", row.bank_account_id),
            _line(
                document, principal, "credit", row.amount_irr, "bank_account", row.bank_account_id
            ),
        )
    draw = next(
        ((event, journal_id) for event, journal_id in events if event.kind == "loan_draw"), None
    )
    if draw is None or document.document_date < draw[0].document_date:
        raise ConflictError("repayment requires the earlier disbursement")
    position = document.payload["installment_position"]
    installment = session.get(LoanInstallment, (access.company_id, row.id, position))
    if installment is None:
        raise InvalidInputError("select a scheduled installment", field_name="installment_position")
    paid = commitments.paid([event for event, _ in events], position)
    amounts = {field: Decimal(document.payload[field]) for field in commitments.COMPONENTS}
    if any(paid[field] + amount > getattr(installment, field) for field, amount in amounts.items()):
        raise ConflictError("payment exceeds the remaining component of the installment")
    origin = journals.journal_detail(session, access, draw[1])
    lines: list[LineInput] = []
    if amounts["principal_irr"]:
        principal = journals.input_from_line(origin.lines[-1], reverse=True)
        lines.append(replace(principal, amount=money(amounts["principal_irr"])))
    for name in ("interest", "penalty"):
        amount = amounts[f"{name}_irr"]
        if amount:
            account_id = uuid.UUID(document.payload[f"{name}_account_id"])
            account = session.get(ChartAccount, account_id)
            if (
                account is None
                or account.company_id != access.company_id
                or not account.is_active
                or account.level != "subsidiary"
                or not account.code.startswith(("3", "4", "8"))
                or account.id == origin.lines[-1].account_id
            ):
                raise InvalidInputError(
                    "select an applicable expense or liability account",
                    field_name=f"{name}_account_id",
                )
            lines.append(
                _line(document, account, "debit", amount, "bank_account", row.bank_account_id)
            )
    total = Decimal(document.payload["amount_irr"])
    return (*lines, _line(document, bank, "credit", total, "bank_account", row.bank_account_id))


def _lock_document_source(
    session: Session, access: CompanyAccess, document: TreasuryDocument
) -> None:
    if document.kind in _ALLOCATED_CHANNEL_DOCUMENTS:
        channels.lock(session, access.company_id, document.scope_id)
    if document.kind in checks.CHECK_EVENTS:
        checks.lock(session, access.company_id, document.scope_id)
    if document.kind in commitments.EVENTS:
        commitments.lock(session, access.company_id, document.scope_id)


def _require_source_reversible(
    session: Session,
    access: CompanyAccess,
    document: TreasuryDocument,
) -> None:
    if document.kind == "check_presentment":
        check = checks.get_row(session, access, document.scope_id)
        if "check_clearance" in checks.stages(session, check):
            raise ConflictError("reverse the clearance before reversing presentment")
    if document.kind in {"loan_draw", "guarantee_record"}:
        row = commitments.get_row(session, access, document.scope_id)
        dependent = "loan_payment" if document.kind == "loan_draw" else "guarantee_release"
        if any(event.kind == dependent for event, _ in commitments.events(session, row)):
            raise ConflictError("reverse the later commitment effects first")


def _require_active_document(document: TreasuryDocument) -> None:
    if document.kind == _RETIRED_FUNDING:
        raise ConflictError("petty cash funding has been retired")


def prepare(
    session: Session,
    access: CompanyAccess,
    document_id: uuid.UUID,
    *,
    version: int | None,
    counter_account_id: uuid.UUID | None,
) -> DocumentRecord:
    access = orders.lock_current_membership(session, access)
    access.require("treasury_documents", "create")
    _lock(session, access.company_id, str(document_id))
    document = _get(session, access, document_id)
    _require_active_document(document)
    _lock_document_source(session, access, document)
    if counter_account_id is not None and document.kind != "cash_count":
        raise InvalidInputError(
            "this operation uses its mapped account", field_name="counter_account_id"
        )
    draft, operation = _draft(session, access, document, counter_account_id)
    if not draft.lines:
        raise ConflictError("the count agrees with the book; no adjustment is required")
    journals.prepare_treasury_document(
        session,
        access,
        document_id=document.id,
        draft=draft,
        operation=dict(operation),
        expected_version=version,
        is_confidential=operation["comparison"].get("confidential") == "yes",
    )
    return _record(session, access, document)


def post(
    session: Session,
    access: CompanyAccess,
    document_id: uuid.UUID,
    *,
    version: int,
    approved_digest: str,
) -> DocumentRecord:
    access = orders.lock_current_membership(session, access)
    access.require("treasury_documents", "approve")
    _lock(session, access.company_id, str(document_id))
    document = _get(session, access, document_id)
    _require_active_document(document)
    _lock_document_source(session, access, document)
    current = journals.treasury_document_detail(session, access, document.id)
    if current is None:
        raise NotFoundError("treasury document draft not found")
    approval = current.revision.operation or {}
    already_posted = current.journal.posted_at is not None
    posted = journals.post(
        session,
        access,
        journal_id=current.id,
        version=version,
        approved_digest=approved_digest,
        treasury_document_id=document.id,
    )
    account = approval.get("counter_account_id")
    if already_posted:
        return _record(session, access, document)
    _, checked = _draft(
        session,
        access,
        document,
        uuid.UUID(account) if isinstance(account, str) else None,
        exclude=posted.id,
    )
    if checked != approval:
        raise ConflictError("treasury evidence or account mapping changed", field_name="version")
    if document.kind in _ALLOCATED_CHANNEL_DOCUMENTS:
        session.add_all(
            TreasuryPayoutAllocation(
                company_id=access.company_id,
                document_id=document.id,
                channel_id=document.scope_id,
                receipt_id=uuid.UUID(receipt_id),
                amount_irr=Decimal(amount),
            )
            for receipt_id, amount in document.payload["allocations"].items()
        )
    session.flush()
    return _record(session, access, document)


def _reversal_record(
    document: TreasuryDocument, journal: journals.JournalRecord
) -> DocumentReversal:
    return DocumentReversal(
        journal.id,
        document.id,
        journal.revision.document_date,
        journal.revision.correction_reason or "",
        journal.version,
        journal.digest,
        journal.journal.posted_at is not None,
        tuple(
            service.EntryRecord(
                line.account_code, line.account_title, line.side, money(line.amount_irr)
            )
            for line in journal.lines
        ),
    )


def list_reversals(
    session: Session, access: CompanyAccess, document_id: uuid.UUID
) -> list[DocumentReversal]:
    access.require("treasury_documents", "view")
    access.require("journals", "view")
    document = _get(session, access, document_id)
    visible = _record(session, access, document)
    if visible.journal_id is None:
        return []
    ids = session.scalars(
        select(Journal.id)
        .join(JournalVersion, journals.current_revision_join())
        .where(
            Journal.company_id == access.company_id,
            Journal.reverses_id == visible.journal_id,
            *journals.allowed_revisions(access),
        )
        .order_by(Journal.created_at.desc(), Journal.id)
    )
    return [
        _reversal_record(document, journals.journal_detail(session, access, reversal_id))
        for reversal_id in ids
    ]


def prepare_reversal(
    session: Session,
    access: CompanyAccess,
    document_id: uuid.UUID,
    *,
    request_key: str,
    document_date: date,
    reason: str,
) -> DocumentReversal:
    access = orders.lock_current_membership(session, access)
    access.require("treasury_documents", "create")
    _lock(session, access.company_id, str(document_id))
    document = _get(session, access, document_id)
    _lock_document_source(session, access, document)
    _require_source_reversible(session, access, document)
    original = journals.treasury_document_detail(session, access, document.id)
    if original is None:
        raise NotFoundError("the treasury document has no journal")
    record = journals.prepare_treasury_reversal(
        session,
        access,
        document_id=document.id,
        original_id=original.id,
        request_key=required_text(request_key, "idempotency_key", maximum=service.MAX_REQUEST_KEY),
        document_date=document_date,
        reason=required_text(reason, "reason", maximum=service.MAX_EVIDENCE_LENGTH),
    )
    return _reversal_record(document, record)


def post_reversal(
    session: Session,
    access: CompanyAccess,
    document_id: uuid.UUID,
    reversal_id: uuid.UUID,
    *,
    version: int,
    approved_digest: str,
) -> DocumentReversal:
    access = orders.lock_current_membership(session, access)
    access.require("treasury_documents", "approve")
    _lock(session, access.company_id, str(document_id))
    document = _get(session, access, document_id)
    _lock_document_source(session, access, document)
    original = journals.treasury_document_detail(session, access, document.id)
    reversal = journals.journal_detail(session, access, reversal_id)
    if original is None or reversal.journal.reverses_id != original.id:
        raise NotFoundError("reversal does not belong to this treasury document")
    already_posted = reversal.journal.posted_at is not None
    if not already_posted:
        _require_source_reversible(session, access, document)
    posted = journals.post(
        session,
        access,
        journal_id=reversal_id,
        version=version,
        approved_digest=approved_digest,
        treasury_document_reversal_id=document_id,
    )
    if not already_posted and document.kind == _RETIRED_FUNDING:
        account = _instrument_account(
            session, access, "employee", document.scope_id, document.branch_id
        )
        remaining, _ = _ledger_position(
            session,
            access,
            account_id=account.id,
            detail_id=document.scope_id,
            through=posted.revision.document_date,
            branch_id=document.branch_id,
            exclude_journal_id=None,
        )
        if remaining is None or remaining < 0:
            raise ConflictError("reversing this funding would leave a negative petty cash balance")
    if not already_posted:
        record_audit(
            session,
            access,
            event="treasury.document_reversed",
            detail={"document_id": str(document.id)},
        )
    return _reversal_record(document, posted)

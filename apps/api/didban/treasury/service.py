"""Transfers between the company's own cash boxes and bank accounts (D39).

A transfer moves one exact IRR amount from a source instrument to a destination
instrument through funds in transit, in two linked journals. The dispatch journal
is dated on the transfer date and credits the source; the receipt journal is
dated on or after the posted dispatch and debits the destination. Each journal
stays a draft until an authorized person approves its exact version, and the
stage record is written in the same transaction as the posting. Fees and
differences are separate adjustments. A bank fee has its own linked document.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Final, Literal, TypedDict, cast

from sqlalchemy import and_, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.company import service as numbering
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import (
    DraftInput,
    LineInput,
    Side,
    digest,
    money,
    required_text,
)
from didban.ledger.journal_references import require_branch
from didban.persistence.journal_models import Journal
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import ChartAccount, ChartAccountRole
from didban.persistence.treasury_models import (
    TreasuryDocument,
    TreasuryPosting,
    TreasuryTransfer,
    TreasuryTransferReversal,
)
from didban.trade import orders

InstrumentKind = Literal["cash_box", "bank_account"]
Stage = journals.TreasuryStage
TransferStatus = Literal[
    "unprepared", "dispatch_draft", "in_transit", "receipt_draft", "received", "reversed"
]

VALUE_PATTERN: Final = r"^[0-9]{1,24}$"
MAX_REFERENCE: Final = 120
MAX_REQUEST_KEY: Final = 200
MAX_EVIDENCE_LENGTH: Final = 240
# Commercial template account 10104 «وجوه در راه».
TRANSIT_ROLE: Final = "cash_in_transit"
_WHOLE_RIAL = re.compile(VALUE_PATTERN)
_INSTRUMENT_ROLES: Final[dict[str, str]] = {"cash_box": "cash", "bank_account": "bank"}
_POLICY: Final = {
    "decision": "D39",
    "rules": ["Treasury transfer through funds in transit"],
    "reference": "docs/financial-rules.md#approved-decisions",
    "summary": (
        "Move the exact amount through funds in transit: dispatch on the transfer date "
        "and receipt on or after the posted dispatch, each as its own approved journal."
    ),
}


@dataclass(frozen=True)
class TransferInput:
    transfer_date: date
    branch_id: uuid.UUID | None
    source_kind: InstrumentKind
    source_id: uuid.UUID
    destination_kind: InstrumentKind
    destination_id: uuid.UUID
    amount_irr: str
    reference: str
    replaces_transfer_id: uuid.UUID | None = None
    bank_fee_irr: str | None = None


@dataclass(frozen=True)
class PreparationInput:
    version: int | None
    evidence: str
    # The receipt stage needs its own date; dispatch is always on the transfer date.
    stage_date: date | None = None


class _Operation(TypedDict):
    policy: dict[str, object]
    stage: str
    source: dict[str, str | None]
    stage_date: str
    evidence: str
    account_mappings: dict[str, dict[str, int | str]]


@dataclass(frozen=True)
class EntryRecord:
    account_code: str
    account_title: str
    side: str
    amount_irr: str


@dataclass(frozen=True)
class StageRecord:
    stage: Stage
    status: Literal["draft", "posted"]
    stage_date: date
    journal_id: uuid.UUID
    journal_number: str | None
    version: int
    digest: str
    evidence: str
    entries: tuple[EntryRecord, ...]
    posted_at: datetime | None


@dataclass(frozen=True)
class TransferRecord:
    id: uuid.UUID
    transfer_date: date
    branch_id: uuid.UUID | None
    source_kind: InstrumentKind
    source_id: uuid.UUID
    source_name: str
    destination_kind: InstrumentKind
    destination_id: uuid.UUID
    destination_name: str
    amount_irr: str
    bank_fee_irr: str | None
    bank_fee_document_id: uuid.UUID | None
    reference: str
    status: TransferStatus
    dispatch: StageRecord | None
    receipt: StageRecord | None
    replaces_transfer_id: uuid.UUID | None
    posted_reversal_id: uuid.UUID | None
    created_at: datetime
    number: str | None = None


@dataclass(frozen=True)
class ReversalRecord:
    id: uuid.UUID
    transfer_id: uuid.UUID
    document_date: date
    reason: str
    dispatch_reversal: StageRecord
    receipt_reversal: StageRecord


@dataclass(frozen=True)
class ReversalApproval:
    version: int
    digest: str


@dataclass(frozen=True)
class _AccountMapping:
    account: ChartAccount
    version: int


# --- Shared checks -------------------------------------------------------------


def _whole_rial(raw: str, field_name: str, *, allow_zero: bool = False) -> Decimal:
    if not isinstance(raw, str) or not _WHOLE_RIAL.fullmatch(raw):
        raise InvalidInputError("enter a whole rial amount", field_name=field_name)
    value = Decimal(raw)
    if value == 0 and not allow_zero:
        raise InvalidInputError("the amount must be positive", field_name=field_name)
    return value


def _branch_visible(access: CompanyAccess, branch_id: uuid.UUID | None) -> bool:
    return branch_id is None or access.can_see_branch(branch_id)


def _lock_transfer(session: Session, company_id: uuid.UUID, transfer_id: uuid.UUID) -> None:
    """Serialize stage work on one transfer; the database guard takes the same lock."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.treasury.transfer:{company_id}:{transfer_id}"},
    )


def _stage_instrument(transfer: TreasuryTransfer, stage: Stage) -> tuple[str, uuid.UUID]:
    if stage == "dispatch":
        return transfer.source_kind, transfer.source_id
    return transfer.destination_kind, transfer.destination_id


def _account_mappings(
    session: Session, company_id: uuid.UUID, instrument_kind: str
) -> dict[str, _AccountMapping]:
    instrument_role = _INSTRUMENT_ROLES[instrument_kind]
    roles = {instrument_role, TRANSIT_ROLE}
    chart.lock_chart(session, company_id, for_posting=True)
    query = (
        select(ChartAccountRole, ChartAccount)
        .join(
            ChartAccount,
            and_(
                ChartAccount.company_id == ChartAccountRole.company_id,
                ChartAccount.id == ChartAccountRole.account_id,
            ),
        )
        .where(ChartAccountRole.company_id == company_id, ChartAccountRole.role.in_(roles))
        .order_by(ChartAccountRole.role)
        .with_for_update(of=ChartAccountRole, read=True)
        .execution_options(populate_existing=True)
    )
    mappings = {
        mapping.role: _AccountMapping(account, mapping.version)
        for mapping, account in session.execute(query)
    }
    if mappings.keys() != roles:
        raise InvalidInputError(
            "configure the treasury accounts in the chart of accounts",
            field_name="account_mapping",
        )
    if mappings[instrument_role].account.id == mappings[TRANSIT_ROLE].account.id:
        raise InvalidInputError(
            "funds in transit needs its own account", field_name="account_mapping"
        )
    for role, mapping in mappings.items():
        account = mapping.account
        # Funds in transit carries no mandatory detail; an instrument account may
        # require only its own instrument as detail.
        allowed_detail = instrument_kind if role == instrument_role else None
        if (
            not account.is_active
            or account.level != "subsidiary"
            or account.normal_balance != "debit"
            or account.code.startswith("9")
            or (account.detail1_required and account.detail1_type != allowed_detail)
            or (account.detail2_required and account.detail2_type != allowed_detail)
        ):
            raise InvalidInputError(
                "treasury roles require active subsidiary asset accounts with supported details",
                field_name="account_mapping",
            )
    return mappings


def _mapping_evidence(mappings: dict[str, _AccountMapping]) -> dict[str, dict[str, int | str]]:
    return {
        role: {
            "account_id": str(mapping.account.id),
            "account_version": mapping.account.version,
            "role_version": mapping.version,
        }
        for role, mapping in mappings.items()
    }


def _line(
    account: ChartAccount,
    side: Side,
    amount: Decimal,
    *,
    detail_type: str | None,
    detail_id: uuid.UUID | None,
    description: str,
) -> LineInput:
    return LineInput(
        account_id=account.id,
        side=side,
        amount=money(amount),
        unit="rial",
        detail1_id=detail_id if detail_type and account.detail1_type == detail_type else None,
        detail2_id=detail_id if detail_type and account.detail2_type == detail_type else None,
        description=description,
    )


def _source(transfer: TreasuryTransfer) -> dict[str, str | None]:
    return {
        "transfer_id": str(transfer.id),
        "transfer_date": transfer.transfer_date.isoformat(),
        "branch_id": str(transfer.branch_id) if transfer.branch_id else None,
        "source_kind": transfer.source_kind,
        "source_id": str(transfer.source_id),
        "destination_kind": transfer.destination_kind,
        "destination_id": str(transfer.destination_id),
        "amount_irr": money(transfer.amount_irr),
        "reference": transfer.reference,
    }


def _validated_references(
    session: Session, access: CompanyAccess, transfer: TreasuryTransfer, *, allow_inactive: bool
) -> tuple[str, str]:
    names: list[str] = []
    for kind, record_id, field_name in (
        (transfer.source_kind, transfer.source_id, "source_id"),
        (transfer.destination_kind, transfer.destination_id, "destination_id"),
    ):
        instrument = master_data.require_reference(
            session,
            access,
            record_id=record_id,
            kind=kind,
            field_name=field_name,
            branch_id=transfer.branch_id,
            allow_inactive=allow_inactive,
        )
        if instrument.currency_code != "IRR":
            # Foreign-currency transfers follow D20 and are delivered with that package.
            raise InvalidInputError(
                "foreign-currency instruments require the D20 workflow", field_name=field_name
            )
        names.append(instrument.name)
    return names[0], names[1]


def _scoped_transfer(
    session: Session, access: CompanyAccess, transfer_id: uuid.UUID
) -> TreasuryTransfer:
    # Transfer rows are append-only for the application role, so writers
    # serialize on the transfer advisory lock instead of a row lock.
    transfer = session.scalar(
        select(TreasuryTransfer).where(
            TreasuryTransfer.company_id == access.company_id, TreasuryTransfer.id == transfer_id
        )
    )
    if transfer is None or not _branch_visible(access, transfer.branch_id):
        raise NotFoundError("treasury transfer not found")
    return transfer


def _posted_reversal(
    session: Session, company_id: uuid.UUID, transfer_id: uuid.UUID
) -> uuid.UUID | None:
    return session.scalar(
        select(TreasuryTransferReversal.id)
        .join(Journal, Journal.id == TreasuryTransferReversal.receipt_reversal_id)
        .where(
            TreasuryTransferReversal.company_id == company_id,
            TreasuryTransferReversal.transfer_id == transfer_id,
            Journal.posted_at.is_not(None),
        )
    )


# --- Transfer requests ---------------------------------------------------------


def _bank_fee(values: TransferInput) -> Decimal:
    if not values.bank_fee_irr:
        return Decimal(0)
    fee = _whole_rial(values.bank_fee_irr, "bank_fee_irr", allow_zero=True)
    if fee and values.source_kind != "bank_account":
        raise InvalidInputError("bank fees require a rial bank account", field_name="bank_fee_irr")
    return fee


def _record_bank_fee(
    session: Session, access: CompanyAccess, transfer: TreasuryTransfer, fee: Decimal
) -> None:
    if fee:
        access.require("treasury_documents", "create")
        session.add(TreasuryDocument(
            id=uuid.uuid4(),
            company_id=access.company_id,
            transfer_id=transfer.id,
            kind="bank_fee",
            scope_id=transfer.source_id,
            branch_id=transfer.branch_id,
            document_date=transfer.transfer_date,
            reference=str(transfer.id),
            evidence=f"کارمزد انتقال وجه · {transfer.reference}",
            payload={"amount_irr": money(fee)},
            request_key=f"system:transfer-fee:{transfer.id}",
            request_digest=transfer.request_digest,
            created_by=access.actor.user_id,
        ))
        session.flush()


def create(
    session: Session, access: CompanyAccess, *, request_key: str, values: TransferInput
) -> TransferRecord:
    access = orders.lock_current_membership(session, access)
    access.require("treasury_transfers", "create")
    for field_name, kind in (
        ("source_kind", values.source_kind),
        ("destination_kind", values.destination_kind),
    ):
        if kind not in _INSTRUMENT_ROLES:
            raise InvalidInputError("unknown treasury instrument", field_name=field_name)
    if values.source_id == values.destination_id:
        raise InvalidInputError(
            "select a different destination instrument", field_name="destination_id"
        )
    if not _branch_visible(access, values.branch_id):
        raise PermissionDeniedError(
            "treasury transfer is outside your branch scope", field_name="branch_id"
        )
    key = required_text(request_key, "idempotency_key", maximum=MAX_REQUEST_KEY)
    amount = _whole_rial(values.amount_irr, "amount_irr")
    fee = _bank_fee(values)
    reference = required_text(values.reference, "reference", maximum=MAX_REFERENCE)
    material = (
        values.transfer_date, values.branch_id, values.source_kind, values.source_id,
        values.destination_kind, values.destination_id, money(amount), reference,
    )
    if values.replaces_transfer_id is not None:
        material = (*material, values.replaces_transfer_id)
    request_digest = digest(material + ((money(fee),) if fee else ()))
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.treasury.request:{access.company_id}:{key}"},
    )
    saved = session.scalar(
        select(TreasuryTransfer).where(
            TreasuryTransfer.company_id == access.company_id,
            TreasuryTransfer.request_key == key,
        )
    )
    if saved is not None:
        if saved.request_digest != request_digest or saved.created_by != access.actor.user_id:
            raise ConflictError(
                "treasury transfer request is already in use", field_name="idempotency_key"
            )
        return _record(session, access, saved)
    if values.branch_id is not None:
        require_branch(session, access, values.branch_id, lock=True)
    if values.replaces_transfer_id is not None:
        original = _scoped_transfer(session, access, values.replaces_transfer_id)
        _lock_transfer(session, access.company_id, original.id)
        if original.branch_id != values.branch_id:
            raise InvalidInputError(
                "the replacement must use the original branch", field_name="branch_id"
            )
        if _posted_reversal(session, access.company_id, original.id) is None:
            raise ConflictError("reverse the original transfer before replacing it")
        prior_replacement = session.scalar(
            select(TreasuryTransfer.id).where(
                TreasuryTransfer.company_id == access.company_id,
                TreasuryTransfer.replaces_transfer_id == original.id,
            )
        )
        if prior_replacement is not None:
            raise ConflictError("this transfer already has a replacement")
    transfer = TreasuryTransfer(
        id=uuid.uuid4(),
        company_id=access.company_id,
        transfer_date=values.transfer_date,
        branch_id=values.branch_id,
        source_kind=values.source_kind,
        source_id=values.source_id,
        destination_kind=values.destination_kind,
        destination_id=values.destination_id,
        amount_irr=amount,
        reference=reference,
        request_key=key,
        request_digest=request_digest,
        created_by=access.actor.user_id,
        replaces_transfer_id=values.replaces_transfer_id,
    )
    _validated_references(session, access, transfer, allow_inactive=False)
    session.add(transfer)
    session.flush()
    _record_bank_fee(session, access, transfer, fee)
    return _record(session, access, transfer)


# --- Preparation and approval ----------------------------------------------------


def _posting(
    session: Session, company_id: uuid.UUID, transfer_id: uuid.UUID, stage: Stage
) -> TreasuryPosting | None:
    return session.get(TreasuryPosting, (company_id, transfer_id, stage))


def _stage_date(
    session: Session,
    access: CompanyAccess,
    transfer: TreasuryTransfer,
    stage: Stage,
    requested: date | None,
) -> date:
    if stage == "dispatch":
        if requested is not None and requested != transfer.transfer_date:
            raise InvalidInputError(
                "the dispatch is dated on the transfer date", field_name="stage_date"
            )
        return transfer.transfer_date
    dispatch = _posting(session, access.company_id, transfer.id, "dispatch")
    if dispatch is None:
        raise ConflictError("post the dispatch before the receipt", field_name="stage")
    if requested is None:
        raise InvalidInputError("enter the receipt date", field_name="stage_date")
    if requested < dispatch.posting_date:
        raise InvalidInputError(
            "the receipt cannot be dated before the dispatch", field_name="stage_date"
        )
    return requested


def _draft(
    transfer: TreasuryTransfer,
    stage: Stage,
    stage_date: date,
    mappings: dict[str, _AccountMapping],
) -> DraftInput:
    kind, instrument_id = _stage_instrument(transfer, stage)
    instrument_account = mappings[_INSTRUMENT_ROLES[kind]].account
    transit_account = mappings[TRANSIT_ROLE].account
    instrument_side: Side = "credit" if stage == "dispatch" else "debit"
    transit_side: Side = "debit" if stage == "dispatch" else "credit"
    instrument = _line(
        instrument_account,
        instrument_side,
        transfer.amount_irr,
        detail_type=kind,
        detail_id=instrument_id,
        description=transfer.reference,
    )
    transit = _line(
        transit_account,
        transit_side,
        transfer.amount_irr,
        detail_type=None,
        detail_id=None,
        description=transfer.reference,
    )
    label = "ارسال وجه انتقالی" if stage == "dispatch" else "دریافت وجه انتقالی"
    # Debit lines come first.
    lines = (transit, instrument) if stage == "dispatch" else (instrument, transit)
    return DraftInput(stage_date, transfer.branch_id, f"{label} {transfer.reference}", lines)


def prepare(
    session: Session,
    access: CompanyAccess,
    *,
    transfer_id: uuid.UUID,
    stage: Stage,
    review: PreparationInput,
) -> TransferRecord:
    access = orders.lock_current_membership(session, access)
    access.require("treasury_transfers", "create")
    access.require("journals", "create")
    _lock_transfer(session, access.company_id, transfer_id)
    transfer = _scoped_transfer(session, access, transfer_id)
    evidence_text = required_text(review.evidence, "evidence", maximum=MAX_EVIDENCE_LENGTH)
    _validated_references(session, access, transfer, allow_inactive=False)
    if transfer.branch_id is not None:
        require_branch(session, access, transfer.branch_id, lock=True)
    stage_date = _stage_date(session, access, transfer, stage, review.stage_date)
    kind, _ = _stage_instrument(transfer, stage)
    mappings = _account_mappings(session, access.company_id, kind)
    journals.prepare_treasury(
        session,
        access,
        transfer_id=transfer.id,
        stage=stage,
        expected_version=review.version,
        draft=_draft(transfer, stage, stage_date, mappings),
        operation={
            "policy": _POLICY,
            "stage": stage,
            "source": _source(transfer),
            "stage_date": stage_date.isoformat(),
            "evidence": evidence_text,
            "account_mappings": _mapping_evidence(mappings),
        },
    )
    return _record(session, access, transfer)


def _operation(record: journals.JournalRecord) -> _Operation:
    operation = record.revision.operation
    if not operation:
        raise ConflictError("treasury journal is missing its review evidence", field_name="version")
    return cast(_Operation, operation)


def post(
    session: Session,
    access: CompanyAccess,
    *,
    transfer_id: uuid.UUID,
    stage: Stage,
    version: int,
    approved_digest: str,
) -> TransferRecord:
    access = orders.lock_current_membership(session, access)
    access.require("treasury_transfers", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    _lock_transfer(session, access.company_id, transfer_id)
    transfer = _scoped_transfer(session, access, transfer_id)
    record = journals.treasury_detail(session, access, transfer.id, stage)
    if record is None:
        raise NotFoundError(f"treasury {stage} draft not found")
    if record.version != version or record.digest != approved_digest:
        raise ConflictError("journal version changed", field_name="version")
    if record.journal.posted_at is not None:
        return _record(session, access, transfer)

    evidence = _operation(record)
    if evidence["source"] != _source(transfer) or evidence["stage"] != stage:
        raise ConflictError("treasury review evidence changed", field_name="version")
    _validated_references(session, access, transfer, allow_inactive=False)
    stage_date = date.fromisoformat(evidence["stage_date"])
    # Recheck the stage order under the transfer lock.
    if _stage_date(session, access, transfer, stage, stage_date) != stage_date:
        raise ConflictError("treasury stage date changed", field_name="version")

    posted = journals.post(
        session,
        access,
        journal_id=record.id,
        version=version,
        approved_digest=approved_digest,
        treasury_dispatch_id=transfer.id if stage == "dispatch" else None,
        treasury_receipt_id=transfer.id if stage == "receipt" else None,
    )
    # The ledger takes the fiscal locks before the chart lock. Revalidate the
    # mapping under that lock so a mismatch rolls back the journal and number.
    kind, _ = _stage_instrument(transfer, stage)
    try:
        mappings = _account_mappings(session, access.company_id, kind)
    except InvalidInputError:
        raise ConflictError("treasury account mapping changed", field_name="version") from None
    if evidence["account_mappings"] != _mapping_evidence(mappings):
        raise ConflictError("treasury account mapping changed", field_name="version")

    session.add(
        TreasuryPosting(
            company_id=access.company_id,
            transfer_id=transfer.id,
            stage=stage,
            journal_id=posted.id,
            posting_date=stage_date,
        )
    )
    session.flush()
    return _record(session, access, transfer)


# --- Reading -------------------------------------------------------------------------


def _names(session: Session, access: CompanyAccess, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    rows = session.execute(
        select(MasterDataRecord.id, MasterDataRecord.name).where(
            MasterDataRecord.company_id == access.company_id, MasterDataRecord.id.in_(ids)
        )
    )
    return dict(rows.tuples().all())


def _stage_record(
    session: Session, access: CompanyAccess, transfer: TreasuryTransfer, stage: Stage
) -> StageRecord | None:
    if not access.can("journals", "view"):
        return None
    journal = journals.treasury_detail(session, access, transfer.id, stage)
    if journal is None:
        return None
    return _journal_stage(journal, stage, evidence=_operation(journal)["evidence"])


def _journal_stage(journal: journals.JournalRecord, stage: Stage, *, evidence: str) -> StageRecord:
    return StageRecord(
        stage=stage,
        status="posted" if journal.journal.posted_at is not None else "draft",
        stage_date=journal.revision.document_date,
        journal_id=journal.id,
        journal_number=journal.journal.number,
        version=journal.version,
        digest=journal.digest,
        evidence=evidence,
        entries=tuple(
            EntryRecord(line.account_code, line.account_title, line.side, money(line.amount_irr))
            for line in journal.lines
        ),
        posted_at=journal.journal.posted_at,
    )


def _status(
    session: Session,
    access: CompanyAccess,
    transfer: TreasuryTransfer,
    dispatch: StageRecord | None,
    receipt: StageRecord | None,
) -> TransferStatus:
    # Posted stages come from the stage records, which do not need journal access.
    if _posting(session, access.company_id, transfer.id, "receipt") is not None:
        return "received"
    if _posting(session, access.company_id, transfer.id, "dispatch") is not None:
        return "receipt_draft" if receipt is not None else "in_transit"
    return "dispatch_draft" if dispatch is not None else "unprepared"


def _record(session: Session, access: CompanyAccess, transfer: TreasuryTransfer) -> TransferRecord:
    names = _names(session, access, {transfer.source_id, transfer.destination_id})
    dispatch = _stage_record(session, access, transfer, "dispatch")
    receipt = _stage_record(session, access, transfer, "receipt")
    reversal = _posted_reversal(session, access.company_id, transfer.id)
    fee = session.scalar(select(TreasuryDocument).where(
        TreasuryDocument.company_id == access.company_id,
        TreasuryDocument.transfer_id == transfer.id,
    ))
    return TransferRecord(
        id=transfer.id,
        transfer_date=transfer.transfer_date,
        branch_id=transfer.branch_id,
        source_kind=cast(InstrumentKind, transfer.source_kind),
        source_id=transfer.source_id,
        source_name=names.get(transfer.source_id, ""),
        destination_kind=cast(InstrumentKind, transfer.destination_kind),
        destination_id=transfer.destination_id,
        destination_name=names.get(transfer.destination_id, ""),
        amount_irr=money(transfer.amount_irr),
        bank_fee_irr=fee.payload["amount_irr"] if fee else None,
        bank_fee_document_id=fee.id if fee else None,
        reference=transfer.reference,
        status="reversed" if reversal else _status(session, access, transfer, dispatch, receipt),
        dispatch=dispatch,
        receipt=receipt,
        replaces_transfer_id=transfer.replaces_transfer_id,
        posted_reversal_id=reversal,
        created_at=transfer.created_at,
        number=numbering.document_number(
            session, access.company_id, "treasury_transfer", transfer.id
        ),
    )


def get(session: Session, access: CompanyAccess, transfer_id: uuid.UUID) -> TransferRecord:
    access.require("treasury_transfers", "view")
    return _record(session, access, _scoped_transfer(session, access, transfer_id))


def list_transfers(session: Session, access: CompanyAccess) -> list[TransferRecord]:
    access.require("treasury_transfers", "view")
    rows = session.scalars(
        select(TreasuryTransfer)
        .where(TreasuryTransfer.company_id == access.company_id)
        .order_by(
            TreasuryTransfer.transfer_date.desc(),
            TreasuryTransfer.created_at.desc(),
            TreasuryTransfer.id.desc(),
        )
    )
    return [
        _record(session, access, transfer)
        for transfer in rows
        if _branch_visible(access, transfer.branch_id)
    ]


def _reversal_record(
    session: Session, access: CompanyAccess, pair: TreasuryTransferReversal
) -> ReversalRecord:
    return ReversalRecord(
        pair.id,
        pair.transfer_id,
        pair.document_date,
        pair.reason,
        _journal_stage(
            journals.journal_detail(session, access, pair.dispatch_reversal_id),
            "dispatch",
            evidence=pair.reason,
        ),
        _journal_stage(
            journals.journal_detail(session, access, pair.receipt_reversal_id),
            "receipt",
            evidence=pair.reason,
        ),
    )


def _reversal(
    session: Session, access: CompanyAccess, transfer_id: uuid.UUID, reversal_id: uuid.UUID
) -> TreasuryTransferReversal:
    _scoped_transfer(session, access, transfer_id)
    pair = session.scalar(
        select(TreasuryTransferReversal).where(
            TreasuryTransferReversal.company_id == access.company_id,
            TreasuryTransferReversal.transfer_id == transfer_id,
            TreasuryTransferReversal.id == reversal_id,
        )
    )
    if pair is None:
        raise NotFoundError("treasury transfer reversal not found")
    return pair


def list_reversals(
    session: Session, access: CompanyAccess, transfer_id: uuid.UUID
) -> list[ReversalRecord]:
    access.require("treasury_transfers", "view")
    access.require("journals", "view")
    _scoped_transfer(session, access, transfer_id)
    pairs = session.scalars(
        select(TreasuryTransferReversal)
        .where(
            TreasuryTransferReversal.company_id == access.company_id,
            TreasuryTransferReversal.transfer_id == transfer_id,
        )
        .order_by(TreasuryTransferReversal.document_date.desc(), TreasuryTransferReversal.id)
    )
    return [_reversal_record(session, access, pair) for pair in pairs]


def get_reversal(
    session: Session, access: CompanyAccess, transfer_id: uuid.UUID, reversal_id: uuid.UUID
) -> ReversalRecord:
    access.require("treasury_transfers", "view")
    return _reversal_record(session, access, _reversal(session, access, transfer_id, reversal_id))


def prepare_reversal(
    session: Session,
    access: CompanyAccess,
    *,
    transfer_id: uuid.UUID,
    request_key: str,
    document_date: date,
    reason: str,
) -> ReversalRecord:
    access = orders.lock_current_membership(session, access)
    access.require("treasury_transfers", "create")
    key = required_text(request_key, "idempotency_key", maximum=MAX_REQUEST_KEY)
    clean_reason = required_text(reason, "reason", maximum=MAX_EVIDENCE_LENGTH)
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.treasury.reversal-request:{access.company_id}:{key}"},
    )
    _lock_transfer(session, access.company_id, transfer_id)
    transfer = _scoped_transfer(session, access, transfer_id)
    saved = session.scalar(
        select(TreasuryTransferReversal).where(
            TreasuryTransferReversal.company_id == access.company_id,
            TreasuryTransferReversal.request_key == key,
        )
    )
    if saved is not None:
        if (saved.transfer_id, saved.document_date, saved.reason, saved.created_by) != (
            transfer_id, document_date, clean_reason, access.actor.user_id
        ):
            raise ConflictError(
                "treasury reversal request is already in use", field_name="idempotency_key"
            )
        return _reversal_record(session, access, saved)
    dispatch = _posting(session, access.company_id, transfer_id, "dispatch")
    receipt = _posting(session, access.company_id, transfer_id, "receipt")
    if dispatch is None or receipt is None:
        raise ConflictError("only a completed transfer can use a paired reversal")
    if document_date < receipt.posting_date:
        raise InvalidInputError("reversal date precedes receipt", field_name="document_date")
    reversals = [
        journals.prepare_treasury_reversal(
            session,
            access,
            transfer_id=transfer.id,
            original_id=posting.journal_id,
            document_date=document_date,
            reason=clean_reason,
        )
        for posting in (dispatch, receipt)
    ]
    pair = TreasuryTransferReversal(
        id=uuid.uuid4(),
        company_id=access.company_id,
        transfer_id=transfer_id,
        document_date=document_date,
        reason=clean_reason,
        dispatch_reversal_id=reversals[0].id,
        receipt_reversal_id=reversals[1].id,
        request_key=key,
        created_by=access.actor.user_id,
    )
    session.add(pair)
    session.flush()
    return _reversal_record(session, access, pair)


def post_reversal(
    session: Session,
    access: CompanyAccess,
    *,
    transfer_id: uuid.UUID,
    reversal_id: uuid.UUID,
    dispatch: ReversalApproval,
    receipt: ReversalApproval,
) -> ReversalRecord:
    access = orders.lock_current_membership(session, access)
    access.require("treasury_transfers", "approve")
    _lock_transfer(session, access.company_id, transfer_id)
    pair = _reversal(session, access, transfer_id, reversal_id)
    saved = _posted_reversal(session, access.company_id, transfer_id)
    if saved is not None and saved != pair.id:
        raise ConflictError("the transfer already has a posted reversal")
    for journal_id, approval in (
        (pair.receipt_reversal_id, receipt),
        (pair.dispatch_reversal_id, dispatch),
    ):
        journals.post(
            session,
            access,
            journal_id=journal_id,
            version=approval.version,
            approved_digest=approval.digest,
            treasury_reversal_id=transfer_id,
        )
    if saved is None:
        record_audit(
            session,
            access,
            event="treasury.transfer_reversed",
            detail={"transfer_id": str(transfer_id), "reversal_id": str(pair.id)},
        )
    return _reversal_record(session, access, pair)

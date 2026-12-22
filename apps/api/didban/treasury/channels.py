"""POS and gateway clearing evidence and available payout capacity."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from typing import Literal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import money, required_text
from didban.ledger.journal_references import require_branch
from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.models import ChartAccount, ChartAccountRole
from didban.persistence.treasury_models import (
    TreasuryChannel,
    TreasuryChannelReceipt,
    TreasuryChannelReceiptVoid,
)
from didban.trade import orders

ChannelKind = Literal["pos", "gateway"]


@dataclass(frozen=True)
class ReceiptInput:
    journal_id: uuid.UUID
    journal_version: int
    journal_position: int
    reference: str


@dataclass(frozen=True)
class ReceiptBalance:
    id: uuid.UUID
    journal_id: uuid.UUID
    journal_version: int
    journal_position: int
    receipt_date: date
    reference: str
    amount_irr: str
    allocated_irr: str
    payout_irr: str
    adjusted_shortage_irr: str
    unsettled_irr: str
    void_reason: str | None


def lock(session: Session, company_id: uuid.UUID, channel_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.treasury.channel:{company_id}:{channel_id}"},
    )


def get(session: Session, access: CompanyAccess, channel_id: uuid.UUID) -> TreasuryChannel:
    channel = session.scalar(
        select(TreasuryChannel).where(
            TreasuryChannel.company_id == access.company_id, TreasuryChannel.id == channel_id
        )
    )
    if channel is None or (
        channel.branch_id is not None and not access.can_see_branch(channel.branch_id)
    ):
        raise NotFoundError("treasury channel not found")
    return channel


def clearing_account(
    session: Session, access: CompanyAccess, account_id: uuid.UUID
) -> ChartAccount:
    account = session.get(ChartAccount, account_id, populate_existing=True)
    if (
        account is None
        or account.company_id != access.company_id
        or not account.is_active
        or account.level != "subsidiary"
        or not account.code.startswith("1")
        or account.normal_balance != "debit"
        or account.detail1_required
        or account.detail2_required
        or session.scalar(
            select(ChartAccountRole.account_id)
            .where(
                ChartAccountRole.company_id == access.company_id,
                ChartAccountRole.account_id == account_id,
            )
            .limit(1)
        )
        is not None
    ):
        raise InvalidInputError(
            "select a dedicated debit asset account for channel clearing",
            field_name="clearing_account_id",
        )
    return account


def create(
    session: Session,
    access: CompanyAccess,
    *,
    kind: ChannelKind,
    code: str,
    name: str,
    branch_id: uuid.UUID | None,
    clearing_account_id: uuid.UUID,
) -> TreasuryChannel:
    access = orders.lock_current_membership(session, access)
    access.require("treasury", "create")
    access.require("chart_of_accounts", "view")
    if branch_id is None and access.branch_scope != "all":
        raise InvalidInputError("select a branch in your scope", field_name="branch_id")
    require_branch(session, access, branch_id, lock=True)
    clean_code = required_text(code, "code", maximum=40)
    clean_name = required_text(name, "name", maximum=120)
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.treasury.channel-register:{access.company_id}"},
    )
    saved = session.scalar(
        select(TreasuryChannel).where(
            TreasuryChannel.company_id == access.company_id,
            TreasuryChannel.kind == kind,
            TreasuryChannel.code == clean_code,
        )
    )
    if saved is not None:
        get(session, access, saved.id)
        if (saved.name, saved.branch_id, saved.clearing_account_id) != (
            clean_name,
            branch_id,
            clearing_account_id,
        ):
            raise ConflictError("channel code is already in use", field_name="code")
        return saved
    chart.lock_chart(session, access.company_id, for_posting=True)
    clearing_account(session, access, clearing_account_id)
    existing_account = session.scalar(
        select(TreasuryChannel.id).where(
            TreasuryChannel.company_id == access.company_id,
            TreasuryChannel.clearing_account_id == clearing_account_id,
        )
    )
    if existing_account is not None:
        raise ConflictError(
            "channel clearing accounts are distinct", field_name="clearing_account_id"
        )
    record = TreasuryChannel(
        id=uuid.uuid4(),
        company_id=access.company_id,
        kind=kind,
        code=clean_code,
        name=clean_name,
        branch_id=branch_id,
        clearing_account_id=clearing_account_id,
        created_by=access.actor.user_id,
    )
    session.add(record)
    session.flush()
    record_audit(
        session, access, event="treasury.channel_created", detail={"channel_id": str(record.id)}
    )
    return record


def list_channels(session: Session, access: CompanyAccess) -> list[TreasuryChannel]:
    access.require("payment_channels", "view")
    rows = session.scalars(
        select(TreasuryChannel)
        .where(TreasuryChannel.company_id == access.company_id)
        .order_by(TreasuryChannel.kind, TreasuryChannel.code)
    )
    return [r for r in rows if r.branch_id is None or access.can_see_branch(r.branch_id)]


def _receipt_amount(session: Session, company_id: uuid.UUID, receipt_id: uuid.UUID) -> Decimal:
    return session.execute(
        text(
            "SELECT coalesce(sum(amount_irr), 0) FROM effective_treasury_payout_allocations "
            "WHERE company_id = :company_id AND receipt_id = :receipt_id"
        ),
        {"company_id": company_id, "receipt_id": receipt_id},
    ).scalar_one()


def _balance(
    session: Session, access: CompanyAccess, receipt: TreasuryChannelReceipt
) -> ReceiptBalance:
    payout, shortage = session.execute(
        text(
            "SELECT coalesce(sum(amount_irr) FILTER (WHERE kind = 'channel_payout'), 0), "
            "coalesce(sum(amount_irr) FILTER (WHERE kind = 'channel_shortage'), 0) "
            "FROM effective_treasury_payout_allocations "
            "WHERE company_id = :company_id AND receipt_id = :receipt_id"
        ),
        {"company_id": access.company_id, "receipt_id": receipt.id},
    ).one()
    void = session.get(TreasuryChannelReceiptVoid, (access.company_id, receipt.id))
    with localcontext() as context:
        context.prec = 65
        allocated = payout + shortage
        unsettled = receipt.amount_irr - allocated
    return ReceiptBalance(
        receipt.id,
        receipt.journal_id,
        receipt.journal_version,
        receipt.journal_position,
        receipt.receipt_date,
        receipt.reference,
        money(receipt.amount_irr),
        money(allocated),
        money(payout),
        money(shortage),
        money(unsettled if void is None else 0),
        void.reason if void is not None else None,
    )


def record_receipt(
    session: Session, access: CompanyAccess, channel_id: uuid.UUID, values: ReceiptInput
) -> ReceiptBalance:
    access = orders.lock_current_membership(session, access)
    access.require("treasury", "create")
    return _record_receipt(session, access, channel_id, values)


def record_customer_receipt(
    session: Session, access: CompanyAccess, channel_id: uuid.UUID, values: ReceiptInput
) -> ReceiptBalance:
    access.require("treasury", "approve")
    return _record_receipt(session, access, channel_id, values)


def _record_receipt(
    session: Session, access: CompanyAccess, channel_id: uuid.UUID, values: ReceiptInput
) -> ReceiptBalance:
    channel = get(session, access, channel_id)
    lock(session, access.company_id, channel_id)
    reference = required_text(values.reference, "reference", maximum=120)
    # Serialize against a correction of the exact original ledger entry.
    session.scalar(
        select(Journal.id)
        .where(Journal.company_id == access.company_id, Journal.id == values.journal_id)
        .with_for_update()
    )
    journal = journals.journal_detail(session, access, values.journal_id)
    if journal.links.reversal_id is not None or journal.journal.reverses_id is not None:
        raise ConflictError("the original channel journal has been reversed")
    if (
        journal.journal.posted_at is None
        or journal.version != values.journal_version
        or journal.revision.branch_id != channel.branch_id
        or journal.revision.currency_code not in {None, "IRR"}
    ):
        raise InvalidInputError(
            "select current posted rial evidence in the channel branch", field_name="journal_id"
        )
    line = next((line for line in journal.lines if line.position == values.journal_position), None)
    if line is None or line.account_id != channel.clearing_account_id or line.side != "debit":
        raise InvalidInputError(
            "select the posted debit to this clearing account", field_name="journal_position"
        )
    all_receipts = select(TreasuryChannelReceipt).where(
        TreasuryChannelReceipt.company_id == access.company_id
    )
    saved = session.scalar(
        all_receipts.where(
            TreasuryChannelReceipt.channel_id == channel.id,
            TreasuryChannelReceipt.reference == reference,
        )
    )
    if saved is not None:
        if (saved.journal_id, saved.journal_version, saved.journal_position) != (
            values.journal_id,
            values.journal_version,
            values.journal_position,
        ):
            raise ConflictError("receipt reference is already in use", field_name="reference")
        return _balance(session, access, saved)
    duplicate = session.scalar(
        all_receipts.where(
            TreasuryChannelReceipt.journal_id == values.journal_id,
            TreasuryChannelReceipt.journal_version == values.journal_version,
            TreasuryChannelReceipt.journal_position == values.journal_position,
        )
    )
    if duplicate is not None:
        raise ConflictError("this journal line already supports a channel receipt")
    record = TreasuryChannelReceipt(
        id=uuid.uuid4(),
        company_id=access.company_id,
        channel_id=channel.id,
        journal_id=values.journal_id,
        journal_version=values.journal_version,
        journal_position=values.journal_position,
        receipt_date=journal.revision.document_date,
        amount_irr=line.amount_irr,
        reference=reference,
        created_by=access.actor.user_id,
    )
    session.add(record)
    session.flush()
    return _balance(session, access, record)


def receipts(
    session: Session, access: CompanyAccess, channel_id: uuid.UUID
) -> list[ReceiptBalance]:
    access.require("treasury", "view")
    access.require("journals", "view")
    get(session, access, channel_id)
    rows = session.scalars(
        select(TreasuryChannelReceipt)
        .join(Journal, Journal.id == TreasuryChannelReceipt.journal_id)
        .join(JournalVersion, journals.current_revision_join())
        .where(
            TreasuryChannelReceipt.company_id == access.company_id,
            TreasuryChannelReceipt.channel_id == channel_id,
            *journals.allowed_revisions(access),
        )
        .order_by(TreasuryChannelReceipt.receipt_date, TreasuryChannelReceipt.id)
    )
    return [_balance(session, access, row) for row in rows]


def check_allocations(
    session: Session,
    access: CompanyAccess,
    channel: TreasuryChannel,
    payout_date: date,
    amounts: dict[str, str],
) -> None:
    with localcontext() as context:
        context.prec = 65
        for receipt_id, amount in sorted(amounts.items()):
            parsed_id = uuid.UUID(receipt_id)
            receipt = session.scalar(
                select(TreasuryChannelReceipt).where(
                    TreasuryChannelReceipt.company_id == access.company_id,
                    TreasuryChannelReceipt.channel_id == channel.id,
                    TreasuryChannelReceipt.id == parsed_id,
                )
            )
            if (
                receipt is None
                or receipt.receipt_date > payout_date
                or session.get(TreasuryChannelReceiptVoid, (access.company_id, parsed_id))
                is not None
            ):
                raise InvalidInputError(
                    "select a prior receipt of this channel", field_name="allocations"
                )
            journals.journal_detail(session, access, receipt.journal_id)
            allocated = _receipt_amount(session, access.company_id, receipt.id)
            if Decimal(amount) > receipt.amount_irr - allocated:
                raise ConflictError(
                    "a channel receipt no longer has enough capacity", field_name="allocations"
                )


def void_receipt(
    session: Session,
    access: CompanyAccess,
    channel_id: uuid.UUID,
    receipt_id: uuid.UUID,
    *,
    reason: str,
) -> ReceiptBalance:
    access = orders.lock_current_membership(session, access)
    access.require("channel_receipts", "approve")
    get(session, access, channel_id)
    lock(session, access.company_id, channel_id)
    receipt = session.scalar(
        select(TreasuryChannelReceipt).where(
            TreasuryChannelReceipt.company_id == access.company_id,
            TreasuryChannelReceipt.channel_id == channel_id,
            TreasuryChannelReceipt.id == receipt_id,
        )
    )
    if receipt is None:
        raise NotFoundError("channel receipt not found")
    source = journals.journal_detail(session, access, receipt.journal_id)
    if source.journal.settlement_id is not None:
        raise ConflictError("reverse the linked customer settlement before voiding this receipt")
    cleaned = required_text(reason, "reason", maximum=240)
    saved = session.get(TreasuryChannelReceiptVoid, (access.company_id, receipt_id))
    if saved is not None:
        if saved.reason != cleaned:
            raise ConflictError("channel receipt is already voided", field_name="reason")
        return _balance(session, access, receipt)
    if _receipt_amount(session, access.company_id, receipt_id):
        raise ConflictError("reverse its payouts before voiding the receipt")
    session.add(
        TreasuryChannelReceiptVoid(
            company_id=access.company_id,
            receipt_id=receipt_id,
            channel_id=channel_id,
            reason=cleaned,
            created_by=access.actor.user_id,
        )
    )
    session.flush()
    return _balance(session, access, receipt)

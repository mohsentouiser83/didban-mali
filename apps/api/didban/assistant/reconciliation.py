"""Explain an open bank difference using exact matching and statement evidence."""

from __future__ import annotations

import re
import uuid
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError
from didban.ledger import journals
from didban.ledger.journal_inputs import DraftInput, LineInput, digest
from didban.persistence.journal_models import Journal
from didban.persistence.models import ChartAccountRole
from didban.persistence.treasury_models import TreasuryDocument
from didban.reconciliation import payouts
from didban.reconciliation import service as bank

_FEE = re.compile(r"(?:کارمزد بانکی|کارمزد تراکنش|\bbank fee\b|\bbank charge\b)", re.IGNORECASE)
_POLICY = "bank_difference_review_v2"
_FEE_POLICY = "bank_difference_review_v1"


@dataclass(frozen=True)
class ChannelEvidence:
    channel_id: uuid.UUID
    payout: payouts.PayoutReconciliation
    date_distance_days: int
    source_path: str


@dataclass(frozen=True)
class Analysis:
    statement_line_id: uuid.UUID
    status: str
    remaining_irr: str
    candidates: bank.MatchSuggestions
    likely_cause: str | None
    evidence: tuple[str, ...]
    proposal: DraftInput | None
    proposal_digest: str | None
    channel_evidence: tuple[ChannelEvidence, ...] = ()
    match_path: str | None = None
    match_input: bank.MatchInput | None = None
    policy_version: str = _POLICY


def _channel_evidence(
    session: Session, access: CompanyAccess, line: bank.LineRecord, matches: bank.MatchSuggestions,
) -> tuple[ChannelEvidence, ...]:
    if not matches.candidates or int(line.amount_irr) <= 0 or not all(
        access.can(module, "view") for module in ("treasury", "bank_accounts")
    ):
        return ()
    payout = TreasuryDocument
    by_journal = {item.journal_id: item for item in matches.candidates}
    query = (
        select(payout.scope_id, payout.id)
        .join(
            Journal,
            and_(
                Journal.company_id == payout.company_id, Journal.treasury_document_id == payout.id,
            ),
        )
        .where(
            payout.company_id == access.company_id, payout.kind == "channel_payout",
            Journal.id.in_(by_journal),
        )
    )
    if access.branch_scope != "all":
        query = query.where(payout.branch_id.in_(access.branch_ids))
    sources: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for channel_id, payout_id in session.execute(query):
        sources[channel_id].add(payout_id)
    through = max(line.value_date, *(match.journal_date for match in matches.candidates))
    prefix = f"/api/companies/{access.company_id}/reconciliation/channels"
    return tuple(
        ChannelEvidence(
            channel_id, row, by_journal[row.journal_id].date_distance_days,
            f"{prefix}/{channel_id}/payouts?through_date={through}",
        )
        for channel_id, ids in sorted(sources.items())
        for row in payouts.channel_payouts(
            session, access, channel_id=channel_id, through_date=through, payout_ids=ids,
        ).payouts
        if row.bank_account_id == line.bank_account_id
    )


def _suggested_channel_match(
    access: CompanyAccess, matches: bank.MatchSuggestions, evidence: tuple[ChannelEvidence, ...],
) -> bank.MatchInput | None:
    if (
        not access.can("reconciliation", "edit") or matches.truncated
        or len(matches.candidates) != 1 or len(evidence) != 1
    ):
        return None
    candidate = matches.candidates[0]
    source = evidence[0].payout
    if (
        not candidate.exact_amount or candidate.journal_id != source.journal_id
        or source.status not in {"unmatched", "partial"}
    ):
        return None
    return bank.MatchInput(
        candidate.journal_id, candidate.journal_version, candidate.journal_position,
        candidate.suggested_amount_irr, "تطبیق واریز خالص کانال پرداخت پس از بررسی مدارک",
    )


def analyze(session: Session, access: CompanyAccess, line_id: uuid.UUID) -> Analysis:
    line = bank.get(session, access, line_id)
    matches = bank.suggest_matches(session, access, line_id, window_days=7)
    cause = None
    evidence = []
    proposal = None
    confirmation = None
    channel = _channel_evidence(session, access, line, matches)
    match_input = _suggested_channel_match(access, matches, channel)
    match_path = (
        f"/api/companies/{access.company_id}/reconciliation/bank-lines/{line.id}/matches"
        if match_input is not None else None
    )
    if channel:
        cause = "possible_channel_payout"
        evidence.append("واریز خالص را با تسویهٔ کانال، کارمزد و رسید‌های تخصیص‌یافته تطبیق دهید.")
    elif line.status in {"unmatched", "partial"} and any(
        item.exact_amount or item.reference_match for item in matches.candidates
    ):
        cause = "existing_ledger_candidate"
        evidence.append("تاریخ، مبلغ یا مرجع یکی از گردش‌های دفتر با ردیف بانکی سازگار است.")
    elif line.status == "unmatched" and int(line.amount_irr) < 0 and _FEE.search(line.description):
        cause = "possible_bank_fee"
        evidence.append(line.description)
        mapping = {
            role: (account_id, version)
            for role, account_id, version in session.execute(
                select(
                    ChartAccountRole.role, ChartAccountRole.account_id, ChartAccountRole.version
                ).where(
                    ChartAccountRole.company_id == access.company_id,
                    ChartAccountRole.role.in_(("bank_fees", "bank")),
                )
            )
        }
        if {"bank_fees", "bank"} <= mapping.keys() and access.can("journals", "create"):
            amount = line.remaining_irr
            proposal = DraftInput(
                line.value_date,
                line.branch_id,
                f"کارمزد بانکی · {line.id}",
                (
                    LineInput(mapping["bank_fees"][0], "debit", amount, "rial"),
                    LineInput(
                        mapping["bank"][0],
                        "credit",
                        amount,
                        "rial",
                        detail1_id=line.bank_account_id,
                    ),
                ),
            )
            confirmation = digest(
                (_FEE_POLICY, line.id, line.status, line.external_id, mapping, amount)
            )
    return Analysis(
        line.id,
        line.status,
        line.remaining_irr,
        matches,
        cause,
        tuple(evidence),
        proposal,
        confirmation,
        channel,
        match_path,
        match_input,
    )


def prepare(
    session: Session,
    access: CompanyAccess,
    line_id: uuid.UUID,
    approved_digest: str,
) -> journals.JournalRecord:
    access.require("reconciliation", "edit")
    access.require("journals", "create")
    # Use the same statement lock as manual matches while checking the reviewed source.
    bank.lock_statement_line(session, access, line_id)
    reviewed = analyze(session, access, line_id)
    if reviewed.proposal is None or reviewed.proposal_digest != approved_digest:
        raise ConflictError("review the current bank reconciliation proposal", field_name="digest")
    return journals.create_draft(
        session,
        access,
        request_key=f"bank-fee:{line_id}",
        kind="manual",
        draft=reviewed.proposal,
    )

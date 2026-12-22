"""Schedule recurring financial follow-up through existing authorized workflows."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, model_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, authorize_user
from didban.errors import AccessError, ConflictError, InvalidInputError, NotFoundError
from didban.jobs.authority import PermanentJobError
from didban.jobs.outbox import enqueue
from didban.ledger import journals
from didban.persistence.automation_models import FinanceAutomationRule, FinanceAutomationRun
from didban.persistence.models import Membership
from didban.reporting import delivery, studio, work_queue
from didban.treasury.liquidity import TEHRAN

TOPIC = "finance.automation"


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DraftTemplate(_Input):
    action: Literal["journal_draft"]
    source_journal_id: uuid.UUID


class Reminder(_Input):
    action: Literal["case_reminder"]
    case_id: uuid.UUID


class InvoiceReminder(_Input):
    action: Literal["collection_reminder", "payment_reminder"]
    invoice_id: uuid.UUID
    owner_membership_id: uuid.UUID


class Assign(_Input):
    action: Literal["case_assignment"]
    case_id: uuid.UUID
    owner_membership_id: uuid.UUID
    minimum_impact_irr: Annotated[str, Field(pattern=r"^[0-9]{1,38}$")]


class SendReport(_Input):
    action: Literal["report_delivery"]
    report_id: uuid.UUID
    version: int = Field(ge=1)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    recipient_membership_id: uuid.UUID
    channel: delivery.Channel


class ApprovalTier(_Input):
    minimum_debit_irr: Annotated[str, Field(pattern=r"^(?:0|[1-9][0-9]{0,37})$")]
    approver_membership_id: uuid.UUID

    @model_validator(mode="before")
    @classmethod
    def legacy_tier(cls, data):
        if isinstance(data, dict) and "approver_role" in data:
            return {key: value for key, value in data.items() if key != "approver_role"}
        return data


class RouteApproval(_Input):
    action: Literal["journal_approval_routing"]
    journal_id: uuid.UUID
    version: int = Field(ge=1)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    review_due_on: date
    tiers: list[ApprovalTier] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def order_tiers(self) -> RouteApproval:
        if len({tier.minimum_debit_irr for tier in self.tiers}) != len(self.tiers):
            raise ValueError("use a distinct minimum amount for each approval tier")
        self.tiers.sort(key=lambda tier: int(tier.minimum_debit_irr), reverse=True)
        return self


Action = Annotated[
    DraftTemplate | Reminder | InvoiceReminder | Assign | SendReport | RouteApproval,
    Field(discriminator="action"),
]
_ACTION = TypeAdapter(Action)


class Definition(_Input):
    request_key: studio.Name
    first_run_at: AwareDatetime
    interval_days: int | None = Field(default=None, ge=1, le=365)
    action: Action

    @model_validator(mode="after")
    def route_a_revision_once(self) -> Definition:
        if isinstance(self.action, RouteApproval) and self.interval_days is not None:
            raise ValueError("an approval routing rule runs once for its selected revision")
        return self


@dataclass(frozen=True)
class Rule:
    id: uuid.UUID
    version: int
    enabled: bool
    first_run_at: datetime
    interval_days: int | None
    action: Action


@dataclass(frozen=True)
class Run:
    due_at: datetime
    version: int
    status: str
    outcome: str
    record_id: uuid.UUID | None


@dataclass(frozen=True)
class RuleSummary(Rule):
    last_run: Run | None


def _run(row: FinanceAutomationRun) -> Run:
    return Run(
        row.due_at,
        row.rule_version,
        row.status,
        row.result["outcome"],
        uuid.UUID(record_id) if (record_id := row.result.get("record_id")) else None,
    )


def _rule(row: FinanceAutomationRule) -> Rule:
    return Rule(
        row.id,
        row.version,
        row.enabled,
        row.first_run_at,
        row.interval_days,
        _ACTION.validate_python(row.definition),
    )


def _identity(row: FinanceAutomationRule, due: datetime) -> str:
    return f"{row.id}:{row.version}:{int(due.timestamp())}:{due.microsecond}"


def _queue(session: Session, row: FinanceAutomationRule, due: datetime) -> None:
    enqueue(
        session,
        company_id=row.company_id,
        topic=TOPIC,
        request_key=_identity(row, due),
        available_at=due,
        payload={"id": str(row.id), "version": row.version, "due_at": due.isoformat()},
    )


def _access_source(session: Session, access: CompanyAccess, action: Action) -> None:
    if isinstance(action, DraftTemplate):
        access.require("journals", "create")
        journals.journal_detail(session, access, action.source_journal_id)
    elif isinstance(action, SendReport):
        delivery.reviewed_capture(
            session,
            access,
            action.report_id,
            action.version,
            action.digest,
            action.recipient_membership_id,
        )
    elif isinstance(action, RouteApproval):
        journals.journal_detail(session, access, action.journal_id)
    elif isinstance(action, InvoiceReminder):
        work_queue.invoice_balance(session, access, _reminder_source(action))
    else:
        if isinstance(action, Assign):
            access.require("finance_automation", "edit")
        work_queue.history(session, access, action.case_id)


def create(session: Session, access: CompanyAccess, definition: Definition) -> Rule:
    access.require("finance_automation", "create")
    _access_source(session, access, definition.action)
    key = f"automation:{access.company_id}:{access.actor.user_id}:{definition.request_key}"
    session.execute(
        select(text("pg_advisory_xact_lock(hashtextextended(:key, 0))")).params(key=key)
    )
    previous = session.scalar(
        select(FinanceAutomationRule).where(
            FinanceAutomationRule.company_id == access.company_id,
            FinanceAutomationRule.owner_id == access.actor.user_id,
            FinanceAutomationRule.request_key == definition.request_key,
        )
    )
    if previous:
        saved = _rule(previous)
        if (saved.first_run_at, saved.interval_days, saved.action) != (
            definition.first_run_at,
            definition.interval_days,
            definition.action,
        ):
            raise ConflictError(
                "automation request key is already in use", field_name="request_key"
            )
        return saved
    if isinstance(definition.action, RouteApproval):
        _reviewed_draft(session, access, definition.action)
    if not 2000 <= definition.first_run_at.year <= 2100:  # noqa: PLR2004 - operational date bounds
        raise InvalidInputError("provide a supported schedule date", field_name="first_run_at")
    row = FinanceAutomationRule(
        company_id=access.company_id,
        id=uuid.uuid4(),
        owner_id=access.actor.user_id,
        enabled=True,
        version=1,
        request_key=definition.request_key,
        definition=definition.action.model_dump(mode="json"),
        first_run_at=definition.first_run_at.astimezone(UTC),
        interval_days=definition.interval_days,
    )
    session.add(row)
    session.flush()
    _queue(session, row, row.first_run_at)
    return _rule(row)


def _own(
    session: Session,
    access: CompanyAccess,
    rule_id: uuid.UUID,
    *,
    lock: bool = False,
) -> FinanceAutomationRule:
    row = session.get(FinanceAutomationRule, (access.company_id, rule_id), with_for_update=lock)
    if row is None or row.owner_id != access.actor.user_id:
        raise NotFoundError("automation rule not found")
    return row


def get(session: Session, access: CompanyAccess, rule_id: uuid.UUID) -> Rule:
    access.require("finance_automation", "view")
    rule = _rule(_own(session, access, rule_id))
    if isinstance(rule.action, SendReport):
        studio.read(
            session, access, rule.action.report_id, version=rule.action.version, export=True
        )
    else:
        _access_source(session, access, rule.action)
    return rule


def list_rules(
    session: Session,
    access: CompanyAccess,
    *,
    offset: int,
    limit: int,
) -> list[RuleSummary]:
    access.require("finance_automation", "view")
    rows = session.scalars(
        select(FinanceAutomationRule)
        .where(
            FinanceAutomationRule.company_id == access.company_id,
            FinanceAutomationRule.owner_id == access.actor.user_id,
        )
        .order_by(FinanceAutomationRule.first_run_at.desc(), FinanceAutomationRule.id)
    )
    visible = []
    for row in rows:
        try:
            rule = get(session, access, row.id)
        except AccessError:
            continue
        last = session.scalar(
            select(FinanceAutomationRun)
            .where(
                FinanceAutomationRun.company_id == access.company_id,
                FinanceAutomationRun.rule_id == rule.id,
            )
            .order_by(FinanceAutomationRun.due_at.desc())
            .limit(1)
        )
        visible.append(
            RuleSummary(
                rule.id,
                rule.version,
                rule.enabled,
                rule.first_run_at,
                rule.interval_days,
                rule.action,
                _run(last) if last else None,
            )
        )
        if len(visible) >= offset + limit:
            break
    return visible[offset:]


def report_schedules(
    session: Session,
    access: CompanyAccess,
    report_id: uuid.UUID,
    version: int,
) -> list[Rule]:
    studio.read(session, access, report_id, version=version, export=True)
    rows = session.scalars(
        select(FinanceAutomationRule)
        .where(
            FinanceAutomationRule.company_id == access.company_id,
            FinanceAutomationRule.owner_id == access.actor.user_id,
            FinanceAutomationRule.definition["action"].astext == "report_delivery",
            FinanceAutomationRule.definition["report_id"].astext == str(report_id),
            FinanceAutomationRule.definition["version"].astext == str(version),
        )
        .order_by(FinanceAutomationRule.first_run_at.desc(), FinanceAutomationRule.id)
    )
    return [_rule(row) for row in rows]


def cancel(session: Session, access: CompanyAccess, rule_id: uuid.UUID, version: int) -> Rule:
    access.require("finance_automation", "edit")
    row = _own(session, access, rule_id, lock=True)
    if row.version != version:
        raise ConflictError("review the current automation schedule", field_name="version")
    row.enabled = False
    row.version += 1
    return _rule(row)


def history(session: Session, access: CompanyAccess, rule_id: uuid.UUID) -> list[Run]:
    get(session, access, rule_id)
    records = session.scalars(
        select(FinanceAutomationRun)
        .where(
            FinanceAutomationRun.company_id == access.company_id,
            FinanceAutomationRun.rule_id == rule_id,
        )
        .order_by(FinanceAutomationRun.due_at.desc())
    )
    return [_run(row) for row in records]


def _reviewed_draft(
    session: Session,
    access: CompanyAccess,
    action: RouteApproval,
) -> journals.JournalRecord:
    record = journals.journal_detail(session, access, action.journal_id)
    if (record.version, record.digest) != (action.version, action.digest):
        raise ConflictError("review the exact journal revision before routing", field_name="digest")
    if (
        record.journal.posted_at is not None
        or record.journal.kind != "manual"
        or record.revision.operation is not None
    ):
        raise ConflictError("route an open manual journal draft")
    return record


def _route_approval(
    session: Session, access: CompanyAccess, action: RouteApproval, key: str
) -> tuple[str, uuid.UUID | None]:
    draft = _reviewed_draft(session, access, action)
    debits = int(journals.totals(draft.lines)[0])
    tier = next((tier for tier in action.tiers if debits >= int(tier.minimum_debit_irr)), None)
    if tier is None:
        return "approval_amount_condition_unmet", None
    member = session.get(Membership, tier.approver_membership_id)
    if member is None or member.company_id != access.company_id or not member.is_active:
        raise InvalidInputError("the designated approver is unavailable")
    reviewer = authorize_user(
        session,
        user_id=member.user_id,
        company_id=access.company_id,
        module="journals",
        action="approve",
    )
    reviewer.require("journals", "post")
    if reviewer.membership_id != member.id:
        raise InvalidInputError("the designated approver is unavailable")
    _reviewed_draft(session, reviewer, action)
    case = work_queue.create(
        session,
        access,
        request_key=key,
        source=work_queue.Source(kind="journal_draft", source_id=action.journal_id),
        owner_membership_id=member.id,
        due_on=action.review_due_on,
        note="نسخهٔ مشخص سند برای بررسی و تأیید ارجاع شده است.",
    )
    if case.evidence.source_version != action.digest:
        raise ConflictError("journal revision changed during approval routing", field_name="digest")
    return "approval_routed", case.id


def _perform(
    session: Session,
    access: CompanyAccess,
    row: FinanceAutomationRule,
    action: Action,
    due: datetime,
) -> tuple[str, uuid.UUID | None]:
    key = _identity(row, due)
    if isinstance(action, RouteApproval):
        return _route_approval(session, access, action, key)
    if isinstance(action, InvoiceReminder):
        return _invoice_reminder(session, access, action, key)
    if isinstance(action, DraftTemplate):
        result = journals.copy_as_template(
            session,
            access,
            journal_id=action.source_journal_id,
            request_key=key,
            document_date=due.astimezone(TEHRAN).date(),
        )
        return "draft_created", result.journal.id
    if isinstance(action, SendReport):
        result = delivery.schedule(
            session,
            access,
            report_id=action.report_id,
            report_version=action.version,
            approved_digest=action.digest,
            recipient_id=action.recipient_membership_id,
            channel=action.channel,
            request_key=key,
            scheduled_for=due,
        )
        return "delivery_queued", result.id
    return _follow_up_case(session, access, action)


def _reminder_source(action: InvoiceReminder) -> work_queue.Source:
    return work_queue.Source(
        kind="collection_due" if action.action == "collection_reminder" else "payment_due",
        source_id=action.invoice_id,
        as_of=datetime.now(TEHRAN).date(),
    )


def _invoice_reminder(
    session: Session, access: CompanyAccess, action: InvoiceReminder, key: str
) -> tuple[str, uuid.UUID | None]:
    source = _reminder_source(action)
    balance = work_queue.invoice_balance(session, access, source, lock=True)
    if balance.due_date is None:
        return "invoice_due_date_unknown", None
    if source.as_of is None or balance.due_date > source.as_of:
        return "invoice_not_due", None
    if balance.open_irr == "0":
        return "invoice_balance_cleared", None
    note = (
        "پیگیری وصول ماندهٔ فاکتور فروش سررسید‌شده."
        if source.kind == "collection_due"
        else "پیگیری پرداخت ماندهٔ فاکتور خرید سررسید‌شده."
    )
    case = work_queue.create(
        session,
        access,
        request_key=key,
        source=source,
        owner_membership_id=action.owner_membership_id,
        due_on=source.as_of,
        note=note,
    )
    return "invoice_reminder_created", case.id


def _follow_up_case(
    session: Session,
    access: CompanyAccess,
    action: Reminder | Assign,
) -> tuple[str, uuid.UUID | None]:
    case = work_queue.history(session, access, action.case_id)[0]
    if case.status == "resolved":
        return "case_resolved", None
    if isinstance(action, Assign):
        source = work_queue.detail(session, access, action.case_id)
        impact = source.evidence.expected_irr
        if impact is None or abs(int(impact)) < int(action.minimum_impact_irr):
            return "impact_condition_unmet", None
        work_queue.update(
            session,
            access,
            action.case_id,
            version=case.version,
            owner_membership_id=action.owner_membership_id,
            due_on=case.due_on,
            status="in_progress",
            note="ارجاع طبق قاعدهٔ خودکار",
            observed_irr=None,
        )
        return "case_assigned", action.case_id
    return "case_reminder_due", action.case_id


def process(session: Session, payload: dict) -> None:
    try:
        company_id = session.scalar(text("SELECT didban_current_company()"))
        rule_id = uuid.UUID(payload["id"])
        version = int(payload["version"])
        due = datetime.fromisoformat(payload["due_at"])
    except (KeyError, TypeError, ValueError) as exc:
        raise PermanentJobError("invalid_automation_request") from exc
    if company_id is None or due.tzinfo is None:
        raise PermanentJobError("invalid_automation_scope")
    row = session.get(FinanceAutomationRule, (company_id, rule_id), with_for_update=True)
    if row is None or not row.enabled or row.version != version:
        return
    if session.get(FinanceAutomationRun, (company_id, rule_id, version, due)) is not None:
        return
    try:
        with session.begin_nested():
            access = authorize_user(
                session,
                user_id=row.owner_id,
                company_id=company_id,
                module="finance_automation",
                action="create",
            )
            action = _ACTION.validate_python(row.definition)
            _access_source(session, access, action)
            outcome, record_id = _perform(session, access, row, action, due)
    except AccessError as exc:
        status, outcome, record_id = "blocked", type(exc).__name__, None
    else:
        status = "succeeded"
    session.add(
        FinanceAutomationRun(
            company_id=company_id,
            rule_id=rule_id,
            rule_version=version,
            due_at=due,
            status=status,
            result={"outcome": outcome, "record_id": str(record_id) if record_id else None},
        )
    )
    if row.interval_days is not None:
        recurrence = timedelta(days=row.interval_days)
        next_due = due + recurrence * (max((datetime.now(UTC) - due) // recurrence, 0) + 1)
        _queue(session, row, next_due)

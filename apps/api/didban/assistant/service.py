"""Permission-scoped assistant intents, essential clarification, and draft effects."""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from didban import storage
from didban.access.permissions import TRADE_ORDER_MODULES
from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger.journal_inputs import digest
from didban.ledger.ledger_reports import report_basis
from didban.persistence.assistant_models import (
    AssistantRequest,
    AssistantRequestEvent,
    AssistantThread,
)
from didban.reporting import explanations, operational, report_language, standard, studio
from didban.settlement import service as settlements
from didban.settlement.inputs import CreateSettlementRequest
from didban.trade import documents, orders
from didban.workbooks import service as workbooks
from didban.workbooks.targets import TARGETS
from didban.workbooks.targets import Kind as WorkbookKind

BATCH_OPERATION = "invoice_batch"
VOICE_OPERATION = "voice_note"
ATTACHMENT_OPERATION = "chat_attachment"
SPECIAL_OPERATIONS = frozenset({BATCH_OPERATION, VOICE_OPERATION, ATTACHMENT_OPERATION})
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024
MAX_FILENAME_BYTES = 255
Channel = Literal["application", "telegram", "bale"]

Quantity = Annotated[str, Field(pattern=r"^[0-9]{1,24}(\.[0-9]{1,6})?$")]
_INVOICE_COMMAND = re.compile(
    r"(?:(?:ایجاد|ساخت) )?(?P<draft>پیش ?نویس )?(?:فاکتور|صورت ?حساب) "
    r"(?P<kind>خرید|فروش)(?P<verb> (?:را |رو )?(?:بساز|ایجاد کن|آماده کن))?"
)
_SETTLEMENT_COMMAND = re.compile(
    r"(?:(?:ایجاد|ساخت) )?(?P<draft>پیش ?نویس )?(?P<kind>دریافت|پرداخت)"
    r"(?P<verb> (?:را |رو )?(?:بساز|ایجاد کن|آماده کن))?"
)
_PENDING_QUESTIONS = frozenset(
    {
        "کارهای منتظر من",
        "چه کارهایی منتظر من است",
        "چه کارهایی منتظر اقدام من است",
        "کارهای در انتظار اقدام من",
        "کارهای در انتظار تأیید من",
    }
)


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InvoiceMatch(_Input):
    document_line_id: uuid.UUID
    quantity: Quantity


class InvoiceLine(_Input):
    order_line_id: uuid.UUID
    quantity: Quantity
    unit_price_irr: Quantity | None = None
    matches: list[InvoiceMatch] = Field(
        default_factory=list, max_length=documents.MAX_MATCHES_PER_LINE
    )


class Invoice(_Input):
    operation: Literal["draft_invoice"]
    kind: orders.OrderKind
    order_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID | None = None
    document_date: date | None = None
    lines: list[InvoiceLine] | None = Field(default=None, min_length=1, max_length=orders.MAX_LINES)


class Report(_Input):
    operation: Literal["open_report"]
    kind: standard.Kind
    period: studio.Period | None = None


class Workbook(_Input):
    operation: Literal["review_workbook"]
    kind: WorkbookKind
    source_id: uuid.UUID | None = None


class FinancialAnalysis(_Input):
    operation: Literal["explain_finances"]
    topic: explanations.Topic
    as_of: date | None = None


class PendingWork(_Input):
    operation: Literal["pending_work"]


class SettlementDraft(_Input):
    operation: Literal["draft_settlement"]
    direction: settlements.Direction
    settlement: CreateSettlementRequest | None = None


Intent = Annotated[
    Invoice | Report | Workbook | FinancialAnalysis | PendingWork | SettlementDraft,
    Field(discriminator="operation"),
]
_INTENT = TypeAdapter(Intent)
_REQUIRED = {
    "draft_invoice": ("order_id", "warehouse_id", "document_date", "lines"),
    "open_report": ("period",),
    "review_workbook": ("source_id",),
    "explain_finances": ("as_of",),
    "pending_work": (),
    "draft_settlement": ("settlement",),
}
QUESTIONS = {
    "order_id": "سفارش مربوط به‌صورت‌حساب کدام است؟",
    "warehouse_id": "انبار مربوط به‌صورت‌حساب کدام است؟",
    "document_date": "تاریخ صورت‌حساب چه روزی است؟",
    "lines": "ردیف‌ها و مقدار هر کالا را مشخص کنید.",  # noqa: RUF001
    "source_id": "شناسهٔ فایل اکسل بررسی‌شده را وارد کنید.",
    "period": "گزارش مربوط به کدام دوره یا بازه است؟",
    "as_of": "تحلیل مالی را تا چه تاریخی انجام بدهم؟",
    "settlement": "اطلاعات دریافت یا پرداخت، شامل مبلغ، تاریخ و ابزار مالی را مشخص کنید.",
}


@dataclass(frozen=True)
class Result:
    path: str
    record_id: uuid.UUID | None
    version: int | None
    title: str


@dataclass(frozen=True)
class Request:
    id: uuid.UUID
    version: int
    operation: str
    status: str
    required_field: str | None
    question: str | None
    result: Result | None
    channel: str | None = None
    context: dict[str, str] | None = None
    message: str | None = None


def threads(session: Session, access: CompanyAccess) -> list[uuid.UUID]:
    if access.membership_id is None:
        return []
    return list(
        session.scalars(
            select(AssistantThread.id)
            .where(
                AssistantThread.company_id == access.company_id,
                AssistantThread.owner_id == access.actor.user_id,
            )
            .order_by(AssistantThread.created_at.desc(), AssistantThread.id)
        )
    )


def require_thread(
    session: Session, access: CompanyAccess, thread_id: uuid.UUID
) -> AssistantThread:
    row = session.get(AssistantThread, (access.company_id, thread_id))
    if row is None or row.owner_id != access.actor.user_id:
        raise NotFoundError("assistant thread not found")
    return row


def start(session: Session, access: CompanyAccess) -> uuid.UUID:
    if access.membership_id is None:
        raise NotFoundError("assistant requires company membership")
    row = AssistantThread(
        company_id=access.company_id, id=uuid.uuid4(), owner_id=access.actor.user_id
    )
    session.add(row)
    return row.id


def lock_thread_key(session: Session, key: str) -> None:
    session.execute(
        select(text("pg_advisory_xact_lock(hashtextextended(:key, 0))")).params(key=key)
    )


def lock_thread(session: Session, access: CompanyAccess, thread_id: uuid.UUID) -> None:
    lock_thread_key(session, f"assistant:{access.company_id}:{thread_id}")
    require_thread(session, access, thread_id)


def latest_events(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    request_id: uuid.UUID | None = None,
) -> list[AssistantRequestEvent]:
    query = select(AssistantRequestEvent).where(
        AssistantRequestEvent.company_id == access.company_id,
        AssistantRequestEvent.thread_id == thread_id,
    )
    if request_id is not None:
        query = query.where(AssistantRequestEvent.request_id == request_id)
    return list(
        session.scalars(
            query.distinct(AssistantRequestEvent.request_id).order_by(
                AssistantRequestEvent.request_id,
                AssistantRequestEvent.version.desc(),
            )
        )
    )


def _authorize(access: CompanyAccess, intent: Intent, *, execute: bool) -> None:
    if isinstance(intent, Invoice):
        access.require(TRADE_ORDER_MODULES[intent.kind], "create" if execute else "view")
    elif isinstance(intent, Workbook):
        access.require(TARGETS[intent.kind].module, "create")
    elif isinstance(intent, FinancialAnalysis):
        explanations.authorize(access, intent.topic)
    elif isinstance(intent, SettlementDraft):
        access.require("settlements", "view")
        access.require("sales" if intent.direction == "receipt" else "purchasing", "view")
        access.require("counterparties", "view")
        if execute:
            access.require("settlements", "create")
    elif isinstance(intent, Report):
        access.require("reports", "view")
        for module in operational.MODULES.get(intent.kind, ()):
            access.require(module, "view")
    else:
        access.require("reports", "view")


def missing_field(intent: Intent) -> str | None:
    return next(
        (field for field in _REQUIRED[intent.operation] if getattr(intent, field) is None), None
    )


def _event_intent(event: AssistantRequestEvent) -> Intent:
    return _INTENT.validate_python(
        {key: value for key, value in event.intent.items() if key != "_message"}
    )


def _view(event: AssistantRequestEvent) -> Request:
    intent = _event_intent(event)
    field = missing_field(intent)
    return Request(
        event.request_id,
        event.version,
        intent.operation,
        event.status,
        field,
        QUESTIONS.get(field) if field else None,
        Result(
            event.result["path"],
            uuid.UUID(event.result["record_id"]) if event.result["record_id"] else None,
            event.result["version"],
            event.result["title"],
        )
        if event.result
        else None,
        event.channel,
        {
            key: str(value)
            for key in ("kind", "direction", "topic", "order_id", "warehouse_id")
            if (value := getattr(intent, key, None)) is not None
        },
        event.intent.get("_message"),
    )


def _authorize_result(
    session: Session,
    access: CompanyAccess,
    event: AssistantRequestEvent,
    intent: Intent,
) -> None:
    if isinstance(intent, Invoice) and intent.order_id:
        orders.get_order(session, access, kind=intent.kind, order_id=intent.order_id)
    if isinstance(intent, Invoice) and event.result and intent.order_id:
        documents.get_document(
            session,
            access,
            kind=intent.kind,
            order_id=intent.order_id,
            document_type="invoice",
            document_id=uuid.UUID(event.result["record_id"]),
        )
    if isinstance(intent, Workbook) and intent.source_id:
        workbooks.get(session, access, intent.kind, intent.source_id)
    if isinstance(intent, SettlementDraft) and event.result:
        settlements.get(session, access, uuid.UUID(event.result["record_id"]))


def _can_attach(access: CompanyAccess) -> bool:
    return access.membership_id is not None and (
        access.can("reports", "view")
        or any(access.can(module, "create") for module in ("sales", "purchasing", "settlements"))
    )


def _attachment_view(event: AssistantRequestEvent) -> Request:
    name = event.intent["filename"]
    path = (
        f"/api/companies/{event.company_id}/assistant/threads/{event.thread_id}"
        f"/attachments/{event.request_id}"
    )
    return Request(
        event.request_id, event.version, ATTACHMENT_OPERATION, event.status, None, None,
        Result(path, event.request_id, event.version, name), event.channel,
        {"size_bytes": str(event.intent["size_bytes"])},
    )


def history(session: Session, access: CompanyAccess, thread_id: uuid.UUID) -> list[Request]:
    require_thread(session, access, thread_id)
    items = latest_events(session, access, thread_id)
    visible = []
    for item in sorted(items, key=lambda value: value.created_at):
        if item.intent["operation"] == ATTACHMENT_OPERATION and _can_attach(access):
            visible.append(_attachment_view(item))
            continue
        if item.intent["operation"] in SPECIAL_OPERATIONS:
            continue
        intent = _event_intent(item)
        try:
            _authorize(access, intent, execute=False)
            _authorize_result(session, access, item, intent)
        except (NotFoundError, PermissionDeniedError):
            continue
        visible.append(_view(item))
    return visible


def _execute(
    session: Session,
    access: CompanyAccess,
    intent: Intent,
    request_id: uuid.UUID,
    thread_id: uuid.UUID,
) -> Result:
    _authorize(access, intent, execute=True)
    base = f"/api/companies/{access.company_id}"
    if isinstance(intent, Report) and intent.period is not None:
        basis = intent.period.filters()
        report_basis(session, access, basis, "view")
        params = intent.period.model_dump(mode="json", exclude_none=True)
        return Result(
            f"{base}/standard-reports/{intent.kind}?{urlencode(params)}",
            None,
            None,
            standard.TITLES[intent.kind],
        )
    if isinstance(intent, Workbook) and intent.source_id is not None:
        source = workbooks.get(session, access, intent.kind, intent.source_id)
        return Result(
            f"{base}/imports/{intent.kind}/{source.id}",
            source.id,
            source.version,
            "بازبینی دادهٔ اکسل",
        )
    if isinstance(intent, FinancialAnalysis) and intent.as_of is not None:
        explanations.require_cutoff(intent.as_of)
        path = f"{base}/assistant/threads/{thread_id}/requests/{request_id}/analysis"
        return Result(path, None, None, explanations.TITLES[intent.topic])
    if isinstance(intent, Invoice):
        return create_invoice_draft(session, access, intent, request_key=f"assistant:{request_id}")
    if isinstance(intent, PendingWork):
        return Result(f"{base}/assistant/pending-work", None, None, "کار‌های در انتظار اقدام شما")
    if isinstance(intent, SettlementDraft) and intent.settlement is not None:
        detail = intent.settlement.values(intent.direction)
        record = settlements.create(
            session,
            access,
            request_key=f"assistant:{request_id}",
            values=detail,
        )
        return Result(
            f"{base}/settlements/{intent.direction}/{record.id}",
            record.id,
            record.version,
            "پیش‌نویس دریافت یا پرداخت",
        )
    raise InvalidInputError("required clarification has not been resolved")


def invoice_input(intent: Invoice) -> tuple[uuid.UUID, documents.DraftInput]:
    if (
        intent.order_id is None
        or intent.warehouse_id is None
        or intent.document_date is None
        or not intent.lines
    ):
        raise InvalidInputError("review the required invoice fields")
    lines = tuple(
        documents.LineInput(
            line.order_line_id,
            line.quantity,
            line.unit_price_irr,
            matches=tuple(
                documents.MatchInput(match.document_line_id, match.quantity)
                for match in line.matches
            ),
        )
        for line in intent.lines
    )
    return intent.order_id, documents.DraftInput(intent.document_date, intent.warehouse_id, lines)


def create_invoice_draft(
    session: Session,
    access: CompanyAccess,
    intent: Invoice,
    *,
    request_key: str,
) -> Result:
    order_id, draft = invoice_input(intent)
    record = documents.create_draft(
        session,
        access,
        kind=intent.kind,
        order_id=order_id,
        document_type="invoice",
        request_key=request_key,
        draft=draft,
    )
    order = f"/api/companies/{access.company_id}/trade/{intent.kind}/orders/{intent.order_id}"
    return Result(
        f"{order}/documents/invoice/{record.id}",
        record.id,
        record.version,
        "پیش‌نویس صورت‌حساب",
    )


def _advance(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    request_id: uuid.UUID,
    version: int,
    intent: Intent,
    channel: Channel,
    message: str | None = None,
) -> Request:
    if isinstance(intent, Invoice) and intent.order_id:
        orders.get_order(session, access, kind=intent.kind, order_id=intent.order_id)
    result = (
        None if missing_field(intent) else _execute(session, access, intent, request_id, thread_id)
    )
    stored = (
        None
        if result is None
        else {
            "path": result.path,
            "record_id": str(result.record_id) if result.record_id else None,
            "version": result.version,
            "title": result.title,
        }
    )
    event = AssistantRequestEvent(
        company_id=access.company_id,
        thread_id=thread_id,
        request_id=request_id,
        version=version,
        intent={**intent.model_dump(mode="json"), **({"_message": message} if message else {})},
        result=stored,
        channel=channel,
        status="waiting" if result is None else "completed",
    )
    session.add(event)
    return _view(event)


def _reserve_request(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    request_key: str,
    token: str,
    reserved_request_id: uuid.UUID | None = None,
) -> tuple[uuid.UUID, AssistantRequestEvent | None]:
    existing = session.scalar(
        select(AssistantRequest).where(
            AssistantRequest.company_id == access.company_id,
            AssistantRequest.thread_id == thread_id,
            AssistantRequest.request_key == request_key,
        )
    )
    if existing is not None:
        if existing.request_digest != token:
            raise ConflictError("assistant request key is already in use", field_name="request_key")
        return existing.id, latest_events(session, access, thread_id, existing.id)[0]
    if any(item.status == "waiting" for item in latest_events(session, access, thread_id)):
        raise ConflictError("answer the current essential clarification first")
    request_id = reserved_request_id or uuid.uuid4()
    session.add(
        AssistantRequest(
            company_id=access.company_id,
            thread_id=thread_id,
            id=request_id,
            request_key=request_key,
            request_digest=token,
        )
    )
    session.flush()
    return request_id, None


def attach(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    request_key: str,
    filename: str,
    content: bytes,
) -> Request:
    lock_thread(session, access, thread_id)
    if not _can_attach(access):
        raise PermissionDeniedError("missing permission for assistant attachments")
    if (
        not filename.strip()
        or filename in {".", ".."}
        or len(filename.encode()) > MAX_FILENAME_BYTES
        or re.search(r"[/\\\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", filename)
    ):
        raise InvalidInputError("invalid attachment filename", field_name="file")
    if len(content) > MAX_ATTACHMENT_BYTES:
        raise InvalidInputError("attachment exceeds 5 MiB", field_name="file")
    sha256 = hashlib.sha256(content).hexdigest()
    token = digest((ATTACHMENT_OPERATION, filename, sha256))
    request_id, prior = _reserve_request(session, access, thread_id, request_key, token)
    if prior:
        return _attachment_view(prior)
    stored = storage.put(access.company_id, "assistant-attachment", content)
    event = AssistantRequestEvent(
        company_id=access.company_id,
        thread_id=thread_id,
        request_id=request_id,
        version=1,
        channel="application",
        status="completed",
        intent={
            "operation": ATTACHMENT_OPERATION,
            "filename": filename,
            "size_bytes": stored.size,
            "sha256": stored.sha256,
        },
        result={"storage_key": stored.key},
    )
    session.add(event)
    return _attachment_view(event)


def download_attachment(
    session: Session, access: CompanyAccess, thread_id: uuid.UUID, attachment_id: uuid.UUID
) -> tuple[str, bytes]:
    require_thread(session, access, thread_id)
    if not _can_attach(access):
        raise PermissionDeniedError("missing permission for assistant attachments")
    events = latest_events(session, access, thread_id, attachment_id)
    if not events or events[0].intent["operation"] != ATTACHMENT_OPERATION:
        raise NotFoundError("assistant attachment not found")
    event = events[0]
    if event.result is None:
        raise NotFoundError("assistant attachment not found")
    try:
        content = storage.read(event.result["storage_key"], event.intent["sha256"])
    except OSError as exc:
        raise ConflictError("assistant attachment unavailable") from exc
    return event.intent["filename"], content


def submit(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    request_key: str,
    intent: Intent,
    *,
    channel: Channel = "application",
    reserved_request_id: uuid.UUID | None = None,
    message: str | None = None,
) -> Request:
    lock_thread(session, access, thread_id)
    _authorize(access, intent, execute=True)
    token = digest(intent.model_dump(mode="json"))
    request_id, event = _reserve_request(
        session, access, thread_id, request_key, token, reserved_request_id
    )
    if event is not None:
        if event.intent["operation"] in SPECIAL_OPERATIONS:
            raise ConflictError("assistant request key is already in use", field_name="request_key")
        _authorize_result(session, access, event, _event_intent(event))
        return _view(event)
    return _advance(session, access, thread_id, request_id, 1, intent, channel, message)


def clarify(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    request_id: uuid.UUID,
    version: int,
    answer: dict,
    *,
    channel: Channel = "application",
) -> Request:
    lock_thread(session, access, thread_id)
    events = latest_events(session, access, thread_id, request_id)
    if not events or events[0].intent["operation"] in SPECIAL_OPERATIONS:
        raise NotFoundError("assistant request not found")
    event = events[0]
    intent = _event_intent(event)
    _authorize(access, intent, execute=True)
    if event.version != version or event.status != "waiting":
        raise ConflictError("review the current clarification", field_name="version")
    field = missing_field(intent)
    if field is None or set(answer) != {field} or answer[field] is None:
        raise InvalidInputError("answer the requested field", field_name=field)
    try:
        changed = _INTENT.validate_python({**intent.model_dump(mode="json"), **answer})
    except ValidationError as exc:
        raise InvalidInputError("invalid clarification value", field_name=field) from exc
    return _advance(
        session,
        access,
        thread_id,
        request_id,
        version + 1,
        changed,
        channel,
        event.intent.get("_message"),
    )


def post_invoice(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    request_id: uuid.UUID,
    *,
    version: int,
    approved_digest: str,
    channel: Channel = "application",
) -> Result:
    lock_thread(session, access, thread_id)
    events = latest_events(session, access, thread_id)
    if any(item.status == "waiting" for item in events):
        raise ConflictError("answer the current essential clarification first")
    event = next((item for item in events if item.request_id == request_id), None)
    if event is None or event.result is None or event.intent["operation"] in SPECIAL_OPERATIONS:
        raise NotFoundError("assistant invoice draft not found")
    intent = _event_intent(event)
    if not isinstance(intent, Invoice) or not intent.order_id:
        raise InvalidInputError("request does not identify an invoice draft")
    posted = post_invoice_draft(
        session,
        access,
        intent.kind,
        intent.order_id,
        uuid.UUID(event.result["record_id"]),
        version=version,
        approved_digest=approved_digest,
    )
    if event.result.get("posting") is None:
        session.add(
            AssistantRequestEvent(
                company_id=access.company_id,
                thread_id=thread_id,
                request_id=request_id,
                version=event.version + 1,
                channel=channel,
                status="completed",
                intent=event.intent,
                result={
                    **event.result,
                    "posting": {
                        "path": posted.path,
                        "record_id": str(posted.record_id),
                        "version": version,
                        "digest": approved_digest,
                    },
                },
            )
        )
    return posted


def post_invoice_draft(
    session: Session,
    access: CompanyAccess,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    *,
    version: int,
    approved_digest: str,
) -> Result:
    from didban.trade import invoice_posting, sales_invoice_posting  # noqa: PLC0415

    post = sales_invoice_posting.post if kind == "sale" else invoice_posting.post
    invoice = post(
        session,
        access,
        order_id=order_id,
        invoice_id=invoice_id,
        version=version,
        approved_digest=approved_digest,
    )
    base = f"/api/companies/{access.company_id}/journals/{invoice.journal_id}"
    path = f"{base}/versions/{invoice.version}"
    return Result(path, invoice.journal_id, invoice.version, "سند ثبت قطعی صورت‌حساب")


def analysis(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    request_id: uuid.UUID,
    source_version: str | None,
) -> explanations.Explanation:
    require_thread(session, access, thread_id)
    events = latest_events(session, access, thread_id, request_id)
    if not events or events[0].intent["operation"] != "explain_finances":
        raise NotFoundError("assistant financial analysis not found")
    request = _event_intent(events[0])
    if not isinstance(request, FinancialAnalysis):
        raise NotFoundError("assistant financial analysis not found")
    explanations.authorize(access, request.topic)
    if events[0].status != "completed" or request.as_of is None:
        raise ConflictError("answer the current essential clarification first")
    return explanations.explain(
        session, access, request.topic, request.as_of, source_version=source_version
    )


def _draft_command(pattern: re.Pattern[str], text: str) -> str | None:
    command = pattern.fullmatch(text)
    if command and (command["draft"] or command["verb"] or text.startswith(("ایجاد ", "ساخت "))):
        return command["kind"]
    return None


def text_intent(message: str) -> Intent:
    """Resolve supported Persian requests into the same validated assistant intents."""
    plain = report_language.normalize_text(message).removeprefix("لطفا ").removeprefix("لطفاً ")
    if plain.replace("کار ها", "کارها") in _PENDING_QUESTIONS:  # noqa: RUF001
        return PendingWork(operation="pending_work")
    invoice = _draft_command(_INVOICE_COMMAND, plain)
    if invoice is not None:
        kind: orders.OrderKind = "purchase" if invoice == "خرید" else "sale"
        return Invoice(operation="draft_invoice", kind=kind)
    settlement = _draft_command(_SETTLEMENT_COMMAND, plain)
    if settlement is not None:
        direction: settlements.Direction = "receipt" if settlement == "دریافت" else "payment"
        return SettlementDraft(operation="draft_settlement", direction=direction)
    topic = report_language.analysis_topic(message)
    if topic is not None:
        return FinancialAnalysis(operation="explain_finances", topic=topic)
    return Report(operation="open_report", kind=report_language.report_kind(message))

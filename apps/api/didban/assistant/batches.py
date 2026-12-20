"""Versioned review and cross-channel continuation for invoice batches."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from didban.access.permissions import TRADE_ORDER_MODULES
from didban.access.service import CompanyAccess
from didban.assistant import intake, service
from didban.errors import (
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
)
from didban.ledger import journals
from didban.ledger.journal_inputs import digest
from didban.persistence.assistant_models import AssistantRequest, AssistantRequestEvent
from didban.reporting.studio import Name
from didban.trade import documents, orders

MAX_ITEMS = 25
MAX_BATCH_LINES = 500
MAX_BATCH_MATCHES = 1000
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
ReviewStatus = Literal[
    "ready",
    "awaiting_information",
    "awaiting_evidence",
    "duplicate",
    "rejected",
    "skipped",
    "draft_created",
    "posted",
]
_TERMINAL = frozenset({"duplicate", "rejected", "skipped", "draft_created", "posted"})
_RECHECK = frozenset({"ready", "awaiting_information", "awaiting_evidence", "duplicate"})


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Candidate(_Input):
    invoice: service.Invoice
    source_id: uuid.UUID | None = None


class CreateBatch(_Input):
    request_key: Name
    items: list[Candidate] = Field(min_length=1, max_length=MAX_ITEMS)

    @model_validator(mode="after")
    def validate_size(self) -> CreateBatch:
        lines = [line for item in self.items for line in item.invoice.lines or []]
        if (
            len(lines) > MAX_BATCH_LINES
            or sum(len(line.matches) for line in lines) > MAX_BATCH_MATCHES
        ):
            raise ValueError("the batch has too many invoice lines or matches")
        return self


class _Action(_Input):
    version: int = Field(ge=1)
    digest: Digest


class Selection(_Action):
    action: Literal["prepare", "skip"]
    item_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_ITEMS)

    @model_validator(mode="after")
    def validate_selection(self) -> Selection:
        if len(self.item_ids) != len(set(self.item_ids)):
            raise ValueError("each selected item must be unique")
        return self


class OpenQuestion(_Action):
    action: Literal["clarify"]
    item_id: uuid.UUID


class ResolveQuestion(_Action):
    action: Literal["answer"]
    item_id: uuid.UUID
    answer: dict[str, Any] = Field(min_length=1, max_length=1)


class ApproveDraft(_Action):
    action: Literal["post"]
    item_id: uuid.UUID
    journal_version: int = Field(ge=1)
    journal_digest: Digest


class Refresh(_Action):
    action: Literal["refresh"]


Action = Annotated[
    Selection | OpenQuestion | ResolveQuestion | ApproveDraft | Refresh,
    Field(discriminator="action"),
]


class SourceEvidence(_Input):
    id: uuid.UUID
    version: int
    digest: str
    status: str
    path: str


class Receipt(_Input):
    id: uuid.UUID
    path: str
    version: int
    title: str


class Item(_Input):
    id: uuid.UUID
    candidate: Candidate
    status: ReviewStatus
    field: str | None = None
    reason: str | None = None
    subtotal_irr: str | None = None
    content_digest: str | None = None
    duplicate_document_id: uuid.UUID | None = None
    duplicate_item_id: uuid.UUID | None = None
    evidence: SourceEvidence | None = None
    draft: Receipt | None = None
    posting: Receipt | None = None


class Question(_Input):
    item_id: uuid.UUID
    field: str
    text: str


class _State(_Input):
    operation: Literal["invoice_batch"] = service.BATCH_OPERATION
    items: list[Item]
    question: Question | None = None
    action_digest: str | None = None


class Batch(_Input):
    id: uuid.UUID
    thread_id: uuid.UUID
    version: int
    digest: str
    channel: str | None
    status: Literal["review", "waiting", "completed"]
    path: str
    continuation_path: str
    items: list[Item]
    question: Question | None = None


def _receipt(result: service.Result) -> Receipt:
    if result.record_id is None or result.version is None:
        raise RuntimeError("an invoice result must have a record and version")
    return Receipt(
        id=result.record_id, path=result.path, version=result.version, title=result.title
    )


def _events(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    batch_id: uuid.UUID,
) -> AssistantRequestEvent:
    rows = service.latest_events(session, access, thread_id, batch_id)
    if not rows or rows[0].intent["operation"] != service.BATCH_OPERATION:
        raise NotFoundError("assistant invoice batch not found")
    return rows[0]


def _event_digest(event: AssistantRequestEvent) -> str:
    return digest((event.request_id, event.version, event.intent))


def _authorize(
    session: Session,
    access: CompanyAccess,
    items: list[Item],
    *,
    execute: bool = False,
) -> None:
    for item in items:
        invoice = item.candidate.invoice
        access.require(TRADE_ORDER_MODULES[invoice.kind], "create" if execute else "view")
        if invoice.order_id is not None:
            orders.get_order(session, access, kind=invoice.kind, order_id=invoice.order_id)
        if item.candidate.source_id is not None:
            intake.get(session, access, item.candidate.source_id)
        document_id = item.draft.id if item.draft else item.duplicate_document_id
        if invoice.order_id and document_id is not None:
            documents.get_document(
                session,
                access,
                kind=invoice.kind,
                order_id=invoice.order_id,
                document_type="invoice",
                document_id=document_id,
            )
        if item.posting:
            journals.journal_detail(session, access, item.posting.id, version=item.posting.version)


def _view(
    session: Session,
    access: CompanyAccess,
    event: AssistantRequestEvent,
) -> Batch:
    state = _State.model_validate(event.intent)
    _authorize(session, access, state.items)
    base = f"/api/companies/{access.company_id}/assistant/threads/{event.thread_id}"
    return Batch(
        id=event.request_id,
        thread_id=event.thread_id,
        version=event.version,
        digest=_event_digest(event),
        channel=event.channel,
        status="completed"
        if event.status == "completed"
        else "waiting"
        if state.question
        else "review",
        path=f"{base}/batches/{event.request_id}",
        continuation_path=f"/companies/{access.company_id}?assistant_thread={event.thread_id}",
        items=state.items,
        question=state.question,
    )


def _save(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    batch_id: uuid.UUID,
    version: int,
    state: _State,
    channel: service.Channel,
) -> Batch:
    done = all(item.status in _TERMINAL for item in state.items)
    event = AssistantRequestEvent(
        company_id=access.company_id,
        thread_id=thread_id,
        request_id=batch_id,
        version=version,
        intent=state.model_dump(mode="json"),
        channel=channel,
        status="completed" if done else "waiting",
        result={"draft_count": sum(item.draft is not None for item in state.items)}
        if done
        else None,
    )
    session.add(event)
    session.flush()
    return _view(session, access, event)


def _validated(
    session: Session,
    access: CompanyAccess,
    item: Item,
    *,
    known: dict[str, uuid.UUID],
) -> Item:
    invoice = item.candidate.invoice
    source_id = item.candidate.source_id
    fresh = Item(id=item.id, candidate=item.candidate, status="ready")
    if source_id is not None:
        source = intake.get(session, access, source_id)
        if source.trade_kind != invoice.kind:
            raise InvalidInputError("invoice type differs from source", field_name="source_id")
        fresh.evidence = SourceEvidence(
            id=source.id,
            version=source.version,
            digest=source.digest,
            status=source.status,
            path=f"/api/companies/{access.company_id}/invoice-intake/{source.id}/versions/{source.version}",
        )
        if source.status == "draft_created":
            fresh.status = "duplicate"
            fresh.reason = "source_already_used"
            return fresh
        if source.status not in {"review", "model_unavailable"}:
            fresh.status = "awaiting_evidence"
            fresh.reason = "source_processing"
            return fresh
    if missing := service.missing_field(invoice):
        fresh.status = "awaiting_information"
        fresh.field = missing
        fresh.reason = "required_value_missing"
        return fresh

    order_id, draft = service.invoice_input(invoice)
    try:
        review = documents.review_invoice_draft(
            session,
            access,
            kind=invoice.kind,
            order_id=order_id,
            draft=draft,
        )
    except (ConflictError, InvalidInputError) as exc:
        _record_error(fresh, exc)
        return fresh
    fresh.subtotal_irr = review.subtotal_irr
    fresh.content_digest = review.content_digest
    if duplicate := known.get(review.content_digest):
        fresh.status = "duplicate"
        fresh.reason = "same_input_in_batch"
        fresh.duplicate_item_id = duplicate
    elif review.duplicate_id is not None:
        fresh.status = "duplicate"
        fresh.reason = "matching_trade_document"
        fresh.duplicate_document_id = review.duplicate_id
    else:
        known[review.content_digest] = fresh.id
    return fresh


def _record_error(item: Item, exc: ConflictError | InvalidInputError) -> None:
    field = (exc.field_name or "").split(".", 1)[0]
    item.reason = str(exc)
    if field in service.QUESTIONS and field != "source_id":
        item.status = "awaiting_information"
        item.field = field
    else:
        item.status = "rejected"


def _review(session: Session, access: CompanyAccess, items: list[Item]) -> list[Item]:
    known: dict[str, uuid.UUID] = {}
    reviewed = []
    used_sources: dict[uuid.UUID, uuid.UUID] = {}
    for original in items:
        item = original
        if item.status in _RECHECK:
            item = _validated(session, access, item, known=known)
            if item.candidate.source_id is not None and item.status in _RECHECK:
                claimed = used_sources.setdefault(item.candidate.source_id, item.id)
                if claimed != item.id:
                    item.status = "duplicate"
                    item.reason = "same_source_in_batch"
                    item.duplicate_item_id = claimed
        reviewed.append(item)
    return reviewed


def create(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    body: CreateBatch,
    *,
    channel: service.Channel = "application",
) -> Batch:
    service.lock_thread(session, access, thread_id)
    access = orders.lock_current_membership(session, access)
    keyed_digest = digest((service.BATCH_OPERATION, body.model_dump(mode="json")))
    prior = session.scalar(
        select(AssistantRequest).where(
            AssistantRequest.company_id == access.company_id,
            AssistantRequest.thread_id == thread_id,
            AssistantRequest.request_key == body.request_key,
        )
    )
    if prior is not None:
        if prior.request_digest != keyed_digest:
            raise ConflictError("assistant request key is already in use", field_name="request_key")
        return _view(session, access, _events(session, access, thread_id, prior.id))
    if any(row.status == "waiting" for row in service.latest_events(session, access, thread_id)):
        raise ConflictError("review or resolve the current assistant request first")
    items = [Item(id=uuid.uuid4(), candidate=item, status="ready") for item in body.items]
    _authorize(session, access, items, execute=True)
    identifier = uuid.uuid4()
    session.add(
        AssistantRequest(
            company_id=access.company_id,
            thread_id=thread_id,
            id=identifier,
            request_key=body.request_key,
            request_digest=keyed_digest,
        )
    )
    session.flush()
    return _save(
        session,
        access,
        thread_id,
        identifier,
        1,
        _State(items=_review(session, access, items)),
        channel,
    )


def get(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    batch_id: uuid.UUID,
) -> Batch:
    service.require_thread(session, access, thread_id)
    return _view(session, access, _events(session, access, thread_id, batch_id))


def list_batches(session: Session, access: CompanyAccess, thread_id: uuid.UUID) -> list[Batch]:
    service.require_thread(session, access, thread_id)
    batches = []
    for row in sorted(
        service.latest_events(session, access, thread_id), key=lambda item: item.created_at
    ):
        if row.intent["operation"] != service.BATCH_OPERATION:
            continue
        try:
            batches.append(_view(session, access, row))
        except (NotFoundError, PermissionDeniedError):
            continue
    return batches


def _selected(state: _State, identifiers: list[uuid.UUID]) -> list[Item]:
    selected = [item for item in state.items if item.id in identifiers]
    if len(selected) != len(identifiers):
        raise NotFoundError("invoice batch item not found")
    return selected


def _draft(
    session: Session,
    access: CompanyAccess,
    item: Item,
    batch_id: uuid.UUID,
) -> Receipt:
    source = item.evidence
    invoice = item.candidate.invoice
    if source is not None:
        saved = intake.confirm(
            session,
            access,
            source.id,
            version=source.version,
            approved_digest=source.digest,
            invoice=invoice,
        )
        return Receipt(
            id=uuid.UUID(saved.snapshot["record_id"]),
            path=saved.snapshot["record_path"],
            version=saved.snapshot.get("record_version", 1),
            title="پیش‌نویس صورت‌حساب",
        )
    return _receipt(
        service.create_invoice_draft(
            session,
            access,
            invoice,
            request_key=f"assistant-batch:{batch_id}:{item.id}",
        )
    )


def _prepare(
    session: Session,
    access: CompanyAccess,
    state: _State,
    batch_id: uuid.UUID,
    item_ids: list[uuid.UUID],
) -> None:
    selected = _selected(state, item_ids)
    if any(item.status != "ready" for item in selected):
        raise ConflictError("select only ready invoice items", field_name="item_ids")
    for identifier in sorted({item.evidence.id for item in selected if item.evidence}):
        intake.lock_source(session, access.company_id, identifier)
    access = orders.lock_current_membership(session, access)
    for identifier in sorted(
        {item.candidate.invoice.order_id for item in selected if item.candidate.invoice.order_id}
    ):
        documents.lock_order_documents(session, access.company_id, identifier)
    _authorize(session, access, selected, execute=True)
    for item in selected:
        fresh = _validated(session, access, item, known={})
        if (
            fresh.status != "ready"
            or fresh.evidence != item.evidence
            or fresh.content_digest != item.content_digest
        ):
            if fresh.status == "ready":
                fresh.reason = "source_changed_review_again"
            state.items[state.items.index(item)] = fresh
            continue
        try:
            with session.begin_nested():
                item.draft = _draft(session, access, item, batch_id)
        except (ConflictError, InvalidInputError) as exc:
            _record_error(item, exc)
        else:
            item.status = "draft_created"


def _answer(
    session: Session,
    access: CompanyAccess,
    state: _State,
    action: ResolveQuestion,
) -> None:
    question = state.question
    if question is None or action.item_id != question.item_id:
        raise ConflictError("review the current essential clarification", field_name="item_id")
    if set(action.answer) != {question.field} or action.answer[question.field] is None:
        raise InvalidInputError("answer the requested field", field_name=question.field)
    item = _selected(state, [action.item_id])[0]
    try:
        invoice = service.Invoice.model_validate(
            {
                **item.candidate.invoice.model_dump(),
                **action.answer,
            }
        )
        changed = item.model_copy(
            update={"candidate": Candidate(invoice=invoice, source_id=item.candidate.source_id)}
        )
        CreateBatch(
            request_key="validate",
            items=[
                row.candidate if row.id != item.id else changed.candidate for row in state.items
            ],
        )
    except ValidationError as exc:
        raise InvalidInputError("invalid clarification value", field_name=question.field) from exc
    _authorize(session, access, [changed], execute=True)
    reviewed = _validated(session, access, changed, known={})
    if reviewed.status == "awaiting_information" and reviewed.field == question.field:
        raise InvalidInputError("invalid clarification value", field_name=question.field)
    state.items[state.items.index(item)] = reviewed
    state.question = None
    state.items = _review(session, access, state.items)


def _apply(
    session: Session,
    access: CompanyAccess,
    state: _State,
    batch_id: uuid.UUID,
    action: Action,
) -> None:
    if isinstance(action, ResolveQuestion):
        _answer(session, access, state, action)
        return
    if state.question is not None:
        raise ConflictError("answer the current essential clarification first")
    if isinstance(action, Selection):
        if action.action == "prepare":
            _prepare(session, access, state, batch_id, action.item_ids)
        else:
            selected = _selected(state, action.item_ids)
            if any(item.status in {"draft_created", "posted"} for item in selected):
                raise ConflictError("a recorded item cannot be skipped", field_name="item_ids")
            for item in selected:
                item.status = "skipped"
                item.field = None
                item.reason = "skipped_by_reviewer"
    elif isinstance(action, OpenQuestion):
        item = _selected(state, [action.item_id])[0]
        if item.status != "awaiting_information" or not item.field:
            raise ConflictError("the selected item has no required answer", field_name="item_id")
        state.question = Question(
            item_id=item.id,
            field=item.field,
            text=service.QUESTIONS[item.field],
        )
    elif isinstance(action, ApproveDraft):
        item = _selected(state, [action.item_id])[0]
        invoice = item.candidate.invoice
        if (
            item.status not in {"draft_created", "posted"}
            or item.draft is None
            or invoice.order_id is None
        ):
            raise ConflictError("select an invoice draft to approve", field_name="item_id")
        result = service.post_invoice_draft(
            session,
            access,
            invoice.kind,
            invoice.order_id,
            item.draft.id,
            version=action.journal_version,
            approved_digest=action.journal_digest,
        )
        item.posting = _receipt(result)
        item.status = "posted"
    else:
        state.items = _review(session, access, state.items)


def apply(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    batch_id: uuid.UUID,
    action: Action,
    *,
    channel: service.Channel = "application",
) -> Batch:
    service.lock_thread(session, access, thread_id)
    current = _events(session, access, thread_id, batch_id)
    state = _State.model_validate(current.intent)
    _authorize(session, access, state.items)
    command_digest = digest(action.model_dump(mode="json"))
    if current.version != action.version:
        recorded = session.get(
            AssistantRequestEvent,
            (
                access.company_id,
                thread_id,
                batch_id,
                action.version + 1,
            ),
        )
        if recorded is not None and recorded.intent.get("action_digest") == command_digest:
            return _view(session, access, current)
        raise ConflictError("review the current batch version", field_name="version")
    if _event_digest(current) != action.digest:
        raise ConflictError("review the exact batch version", field_name="digest")
    if any(
        item.request_id != batch_id and item.status == "waiting"
        for item in service.latest_events(session, access, thread_id)
    ):
        raise ConflictError("answer the current essential clarification first")
    _apply(session, access, state, batch_id, action)
    state.action_digest = command_digest
    return _save(session, access, thread_id, batch_id, current.version + 1, state, channel)

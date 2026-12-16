"""Specialized PDF and image invoice intake with human-reviewed draft creation."""

from __future__ import annotations

import base64
import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Annotated, Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from didban import storage
from didban.access.permissions import TRADE_ORDER_MODULES
from didban.access.service import CompanyAccess, authorize_user
from didban.assistant import invoice_workbook, service
from didban.errors import (
    AccessError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
)
from didban.integrations import messengers, model_usage, requests
from didban.integrations.contracts import ModelProvider, ProviderResult, RequestContext
from didban.integrations.models import ProviderRequest, ProviderRequestEvent
from didban.jobs.outbox import enqueue
from didban.ledger.journal_inputs import digest
from didban.persistence.database import transaction
from didban.persistence.intake_models import InvoiceIntakeSource, InvoiceIntakeVersion
from didban.trade import documents
from didban.trade.orders import OrderKind
from didban.workbooks import workbook

TOPIC = "assistant.invoice_extract"
MAX_BYTES = 5 * 1024 * 1024
MAX_MODEL_BYTES = 128 * 1024
_POLICY = "invoice_extraction_v1"
_SIGNATURES = {
    "application/pdf": b"%PDF-",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
}


class FieldEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: Literal[
        "invoice_reference", "counterparty", "invoice_date", "total", "line", "account_hint"
    ]
    value: str = Field(min_length=1, max_length=400)
    evidence: str = Field(min_length=1, max_length=400)
    page: int = Field(ge=1, le=500)


class Extraction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fields: list[FieldEvidence] = Field(max_length=250)
    questions: list[Annotated[str, Field(min_length=1, max_length=300)]] = Field(max_length=30)


@dataclass(frozen=True)
class Intake:
    id: uuid.UUID
    trade_kind: str
    sha256: str
    media_type: str
    version: int
    digest: str
    status: str
    snapshot: dict[str, Any]


def _latest(session: Session, source: InvoiceIntakeSource) -> InvoiceIntakeVersion:
    row = session.scalar(
        select(InvoiceIntakeVersion)
        .where(
            InvoiceIntakeVersion.company_id == source.company_id,
            InvoiceIntakeVersion.source_id == source.id,
        )
        .order_by(InvoiceIntakeVersion.version.desc())
        .limit(1)
    )
    if row is None:
        raise RuntimeError("invoice intake version is missing")
    return row


def _save(
    session: Session,
    source: InvoiceIntakeSource,
    *,
    version: int,
    status: str,
    snapshot: dict,
) -> InvoiceIntakeVersion:
    row = InvoiceIntakeVersion(
        company_id=source.company_id,
        source_id=source.id,
        version=version,
        digest=digest((source.sha256, version, status, snapshot)),
        status=status,
        snapshot=snapshot,
        actor_id=source.owner_id,
    )
    session.add(row)
    session.flush()
    return row


def _view(source: InvoiceIntakeSource, row: InvoiceIntakeVersion) -> Intake:
    return Intake(
        source.id,
        source.trade_kind,
        source.sha256,
        source.media_type,
        row.version,
        row.digest,
        row.status,
        {key: value for key, value in row.snapshot.items() if key != "source_chat_id"},
    )


def lock_source(session: Session, company_id: uuid.UUID, source_id: uuid.UUID) -> None:
    key = f"invoice-intake-source:{company_id}:{source_id}"
    session.execute(
        select(text("pg_advisory_xact_lock(hashtextextended(:key, 0))")).params(key=key)
    )


def _find(
    session: Session, access: CompanyAccess, source_id: uuid.UUID, *, lock: bool = False
) -> InvoiceIntakeSource:
    if lock:
        lock_source(session, access.company_id, source_id)
    source = session.get(InvoiceIntakeSource, (access.company_id, source_id))
    if source is None or source.owner_id != access.actor.user_id:
        raise NotFoundError("invoice intake source not found")
    access.require(TRADE_ORDER_MODULES[source.trade_kind], "create")
    current = _latest(session, source)
    if current.status == "draft_created":
        reviewed = service.Invoice.model_validate(current.snapshot["confirmation"]["invoice"])
        if reviewed.order_id is not None:
            documents.get_document(
                session,
                access,
                kind=reviewed.kind,
                order_id=reviewed.order_id,
                document_type="invoice",
                document_id=uuid.UUID(current.snapshot["record_id"]),
            )
    return source


def start(
    session: Session,
    access: CompanyAccess,
    kind: OrderKind,
    media_type: str,
    content: bytes,
    *,
    channel: service.Channel = "application",
    chat_id: str | None = None,
) -> Intake:
    module = TRADE_ORDER_MODULES[kind]
    access.require(module, "create")
    if media_type == invoice_workbook.MEDIA_TYPE:
        workbook.validate_container(content)
    else:
        signature = _SIGNATURES.get(media_type)
        if signature is None or len(content) > MAX_BYTES or not content.startswith(signature):
            raise InvalidInputError(
                "provide a supported XLSX, PDF, PNG or JPEG invoice",
                field_name="file",
            )
    sha256 = hashlib.sha256(content).hexdigest()
    key = f"invoice-intake:{access.company_id}:{access.actor.user_id}:{kind}:{sha256}"
    session.execute(
        select(text("pg_advisory_xact_lock(hashtextextended(:key, 0))")).params(key=key)
    )
    previous = session.scalar(
        select(InvoiceIntakeSource).where(
            InvoiceIntakeSource.company_id == access.company_id,
            InvoiceIntakeSource.owner_id == access.actor.user_id,
            InvoiceIntakeSource.trade_kind == kind,
            InvoiceIntakeSource.sha256 == sha256,
        )
    )
    if previous:
        return _view(previous, _latest(session, previous))
    stored = storage.put(access.company_id, "invoice-evidence", content)
    source = InvoiceIntakeSource(
        company_id=access.company_id,
        id=uuid.uuid4(),
        owner_id=access.actor.user_id,
        trade_kind=kind,
        media_type=media_type,
        sha256=sha256,
        storage_key=stored.key,
        size_bytes=stored.size,
    )
    session.add(source)
    session.flush()
    payload = {"source_id": str(source.id)}
    if media_type != invoice_workbook.MEDIA_TYPE:
        work = requests.reserve(
            session,
            access,
            family="ai",
            operation="infer",
            connection_id=uuid.uuid5(access.company_id, "invoice-extraction"),
            intent_key=str(source.id),
            payload_digest=digest((sha256, media_type, _POLICY)),
            module=module,
            action="create",
        )
        payload["provider_id"] = str(work.context.request_id)
    row = _save(
        session,
        source,
        version=1,
        status="queued",
        snapshot={"policy_version": _POLICY, "source_channel": channel, "source_chat_id": chat_id},
    )
    enqueue(
        session,
        company_id=access.company_id,
        topic=TOPIC,
        request_key=str(source.id),
        payload=payload,
    )
    return _view(source, row)


def get(
    session: Session,
    access: CompanyAccess,
    source_id: uuid.UUID,
    *,
    version: int | None = None,
) -> Intake:
    source = _find(session, access, source_id)
    row = (
        _latest(session, source)
        if version is None
        else session.get(
            InvoiceIntakeVersion,
            (access.company_id, source_id, version),
        )
    )
    if row is None:
        raise NotFoundError("invoice evidence version not found")
    return _view(source, row)


def download(session: Session, access: CompanyAccess, source_id: uuid.UUID) -> tuple[str, bytes]:
    source = _find(session, access, source_id)
    return source.media_type, storage.read(source.storage_key, source.sha256)


def map_workbook(
    session: Session,
    access: CompanyAccess,
    source_id: uuid.UUID,
    *,
    version: int,
    approved_digest: str,
    mapping: invoice_workbook.Mapping,
) -> Intake:
    source = _find(session, access, source_id, lock=True)
    current = _latest(session, source)
    token = digest((version, approved_digest, mapping.model_dump(mode="json")))
    if current.snapshot.get("mapping_digest") == token:
        return _view(source, current)
    if current.version != version or current.digest != approved_digest:
        raise ConflictError("review the exact intake version", field_name="version")
    if source.media_type != invoice_workbook.MEDIA_TYPE or current.status != "review":
        raise ConflictError("select an invoice workbook ready for mapping")
    data = invoice_workbook.preview(
        cast(OrderKind, source.trade_kind),
        storage.read(source.storage_key, source.sha256),
        mapping,
    )
    row = _save(
        session,
        source,
        version=version + 1,
        status="review",
        snapshot={
            **current.snapshot,
            "workbook": data,
            "mapping_digest": token,
        },
    )
    return _view(source, row)


def confirm(
    session: Session,
    access: CompanyAccess,
    source_id: uuid.UUID,
    *,
    version: int,
    approved_digest: str,
    invoice: service.Invoice,
) -> Intake:
    source = _find(session, access, source_id, lock=True)
    current = _latest(session, source)
    reviewed = invoice.model_dump(mode="json")
    if current.status == "draft_created" and current.snapshot.get("confirmation") == {
        "version": version,
        "digest": approved_digest,
        "invoice": reviewed,
    }:
        return _view(source, current)
    if current.version != version or current.digest != approved_digest:
        raise ConflictError("review the exact intake version", field_name="version")
    if current.status not in {"review", "model_unavailable"}:
        raise ConflictError("the current invoice intake is not ready for review")
    if invoice.kind != source.trade_kind:
        raise InvalidInputError("invoice type differs from source", field_name="kind")
    result = service.create_invoice_draft(
        session, access, invoice, request_key=f"invoice-intake:{source.id}"
    )
    outcome = _save(
        session,
        source,
        version=version + 1,
        status="draft_created",
        snapshot={
            **current.snapshot,
            "confirmation": {"version": version, "digest": approved_digest, "invoice": reviewed},
            "record_id": str(result.record_id),
            "record_version": result.version,
            "record_path": result.path,
        },
    )
    return _view(source, outcome)


def _worker_access(
    session: Session,
    source: InvoiceIntakeSource,
    current: InvoiceIntakeVersion,
) -> None:
    channel = current.snapshot.get("source_channel")
    chat_id = current.snapshot.get("source_chat_id")
    if channel in {"telegram", "bale"} and chat_id:
        actor = messengers.access_for(session, source.company_id, channel, chat_id)
        if actor.actor.user_id != source.owner_id:
            raise PermissionDeniedError("invoice intake channel access revoked")
        actor.require(TRADE_ORDER_MODULES[source.trade_kind], "create")
    else:
        authorize_user(
            session,
            user_id=source.owner_id,
            company_id=source.company_id,
            module=TRADE_ORDER_MODULES[source.trade_kind],
            action="create",
        )


def _process_workbook(company_id: uuid.UUID, source_id: uuid.UUID) -> str:
    with transaction(company_id) as session:
        lock_source(session, company_id, source_id)
        source = session.get(InvoiceIntakeSource, (company_id, source_id))
        if source is None or source.media_type != invoice_workbook.MEDIA_TYPE:
            return "source_unavailable"
        current = _latest(session, source)
        if current.status != "queued":
            return "accepted" if current.status in {"review", "draft_created"} else current.status
        status = "review"
        snapshot = dict(current.snapshot)
        try:
            _worker_access(session, source, current)
            content = storage.read(source.storage_key, source.sha256)
            snapshot["workbook"] = invoice_workbook.preview(
                cast(OrderKind, source.trade_kind), content
            )
        except (NotFoundError, PermissionDeniedError):
            status = "model_unavailable"
            snapshot["reason"] = "access_revoked"
        except (InvalidInputError, OSError):
            snapshot["workbook"] = {
                "status": "invalid_workbook",
                "policy_version": invoice_workbook.POLICY,
            }
        _save(
            session,
            source,
            version=current.version + 1,
            status=status,
            snapshot={**current.snapshot, **snapshot},
        )
    return "accepted" if status == "review" else status


@dataclass(frozen=True)
class _Attempt:
    context: RequestContext
    version: int
    source_id: uuid.UUID
    storage_key: str
    sha256: str
    media_type: str


def _prepare(  # noqa: PLR0911 - each worker status has an explicit terminal outcome
    company_id: uuid.UUID, payload: dict, provider_available: bool
) -> _Attempt | str:
    with transaction(company_id) as session:
        source_id = uuid.UUID(payload["source_id"])
        lock_source(session, company_id, source_id)
        source = session.get(InvoiceIntakeSource, (company_id, source_id))
        if source is None:
            return "source_unavailable"
        current = _latest(session, source)
        if current.status != "queued":
            return "accepted" if current.status in {"review", "draft_created"} else current.status
        request = session.get(ProviderRequest, uuid.UUID(payload["provider_id"]))
        if request is None:
            return "request_unavailable"
        event = session.get(ProviderRequestEvent, (company_id, request.id, request.current_version))
        if event is None:
            return "request_unavailable"
        context = RequestContext(
            company_id, request.connection_id, request.id, request.payload_digest
        )
        if (
            request.intent_key != str(source.id)
            or request.requested_by != source.owner_id
            or request.payload_digest != digest((source.sha256, source.media_type, _POLICY))
        ):
            return "request_mismatch"
        if event.state == "in_flight":
            requests.finish_attempt(
                session,
                context,
                expected_version=event.version,
                result=ProviderResult("inquiry_required", "worker_interrupted"),
            )
            _save(
                session,
                source,
                version=current.version + 1,
                status="model_unavailable",
                snapshot={**current.snapshot, "reason": "worker_interrupted"},
            )
            return "inquiry_required"
        try:
            _worker_access(session, source, current)
            work = requests.begin_attempt(
                session,
                context,
                expected_version=event.version,
                meter_model_call=provider_available,
            )
        except AccessError:
            _save(
                session,
                source,
                version=current.version + 1,
                status="model_unavailable",
                snapshot={**current.snapshot, "reason": "access_revoked"},
            )
            return "access_revoked"
        if not provider_available or work.state == "rejected":
            reason = model_usage.LIMIT_REASON if provider_available else "model_unconfigured"
            if not provider_available:
                requests.finish_attempt(
                    session,
                    context,
                    expected_version=work.version,
                    result=ProviderResult("renewal_required", reason),
                )
            _save(
                session,
                source,
                version=current.version + 1,
                status="model_unavailable",
                snapshot={**current.snapshot, "reason": reason},
            )
            return reason
        return _Attempt(
            context, work.version, source_id, source.storage_key, source.sha256, source.media_type
        )


def process(
    company_id: uuid.UUID,
    payload: dict,
    *,
    provider: ModelProvider | None = None,
    final_attempt: bool = True,
) -> str:
    if "provider_id" not in payload:
        return _process_workbook(company_id, uuid.UUID(payload["source_id"]))
    prepared = _prepare(company_id, payload, provider is not None)
    if isinstance(prepared, str):
        return prepared
    provider = cast(ModelProvider, provider)
    snapshot: dict[str, Any] = {"policy_version": _POLICY}
    status = "model_unavailable"
    try:
        content = storage.read(prepared.storage_key, prepared.sha256)
        output = provider.infer(
            prepared.context,
            json.dumps(
                {
                    "task": _POLICY,
                    "media_type": prepared.media_type,
                    "sha256": prepared.sha256,
                    "content_base64": base64.b64encode(content).decode("ascii"),
                    "response_schema": Extraction.model_json_schema(),
                }
            ).encode(),
        )
        outcome = output.result
        if outcome.outcome == "accepted":
            if (
                output.content is None
                or len(output.content) > MAX_MODEL_BYTES
                or not output.model_version
            ):
                raise ValueError("invalid extraction output")
            proposed = Extraction.model_validate_json(output.content)
            snapshot.update(
                extraction=proposed.model_dump(mode="json"),
                model_version=output.model_version[:160],
            )
            status = "review"
    except (ValueError, ValidationError):
        outcome = ProviderResult("rejected", "invalid_extraction")
    except Exception:
        outcome = ProviderResult("inquiry_required", "inference_outcome_unknown")
    with transaction(company_id) as session:
        lock_source(session, company_id, prepared.source_id)
        source = session.get(InvoiceIntakeSource, (company_id, prepared.source_id))
        if source is None:
            return "source_unavailable"
        current = _latest(session, source)
        if current.status != "queued":
            return "accepted" if current.status in {"review", "draft_created"} else current.status
        try:
            _worker_access(session, source, current)
        except AccessError:
            status = "model_unavailable"
            snapshot = {"policy_version": _POLICY, "reason": "access_revoked"}
        requests.finish_attempt(
            session, prepared.context, expected_version=prepared.version, result=outcome
        )
        if (
            outcome.outcome == "retryable"
            and not final_attempt
            and snapshot.get("reason") != "access_revoked"
        ):
            return "retryable"
        if status == "model_unavailable":
            snapshot.setdefault("reason", outcome.reason or outcome.outcome)
        _save(
            session,
            source,
            version=current.version + 1,
            status=status,
            snapshot={**current.snapshot, **snapshot},
        )
    return "accepted" if status == "review" else status

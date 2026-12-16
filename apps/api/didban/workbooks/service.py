"""Specialized workbook intake, private evidence, and exact-version confirmation."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime
from typing import Any, Literal, Protocol, cast
from unicodedata import category

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from didban import storage
from didban.access import service as access_service
from didban.access.service import CompanyAccess
from didban.budgets import purchases as purchase_budgets
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.fixed_assets import register as assets
from didban.inventory import replenishment
from didban.jobs.authority import REQUESTED_BY, require_job_authority
from didban.jobs.outbox import enqueue
from didban.jobs.registry import PermanentJobError
from didban.ledger import journals
from didban.ledger.journal_references import branch_visible
from didban.payroll import personnel
from didban.persistence.journal_models import Journal
from didban.persistence.models import OutboxMessage
from didban.persistence.payroll_models import EmploymentAgreement, PayrollAttendance
from didban.reconciliation import service as reconciliation
from didban.settlement import opening_invoices
from didban.settlement import service as settlements
from didban.tax import fiscal_comparisons
from didban.trade import orders
from didban.treasury import checks
from didban.workbooks import workbook
from didban.workbooks.models import WorkbookImport, WorkbookImportVersion
from didban.workbooks.targets import ORDER_KINDS, TARGETS, Kind, apply_rows
from didban.workbooks.workbook import Mapping, Row, RowError

Mode = Literal["standard", "external"]
State = Literal["processing", "needs_mapping", "ready", "failed", "confirmed"]
PROCESS_TOPIC = "workbook.prepare"
_CONFIRMED_INDEX = "workbook_imports_confirmed_source"
MAX_FILENAME_LENGTH = 160


@dataclass(frozen=True)
class ImportView:
    id: uuid.UUID
    kind: Kind
    mode: Mode
    filename: str
    sha256: str
    size_bytes: int
    version: int
    status: State
    fields: tuple[workbook.Field, ...]
    snapshot: dict[str, Any]
    created_at: datetime


@dataclass(frozen=True)
class SuggestedMapping:
    source: str
    mapping: Mapping
    model_version: str | None = None


class WorkbookMapper(Protocol):
    """A provider can propose sheet and field mappings, subject to mandatory review."""

    def propose(
        self, sheets: list[workbook.Sheet], fields: tuple[workbook.Field, ...]
    ) -> SuggestedMapping | None: ...


class MappingUnavailable(Exception):
    """The configured mapping service is unavailable for this request."""


def _validate_upload(filename: str, content: bytes) -> str:
    cleaned = filename.strip()
    if (
        not cleaned.lower().endswith(".xlsx")
        or len(cleaned) > MAX_FILENAME_LENGTH
        or any(category(char) == "Cc" or char in "/\\" for char in cleaned)
    ):
        raise InvalidInputError("select an XLSX workbook", field_name="file")
    workbook.validate_container(content)
    return cleaned


def _request_key(id_: uuid.UUID, version: int) -> str:
    return f"{id_}:{version}"


def _queue(session: Session, item: WorkbookImport, actor_id: uuid.UUID) -> None:
    enqueue(
        session,
        company_id=item.company_id,
        topic=PROCESS_TOPIC,
        request_key=_request_key(item.id, item.current_version),
        payload={
            "id": str(item.id),
            "kind": item.kind,
            "version": item.current_version,
            REQUESTED_BY: str(actor_id),
        },
    )


def _find(
    session: Session, access: CompanyAccess, kind: Kind, id_: uuid.UUID, *, lock: bool = False
) -> WorkbookImport:
    query = select(WorkbookImport).where(
        WorkbookImport.company_id == access.company_id,
        WorkbookImport.id == id_,
        WorkbookImport.kind == kind,
    )
    if lock:
        query = query.with_for_update()
    if kind not in {"manual-journals", "opening-balances"} and access.branch_scope != "all":
        query = query.where(WorkbookImport.requested_by == access.actor.user_id)
    item = session.scalar(query)
    if item is None or (item.confirmed_at is None and item.requested_by != access.actor.user_id):
        raise NotFoundError("workbook import not found")
    _require_source_access(session, access, item)
    return item


def _require_source_access(session: Session, access: CompanyAccess, item: WorkbookImport) -> None:
    if item.confirmed_at is None:
        return
    if item.kind == "bank-statements":
        reconciliation.require_workbook_access(session, access, item.id)
        return
    if TARGETS[item.kind].module == "payroll":
        _require_payroll_source_access(session, access, item)
        return
    reader = {
        "opening-assets": assets.asset,
        "opening-checks": checks.get,
        "opening-invoices": opening_invoices.get,
        "opening-foreign-invoices": opening_invoices.get,
        "fiscal-invoice-observations": fiscal_comparisons.get,
        "replenishment-policies": replenishment.require_policy_access,
        "settlement-drafts": settlements.get,
    }.get(item.kind)
    if reader is not None:
        for effect in _version(session, item).snapshot["effects"]:
            reader(session, access, uuid.UUID(effect["id"]))
        return
    if item.kind == "purchase-budgets":
        for effect in _version(session, item).snapshot["effects"]:
            purchase_budgets.require_version_access(
                session, access, uuid.UUID(effect["id"]), effect["version"],
            )
    elif item.kind in ORDER_KINDS:
        kind = ORDER_KINDS[item.kind]
        for effect in _version(session, item).snapshot["effects"]:
            orders.get_order(session, access, kind=kind, order_id=uuid.UUID(effect["id"]))
    elif item.kind in {"manual-journals", "opening-balances", "opening-inventory"}:
        linked_id = session.scalar(
            select(Journal.id).where(
                Journal.company_id == access.company_id, Journal.source_id == item.id
            )
        )
        if linked_id is None:
            raise NotFoundError("workbook import not found")
        journals.journal_detail(session, access, linked_id)


def _require_payroll_source_access(
    session: Session, access: CompanyAccess, item: WorkbookImport,
) -> None:
    for effect in _version(session, item).snapshot["effects"]:
        employee_id = uuid.UUID(effect["id"])
        personnel.employee(session, access, employee_id)
        if item.kind == "employees":
            continue
        version = effect["version"]
        if item.kind == "payroll-attendance":
            entry = session.get(PayrollAttendance, (
                access.company_id, employee_id, date.fromisoformat(effect["work_date"]), version,
            ))
            if entry is None:
                raise NotFoundError("workbook import not found")
            version = entry.agreement_version
        agreement = session.get(EmploymentAgreement, (access.company_id, employee_id, version))
        if agreement is None or not branch_visible(access, agreement.branch_id):
            raise NotFoundError("workbook import not found")


def _version(session: Session, item: WorkbookImport) -> WorkbookImportVersion:
    version = session.get(WorkbookImportVersion, (item.company_id, item.id, item.current_version))
    if version is None:
        raise RuntimeError("workbook interpretation is missing")
    return version


def _append(
    session: Session,
    item: WorkbookImport,
    actor_id: uuid.UUID,
    *,
    status: State,
    snapshot: dict[str, Any],
) -> WorkbookImportVersion:
    item.current_version += 1
    version = WorkbookImportVersion(
        company_id=item.company_id,
        import_id=item.id,
        version=item.current_version,
        status=status,
        snapshot=snapshot,
        created_by=actor_id,
    )
    session.add(version)
    session.flush()
    return version


def _view(session: Session, item: WorkbookImport, version: WorkbookImportVersion) -> ImportView:
    status, snapshot = cast(State, version.status), dict(version.snapshot)
    if status == "processing":
        job = session.scalar(
            select(OutboxMessage).where(
                OutboxMessage.company_id == item.company_id,
                OutboxMessage.topic == PROCESS_TOPIC,
                OutboxMessage.request_key == _request_key(item.id, version.version),
            )
        )
        if job is not None and job.status == "failed":
            status = "failed"
            snapshot["error"] = (
                "access_revoked" if job.last_error == "access_revoked" else "processing_failed"
            )
    kind = cast(Kind, item.kind)
    return ImportView(
        item.id,
        kind,
        cast(Mode, item.mode),
        item.filename,
        item.sha256,
        item.size_bytes,
        version.version,
        status,
        TARGETS[kind].fields,
        snapshot,
        item.created_at,
    )


def _require_import(access: CompanyAccess, kind: Kind) -> None:
    module = TARGETS[kind].module
    access.require(module, "import")
    if module in {"payroll", "budgets", "settlements"}:
        access.require(module, "view")
    if kind == "replenishment-policies":
        access.require("inventory", "view")


def template_for(access: CompanyAccess, kind: Kind) -> bytes:
    _require_import(access, kind)
    return workbook.template(TARGETS[kind].fields)


def start(
    session: Session, access: CompanyAccess, kind: Kind, mode: Mode, filename: str, content: bytes
) -> ImportView:
    _require_import(access, kind)
    filename = _validate_upload(filename, content)
    source = storage.put(access.company_id, "workbook-imports", content)
    id_, actor_id = uuid.uuid4(), access.actor.user_id
    identity = {
        "company_id": access.company_id,
        "kind": kind,
        "mode": mode,
        "sha256": source.sha256,
        "requested_by": actor_id,
    }
    created = session.scalar(
        insert(WorkbookImport)
        .values(
            **identity,
            id=id_,
            filename=filename,
            storage_key=source.key,
            size_bytes=source.size,
            current_version=1,
        )
        .on_conflict_do_nothing(index_elements=list(identity))
        .returning(WorkbookImport.id)
    )
    item = session.scalar(select(WorkbookImport).filter_by(**identity))
    if item is None:
        raise RuntimeError("workbook upload was not persisted")
    _require_source_access(session, access, item)
    if created is not None:
        session.add(
            WorkbookImportVersion(
                company_id=item.company_id,
                import_id=item.id,
                version=1,
                status="processing",
                snapshot={},
                created_by=actor_id,
            )
        )
        session.flush()
        _queue(session, item, actor_id)
    else:
        item = session.scalar(
            select(WorkbookImport)
            .filter_by(**identity)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if item is None:
            raise RuntimeError("workbook upload was not persisted")
    current_version = _version(session, item)
    current = _view(session, item, current_version)
    if current_version.status == "processing" and current.status == "failed":
        replacement = _append(
            session,
            item,
            actor_id,
            status="processing",
            snapshot=current_version.snapshot,
        )
        _queue(session, item, actor_id)
        return _view(session, item, replacement)
    return current


def get(
    session: Session,
    access: CompanyAccess,
    kind: Kind,
    id_: uuid.UUID,
    *,
    version: int | None = None,
) -> ImportView:
    _require_import(access, kind)
    item = _find(session, access, kind, id_)
    snapshot = _version(session, item)
    if version is not None and version != snapshot.version:
        snapshot = session.get(WorkbookImportVersion, (item.company_id, item.id, version))
        if snapshot is None:
            raise NotFoundError("workbook interpretation version not found")
    return _view(session, item, snapshot)


def download(
    session: Session, access: CompanyAccess, kind: Kind, id_: uuid.UUID
) -> tuple[str, bytes]:
    access.require(TARGETS[kind].module, "view")
    item = _find(session, access, kind, id_)
    try:
        return item.filename, storage.read(item.storage_key, item.sha256)
    except OSError as exc:
        raise NotFoundError("workbook evidence is unavailable") from exc


def _reauthorize(session: Session, access: CompanyAccess, kind: Kind) -> CompanyAccess:
    current = access_service.authorize_user(
        session,
        user_id=access.actor.user_id,
        company_id=access.company_id,
        module=TARGETS[kind].module,
        action="import",
    )
    _require_import(current, kind)
    return current


def revise(
    session: Session,
    access: CompanyAccess,
    kind: Kind,
    id_: uuid.UUID,
    *,
    expected_version: int,
    mapping: Mapping,
) -> ImportView:
    _require_import(access, kind)
    item = _find(session, access, kind, id_, lock=True)
    access = _reauthorize(session, access, kind)
    _find(session, access, kind, id_)
    previous = _version(session, item)
    current = _view(session, item, previous)
    if current.version != expected_version:
        raise ConflictError("the workbook interpretation has changed", field_name="version")
    if item.mode != "external" or current.status not in {"needs_mapping", "ready", "failed"}:
        raise ConflictError("the workbook mapping cannot be edited in its current state")
    sheets = [workbook.Sheet(**sheet) for sheet in current.snapshot.get("sheets", [])]
    workbook.validate_mapping(mapping, TARGETS[kind].fields, sheets)
    version = _append(
        session,
        item,
        access.actor.user_id,
        status="processing",
        snapshot={
            "sheets": current.snapshot["sheets"],
            "mapping": asdict(mapping),
            "mapping_source": "reviewed",
            "mapping_model_version": current.snapshot.get("mapping_model_version"),
            "proposal": current.snapshot.get("proposal"),
            "mapping_warning": current.snapshot.get("mapping_warning"),
        },
    )
    _queue(session, item, access.actor.user_id)
    return _view(session, item, version)


def _suggest(
    sheets: list[workbook.Sheet], kind: Kind, mapper: WorkbookMapper | None
) -> tuple[SuggestedMapping | None, str | None]:
    fields = TARGETS[kind].fields
    warning = "ai_unavailable"
    if mapper is not None:
        try:
            provider_suggestion = mapper.propose(sheets, fields)
            if provider_suggestion is not None:
                workbook.validate_mapping(provider_suggestion.mapping, fields, sheets)
                return provider_suggestion, None
            warning = "ai_no_suggestion"
        except InvalidInputError:
            warning = "ai_invalid_suggestion"
        except MappingUnavailable:
            pass
    by_header = workbook.propose(sheets, fields)
    return (SuggestedMapping("header_match", by_header) if by_header is not None else None), warning


def _confirmed_source_exists(session: Session, item: WorkbookImport) -> bool:
    return (
        session.scalar(
            select(WorkbookImport.id)
            .where(
                WorkbookImport.company_id == item.company_id,
                WorkbookImport.kind == item.kind,
                WorkbookImport.sha256 == item.sha256,
                WorkbookImport.confirmed_at.is_not(None),
            )
            .limit(1)
        )
        is not None
    )


def _prepare(
    session: Session,
    access: CompanyAccess,
    kind: Kind,
    item: WorkbookImport,
    previous: WorkbookImportVersion,
    mapper: WorkbookMapper | None,
) -> tuple[State, dict[str, Any]]:
    fields = TARGETS[kind].fields
    snapshot = dict(previous.snapshot)
    content = storage.read(item.storage_key, item.sha256)
    with workbook.open_workbook(content) as book:
        sheets = workbook.describe(book)
        snapshot["sheets"] = [asdict(sheet) for sheet in sheets]
        if snapshot.get("mapping_source") == "reviewed":
            mapping = Mapping(**snapshot["mapping"])
        elif item.mode == "standard":
            mapping = workbook.standard_mapping(sheets, fields)
            snapshot.update(mapping=asdict(mapping), mapping_source="template")
        else:
            proposed, warning = _suggest(sheets, kind, mapper)
            if proposed is not None:
                candidate = asdict(proposed.mapping)
                snapshot.update(
                    mapping=candidate,
                    mapping_source=proposed.source,
                    proposal={"source": proposed.source, "mapping": candidate},
                )
                if proposed.model_version is not None:
                    snapshot["mapping_model_version"] = proposed.model_version
            snapshot["mapping_warning"] = warning
            return "needs_mapping", snapshot
        rows = workbook.read_rows(book, fields, mapping)
    if _confirmed_source_exists(session, item):
        first = rows[0]
        rows[0] = replace(
            first, errors=[*first.errors, RowError(None, "duplicate")], duplicate=True
        )
    else:
        rows, _ = apply_rows(
            session, access, kind, rows, item.id, previous.version,
            source_sha256=item.sha256, preview=True,
        )
    snapshot["rows"] = [asdict(row) for row in rows]
    return "ready", snapshot


@dataclass(frozen=True)
class Preparation:
    access: CompanyAccess
    kind: Kind
    item: WorkbookImport
    previous: WorkbookImportVersion


def job_target(session: Session, payload: dict[str, Any]) -> Preparation | None:
    try:
        kind = cast(Kind, payload["kind"])
        module = TARGETS[kind].module
        id_ = uuid.UUID(payload["id"])
        requested_version = int(payload["version"])
    except (KeyError, TypeError, ValueError) as exc:
        raise PermanentJobError("invalid_workbook_request") from exc
    access = require_job_authority(session, payload, module=module, action="import")
    if module == "payroll" and not access.can("payroll", "view"):
        raise PermanentJobError("access_revoked")
    try:
        item = _find(session, access, kind, id_, lock=True)
    except NotFoundError as exc:
        raise PermanentJobError("workbook_not_found") from exc
    previous = _version(session, item)
    if previous.status != "processing" or requested_version != previous.version:
        return None
    access = require_job_authority(session, payload, module=module, action="import")
    return Preparation(access, kind, item, previous)


def finish_job(
    session: Session,
    target: Preparation,
    *,
    mapper: WorkbookMapper | None = None,
) -> None:
    access, kind, item, previous = target.access, target.kind, target.item, target.previous
    try:
        status, snapshot = _prepare(session, access, kind, item, previous, mapper)
    except InvalidInputError:
        status, snapshot = "failed", {**previous.snapshot, "error": "invalid_workbook"}
    _append(session, item, access.actor.user_id, status=status, snapshot=snapshot)


def process_job(
    session: Session, payload: dict[str, Any], *, mapper: WorkbookMapper | None = None
) -> None:
    target = job_target(session, payload)
    if target is not None:
        finish_job(session, target, mapper=mapper)


def _stored_rows(snapshot: dict[str, Any]) -> list[Row]:
    return [
        Row(
            row["row"],
            row["values"],
            [RowError(**error) for error in row["errors"]],
            row["duplicate"],
        )
        for row in snapshot["rows"]
    ]


def confirm(
    session: Session, access: CompanyAccess, kind: Kind, id_: uuid.UUID, *, expected_version: int
) -> ImportView:
    _require_import(access, kind)
    item = _find(session, access, kind, id_, lock=True)
    access = _reauthorize(session, access, kind)
    _find(session, access, kind, id_)
    previous = _version(session, item)
    if previous.status == "confirmed" and previous.version == expected_version + 1:
        return _view(session, item, previous)
    if previous.version != expected_version:
        raise ConflictError("the workbook interpretation has changed", field_name="version")
    if previous.status != "ready":
        raise ConflictError("a completed preview is required before confirmation")
    rows = _stored_rows(previous.snapshot)
    if any(row.errors for row in rows):
        raise InvalidInputError(
            "resolve the workbook row errors before confirmation", field_name="file"
        )
    try:
        with session.begin_nested():
            item.confirmed_at = func.now()  # type: ignore[assignment]
            session.flush()
            checked, effects = apply_rows(
                session, access, kind, rows, item.id, previous.version,
                source_sha256=item.sha256, preview=False,
            )
            if any(row.errors for row in checked):
                raise ConflictError("the preview no longer matches current records")
    except IntegrityError as exc:
        if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == _CONFIRMED_INDEX:
            raise ConflictError("this source workbook has already been confirmed") from exc
        raise
    version = _append(
        session,
        item,
        access.actor.user_id,
        status="confirmed",
        snapshot={**previous.snapshot, "effects": effects, "confirmed_version": expected_version},
    )
    return _view(session, item, version)

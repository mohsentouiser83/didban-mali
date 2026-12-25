"""Use the configured model for header suggestions, with mandatory mapping review."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from hashlib import sha256

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from didban import storage
from didban.errors import AccessError, InvalidInputError
from didban.integrations import requests
from didban.integrations.contracts import ModelProvider, ProviderResult, RequestContext
from didban.jobs.authority import PermanentJobError
from didban.persistence.database import transaction
from didban.workbooks import service, workbook
from didban.workbooks.targets import TARGETS

_TASK = "workbook_column_mapping_v1"
_MAX_LABEL_LENGTH = 64


class _Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sheet_index: int = Field(ge=1)
    header_row: int = Field(ge=1)
    columns: dict[str, int]


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    candidate: _Candidate | None


@dataclass(frozen=True)
class _Suggestion:
    mapping: workbook.Mapping | None
    invalid: bool = False
    model_version: str | None = None

    def propose(
        self,
        sheets: list[workbook.Sheet],
        fields: tuple[workbook.Field, ...],
    ) -> service.SuggestedMapping | None:
        if self.invalid:
            raise InvalidInputError("invalid model workbook mapping")
        return (
            service.SuggestedMapping("model", self.mapping, self.model_version)
            if self.mapping
            else None
        )


@dataclass(frozen=True)
class _Attempt:
    context: RequestContext
    version: int
    request: bytes
    sheets: list[workbook.Sheet]
    fields: tuple[workbook.Field, ...]
    candidate_rows: frozenset[tuple[int, int]]


def _label(value: str) -> str:
    if "@" in value or "://" in value or not any(char.isalpha() for char in value):
        return ""
    return value[:_MAX_LABEL_LENGTH]


def _provider_input(
    sheets: list[workbook.Sheet], fields: tuple[workbook.Field, ...]
) -> tuple[bytes, frozenset[tuple[int, int]]]:
    # Keep worksheet names and data rows local. Offer the first plausible header
    # per sheet plus a locally recognized header when it differs.
    recognized = workbook.propose(sheets, fields)
    candidates = []
    identities = set()
    minimum = max(1, sum(field.required for field in fields))
    for sheet_index, sheet in enumerate(sheets, 1):
        first_candidate = True
        for header_row, row in enumerate(sheet.header_rows, 1):
            labels = [_label(value) for value in row]
            local_match = recognized is not None and (recognized.sheet, recognized.header_row) == (
                sheet.name,
                header_row,
            )
            if local_match or (first_candidate and sum(bool(value) for value in labels) >= minimum):
                candidates.append(
                    {
                        "sheet_index": sheet_index,
                        "header_row": header_row,
                        "columns": labels,
                    }
                )
                identities.add((sheet_index, header_row))
                first_candidate = False
    request = json.dumps(
        {
            "task": _TASK,
            "header_candidates": candidates,
            "target_fields": [
                {"key": field.key, "label": field.label, "required": field.required}
                for field in fields
            ],
            "response_schema": _Response.model_json_schema(),
        },
        ensure_ascii=False,
    ).encode()
    return request, frozenset(identities)


def _candidate_input(
    target: service.Preparation,
) -> tuple[bytes, frozenset[tuple[int, int]], list[workbook.Sheet]] | None:
    item = target.item
    if item.mode != "external" or target.previous.snapshot.get("mapping_source") == "reviewed":
        return None
    if TARGETS[target.kind].module == "payroll":
        # Candidate headers are drawn from worksheet cells that may contain payroll data.
        return None
    try:
        with workbook.open_workbook(storage.read(item.storage_key, item.sha256)) as book:
            sheets = workbook.describe(book)
    except InvalidInputError:
        return None
    request, candidates = _provider_input(sheets, TARGETS[target.kind].fields)
    return (request, candidates, sheets) if candidates else None


def _start(company_id: uuid.UUID, payload: dict) -> _Attempt | None:
    with transaction(company_id) as session:
        target = service.job_target(session, payload)
        if target is None:
            return None
        inputs = _candidate_input(target)
        if inputs is None:
            service.finish_job(session, target)
            return None
        request, candidates, sheets = inputs
        schema = TARGETS[target.kind]
        work = requests.reserve(
            session,
            target.access,
            family="ai",
            operation="infer",
            connection_id=uuid.uuid5(company_id, "workbook-column-mapping"),
            intent_key=f"{target.item.id}:{target.previous.version}",
            payload_digest=sha256(request).hexdigest(),
            module=schema.module,
            action="create",
        )
        if work.state == "in_flight":
            requests.finish_attempt(
                session,
                work.context,
                expected_version=work.version,
                result=ProviderResult("inquiry_required", "worker_interrupted"),
            )
        if work.state not in {"queued", "retryable"}:
            service.finish_job(session, target)
            return None
        attempt = requests.begin_attempt(
            session,
            work.context,
            expected_version=work.version,
            meter_model_call=True,
        )
        if attempt.state == "rejected":
            service.finish_job(session, target)
            return None
        return _Attempt(
            work.context,
            attempt.version,
            request,
            sheets,
            schema.fields,
            candidates,
        )


def _infer(
    attempt: _Attempt,
    provider: ModelProvider,
) -> tuple[ProviderResult, _Suggestion | None]:
    try:
        result = provider.infer(attempt.context, attempt.request)
    except Exception:
        return ProviderResult("inquiry_required", "mapping_outcome_unknown"), None
    if result.result.outcome != "accepted":
        return result.result, None
    try:
        if not result.content or not result.model_version:
            raise InvalidInputError("mapping response is incomplete")
        proposed = _Response.model_validate_json(result.content).candidate
        if proposed is None:
            return result.result, _Suggestion(None)
        if (proposed.sheet_index, proposed.header_row) not in attempt.candidate_rows:
            raise InvalidInputError("unknown header candidate")
        mapping = workbook.Mapping(
            attempt.sheets[proposed.sheet_index - 1].name,
            proposed.columns,
            proposed.header_row,
        )
        workbook.validate_mapping(mapping, attempt.fields, attempt.sheets)
    except (InvalidInputError, ValidationError):
        return ProviderResult("rejected", "invalid_workbook_mapping"), _Suggestion(
            None, invalid=True
        )
    return result.result, _Suggestion(mapping, model_version=result.model_version[:160])


def process(company_id: uuid.UUID, payload: dict, provider: ModelProvider) -> str:
    attempt = _start(company_id, payload)
    if attempt is None:
        return "accepted"
    outcome, suggestion = _infer(attempt, provider)
    with transaction(company_id) as session:
        try:
            target = service.job_target(session, payload)
        except (AccessError, PermanentJobError):
            requests.finish_attempt(
                session, attempt.context, expected_version=attempt.version, result=outcome
            )
            return "access_revoked"
        if target is None:
            return "accepted"
        requests.finish_attempt(
            session, attempt.context, expected_version=attempt.version, result=outcome
        )
        service.finish_job(session, target, mapper=suggestion)
    return "accepted"

"""Versioned template-free import routes. All domain effects remain behind confirmation."""

from hashlib import sha256

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from ..document_archive_service import read_spreadsheet_upload
from ..http import C, access, mutate
from ..import_commit_service import commit_confirmed_import, revise_mapping
from ..import_interpretation_service import classify_and_map_file, latest_file_interpretation
from ..import_profile_service import (
    SENSITIVE_FAMILIES,
    add_import_file,
    create_import_session,
    import_session_access,
    latest_profile,
)
from ..import_question_service import (
    answer_question,
    confirm_preview,
    list_open_questions,
    open_interpretation_questions,
    open_unit_calendar_questions,
    public_question,
)
from ..import_validation_service import validate_interpretation
from ..ingestion import scan
from ..security import require_payroll_access

router = APIRouter()


def _session_public(session) -> dict:
    return {
        "id": session.id,
        "company_id": session.company_id,
        "actor_id": session.actor_id,
        "entry_point": session.entry_point,
        "target_family": session.target_family,
        "state": session.state,
        "version": session.version,
        "current_version": session.current_version,
    }


@router.post(C + "/import-sessions")
def create_session(company_id: str, request: Request, entry_point: str, target_family: str):
    with access(request, company_id, "write") as (db, user, _member):
        if target_family in SENSITIVE_FAMILIES:
            require_payroll_access(db, company_id, user)
        result = create_import_session(db, company_id, user, entry_point, target_family)
        return _session_public(result)


@router.get(C + "/import-sessions/{session_id}")
def session_detail(company_id: str, session_id: str, request: Request):
    with access(request, company_id) as (db, user, _member):
        session = import_session_access(db, company_id, user, session_id)
        return _session_public(session)


@router.post(C + "/import-sessions/{session_id}/files", status_code=201)
async def upload_file(company_id: str, session_id: str, request: Request):
    name, content = await read_spreadsheet_upload(request)
    scanned = await run_in_threadpool(scan, content)

    def apply(db, user):
        import_session_access(db, company_id, user, session_id)
        record = add_import_file(db, company_id, user, session_id, name, content, scanned)
        return {"id": record.id, "name": record.original_name, "sha256": record.sha256, "row_count": record.row_count, "sheet_count": record.sheet_count, "state": record.state}

    return mutate(
        request,
        company_id,
        {"session_id": session_id, "name": name, "sha256": sha256(content).hexdigest()},
        "write",
        apply,
    )


@router.post(C + "/import-sessions/{session_id}/files/{file_id}/validate")
def validate(company_id: str, session_id: str, file_id: str, request: Request, sheet_name: str | None = None):
    def apply(db, user):
        import_session_access(db, company_id, user, session_id)
        return validate_interpretation(db, company_id, user, session_id, file_id, sheet_name)

    return mutate(request, company_id, {"session_id": session_id, "file_id": file_id, "sheet_name": sheet_name}, "write", apply)


@router.get(C + "/import-sessions/{session_id}/files/{file_id}/profile")
def profile(company_id: str, session_id: str, file_id: str, request: Request):
    with access(request, company_id) as (db, user, _member):
        import_session_access(db, company_id, user, session_id)
        record = latest_profile(db, company_id, file_id, session_id=session_id)
        return {"file_id": file_id, "version": record.version, "parser_version": record.parser_version, "profile": record.profile_json}


class ImportMappingRevision(BaseModel):
    file_id: str = Field(min_length=1, max_length=36)
    sheet_name: str = Field(min_length=1, max_length=100)
    mapping: dict[str, str]
    expected_version: int = Field(ge=1)


@router.post(C + "/import-sessions/{session_id}/mapping-revision")
def mapping_revision(company_id: str, session_id: str, data: ImportMappingRevision, request: Request):
    def apply(db, user):
        import_session_access(db, company_id, user, session_id)
        return revise_mapping(db, company_id, user, session_id, data.file_id, data.sheet_name, data.mapping, data.expected_version)

    return mutate(request, company_id, data.model_dump(), "write", apply)


class ImportCommitInput(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=36)


@router.post(C + "/import-sessions/{session_id}/commit")
def commit(company_id: str, session_id: str, data: ImportCommitInput, request: Request):
    def apply(db, user):
        import_session_access(db, company_id, user, session_id)
        return commit_confirmed_import(db, company_id, user, session_id, data.confirmation_id)

    return mutate(request, company_id, data.model_dump(), "write", apply)


@router.get(C + "/import-sessions/{session_id}/questions")
def questions(company_id: str, session_id: str, request: Request):
    with access(request, company_id) as (db, user, _member):
        session = import_session_access(db, company_id, user, session_id)
        return {
            "session_id": session.id,
            "questions": list_open_questions(db, company_id, session.id),
            "version": session.version,
        }


class ImportQuestionAnswer(BaseModel):
    value: str = Field(min_length=1, max_length=100)
    expected_version: int = Field(ge=1)


@router.post(C + "/import-sessions/{session_id}/questions/{question_id}/answer")
def answer(company_id: str, session_id: str, question_id: str, data: ImportQuestionAnswer, request: Request):
    def apply(db, user):
        import_session_access(db, company_id, user, session_id)
        return answer_question(db, company_id, user, session_id, question_id, data.value, data.expected_version)

    return mutate(request, company_id, data.model_dump(), "write", apply)


class ImportPreviewConfirmation(BaseModel):
    preview_version: int = Field(ge=1)
    mapping_digest: str = Field(min_length=64, max_length=64)
    validation_digest: str = Field(min_length=64, max_length=64)
    expected_version: int = Field(ge=1)


@router.post(C + "/import-sessions/{session_id}/confirm-preview")
def confirm(company_id: str, session_id: str, data: ImportPreviewConfirmation, request: Request):
    def apply(db, user):
        import_session_access(db, company_id, user, session_id)
        return confirm_preview(db, company_id, user, session_id, **data.model_dump())

    return mutate(request, company_id, data.model_dump(), "write", apply)


@router.post(C + "/import-sessions/{session_id}/files/{file_id}/interpret")
def interpret(company_id: str, session_id: str, file_id: str, request: Request, target_hint: str | None = None):
    def apply(db, user):
        session = import_session_access(db, company_id, user, session_id)
        if target_hint in SENSITIVE_FAMILIES and target_hint != session.target_family:
            require_payroll_access(db, company_id, user)
        result = classify_and_map_file(db, company_id, user, session_id, file_id, target_hint or session.target_family or None)
        questions = open_interpretation_questions(db, company_id, user, session, file_id, result)
        interpretation = latest_file_interpretation(db, company_id, file_id)
        if interpretation:
            questions.extend(open_unit_calendar_questions(db, company_id, user, session, file_id, interpretation))
        result["questions"] = [public_question(question) for question in questions]
        result["mapping_digest"] = interpretation.output_digest if interpretation else None
        return result

    return mutate(request, company_id, {"session_id": session_id, "file_id": file_id, "target_hint": target_hint}, "write", apply)

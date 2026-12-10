"""Blocking questions and exact preview confirmation for template-free imports."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from hashlib import sha256

from sqlalchemy import select

from .errors import require
from .import_models import (
    ImportConfirmation,
    ImportFile,
    ImportInterpretation,
    ImportQuestion,
    ImportSession,
    ImportValidation,
)
from .table_import_service import TABLE_IMPORT_TARGETS
from .workflow import audit


def _latest_question(db, company_id: str, session_id: str, question_key: str) -> ImportQuestion | None:
    return db.scalar(
        select(ImportQuestion)
        .where(
            ImportQuestion.company_id == company_id,
            ImportQuestion.import_session_id == session_id,
            ImportQuestion.question_key == question_key,
        )
        .order_by(ImportQuestion.version.desc())
        .limit(1)
    )


def open_question(
    db,
    company_id: str,
    user,
    session: ImportSession,
    *,
    question_key: str,
    file_id: str | None,
    sheet_name: str | None,
    question_type: str,
    prompt: str,
    options: list[dict],
    fields: list[str] | None = None,
) -> ImportQuestion:
    existing = _latest_question(db, company_id, session.id, question_key)
    if existing:
        return existing
    question = ImportQuestion(
        company_id=company_id,
        import_session_id=session.id,
        file_id=file_id,
        sheet_name=sheet_name,
        question_key=question_key,
        scope="sheet" if sheet_name else "session",
        question_type=question_type,
        prompt=prompt,
        options_json=options,
        fields_json=fields or [],
        blocks_session=True,
        expected_version=session.version,
        state="open",
    )
    db.add(question)
    session.state = "waiting_for_question"
    session.version += 1
    session.current_version += 1
    db.flush()
    audit(db, company_id, user.id, "import.question_opened", question.id, {"question_key": question_key, "session_id": session.id})
    return question


def public_question(question: ImportQuestion) -> dict:
    return {
        "id": question.id,
        "session_id": question.import_session_id,
        "file_id": question.file_id,
        "sheet_name": question.sheet_name,
        "question_key": question.question_key,
        "question_type": question.question_type,
        "prompt": question.prompt,
        "options": question.options_json,
        "fields": question.fields_json,
        "expected_version": question.expected_version,
        "version": question.version,
        "state": question.state,
        "answer": question.answer_json,
    }


def list_open_questions(db, company_id: str, session_id: str) -> list[dict]:
    questions = db.scalars(
        select(ImportQuestion)
        .where(
            ImportQuestion.company_id == company_id,
            ImportQuestion.import_session_id == session_id,
            ImportQuestion.state == "open",
        )
        .order_by(ImportQuestion.created_at, ImportQuestion.id)
    )
    return [public_question(question) for question in questions]


def open_interpretation_questions(db, company_id: str, user, session: ImportSession, file_id: str, result: dict) -> list[ImportQuestion]:
    questions: list[ImportQuestion] = []
    for sheet_result in result.get("sheets", []):
        profile = sheet_result["profile"]
        classification = sheet_result["classification"]
        sheet = profile["sheet"]
        if classification["decision"] == "needs_question":
            options = [
                {"key": item["family"], "label": item["family"], "confidence": item["score"]}
                for item in classification["candidate_families"]
                if item["score"] >= 0.45
            ]
            if options:
                questions.append(open_question(db, company_id, user, session, question_key=f"family:{file_id}:{sheet}", file_id=file_id, sheet_name=sheet, question_type="family", prompt="این شیت مربوط به کدام نوع داده است؟", options=options))
        mapping = sheet_result.get("mapping") or {}
        if mapping and mapping.get("missing_required"):
            questions.append(open_question(db, company_id, user, session, question_key=f"mapping:{file_id}:{sheet}", file_id=file_id, sheet_name=sheet, question_type="mapping", prompt="نگاشت ستون‌های اجباری این شیت را تأیید کنید.", options=[{"key": field.key, "label": field.label} for field in TABLE_IMPORT_TARGETS.get(mapping["family"], ())], fields=mapping["missing_required"]))
    return questions


def open_unit_calendar_questions(db, company_id: str, user, session: ImportSession, file_id: str, interpretation) -> list[ImportQuestion]:
    questions = []
    if interpretation.unit is None and interpretation.family not in {"employees", "dimensions", "counterparties"}:
        questions.append(open_question(db, company_id, user, session, question_key=f"unit:{file_id}:{interpretation.sheet_name}", file_id=file_id, sheet_name=interpretation.sheet_name, question_type="unit", prompt="واحد مبلغ این شیت چیست؟", options=[{"key": "IRR", "label": "ریال"}, {"key": "TOMAN", "label": "تومان"}], fields=[field for field in interpretation.mapping_json if "amount" in field or field in {"debit", "credit", "gross_pay", "net_pay"}]))
    if interpretation.calendar is None and any("date" in field or field in {"date", "issue_date", "due_date"} for field in interpretation.mapping_json):
        questions.append(open_question(db, company_id, user, session, question_key=f"calendar:{file_id}:{interpretation.sheet_name}", file_id=file_id, sheet_name=interpretation.sheet_name, question_type="calendar", prompt="تقویم تاریخ‌های این شیت چیست؟", options=[{"key": "jalali", "label": "شمسی"}, {"key": "gregorian", "label": "میلادی"}]))
    return questions


def answer_question(db, company_id: str, user, session_id: str, question_id: str, value: str, expected_version: int) -> dict:
    session = db.scalar(select(ImportSession).where(ImportSession.company_id == company_id, ImportSession.id == session_id))
    require(session is not None, "not_found", "نشست ورود یافت نشد.", 404)
    require(session.version == expected_version, "stale_version", "نسخه نشست تغییر کرده است.", 409)
    question = db.scalar(select(ImportQuestion).where(ImportQuestion.company_id == company_id, ImportQuestion.id == question_id, ImportQuestion.import_session_id == session_id))
    require(question is not None, "not_found", "سؤال ورود یافت نشد.", 404)
    require(question.state == "open", "question_answered", "این سؤال قبلاً پاسخ داده شده است.", 409)
    require(value in {str(option["key"]) for option in question.options_json}, "invalid_question_answer", "پاسخ سؤال معتبر نیست.")
    question.answer_json = {"value": value}
    question.answered_by = user.id
    question.answered_at = datetime.now(timezone.utc)
    question.state = "answered"
    question.version += 1
    session.version += 1
    session.current_version += 1
    if question.file_id and question.question_type in {"unit", "calendar"}:
        interpretation = db.scalar(select(ImportInterpretation).where(ImportInterpretation.company_id == company_id, ImportInterpretation.file_id == question.file_id, ImportInterpretation.sheet_name == question.sheet_name).order_by(ImportInterpretation.version.desc()).limit(1))
        require(interpretation is not None, "interpretation_required", "تفسیر این شیت یافت نشد.", 409)
        clone = ImportInterpretation(company_id=company_id, file_id=interpretation.file_id, sheet_name=interpretation.sheet_name, version=interpretation.version + 1, family=interpretation.family, header_row=interpretation.header_row, mapping_json=dict(interpretation.mapping_json), field_confidence_json=dict(interpretation.field_confidence_json), unit=value if question.question_type == "unit" else interpretation.unit, calendar=value if question.question_type == "calendar" else interpretation.calendar, input_digest=interpretation.input_digest, output_digest=sha256(json.dumps({"mapping": interpretation.mapping_json, "unit": value if question.question_type == "unit" else interpretation.unit, "calendar": value if question.question_type == "calendar" else interpretation.calendar}, sort_keys=True).encode()).hexdigest(), provenance="model_plus_human", actor_id=user.id, state="proposed")
        db.add(clone)
    open_questions = list(db.scalars(select(ImportQuestion).where(ImportQuestion.company_id == company_id, ImportQuestion.import_session_id == session_id, ImportQuestion.state == "open")))
    if not open_questions:
        session.state = "mapping"
    audit(db, company_id, user.id, "import.question_answered", question.id, {"question_type": question.question_type, "session_id": session.id})
    db.flush()
    return {"question": public_question(question), "session_id": session.id, "session_version": session.version, "state": session.state}


def confirm_preview(db, company_id: str, user, session_id: str, preview_version: int, mapping_digest: str, validation_digest: str, expected_version: int) -> dict:
    session = db.scalar(select(ImportSession).where(ImportSession.company_id == company_id, ImportSession.id == session_id))
    require(session is not None, "not_found", "نشست ورود یافت نشد.", 404)
    require(session.version == expected_version, "stale_version", "نسخه نشست تغییر کرده است.", 409)
    validation = db.scalar(select(ImportValidation).where(ImportValidation.company_id == company_id, ImportValidation.version == preview_version).join(ImportInterpretation, ImportValidation.interpretation_id == ImportInterpretation.id).where(ImportInterpretation.file_id.in_(select(ImportFile.id).where(ImportFile.company_id == company_id, ImportFile.import_session_id == session_id))).order_by(ImportValidation.created_at.desc()).limit(1))
    require(validation is not None, "preview_not_found", "نسخه پیش‌نمایش یافت نشد.", 404)
    require(validation.digest == validation_digest, "preview_changed", "پیش‌نمایش تغییر کرده است.", 409)
    require(validation.status != "error", "preview_has_errors", "پیش‌نمایش خطای قابل ثبت دارد.", 409)
    interpretation = db.get(ImportInterpretation, validation.interpretation_id)
    require(interpretation is not None and interpretation.output_digest == mapping_digest, "mapping_changed", "نگاشت تغییر کرده است.", 409)
    confirmation = ImportConfirmation(company_id=company_id, import_session_id=session_id, preview_version=preview_version, actor_id=user.id, mapping_digest=mapping_digest, validation_digest=validation_digest, confirmed_at=datetime.now(timezone.utc))
    db.add(confirmation)
    session.state = "preview_confirmed"
    session.version += 1
    session.current_version += 1
    db.flush()
    audit(db, company_id, user.id, "import.preview_confirmed", confirmation.id, {"preview_version": preview_version, "validation_digest": validation_digest})
    return {"confirmation_id": confirmation.id, "session_id": session.id, "state": session.state, "version": session.version}

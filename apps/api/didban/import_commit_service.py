"""Controlled import confirmation commit adapters for safe non-journal domain families."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from hashlib import sha256

from sqlalchemy import select

from .commercial_service import add_counterparty
from .dimensions_service import save_dimension
from .errors import require
from .import_models import (
    ImportConfirmation,
    ImportFile,
    ImportInterpretation,
    ImportRowEvidence,
    ImportSession,
    ImportValidation,
)
from .import_profile_service import latest_profile
from .payroll_service import add_employee
from .workflow import audit

SUPPORTED_COMMIT_FAMILIES = {"employees", "dimensions", "counterparties"}


def _latest_confirmation(db, company_id: str, session_id: str, confirmation_id: str | None = None):
    query = select(ImportConfirmation).where(
        ImportConfirmation.company_id == company_id,
        ImportConfirmation.import_session_id == session_id,
    )
    if confirmation_id:
        query = query.where(ImportConfirmation.id == confirmation_id)
    return db.scalar(query.order_by(ImportConfirmation.created_at.desc()).limit(1))


def _latest_validation(db, company_id: str, interpretation_id: str, digest: str):
    validation = db.scalar(
        select(ImportValidation)
        .where(
            ImportValidation.company_id == company_id,
            ImportValidation.interpretation_id == interpretation_id,
            ImportValidation.digest == digest,
        )
        .order_by(ImportValidation.version.desc())
        .limit(1)
    )
    require(validation is not None, "validation_not_found", "نسخهٔ اعتبارسنجی یافت نشد.", 409)
    require(validation.status != "error", "preview_has_errors", "پیش‌نمایش خطای قابل ثبت دارد.", 409)
    return validation


def _domain_payload(family: str, values: dict) -> dict:
    if family == "employees":
        name = values.get("full_name") or values.get("name") or ""
        parts = str(name).split(maxsplit=1)
        return {
            "employee_code": values.get("employee_code"),
            "first_name": values.get("first_name") or (parts[0] if parts else ""),
            "last_name": values.get("last_name") or (parts[1] if len(parts) > 1 else "-"),
            **{
                key: values[key]
                for key in (
                    "national_id", "phone", "iban", "bank_name", "account_number",
                    "job_title", "department", "children_count",
                )
                if key in values and values[key] is not None
            },
        }
    if family == "dimensions":
        return {"kind": values.get("kind", "project"), "name": values.get("name", ""), "active": True}
    if family == "counterparties":
        roles = [role.strip() for role in str(values.get("roles") or "other").split(",") if role.strip()]
        return {
            "name": values.get("name", ""),
            "type": roles[0] if roles else "other",
            "roles": roles or ["other"],
            "entity_kind": values.get("entity_kind", "other"),
            **{
                key: values[key]
                for key in ("national_id", "economic_code", "phone", "address", "credit_limit_irr")
                if key in values and values[key] is not None
            },
        }
    raise ValueError(family)


def revise_mapping(db, company_id: str, user, session_id: str, file_id: str, sheet_name: str, mapping: dict[str, str], expected_version: int) -> dict:
    session = db.scalar(select(ImportSession).where(ImportSession.company_id == company_id, ImportSession.id == session_id))
    require(session is not None, "not_found", "نشست ورود یافت نشد.", 404)
    require(session.version == expected_version, "stale_version", "نسخه نشست تغییر کرده است.", 409)
    profile = latest_profile(db, company_id, file_id, session_id=session_id)
    sheet = next((item for item in profile.profile_json.get("sheets", []) if item["sheet"] == sheet_name), None)
    require(sheet is not None, "sheet_not_found", "شیت یافت نشد.", 404)
    headers = {column.get("header") for column in sheet.get("columns", []) if column.get("header")}
    require(set(mapping.values()) <= headers, "mapping_unknown_column", "ستون نگاشت‌شده در فایل وجود ندارد.")
    current = db.scalar(select(ImportInterpretation).where(ImportInterpretation.company_id == company_id, ImportInterpretation.file_id == file_id, ImportInterpretation.sheet_name == sheet_name).order_by(ImportInterpretation.version.desc()).limit(1))
    require(current is not None, "interpretation_required", "تفسیر شیت یافت نشد.", 409)
    output = {"family": current.family, "mapping": mapping, "confidence": {key: 1.0 for key in mapping}}
    clone = ImportInterpretation(company_id=company_id, file_id=file_id, sheet_name=sheet_name, version=current.version + 1, family=current.family, header_row=current.header_row, mapping_json=dict(mapping), field_confidence_json=output["confidence"], unit=current.unit, calendar=current.calendar, input_digest=current.input_digest, output_digest=sha256(json.dumps(output, ensure_ascii=False, sort_keys=True).encode()).hexdigest(), provenance="human", actor_id=user.id, state="proposed")
    db.add(clone)
    session.version += 1
    session.current_version += 1
    session.state = "mapping"
    db.flush()
    audit(db, company_id, user.id, "import.mapping_revised", clone.id, {"file_id": file_id, "sheet": sheet_name, "version": clone.version})
    return {"interpretation_id": clone.id, "version": clone.version, "family": clone.family, "mapping": clone.mapping_json, "output_digest": clone.output_digest, "session_version": session.version}


def commit_confirmed_import(db, company_id: str, user, session_id: str, confirmation_id: str) -> dict:
    session = db.scalar(select(ImportSession).where(ImportSession.company_id == company_id, ImportSession.id == session_id))
    require(session is not None, "not_found", "نشست ورود یافت نشد.", 404)
    confirmation = _latest_confirmation(db, company_id, session_id, confirmation_id)
    require(confirmation is not None, "confirmation_not_found", "تأیید پیش‌نمایش یافت نشد.", 404)
    require(session.state == "preview_confirmed", "commit_not_allowed", "این نشست آمادهٔ ثبت نیست.", 409)
    files = list(db.scalars(select(ImportFile).where(ImportFile.company_id == company_id, ImportFile.import_session_id == session_id)))
    committed = []
    evidence_count = 0
    session.state = "committing"
    for file in files:
        interpretation = db.scalar(select(ImportInterpretation).where(ImportInterpretation.company_id == company_id, ImportInterpretation.file_id == file.id).order_by(ImportInterpretation.version.desc()).limit(1))
        require(interpretation is not None and interpretation.family in SUPPORTED_COMMIT_FAMILIES, "unsupported_commit_family", "این خانواده هنوز برای ثبت تخصصی آماده نیست.", 409)
        validation = _latest_validation(db, company_id, interpretation.id, confirmation.validation_digest)
        for item in validation.row_errors_json.get("rows", []):
            payload = _domain_payload(interpretation.family, item["values"])
            if interpretation.family == "employees":
                record = add_employee(db, company_id, user, payload)
            elif interpretation.family == "dimensions":
                record = save_dimension(db, company_id, user, payload)
            else:
                record = add_counterparty(db, company_id, user, payload)
            committed.append({"family": interpretation.family, "record_id": record["id"], "source_row": item["source_row"]})
            db.add(ImportRowEvidence(company_id=company_id, import_file_id=file.id, confirmation_id=confirmation.id, sheet_name=interpretation.sheet_name, source_row_number=item["source_row"], raw_values_json={key: cell["raw"] for key, cell in item["cells"].items()}, normalized_values_json=item["values"], domain_type=interpretation.family, domain_record_id=record["id"]))
            evidence_count += 1
    session.state = "completed" if committed else "completed_limited"
    session.completed_at = datetime.now(timezone.utc)
    session.version += 1
    session.current_version += 1
    audit(db, company_id, user.id, "import.committed", session.id, {"confirmation_id": confirmation.id, "record_count": len(committed), "evidence_count": evidence_count})
    db.flush()
    return {"session_id": session.id, "state": session.state, "records": committed, "evidence_count": evidence_count}

"""Deterministic family classification and column mapping for template-free imports."""

from __future__ import annotations

import json
from hashlib import sha256

from sqlalchemy import select

from .errors import require
from .import_models import ImportInterpretation, ImportSession
from .import_profile_service import latest_profile
from .table_import_service import TABLE_IMPORT_TARGETS, TargetFieldDef, heuristic_column_mapping
from .workflow import audit


def _fields(family: str) -> tuple[TargetFieldDef, ...]:
    return TABLE_IMPORT_TARGETS.get(family, ())


def classify_sheet(profile: dict, target_hint: str | None = None) -> dict:
    """Classify from persisted profile evidence only; model confidence is not used here."""
    columns = profile.get("columns", [])
    aliases = {alias for column in columns for alias in column.get("alias_fields", [])}
    candidates = []
    for family, fields in TABLE_IMPORT_TARGETS.items():
        if target_hint and family != target_hint:
            continue
        required = [field for field in fields if field.required]
        matched = []
        for field in fields:
            field_aliases = {field.key, field.label, *field.aliases}
            if any(
                field.key in column.get("alias_fields", [])
                or column.get("header", "").strip().lower() in {str(a).strip().lower() for a in field_aliases}
                for column in columns
            ):
                matched.append(field.key)
        required_count = sum(key in matched for key in (field.key for field in required))
        score = (required_count / len(required) if required else 0.0) * 0.75
        score += (len(matched) / len(fields) if fields else 0.0) * 0.25
        if required_count == len(required) and required:
            score += 0.1
        candidates.append(
            {
                "family": family,
                "score": round(min(score, 1.0), 3),
                "matched_fields": matched,
                "required_fields": [field.key for field in required],
            }
        )
    candidates.sort(key=lambda item: (-item["score"], item["family"]))
    top = candidates[0] if candidates else None
    second = candidates[1] if len(candidates) > 1 else None
    decision = "unknown"
    if top and ((target_hint and top["score"] >= 0.45) or (top["score"] >= 0.98 and (not second or top["score"] - second["score"] >= 0.15))):
        decision = "rule_candidate"
    elif top and top["score"] >= 0.45:
        decision = "needs_question"
    return {
        "candidate_families": candidates[:8],
        "decision": decision,
        "selected_family": top["family"] if decision == "rule_candidate" else None,
        "evidence": {"profile_sheet": profile.get("sheet"), "alias_count": len(aliases)},
    }


def map_profile(profile: dict, family: str) -> dict:
    fields = _fields(family)
    require(bool(fields), "invalid_import_target", "نوع جدول مقصد معتبر نیست.")
    headers = [column.get("header", "") for column in profile.get("columns", []) if column.get("header")]
    mapping = heuristic_column_mapping(headers, fields)
    confidence: dict[str, float] = {}
    provenance: dict[str, str] = {}
    for field in fields:
        header = mapping.get(field.key)
        if not header:
            confidence[field.key] = 0.0
            provenance[field.key] = "unmapped"
            continue
        column = next((item for item in profile["columns"] if item.get("header") == header), {})
        if field.key in column.get("alias_fields", []):
            confidence[field.key] = 0.99
            provenance[field.key] = "alias_rule"
        else:
            confidence[field.key] = 0.78
            provenance[field.key] = "substring_rule"
    missing = [field.key for field in fields if field.required and field.key not in mapping]
    ambiguous = [field.key for field in fields if 0 < confidence[field.key] < 0.9]
    return {
        "family": family,
        "mapping": mapping,
        "field_confidence": confidence,
        "field_provenance": provenance,
        "missing_required": missing,
        "requires_review": bool(missing or ambiguous),
        "review_fields": sorted(set(missing + ambiguous)),
    }


def persist_interpretation(
    db,
    company_id: str,
    user,
    session: ImportSession,
    file_id: str,
    profile: dict,
    family: str,
    mapping: dict,
    confidence: dict,
    provenance: str = "rule",
) -> ImportInterpretation:
    require(session.company_id == company_id, "company_mismatch", "نشست ورود متعلق به شرکت دیگری است.", 403)
    input_digest = sha256(
        json.dumps({"profile": profile, "family": family}, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()
    output = {"family": family, "mapping": mapping, "confidence": confidence}
    date_calendars = {column.get("calendar") for column in profile.get("columns", []) if column.get("calendar") in {"jalali", "gregorian"}}
    detected_calendar = next(iter(date_calendars)) if len(date_calendars) == 1 else None
    output_digest = sha256(json.dumps(output, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    current = db.scalar(
        select(ImportInterpretation)
        .where(
            ImportInterpretation.company_id == company_id,
            ImportInterpretation.file_id == file_id,
            ImportInterpretation.sheet_name == profile["sheet"],
        )
        .order_by(ImportInterpretation.version.desc())
        .limit(1)
    )
    version = current.version + 1 if current else 1
    interpretation = ImportInterpretation(
        company_id=company_id,
        file_id=file_id,
        sheet_name=profile["sheet"],
        version=version,
        family=family,
        header_row=profile["header_row"],
        mapping_json=mapping,
        field_confidence_json=confidence,
        unit=None,
        calendar=detected_calendar,
        input_digest=input_digest,
        output_digest=output_digest,
        provenance=provenance,
        actor_id=user.id,
        state="needs_review" if any(value < 0.9 for value in confidence.values()) else "proposed",
    )
    db.add(interpretation)
    session.current_version += 1
    session.state = "mapping"
    db.flush()
    audit(
        db,
        company_id,
        user.id,
        "import.interpretation_created",
        interpretation.id,
        {"file_id": file_id, "sheet": profile["sheet"], "family": family, "version": version},
    )
    return interpretation


def classify_and_map_file(db, company_id: str, user, session_id: str, file_id: str, target_hint: str | None = None) -> dict:
    session = db.scalar(select(ImportSession).where(ImportSession.company_id == company_id, ImportSession.id == session_id))
    require(session is not None, "not_found", "نشست ورود یافت نشد.", 404)
    profile_record = latest_profile(db, company_id, file_id, session_id=session_id)
    results = []
    for profile in profile_record.profile_json.get("sheets", []):
        classification = classify_sheet(profile, target_hint)
        family = classification.get("selected_family") or target_hint
        mapping_result = map_profile(profile, family) if family else None
        interpretation = None
        if mapping_result and classification["decision"] == "rule_candidate":
            interpretation = persist_interpretation(
                db, company_id, user, session, file_id, profile, family,
                mapping_result["mapping"], mapping_result["field_confidence"], "rule"
            )
        results.append({"profile": profile, "classification": classification, "mapping": mapping_result, "interpretation_id": interpretation.id if interpretation else None})
    if any(item["classification"]["decision"] == "needs_question" for item in results):
        session.state = "waiting_for_question"
    return {"session_id": session.id, "file_id": file_id, "sheets": results}


def latest_file_interpretation(db, company_id: str, file_id: str) -> ImportInterpretation | None:
    return db.scalar(
        select(ImportInterpretation)
        .where(ImportInterpretation.company_id == company_id, ImportInterpretation.file_id == file_id)
        .order_by(ImportInterpretation.version.desc())
        .limit(1)
    )

"""Deterministic normalization, validation and persisted previews for template-free imports."""

from __future__ import annotations

import json
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

from sqlalchemy import select

from . import models as m
from .errors import DomainError, require
from .import_models import ImportFile, ImportInterpretation, ImportSession, ImportValidation
from .ingestion import DIGITS, money, normalized, parsed_date
from .table_import_service import TABLE_IMPORT_TARGETS
from .workflow import audit


@dataclass(frozen=True)
class CellValue:
    raw: str
    normalized: str | None
    value_type: str
    unit: str | None = None
    conversion: str | None = None


def normalize_text(value: Any) -> CellValue:
    raw = "" if value is None else str(value).strip()
    return CellValue(raw, normalized(raw) or None, "text")


def normalize_identifier(value: Any) -> CellValue:
    raw = "" if value is None else str(value).strip()
    clean = raw.translate(DIGITS)
    return CellValue(raw, clean or None, "identifier")


def normalize_amount(value: Any, unit: str | None) -> CellValue:
    raw = "" if value is None else str(value).strip()
    require(unit in ("IRR", "TOMAN"), "unit_required", "واحد مبلغ باید ریال یا تومان باشد.")
    result = money(raw, unit)
    return CellValue(raw, result, "amount", "IRR", "toman_to_irr_x10" if unit == "TOMAN" else None)


def normalize_date(value: Any, calendar: str | None) -> CellValue:
    raw = "" if value is None else str(value).strip()
    require(calendar in ("gregorian", "jalali"), "calendar_required", "تقویم تاریخ مشخص نیست.")
    return CellValue(raw, parsed_date(raw, calendar).isoformat(), "date", conversion=calendar)


def normalize_cell(value: Any, field_type: str, *, unit: str | None = None, calendar: str | None = None) -> CellValue:
    if field_type == "amount":
        return normalize_amount(value, unit)
    if field_type in {"identifier", "iranian_national_id", "iban"}:
        return normalize_identifier(value)
    if field_type == "date":
        return normalize_date(value, calendar)
    return normalize_text(value)


def validate_national_id(value: str) -> bool:
    code = value.translate(DIGITS).strip()
    if len(code) != 10 or not code.isdigit() or len(set(code)) == 1:
        return False
    check = sum(int(code[index]) * (10 - index) for index in range(9)) % 11
    return (check if check < 2 else 11 - check) == int(code[-1])


def validate_rows(headers: list[str], rows: list[tuple[int, dict[str, Any]]], mapping: dict[str, str], field_types: dict[str, str], *, unit: str | None = None, calendar: str | None = None, required: set[str] | None = None) -> dict:
    required = required or set()
    errors: list[dict] = []
    warnings: list[dict] = []
    normalized_rows: list[dict] = []
    seen_keys: set[tuple] = set()
    for number, row in rows:
        converted: dict[str, CellValue] = {}
        row_errors = []
        for field, source_header in mapping.items():
            value = row.get(source_header, "")
            if field in required and not str(value).strip():
                row_errors.append({"code": "required_value", "field": field})
                continue
            if not str(value).strip():
                converted[field] = normalize_text(value)
                continue
            try:
                converted[field] = normalize_cell(value, field_types.get(field, "text"), unit=unit, calendar=calendar)
                if field_types.get(field) == "iranian_national_id" and not validate_national_id(converted[field].normalized or ""):
                    row_errors.append({"code": "invalid_national_id", "field": field})
            except DomainError as exc:
                row_errors.append({"code": exc.code, "field": field})
        if row_errors:
            errors.append({"row": number, "issues": row_errors})
            continue
        normalized_row = {field: value.normalized for field, value in converted.items()}
        key = tuple(normalized_row.get(field) for field in sorted(required))
        if required and key in seen_keys:
            warnings.append({"row": number, "code": "duplicate_row"})
        seen_keys.add(key)
        normalized_rows.append({"source_row": number, "values": normalized_row, "cells": {field: value.__dict__ for field, value in converted.items()}})
    summary = {"row_count": len(rows), "valid_row_count": len(normalized_rows), "error_count": len(errors), "warning_count": len(warnings), "status": "error" if errors else "warning" if warnings else "valid"}
    digest = sha256(json.dumps({"summary": summary, "rows": normalized_rows}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return {"summary": summary, "errors": errors, "warnings": warnings, "rows": normalized_rows, "digest": digest}


def _field_types(family: str) -> dict[str, str]:
    types = {}
    for field in TABLE_IMPORT_TARGETS.get(family, ()):
        name = field.key.lower()
        types[field.key] = "amount" if any(token in name for token in ("amount", "salary", "price", "debit", "credit", "discount", "cost")) else "date" if "date" in name else "identifier" if any(token in name for token in ("code", "id", "number", "reference", "iban")) else "text"
    return types


def validate_interpretation(db, company_id: str, user, session_id: str, file_id: str, sheet_name: str | None = None) -> dict:
    session = db.scalar(select(ImportSession).where(ImportSession.company_id == company_id, ImportSession.id == session_id))
    require(session is not None, "not_found", "نشست ورود یافت نشد.", 404)
    source = db.scalar(select(ImportFile).where(ImportFile.company_id == company_id, ImportFile.id == file_id, ImportFile.import_session_id == session_id))
    require(source is not None, "not_found", "فایل ورود یافت نشد.", 404)
    conditions = [ImportInterpretation.company_id == company_id, ImportInterpretation.file_id == file_id]
    if sheet_name:
        conditions.append(ImportInterpretation.sheet_name == sheet_name)
    interpretation = db.scalar(select(ImportInterpretation).where(*conditions).order_by(ImportInterpretation.version.desc()).limit(1))
    require(interpretation is not None, "interpretation_required", "ابتدا تفسیر فایل را آماده کنید.", 409)
    rows = list(db.scalars(select(m.SourceRow).where(m.SourceRow.company_id == company_id, m.SourceRow.file_id == file_id, m.SourceRow.sheet == interpretation.sheet_name).order_by(m.SourceRow.row_number)))
    raw_rows = [(row.row_number, row.values) for row in rows]
    required = {field.key for field in TABLE_IMPORT_TARGETS.get(interpretation.family, ()) if field.required and field.key in interpretation.mapping_json}
    result = validate_rows(
        list(interpretation.mapping_json.values()),
        raw_rows,
        interpretation.mapping_json,
        _field_types(interpretation.family),
        unit=interpretation.unit,
        calendar=interpretation.calendar,
        required=required,
    )
    previous = db.scalar(select(ImportValidation).where(ImportValidation.company_id == company_id, ImportValidation.interpretation_id == interpretation.id).order_by(ImportValidation.version.desc()).limit(1))
    version = previous.version + 1 if previous else 1
    validation = ImportValidation(company_id=company_id, interpretation_id=interpretation.id, version=version, status=result["summary"]["status"], error_count=result["summary"]["error_count"], warning_count=result["summary"]["warning_count"], valid_row_count=result["summary"]["valid_row_count"], summary_json=result["summary"], row_errors_json={"errors": result["errors"], "warnings": result["warnings"], "rows": result["rows"]}, digest=result["digest"], control_version="deterministic-v1")
    db.add(validation)
    session.current_version += 1
    session.state = "preview_ready" if not result["errors"] else "waiting_for_confirmation"
    db.flush()
    audit(db, company_id, user.id, "import.validation_created", validation.id, {"interpretation_id": interpretation.id, "version": version, "status": validation.status})
    return {"validation_id": validation.id, "interpretation_id": interpretation.id, "version": version, "status": validation.status, "digest": validation.digest, "summary": result["summary"], "errors": result["errors"], "warnings": result["warnings"], "rows": result["rows"]}

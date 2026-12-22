"""Export an authorized, immutable interpretation of an imported workbook."""

# ruff: noqa: RUF001 - intentional Persian localization

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError
from didban.workbooks import service
from didban.workbooks.exports import ExportTable
from didban.workbooks.targets import TARGETS, Kind

_ERROR_LABELS = {
    "duplicate": "ردیف تکراری",
    "required": "مقدار الزامی است",
    "invalid_value": "مقدار نامعتبر است",
    "unbalanced_opening": "جمع مانده‌های بدهکار و بستانکار برابر نیست.",
    "text_required": "سلول باید متنی باشد",
    "unsupported_cell": "فرمول یا خطای اکسل",
    "too_long": "مقدار طولانی است",
    "conflict": "با داده‌های فعلی سازگار نیست",
    "forbidden": "دسترسی ندارید",
    "fiscal_period_closed": "سال مالی بسته است",
}


def preview_table(
    session: Session,
    access: CompanyAccess,
    kind: Kind,
    import_id: uuid.UUID,
    version: int | None,
) -> ExportTable:
    access.require(TARGETS[kind].module, "export")
    item = service.get(session, access, kind, import_id, version=version)
    if "rows" not in item.snapshot:
        raise ConflictError("workbook interpretation has no reviewed preview")
    rows = item.snapshot["rows"]
    labels = {field.key: field.label for field in item.fields}
    fields = tuple(
        field
        for field in item.fields
        if field.required
        or any(
            row["values"].get(field.key) is not None
            or any(issue["field"] == field.key for issue in row["errors"])
            for row in rows
        )
    )
    mapping = item.snapshot.get("mapping") or {}
    return ExportTable(
        ("ردیف", "وضعیت", *(field.label for field in fields)),
        (
            (
                row["row"],
                "\n".join(
                    " · ".join(
                        filter(
                            None,
                            (
                                labels.get(issue["field"]),
                                _ERROR_LABELS.get(issue["code"], "ردیف را بررسی کنید"),
                            ),
                        )
                    )
                    for issue in row["errors"]
                )
                or "آماده",
                *(row["values"].get(field.key) for field in fields),
            )
            for row in rows
        ),
        (
            ("نام فایل منبع", item.filename),
            ("شناسهٔ فایل منبع", item.id),
            ("اثر انگشت فایل منبع", item.sha256),
            ("نسخهٔ منبع", item.version),
            ("برگهٔ فایل منبع", mapping.get("sheet")),
            ("ردیف عنوان ستون‌ها", mapping.get("header_row")),
        ),
    )

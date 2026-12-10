"""Template-free import: secure raw-grid reading, header detection and versioned file profiles.

Original bytes are stored once (write-exclusive, 0600) and never modified. Profiles are
append-only versions; nothing here creates domain records or journals.
"""

import csv
import io
import re
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

import openpyxl
import xlrd
from defusedxml.common import DefusedXmlException
from sqlalchemy import func, select

from . import models as m
from .config import settings
from .errors import DomainError, require
from .import_models import TERMINAL_IMPORT_STATES, ImportFile, ImportFileProfile, ImportSession
from .ingestion import ALIASES, DIGITS, cell, inspect_xls, inspect_xlsx, normalized
from .security import require_payroll_access
from .workflow import audit

PARSER_VERSION = "grid-v1"
HEADER_SCAN_ROWS = 20
SAMPLE_ROWS = 5
SENSITIVE_FAMILIES = {"employees", "contracts", "payroll_runs", "payroll"}
MIME = {
    ".csv": "text/csv",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel",
}
_NUMBER = re.compile(r"^[+-]?[\d,٬]+(?:[.٫]\d+)?$")
_DATE = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})")


def read_grid(name: str, content: bytes) -> list[tuple[str, list[list[str]]]]:
    """Return raw cell text per sheet without assuming header position or uniqueness."""
    suffix = Path(name).suffix.lower()
    require(suffix in MIME, "unsupported_format", "فقط Excel و CSV مجاز است.", 415)
    require(
        0 < len(content) <= settings.max_file_bytes, "file_size_limit", "حداکثر حجم فایل ۲۰ مگابایت است.", 413
    )
    limit = settings.max_rows + HEADER_SCAN_ROWS

    def bounded(rows) -> list[list[str]]:
        grid = []
        for raw in rows:
            values = [cell(v) for v in raw]
            require(len(values) <= 200, "column_limit", "تعداد ستون‌ها بیش از حد مجاز است.", 413)
            grid.append(values)
            require(len(grid) <= limit, "row_limit", "حداکثر ۲۰ هزار ردیف در هر فایل مجاز است.", 413)
        while grid and not any(grid[-1]):
            grid.pop()
        return grid

    try:
        if suffix == ".csv":
            require(
                not content.startswith((b"MZ", b"PK", b"%PDF", b"\x7fELF")) and b"\0" not in content,
                "invalid_csv",
                "محتوای CSV معتبر نیست.",
                415,
            )
            try:
                data = content.decode("utf-8-sig")
            except UnicodeDecodeError:
                data = content.decode("cp1256")
            try:
                dialect = csv.Sniffer().sniff(data[:8192], delimiters=",;\t|")
            except csv.Error:
                dialect = csv.excel
            sheets = [("CSV", bounded(csv.reader(io.StringIO(data), dialect, strict=True)))]
        elif suffix == ".xlsx":
            with ZipFile(io.BytesIO(content)) as archive:
                parts = archive.infolist()
                require(
                    len(parts) <= 1000 and sum(p.file_size for p in parts) <= settings.max_unpacked_bytes,
                    "archive_limit",
                    "حجم بازشدهٔ Excel بیش از حد مجاز است.",
                    413,
                )
                inspect_xlsx(archive)
            book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=False, keep_links=False)
            try:
                require(len(book.worksheets) <= 30, "sheet_limit", "تعداد شیت‌ها بیش از حد مجاز است.", 413)
                sheets = [(ws.title, bounded(ws.iter_rows(values_only=True))) for ws in book.worksheets]
            finally:
                book.close()
        else:
            require(content[:8] == bytes.fromhex("D0CF11E0A1B11AE1"), "invalid_xls", "فایل XLS معتبر نیست.", 415)
            inspect_xls(content)
            book = xlrd.open_workbook(file_contents=content, on_demand=True)
            try:
                require(book.nsheets <= 30, "sheet_limit", "تعداد شیت‌ها بیش از حد مجاز است.", 413)
                sheets = [
                    (
                        sh.name,
                        bounded(
                            [
                                xlrd.xldate_as_datetime(sh.cell_value(r, c), book.datemode)
                                if sh.cell_type(r, c) == xlrd.XL_CELL_DATE
                                else sh.cell_value(r, c)
                                for c in range(sh.ncols)
                            ]
                            for r in range(sh.nrows)
                        ),
                    )
                    for sh in book.sheets()
                ]
            finally:
                book.release_resources()
    except DomainError:
        raise
    except (
        ValueError,
        KeyError,
        BadZipFile,
        csv.Error,
        UnicodeError,
        OSError,
        SyntaxError,
        DefusedXmlException,
        RuntimeError,
        NotImplementedError,
        xlrd.XLRDError,
    ) as exc:
        raise DomainError("invalid_file", "ساختار فایل معتبر نیست.", 415) from exc
    sheets = [(title, grid) for title, grid in sheets if any(any(row) for row in grid)]
    require(bool(sheets), "empty_file", "فایل داده ندارد.")
    return sheets


def _kind(value: str) -> str:
    text = value.translate(DIGITS).strip()
    if not text:
        return "empty"
    if _DATE.match(text):
        return "date"
    if _NUMBER.match(text):
        return "number"
    return "text"


def detect_header_row(grid: list[list[str]]) -> tuple[int, float]:
    """Pick the 1-based row most likely to hold headers; return (row, confidence 0..1)."""
    known = {normalized(alias) for aliases in ALIASES.values() for alias in aliases}
    best, best_score = 1, -1.0
    for index, row in enumerate(grid[:HEADER_SCAN_ROWS]):
        filled = [v for v in row if v.strip()]
        if len(filled) < 2:
            continue
        texts = sum(1 for v in filled if _kind(v) == "text")
        unique = len({normalized(v) for v in filled}) == len(filled)
        alias_hits = sum(1 for v in filled if normalized(v) in known)
        below = [r for r in grid[index + 1 : index + 6] if any(r)]
        data_like = sum(1 for r in below for v in r if _kind(v) in ("number", "date"))
        score = texts / len(filled) + (0.5 if unique else 0) + alias_hits * 0.4 + min(data_like, 10) * 0.05
        score += min(len(filled), 20) * 0.02
        if score > best_score:
            best, best_score = index + 1, score
    confidence = max(0.0, min(1.0, best_score / 2.5)) if best_score >= 0 else 0.0
    return best, round(confidence, 3)


def profile_sheet(title: str, grid: list[list[str]]) -> dict:
    header_row, confidence = detect_header_row(grid)
    raw_headers = grid[header_row - 1] if grid else []
    data = [row for row in grid[header_row:] if any(v.strip() for v in row)]
    width = max([len(raw_headers), *(len(r) for r in data)] or [0])
    columns = []
    seen: dict[str, int] = {}
    for index in range(width):
        header = raw_headers[index].strip() if index < len(raw_headers) else ""
        label = header or f"ستون {index + 1}"
        seen[label] = seen.get(label, 0) + 1
        key = label if seen[label] == 1 else f"{label} ({seen[label]})"
        values = [row[index] if index < len(row) else "" for row in data]
        kinds = {"empty": 0, "number": 0, "date": 0, "text": 0}
        years = set()
        for value in values:
            kind = _kind(value)
            kinds[kind] += 1
            if kind == "date":
                years.add(int(_DATE.match(value.translate(DIGITS).strip()).group(1)))
        filled = len(values) - kinds["empty"]
        calendar = (
            "gregorian"
            if years and all(1700 <= y <= 2300 for y in years)
            else "jalali"
            if years and all(1200 <= y <= 1600 for y in years)
            else "mixed"
            if years
            else None
        )
        alias_fields = sorted(field for field, aliases in ALIASES.items() if normalized(header) in aliases)
        columns.append(
            {
                "index": index,
                "key": key,
                "header": header,
                "blank_header": not header,
                "duplicate_header": seen[label] > 1,
                "filled": filled,
                "kinds": kinds,
                "dominant_kind": max(("number", "date", "text"), key=lambda k: kinds[k]) if filled else "empty",
                "calendar": calendar,
                "alias_fields": alias_fields,
                "distinct_sample": sorted({v for v in values if v})[:SAMPLE_ROWS],
            }
        )
    return {
        "sheet": title,
        "header_row": header_row,
        "header_confidence": confidence,
        "preamble": [r for r in grid[: header_row - 1] if any(r)][:5],
        "row_count": len(data),
        "first_data_row": header_row + 1,
        "column_count": width,
        "columns": columns,
        "sample_rows": data[:SAMPLE_ROWS],
        "needs_header_question": confidence < 0.5 or any(c["blank_header"] or c["duplicate_header"] for c in columns if c["filled"]),
    }


def create_import_session(db, company_id: str, user, entry_point: str, target_family: str) -> ImportSession:
    require(bool(entry_point) and len(entry_point) <= 60, "invalid_entry_point", "مسیر ورود معتبر نیست.")
    require(bool(target_family) and len(target_family) <= 60, "invalid_family", "نوع داده معتبر نیست.")
    session = ImportSession(
        company_id=company_id, actor_id=user.id, entry_point=entry_point, target_family=target_family
    )
    db.add(session)
    db.flush()
    audit(db, company_id, user.id, "import.session_created", session.id, {"entry_point": entry_point, "target_family": target_family})
    return session


def get_import_session(db, company_id: str, session_id: str) -> ImportSession:
    session = db.scalar(
        select(ImportSession).where(ImportSession.company_id == company_id, ImportSession.id == session_id)
    )
    require(session is not None, "not_found", "نشست ورود یافت نشد.", 404)
    return session


def import_session_access(db, company_id: str, user: m.User, session_id: str) -> ImportSession:
    session = get_import_session(db, company_id, session_id)
    require(session.actor_id == user.id, "not_found", "نشست ورود یافت نشد.", 404)
    if session.target_family in SENSITIVE_FAMILIES:
        require_payroll_access(db, company_id, user)
    return session


def add_import_file(db, company_id: str, user, session_id: str, name: str, content: bytes, scanned: str) -> ImportFile:
    session = get_import_session(db, company_id, session_id)
    require(session.state not in TERMINAL_IMPORT_STATES, "session_closed", "این نشست ورود بسته شده است.", 409)
    require(session.state in ("profiling", "classifying", "mapping"), "session_locked", "افزودن فایل در این مرحله ممکن نیست.", 409)
    count = db.scalar(
        select(func.count()).select_from(ImportFile).where(
            ImportFile.company_id == company_id, ImportFile.import_session_id == session_id
        )
    )
    require(count < settings.max_files, "file_limit", "حداکثر ۱۰ فایل در هر نشست مجاز است.", 413)
    checksum = sha256(content).hexdigest()
    duplicate = db.scalar(
        select(ImportFile).where(
            ImportFile.company_id == company_id,
            ImportFile.import_session_id == session_id,
            ImportFile.sha256 == checksum,
        )
    )
    require(duplicate is None, "duplicate_file", "این فایل قبلاً به همین نشست افزوده شده است.", 409)
    sheets = read_grid(name, content)
    profiles = [profile_sheet(title, grid) for title, grid in sheets]
    total = sum(p["row_count"] for p in profiles)
    require(total <= settings.max_rows, "row_limit", "حداکثر ۲۰ هزار ردیف در هر فایل مجاز است.", 413)
    key = str(uuid4())
    path = settings.storage / key
    with path.open("xb") as target:
        target.write(content)
    path.chmod(0o600)
    record = ImportFile(
        company_id=company_id,
        import_session_id=session_id,
        original_name=Path(name).name[:255],
        storage_key=key,
        sha256=checksum,
        mime_type=MIME[Path(name).suffix.lower()],
        size=len(content),
        row_count=total,
        sheet_count=len(profiles),
        state="profiled",
    )
    db.add(record)
    db.flush()
    db.add(
        ImportFileProfile(
            company_id=company_id,
            file_id=record.id,
            version=1,
            profile_json={"scan_status": scanned, "sheets": profiles},
            parser_version=PARSER_VERSION,
        )
    )
    # Keep raw source rows in the tenant-isolated source evidence chain for full-file validation.
    for title, grid in sheets:
        profile = next(item for item in profiles if item["sheet"] == title)
        headers = [column["header"] or f"ستون {index + 1}" for index, column in enumerate(profile["columns"])]
        for number, row in enumerate(grid[profile["header_row"] :], profile["first_data_row"]):
            if any(row):
                values = {header: row[index] if index < len(row) else "" for index, header in enumerate(headers)}
                db.add(m.SourceRow(company_id=company_id, file_id=record.id, sheet=title, row_number=number, values=values))
    session.current_version += 1
    session.state = "classifying"
    audit(
        db,
        company_id,
        user.id,
        "import.file_profiled",
        record.id,
        {"sha256": checksum, "rows": total, "sheets": len(profiles), "scan_status": scanned},
    )
    return record


def latest_profile(db, company_id: str, file_id: str, *, session_id: str | None = None) -> ImportFileProfile:
    query = select(ImportFileProfile).where(
        ImportFileProfile.company_id == company_id, ImportFileProfile.file_id == file_id
    )
    if session_id is not None:
        query = query.join(
            ImportFile,
            (ImportFile.company_id == ImportFileProfile.company_id) & (ImportFile.id == ImportFileProfile.file_id),
        ).where(ImportFile.import_session_id == session_id)
    profile = db.scalar(
        query.order_by(ImportFileProfile.version.desc()).limit(1)
    )
    require(profile is not None, "not_found", "پروفایل فایل یافت نشد.", 404)
    return profile

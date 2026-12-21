"""Bounded XLSX parsing and deterministic templates for specialized imports."""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
from xml.etree.ElementTree import ParseError
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.xml.constants import CONTYPES_NS, XLSX

from didban.errors import InvalidInputError

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2_000
MAX_COLUMNS = 64
MAX_CELL_LENGTH = 2_000
MAX_HEADER_ROWS = 15
_MIN_XLSX_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
_EXCEL_SAFE_NUMBER_LIMIT = 10**15
_MAX_ZIP_MEMBERS = 160
_MAX_XML_BYTES = 24 * 1024 * 1024
_MAX_MANIFEST_BYTES = 256 * 1024
_MAX_SHEETS = 12
_BOOL_VALUE = {False: "false", True: "true"}


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    required: bool = True
    cell_type: str = "text"
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Mapping:
    sheet: str
    columns: dict[str, int]
    header_row: int = 1


@dataclass(frozen=True)
class Sheet:
    name: str
    headers: list[str]
    header_rows: list[list[str]]


@dataclass(frozen=True)
class RowError:
    field: str | None
    code: str


@dataclass(frozen=True)
class Row:
    row: int
    values: dict[str, str | None]
    errors: list[RowError]
    duplicate: bool = False


def template(fields: tuple[Field, ...]) -> bytes:
    book = Workbook(write_only=True)
    sheet = book.create_sheet("Import")
    sheet.sheet_view.rightToLeft = True
    sheet.freeze_panes = "A2"
    for column in range(1, len(fields) + 1):
        dim = sheet.column_dimensions[get_column_letter(column)]
        dim.width = 24
        dim.number_format = "@"
    headers = [WriteOnlyCell(sheet, value=field.key) for field in fields]
    for cell in headers:
        cell.number_format = "@"
    sheet.append(headers)
    help_sheet = book.create_sheet("راهنما")
    help_sheet.sheet_view.rightToLeft = True
    help_sheet.append(("ستون", "عنوان", "الزامی", "قالب"))
    formats = {
        "text": "متن",
        "amount": "عدد دقیق به‌صورت متن",
        "date": "YYYY-MM-DD",
        "boolean": "true / false",
    }
    for field in fields:
        help_sheet.append(
            (field.key, field.label, "بله" if field.required else "خیر", formats[field.cell_type])
        )
    content = BytesIO()
    book.save(content)
    normalized = BytesIO()
    with ZipFile(content) as original, ZipFile(normalized, "w", ZIP_DEFLATED) as result:
        for name in sorted(original.namelist()):
            value = original.read(name)
            if name == "docProps/core.xml":
                value = re.sub(
                    rb"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", b"2000-01-01T00:00:00Z", value
                )
            part = ZipInfo(name, _MIN_XLSX_TIMESTAMP)
            part.compress_type = ZIP_DEFLATED
            result.writestr(part, value)
    return normalized.getvalue()


def _check_archive(content: bytes) -> None:
    if not content or len(content) > MAX_FILE_BYTES:
        raise InvalidInputError("workbook size is outside the supported range", field_name="file")
    with ZipFile(BytesIO(content)) as archive:
        members = archive.infolist()
        names = {member.filename for member in members}
        if (
            len(members) > _MAX_ZIP_MEMBERS
            or len(members) != len(names)
            or sum(member.file_size for member in members) > _MAX_XML_BYTES
        ):
            raise InvalidInputError(
                "workbook archive exceeds its supported limits", field_name="file"
            )
        if not {"[Content_Types].xml", "xl/workbook.xml"} <= names:
            raise InvalidInputError("select an XLSX workbook", field_name="file")
        manifest_name = "[Content_Types].xml"
        if archive.getinfo(manifest_name).file_size > _MAX_MANIFEST_BYTES:
            raise InvalidInputError("workbook manifest is too large", field_name="file")
        manifest_data = archive.read(manifest_name)
        if b"macroenabled" in manifest_data.lower() or any(
            name.lower().startswith(("xl/externallinks/", "xl/vbaproject")) for name in names
        ):
            raise InvalidInputError("external links or macros are unsupported", field_name="file")
        manifest = fromstring(manifest_data)
        if not any(
            item.get("PartName") == "/xl/workbook.xml" and item.get("ContentType") == XLSX
            for item in manifest.findall(f"{{{CONTYPES_NS}}}Override")
        ):
            raise InvalidInputError("select an XLSX workbook", field_name="file")


def validate_container(content: bytes) -> None:
    """Reject unsupported containers before writing specialized evidence to private storage."""
    try:
        _check_archive(content)
    except (BadZipFile, DefusedXmlException, KeyError, OSError, ParseError, RuntimeError) as exc:
        raise InvalidInputError("select a valid XLSX workbook", field_name="file") from exc


@contextmanager
def open_workbook(content: bytes) -> Iterator[Workbook]:
    try:
        validate_container(content)
        book = load_workbook(BytesIO(content), read_only=True, keep_links=False, data_only=False)
        try:
            if not book.worksheets or len(book.worksheets) > _MAX_SHEETS:
                raise InvalidInputError("workbook contains an unsupported number of sheets")
            yield book
        finally:
            book.close()
    except (
        BadZipFile,
        DefusedXmlException,
        IndexError,
        InvalidFileException,
        KeyError,
        OSError,
        ParseError,
        RuntimeError,
        TypeError,
        ValueError,
    ) as exc:
        raise InvalidInputError("select a valid XLSX workbook", field_name="file") from exc


def _label(value: object) -> str:
    return str(value).strip()[:200] if value is not None else ""


def describe(book: Workbook) -> list[Sheet]:
    sheets: list[Sheet] = []
    for sheet in book.worksheets:
        # Workbook dimensions are advisory and may omit rows saved by an external producer.
        sheet.reset_dimensions()
        header_rows = []
        for cells in sheet.iter_rows(
            max_row=MAX_HEADER_ROWS, max_col=MAX_COLUMNS, values_only=True
        ):
            row = [_label(value) for value in cells]
            while row and not row[-1]:
                row.pop()
            header_rows.append(row)
        while header_rows and not header_rows[-1]:
            header_rows.pop()
        sheets.append(Sheet(sheet.title, header_rows[0] if header_rows else [], header_rows))
    return sheets


def _normalize(value: str) -> str:
    return re.sub(r"[\s_\-\u200c]+", "", value.strip().casefold()).translate(
        str.maketrans("يك", "یک")
    )


def _match_columns(headers: list[str], fields: tuple[Field, ...]) -> dict[str, int]:
    normalized = [_normalize(value) for value in headers]
    columns: dict[str, int] = {}
    for field in fields:
        names = {_normalize(name) for name in (field.key, field.label, *field.aliases)}
        matches = [column for column, header in enumerate(normalized, 1) if header in names]
        if len(matches) == 1:
            columns[field.key] = matches[0]
    return columns


def propose(sheets: list[Sheet], fields: tuple[Field, ...]) -> Mapping | None:
    suggestions: list[Mapping] = []
    mandatory = {field.key for field in fields if field.required}
    for sheet in sheets:
        for index, headers in enumerate(sheet.header_rows, 1):
            columns = _match_columns(headers, fields)
            if mandatory <= columns.keys() and len(set(columns.values())) == len(columns):
                suggestions.append(Mapping(sheet.name, columns, index))
    if not suggestions:
        return None
    suggestions.sort(key=lambda item: len(item.columns), reverse=True)
    if len(suggestions) > 1 and len(suggestions[0].columns) == len(suggestions[1].columns):
        return None
    return suggestions[0]


def standard_mapping(sheets: list[Sheet], fields: tuple[Field, ...]) -> Mapping:
    expected = [field.key for field in fields]
    sheet = next((sheet for sheet in sheets if sheet.name == "Import"), None)
    legacy_fields = ("parent_warehouse_code", "is_service")
    if sheet is not None and any(key in expected for key in legacy_fields):
        previous = [key for key in expected if key not in legacy_fields]
        if sheet.headers == previous:
            return Mapping(sheet.name, {key: column for column, key in enumerate(previous, 1)})
    if sheet is None or sheet.headers != expected:
        raise InvalidInputError(
            "workbook headers do not match the standard template", field_name="file"
        )
    return Mapping(sheet.name, {key: column for column, key in enumerate(expected, 1)})


def _cell(value: object, style: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        if len(value) > MAX_CELL_LENGTH:
            raise ValueError("too_long")
        return value.strip() or None
    if isinstance(value, bool) and style == "boolean":
        return _BOOL_VALUE[value]
    if isinstance(value, datetime) and style == "date" and value.time() == datetime.min.time():
        return value.date().isoformat()
    if isinstance(value, date) and not isinstance(value, datetime) and style == "date":
        return value.isoformat()
    if style == "amount" and type(value) is int and abs(value) < _EXCEL_SAFE_NUMBER_LIMIT:
        return str(value)
    if style == "amount" and isinstance(value, float) and not math.isfinite(value):
        raise ValueError("invalid_amount")
    raise ValueError("text_required")


def validate_mapping(mapping: Mapping, fields: tuple[Field, ...], sheets: list[Sheet]) -> None:
    fields_by_key = {field.key: field for field in fields}
    if {field.key for field in fields if field.required} - mapping.columns.keys():
        raise InvalidInputError("map all required fields", field_name="columns")
    if mapping.columns.keys() - fields_by_key.keys():
        raise InvalidInputError("unknown target field", field_name="columns")
    if len(set(mapping.columns.values())) != len(mapping.columns):
        raise InvalidInputError("each column can only be mapped once", field_name="columns")
    sheet = next((sheet for sheet in sheets if sheet.name == mapping.sheet), None)
    if sheet is None:
        raise InvalidInputError("mapped sheet does not exist", field_name="sheet")
    if not 1 <= mapping.header_row <= len(sheet.header_rows):
        raise InvalidInputError("the header row is outside the preview", field_name="header_row")
    headers = sheet.header_rows[mapping.header_row - 1]
    if not all(
        1 <= column <= MAX_COLUMNS and column <= len(headers) for column in mapping.columns.values()
    ):
        raise InvalidInputError("mapped column is outside the header row", field_name="columns")


def _read_row(cells: tuple, fields: tuple[Field, ...], mapping: Mapping, number: int) -> Row:
    values: dict[str, str | None] = {}
    errors: list[RowError] = []
    for field in fields:
        column = mapping.columns.get(field.key)
        cell = cells[column - 1] if column is not None else None
        try:
            if cell is not None and cell.data_type in {"f", "e"}:
                raise ValueError("unsupported_cell")
            value = _cell(cell.value, field.cell_type) if cell is not None else None
            if value is None and field.required:
                raise ValueError("required")
            values[field.key] = value
        except ValueError as exc:
            values[field.key] = None
            errors.append(RowError(field.key, str(exc)))
    return Row(number, values, errors)


def read_rows(book: Workbook, fields: tuple[Field, ...], mapping: Mapping) -> list[Row]:
    sheet = book[mapping.sheet]
    sheet.reset_dimensions()
    rows = []
    first = mapping.header_row + 1
    for number, cells in enumerate(
        sheet.iter_rows(min_row=first, max_col=max(mapping.columns.values())), first
    ):
        if number - first >= MAX_ROWS:
            raise InvalidInputError(
                "workbook exceeds the supported number of rows", field_name="file"
            )
        if any(cells[column - 1].value is not None for column in mapping.columns.values()):
            rows.append(_read_row(cells, fields, mapping, number))
    if not rows:
        raise InvalidInputError("workbook contains no data rows", field_name="file")
    return rows

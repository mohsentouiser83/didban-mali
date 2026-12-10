"""Binary dBase III (.DBF) writer for Tamin Ejtemaei (SSO) and standardized Iranian payroll tax exports."""

from __future__ import annotations

import io
import struct
import zipfile
from datetime import date
from decimal import Decimal
from typing import Any


def _sanitize_dbf_text(value: Any) -> str:
    """Remove characters disallowed by Tamin Ejtemaei SAMT DBF validator."""
    text = str(value or "").strip()
    for ch in ("&", "'", "<", ">", "\r", "\n", "\t"):
        text = text.replace(ch, " ")
    return " ".join(text.split())


def build_dbf_bytes(
    fields: list[tuple[str, str, int, int]],
    records: list[dict[str, Any]],
    encoding: str = "utf-8",
) -> bytes:
    """Build a standard dBase III (.DBF) binary file in memory.

    Args:
        fields: List of (name <= 10 chars, type 'C' or 'N', length, decimal_count).
        records: List of dicts keyed by field name.
        encoding: Text encoding for character fields (utf-8 for SAMT Unicode mode).
    """
    num_records = len(records)
    num_fields = len(fields)
    header_len = 32 + num_fields * 32 + 1
    record_len = 1 + sum(length for _, _, length, _ in fields)

    today = date.today()
    header = bytearray(32)
    header[0] = 0x03  # dBase III without memo
    header[1] = today.year % 100
    header[2] = today.month
    header[3] = today.day
    struct.pack_into("<I", header, 4, num_records)
    struct.pack_into("<HH", header, 8, header_len, record_len)

    field_defs = bytearray()
    for name, ftype, length, decimals in fields:
        desc = bytearray(32)
        name_bytes = name.encode("ascii")[:10]
        desc[0 : len(name_bytes)] = name_bytes
        desc[11] = ord(ftype)
        desc[16] = length
        desc[17] = decimals
        field_defs.extend(desc)

    out = io.BytesIO()
    out.write(header)
    out.write(field_defs)
    out.write(b"\r")  # Header terminator

    for rec in records:
        out.write(b" ")  # Active (not deleted) record marker
        for name, ftype, length, decimals in fields:
            val = rec.get(name)
            if ftype == "N":
                if val is None or val == "":
                    num_str = "0"
                else:
                    d_val = Decimal(str(val))
                    num_str = f"{d_val:.{decimals}f}" if decimals > 0 else str(int(d_val))
                raw = num_str.encode("ascii", errors="replace")[:length].rjust(length, b" ")
                out.write(raw)
            else:
                text = _sanitize_dbf_text(val)
                encoded = text.encode(encoding, errors="replace")
                if len(encoded) > length:
                    # Truncate cleanly on UTF-8 character boundaries
                    encoded = encoded[:length]
                    while encoded and (encoded[-1] & 0xC0) == 0x80:
                        encoded = encoded[:-1]
                    if encoded and (encoded[-1] & 0x80):
                        # Drop potentially incomplete multi-byte lead byte
                        while encoded and (encoded[-1] & 0xC0) == 0xC0:
                            encoded = encoded[:-1]
                out.write(encoded.ljust(length, b" "))

    out.write(b"\x1a")  # EOF marker
    return out.getvalue()


DSKKAR_FIELDS: list[tuple[str, str, int, int]] = [
    ("DSK_ID", "C", 10, 0),
    ("DSK_NAME", "C", 30, 0),
    ("DSK_FARM", "C", 30, 0),
    ("DSK_ADRS", "C", 50, 0),
    ("DSK_KIND", "N", 1, 0),
    ("DSK_YY", "N", 2, 0),
    ("DSK_MM", "N", 2, 0),
    ("DSK_LISTNO", "C", 12, 0),
    ("DSK_DISC", "C", 100, 0),
    ("DSK_NUM", "N", 6, 0),
    ("DSK_TDD", "N", 6, 0),
    ("DSK_TROOZ", "N", 12, 0),
    ("DSK_TMAH", "N", 12, 0),
    ("DSK_TMAZ", "N", 12, 0),
    ("DSK_TMASH", "N", 12, 0),
    ("DSK_TTOTL", "N", 12, 0),
    ("DSK_TBIME", "N", 12, 0),
    ("DSK_TKOSO", "N", 12, 0),
    ("DSK_BIC", "N", 12, 0),
    ("DSK_RATE", "N", 5, 0),
    ("DSK_PRATE", "N", 5, 0),
    ("DSK_BIMH", "N", 12, 0),
    ("MON_PYM", "C", 3, 0),
    ("DSK_INC", "N", 12, 0),
    ("DSK_SPOUSE", "N", 12, 0),
]

DSKWOR_FIELDS: list[tuple[str, str, int, int]] = [
    ("DSW_ID", "C", 10, 0),
    ("DSW_YY", "N", 2, 0),
    ("DSW_MM", "N", 2, 0),
    ("DSW_LISTNO", "C", 12, 0),
    ("DSW_REW", "C", 10, 0),
    ("DSW_FNAME", "C", 20, 0),
    ("DSW_LNAME", "C", 30, 0),
    ("DSW_DAD", "C", 15, 0),
    ("DSW_IDNO", "C", 10, 0),
    ("DSW_IDPLC", "C", 15, 0),
    ("DSW_BDATE", "C", 8, 0),
    ("DSW_SEX", "C", 4, 0),
    ("DSW_NAT", "C", 20, 0),
    ("DSW_OCP", "C", 30, 0),
    ("DSW_IDD", "N", 2, 0),
    ("DSW_ROOZ", "N", 12, 0),
    ("DSW_MAH", "N", 12, 0),
    ("DSW_MAZ", "N", 12, 0),
    ("DSW_MASH", "N", 12, 0),
    ("DSW_TOTL", "N", 12, 0),
    ("DSW_BIME", "N", 12, 0),
    ("DSW_KOSO", "N", 12, 0),
    ("DSW_BIC", "N", 12, 0),
    ("DSW_BIMH", "N", 12, 0),
    ("DSW_KIND", "N", 1, 0),
    ("DSW_PERNO", "C", 10, 0),
    ("DSW_JOB", "C", 7, 0),
    ("PER_NATCOD", "C", 10, 0),
    ("DSW_INC", "N", 12, 0),
    ("DSW_SPOUSE", "N", 12, 0),
]


def build_tamin_dbf_zip(
    kar_record: dict[str, Any],
    wor_records: list[dict[str, Any]],
) -> bytes:
    """Package DSKKAR00.DBF and DSKWOR00.DBF into a ZIP archive for Tamin Ejtemaei."""
    kar_bytes = build_dbf_bytes(DSKKAR_FIELDS, [kar_record])
    wor_bytes = build_dbf_bytes(DSKWOR_FIELDS, wor_records)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("DSKKAR00.DBF", kar_bytes)
        zf.writestr("DSKWOR00.DBF", wor_bytes)
    return buf.getvalue()


def build_tax_zip(wk_content: str, wp_content: str, csv_content: str) -> bytes:
    """Package standardized Iranian payroll tax files (WK summary, WP detail, CSV) into a ZIP."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("WK.TXT", wk_content.encode("utf-8-sig"))
        zf.writestr("WP.TXT", wp_content.encode("utf-8-sig"))
        zf.writestr("TAX_PAYROLL.CSV", csv_content.encode("utf-8-sig"))
    return buf.getvalue()

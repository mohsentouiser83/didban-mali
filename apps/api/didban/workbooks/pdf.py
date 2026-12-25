"""Paginated Persian table exports using only the project's IRANYekanX weights."""

# ruff: noqa: RUF001 - intentional Persian localization and decimal separators

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from html import escape
from io import BytesIO
from pathlib import Path
from unicodedata import category

from fontTools.ttLib import TTFont

from didban.errors import InvalidInputError
from didban.workbooks.exports import ExportTable

MEDIA_TYPE = "application/pdf"
_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_NUMERIC_TEXT = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
_PORTRAIT_MAX_COLUMNS = 5
_COMPACT_FOOTER_LENGTH = 250
_FONT_NAMES = {400: "Regular", 500: "Medium", 600: "DemiBold", 700: "Bold", 800: "ExtraBold"}
_TITLES: dict[str, str] = {
    "chart": "سرفصل حساب‌ها",
    "account-roles": "نقش‌های عملیاتی حساب‌ها",
    "counterparties": "طرف‌های حساب",
    "items": "کالا‌ها",
    "warehouses": "انبار‌ها",
    "bank-accounts": "حساب‌های بانکی",
    "cashboxes": "صندوق‌ها",
    "dimensions": "ابعاد تحلیلی",
    "employees": "پرسنل",
    "trial-balance": "تراز آزمایشی",
    "journal-ledger": "دفتر و گردش حساب",
    "journals": "اسناد حسابداری",
    "dimension-balances": "گردش ابعاد تحلیلی",
}
_AMOUNTS = frozenset(
    {
        "مبلغ",
        "مقدار مبنا",
        "مقدار جاری",
        "درآمد مبنا",
        "درآمد جاری",
        "بهای مبنا",
        "بهای جاری",
        "تغییر سود تحویل",
        "درآمد خالص فروش",
        "بهای خالص فروش",
        "سود ناخالص",
        "سود ناخالص دفتر",
        "سود ناخالص تخصیص‌یافته",
        "ماندهٔ تخصیص‌نیافتهٔ دفتر",
        "ماندهٔ مطالبات",
        "مبلغ قول پرداخت",
        "مطالبات گذشته از سررسید",
        "مطالبات بدون سررسید",
        "سود ناخالص دفتر در دورهٔ مبنا",
        "سود ناخالص دفتر در دورهٔ جاری",
        "تغییر سود ناخالص دفتر",
        "اثر تخفیف ثبت‌شده",
        "اثر برگشت فروش",
        "اثر تعدیل بعدی بهای خرید",
        "سایر تغییرات دفتر",
        "اثر قیمت",
        "اثر حجم",
        "اثر ترکیب فروش",
        "اثر بهای واحد",
        "اثر تحویل فقط در یک دوره",
        "ارزش",
        "ارزش ناخالص",
        "ارزش ناخالص موجودی کم‌گردش",
        "ماندهٔ ارزش",
        "مقدار موجودی",
        "رزرو‌شده",
        "موجودی قابل فروش",
        "مقدار",
        "مقدار فروش در بازه",
        "ماندهٔ مقدار",
        "مبلغ ریال",
        "مزد پایه",
        "بها",
        "مبلغ خالص",
        "مبلغ تسویهٔ تطبیق",
        "مبلغ رفع تعهد",
        "مبلغ تطبیق‌شده",
        "مبلغ باقی‌مانده",
        "مبلغ تسویه",
        "مبلغ اصلاح‌شده",
        "مبلغ ارزی",
        "ماندهٔ ارزی",
        "نرخ دفتری ارز به ریال",
        "ابتدای بازه",
        "تغییر در بازه",
        "پایان بازه",
        "درآمد",
        "بهای اولیه با علامت کاهنده",
        "حاشیهٔ سود اولیه",
        "دفتر دارایی",
        "اختلاف",
        "دفتر کل",
        "جمع بدهکار",
        "جمع بستانکار",
        "بدهکار",
        "بستانکار",
        "افتتاحیهٔ بدهکار",
        "افتتاحیهٔ بستانکار",
        "گردش بدهکار",
        "گردش بستانکار",
        "ماندهٔ بدهکار",
        "ماندهٔ بستانکار",
    }
)
_TECHNICAL = frozenset(
    {
        "کد",
        "کد حساب",
        "ایمیل",
        "شمارهٔ سند",
        "شمارهٔ پیش‌نویس",
        "اثر انگشت نسخه",
        "اثر انگشت فایل منبع",
        "ارز",
        "نقش عملیاتی",
        "نسخهٔ سیاست",
    }
)

_STYLES = """
@counter-style fa {
  system: numeric;
  symbols: "۰" "۱" "۲" "۳" "۴" "۵" "۶" "۷" "۸" "۹";
}
@page {
  margin: 20mm;
  font: 400 8pt IRANYekanX;
  color: #53636b;
  @top-right { content: string(company); direction: rtl; }
  @top-left { content: string(table-title); direction: rtl; }
  @bottom-center { content: 'صفحه ' counter(page, fa) ' از ' counter(pages, fa); direction: rtl; }
}
html { direction: rtl; }
body { margin: 0; color: #16323c; font: 400 8.6pt/1.6 IRANYekanX; }
h1 { margin: 0 0 2mm; font-size: 19pt; font-weight: 800; string-set: table-title content(); }
.letterhead { display: flex; align-items: flex-start; gap: 4mm; margin-bottom: 4mm; }
.letterhead img { width: 22mm; height: 14mm; object-fit: contain; }
.letterhead .company { margin: 0; font-size: 11pt; }
.letterhead p { margin: 0; overflow-wrap: anywhere; }
.pdf-footer { position: running(pdf-footer); text-align: center; direction: rtl;
  font: 400 8pt/1.2 IRANYekanX; overflow-wrap: anywhere; }
.pdf-footer.long { font-size: 6.5pt; line-height: 1.02; }
.company { margin: 0 0 4mm; color: #4a606b; font-weight: 500; string-set: company content(); }
h2 { margin: 4mm 0 1.5mm; font-size: 11pt; font-weight: 700; break-after: avoid; }
table { width: 100%; table-layout: fixed; border-collapse: collapse; }
thead { display: table-header-group; }
tr { break-inside: avoid; }
th, td {
  border: .2mm solid #d5e0e5;
  padding: 1.1mm 1.25mm;
  text-align: right;
  vertical-align: top;
  overflow-wrap: anywhere;
}
th { background: #e8f0f3; font-weight: 700; }
td { white-space: pre-wrap; }
tbody tr:nth-child(even) td { background: #f5f8f9; }
.ltr { direction: ltr; text-align: right; }
.grouped { overflow-wrap: normal; }
.basis { margin-bottom: 4mm; }
.basis th { width: 31%; }
.later-panel { break-before: page; }
.empty { padding: 4mm; border: .2mm solid #d5e0e5; }
"""


_FOOTER_STYLE = """
@page {
  @bottom-center { content: element(pdf-footer); width: 80%; }
  @bottom-left {
    content: 'صفحه ' counter(page, fa) ' از ' counter(pages, fa);
    direction: rtl;
  }
}
"""


class PdfUnavailableError(RuntimeError):
    """The renderer or a required licensed font cannot be loaded."""


@dataclass(frozen=True)
class Letterhead:
    name: str
    address: str | None
    phone: str | None
    national_id: str | None
    economic_code: str | None
    footer: str | None
    logo: tuple[bytes, str] | None = None


@dataclass(frozen=True)
class _Font:
    data: bytes
    codepoints: frozenset[int]


@dataclass(frozen=True)
class _Panel:
    columns: tuple[int, ...]
    widths: tuple[int, ...]
    title: str = ""


_PANELS: dict[str, tuple[_Panel, ...]] = {
    "margin-variance": (
        _Panel(tuple(range(11)), (13, 14, 6, 9, 8, 8, 8, 8, 8, 8, 10), "تحویل‌های دو دوره"),
        _Panel(
            (0, 1, 2, 10, 11, 12, 13, 14, 15),
            (16, 16, 7, 11, 10, 10, 10, 10, 10),
            "اثر‌ها به واحد مبلغ گزارش",
        ),
        _Panel(
            (0, 1, 2, 16, 17, 18, 19, 20),
            (17, 16, 7, 12, 12, 12, 12, 12),
            "مقادیر دقیق پیش از گرد کردن",
        ),
    ),
    "journal-ledger": (
        _Panel((0, 1, 2, 4, 5, 6, 7, 8, 9), (12, 10, 7, 5, 7, 14, 9, 15, 21), "گردش ثبت‌شده"),
        _Panel((0, 4, 3, 10, 11, 12, 13, 14), (12, 4, 14, 14, 14, 14, 14, 14), "تفصیلی‌ها و ابعاد"),
        _Panel((0, 4, 15, 16, 17, 18, 19), (12, 4, 17, 17, 17, 17, 16), "شناسه‌ها و منابع"),
    ),
    "trial-balance": (
        _Panel((0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (6, 13, 7, 5, 12, 12, 11, 11, 12, 11)),
        _Panel((0, 1, 10), (16, 41, 43), "شناسهٔ حساب‌ها"),
    ),
    "standard-report": (
        _Panel(tuple(range(8)), (15, 19, 12, 12, 12, 11, 10, 9), "اقلام گزارش"),
        _Panel((0, 1, 5, 8, 9, 10, 11, 12), (11, 13, 9, 15, 15, 7, 15, 15), "شناسه‌ها و منابع"),
    ),
    "inventory-cardex": (
        _Panel((0, 1, 2, 3, 4, 5, 6, 15), (10, 13, 7, 9, 13, 11, 13, 24), "گردش موجودی"),
        _Panel(
            (15, 7, 8, 9, 10, 11, 12, 13, 14), (13, 13, 13, 11, 10, 8, 11, 11, 10), "منابع گردش"
        ),
    ),
    "bank-lines": (
        _Panel((0, 1, 2, 3, 4, 5, 6, 9), (10, 12, 17, 7, 13, 12, 12, 17)),
        _Panel((9, 7, 8, 10, 11, 12), (21, 21, 20, 20, 9, 9), "شناسه‌ها و منبع"),
    ),
    "stock-watch": (
        _Panel((0, 1, 2, 3, 4, 5), (21, 21, 19, 19, 10, 10), "موقعیت موجودی"),
        _Panel(
            (0, 1, 2, 3, 4, 6, 7, 8, 9, 10, 11),
            (13, 13, 12, 12, 9, 7, 7, 7, 8, 8, 4),
            "گردش و انقضا",
        ),
    ),
    "payroll-agreements": (
        _Panel(tuple(range(9)), (6, 14, 11, 11, 11, 13, 12, 8, 14), "شرایط مالی قرارداد"),
        _Panel((0, 9, 10, 11), (7, 34, 34, 25), "شرایط کار و مدرک"),
        _Panel((0, 12, 13, 14), (8, 34, 34, 24), "شعبه و ثبت قرارداد"),
    ),
    "check-register": (
        _Panel(tuple(range(7)), (21, 17, 7, 11, 11, 12, 21), "خلاصهٔ چک‌ها"),
        _Panel((0, 7, 8, 9, 10, 11), (19, 18, 19, 18, 8, 18), "طرف حساب و دسته‌چک"),
        _Panel((0, 12, 13, 14, 15, 16), (18, 15, 15, 15, 20, 17), "گردش و مدرک چک"),
    ),
    "settlement-open-items": (
        _Panel(tuple(range(9)), (15, 13, 11, 8, 8, 12, 11, 11, 11), "ماندهٔ صورت‌حساب"),
        _Panel(
            (0, 9, 10, 11, 12, 13, 14, 15, 16),
            (15, 6, 9, 5, 10, 10, 12, 17, 16),
            "سررسید، ارز و شناسه‌ها",
        ),
    ),
    "chart": (_Panel(tuple(range(10)), (7, 15, 8, 8, 10, 8, 10, 8, 6, 20)),),
    "journals": (
        _Panel((0, 1, 2, 3, 4, 5, 6, 8), (13, 11, 8, 6, 8, 15, 15, 24)),
        _Panel((0, 7, 9, 10, 11, 12, 13, 14), (9, 15, 5, 6, 20, 15, 15, 15), "نسخه‌ها و منابع"),
    ),
}


@lru_cache(maxsize=1)
def _fonts() -> dict[int, _Font]:
    app = Path(__file__).resolve().parents[2]
    packaged = app / "fonts" / "iranyekanx"
    directory = packaged if packaged.is_dir() else app.parent / "web/app/fonts/iranyekanx"
    fonts = {}
    for weight, name in _FONT_NAMES.items():
        path = directory / f"IRANYekanX-{name}.woff2"
        if not path.is_file():
            raise PdfUnavailableError("IRANYekanX fonts for PDF are unavailable")
        with TTFont(path) as font:
            codepoints = frozenset(font.getBestCmap())
            font.flavor = None
            buffer = BytesIO()
            font.save(buffer)
            fonts[weight] = _Font(buffer.getvalue(), codepoints)
    return fonts


def _amount(value: object) -> str:
    integer, period, fraction = str(value).partition(".")
    sign = "-" if integer.startswith("-") else ""
    integer = integer.removeprefix("-")
    chunks = [integer[max(index - 3, 0) : index] for index in range(len(integer), 0, -3)]
    result = sign + "٬\u200b".join(reversed(chunks))
    if period:
        result = f"{result}٫{fraction}"
    return result.translate(_DIGITS)


def _print_value(label: str, value: object) -> tuple[str, bool]:
    if value is None or value == "":
        return "", False
    if isinstance(value, uuid.UUID):
        return str(value).replace("-", "-\u200b"), True
    if label in _AMOUNTS and _NUMERIC_TEXT.fullmatch(str(value)):
        return _amount(value), True
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds").translate(_DIGITS), True
    if isinstance(value, (date, int)) or label.startswith("مقدار دقیق اثر "):
        return str(value).translate(_DIGITS), True
    return str(value), label in _TECHNICAL or label.startswith("شناسهٔ")


def _layout(kind: str, table: ExportTable) -> tuple[_Panel, ...]:
    if kind == "standard-report" and table.columns[-1:] == ("پایان بازهٔ زمانی",):
        return (
            _PANELS[kind][0],
            _Panel(
                (0, 1, 5, 8, 9, 10, 11, 12, 13), (10, 13, 9, 13, 13, 7, 13, 11, 11),
                "شناسه‌ها و منابع",
            ),
        )
    if kind in _PANELS:
        return _PANELS[kind]
    if kind == "workbook-preview":
        return tuple(
            _Panel(
                (0, 1, *range(start, min(start + 5, len(table.columns)))),
                (7, 24, *((14,) * min(5, len(table.columns) - start))),
            )
            for start in range(2, len(table.columns), 5)
        )
    widths = {
        "کد": 13,
        "کد حساب": 13,
        "عنوان حساب": 33,
        "ایمیل": 33,
        "نام": 32,
        "بُعد": 30,
        "شناسه": 28,
        "شناسهٔ حساب": 28,
        "شناسهٔ شعبه": 28,
    }
    return (
        _Panel(
            tuple(range(len(table.columns))), tuple(widths.get(col, 15) for col in table.columns)
        ),
    )


def _stationery_text(value: str) -> str:
    """Keep branding printable even when older settings contain unsupported glyphs."""
    codepoints = _fonts()[400].codepoints
    printable = "".join(
        char if ord(char) in codepoints or category(char) in ("Cc", "Cf") else "?"
        for char in value.translate(_DIGITS)
    )
    return escape(printable)


def _document_header(title: str, company: str, letterhead: Letterhead | None) -> list[str]:
    if letterhead is None:
        return [f'<h1>{title}</h1><p class="company">{company}</p>']

    header = ['<header class="letterhead">']
    if letterhead.logo:
        header.append('<img src="didban-letterhead:logo" alt="">')
    header.append(f'<div><p class="company">{company}</p>')
    if letterhead.address:
        header.append(f'<p>نشانی، {_stationery_text(letterhead.address)}</p>')
    details = (
        ("تلفن", letterhead.phone),
        ("شناسهٔ ملی", letterhead.national_id),
        ("کد اقتصادی", letterhead.economic_code),
    )
    header.extend(
        f'<p>{label}، <bdi dir="ltr">{_stationery_text(value)}</bdi></p>'
        for label, value in details if value
    )
    header.append(f"</div></header><h1>{title}</h1>")
    return header


def render_pdf(
    *,
    company: str,
    kind: str,
    table: ExportTable,
    title: str | None = None,
    letterhead: Letterhead | None = None,
) -> bytes:
    try:
        from weasyprint import HTML  # noqa: PLC0415 - PDF-only native dependency
        from weasyprint.text.fonts import FontConfiguration  # noqa: PLC0415
        from weasyprint.urls import (  # noqa: PLC0415
            FatalURLFetchingError,
            URLFetcher,
            URLFetcherResponse,
        )
    except (ImportError, OSError) as exc:
        raise PdfUnavailableError("PDF renderer is unavailable") from exc

    fonts = _fonts()
    codepoints = frozenset.intersection(*(font.codepoints for font in fonts.values()))

    def text(value: str) -> str:
        if any(
            ord(char) not in codepoints and category(char) not in ("Cc", "Cf") for char in value
        ):
            raise InvalidInputError("IRANYekanX cannot render some characters in this export")
        return escape(value)

    def cell(label: str, value: object) -> str:
        formatted, ltr = _print_value(label, value)
        if isinstance(value, uuid.UUID) or (ltr and label in _AMOUNTS):
            return f'<td class="ltr grouped">{text(formatted)}</td>'
        return ('<td class="ltr">' if ltr else "<td>") + text(formatted) + "</td>"

    logo = letterhead.logo if letterhead else None

    class ExportFetcher(URLFetcher):
        def fetch(self, url, headers=None):
            if url == "didban-letterhead:logo" and logo:
                return URLFetcherResponse(url, logo[0], {"Content-Type": logo[1]})
            data = font_resources.get(url)
            if data is None:
                raise FatalURLFetchingError("only local PDF export resources are allowed")
            return URLFetcherResponse(url, data, {"Content-Type": "font/ttf"})

    font_resources = {f"didban-font:{weight}": font.data for weight, font in fonts.items()}
    font_styles = "".join(
        f"@font-face {{ font-family: IRANYekanX; font-weight: {weight}; "
        f'src: url("didban-font:{weight}") format("truetype"); }}'
        for weight in fonts
    )
    orientation = "landscape" if len(table.columns) > _PORTRAIT_MAX_COLUMNS else "portrait"
    title = text(title or _TITLES[kind])
    footer = " ".join(letterhead.footer.split()) if letterhead and letterhead.footer else ""
    document = [
        '<!doctype html><html lang="fa" dir="rtl"><head><meta charset="UTF-8">',
        f"<title>{title}</title><style>{font_styles}{_STYLES}",
        _FOOTER_STYLE if footer else "",
        f"@page {{ size: A4 {orientation}; }}</style></head><body>",
    ]
    if footer:
        style = "pdf-footer long" if len(footer) > _COMPACT_FOOTER_LENGTH else "pdf-footer"
        document.append(f'<footer class="{style}">{_stationery_text(footer)}</footer>')
    company_label = _stationery_text(company) if letterhead else text(company)
    document.extend(_document_header(title, company_label, letterhead))

    if table.basis:
        document.append('<table class="basis"><tbody>')
        for label, value in table.basis:
            document.append(f'<tr><th scope="row">{text(label)}</th>{cell(label, value)}</tr>')
        document.append("</tbody></table>")

    rows = tuple(table.rows)
    if not rows:
        document.append('<p class="empty">ردیفی در این بازه یا فیلتر وجود ندارد.</p>')
    else:
        for index, panel in enumerate(_layout(kind, table)):
            document.append('<section class="later-panel">' if index else "<section>")
            if panel.title:
                document.append(f"<h2>{text(panel.title)}</h2>")
            document.append("<table><colgroup>")
            total_width = sum(panel.widths)
            document.extend(
                f'<col style="width:{width / total_width:.3%}">' for width in panel.widths
            )
            document.append("</colgroup><thead><tr>")
            columns = tuple(table.columns[i] for i in panel.columns)
            document.extend(f'<th scope="col">{text(label)}</th>' for label in columns)
            document.append("</tr></thead><tbody>")
            for row in rows:
                cells = [
                    cell(label, row[i]) for label, i in zip(columns, panel.columns, strict=True)
                ]
                document.append(f"<tr>{''.join(cells)}</tr>")
            document.append("</tbody></table></section>")
    document.append("</body></html>")
    return HTML(string="".join(document), url_fetcher=ExportFetcher()).write_pdf(
        font_config=FontConfiguration(),
        pdf_tags=True,
    )

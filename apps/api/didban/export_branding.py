"""Shared letterhead for report exports: system mark, company identity, page footer and draft label."""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import jdatetime
from PIL import Image
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas as rl_canvas

from .export_primitives import FONT_MEDIUM, FONT_REGULAR, INK, LINE, MUTED, register_fonts, shaped

SYSTEM_NAME = "دیدبان مالی"
DRAFT_LABEL = "پیش‌نویس"
LOGO_MAX_BYTES = 512 * 1024
LOGO_MAX_SIDE = 2048
LOGO_NORMALIZED_SIDE = 512
HEADER_HEIGHT = 26 * mm
FOOTER_HEIGHT = 14 * mm
PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

# Simplified mark: axes plus a rising trend line with an arrowhead, in a unit square.
_AXES = [(0.12, 0.88), (0.12, 0.12), (0.88, 0.12)]
_TREND = [(0.22, 0.30), (0.42, 0.50), (0.58, 0.40), (0.82, 0.70)]
_ARROW = [(0.70, 0.70), (0.82, 0.70), (0.82, 0.58)]


class LogoError(ValueError):
    pass


@dataclass(frozen=True)
class Branding:
    company_name: str
    report_title: str
    national_id: str | None = None
    economic_code: str | None = None
    logo_png: bytes | None = None
    period_label: str | None = None
    preparer: str | None = None
    version: str | None = None
    draft: bool = False
    generated_at: datetime | None = None
    tz: str = "Asia/Tehran"

    def generated_label(self) -> str:
        moment = (self.generated_at or datetime.now(timezone.utc)).astimezone(ZoneInfo(self.tz))
        value = jdatetime.datetime.fromgregorian(datetime=moment).strftime("%Y/%m/%d %H:%M")
        return "تهیه: " + value.translate(PERSIAN_DIGITS)

    def identity_label(self) -> str:
        parts = []
        if self.national_id:
            parts.append("شناسهٔ ملی: " + self.national_id.translate(PERSIAN_DIGITS))
        if self.economic_code:
            parts.append("کد اقتصادی: " + self.economic_code.translate(PERSIAN_DIGITS))
        return " | ".join(parts)

    def footer_meta(self) -> str:
        parts = [self.generated_label()]
        if self.preparer:
            parts.append("تهیه‌کننده: " + self.preparer)
        if self.version:
            parts.append("نسخه: " + str(self.version).translate(PERSIAN_DIGITS))
        return " | ".join(parts)


def normalize_logo(data: bytes) -> bytes:
    """Validate an uploaded logo and re-encode it as a bounded PNG (drops metadata/scripts)."""
    if not data or len(data) > LOGO_MAX_BYTES:
        raise LogoError("حجم لوگو مجاز نیست.")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(data)) as img:
            if img.format not in ("PNG", "JPEG", "WEBP"):
                raise LogoError("قالب لوگو باید PNG، JPEG یا WEBP باشد.")
            if max(img.size) > LOGO_MAX_SIDE:
                raise LogoError("ابعاد لوگو بیش از حد مجاز است.")
            img = img.convert("RGBA")
            img.thumbnail((LOGO_NORMALIZED_SIDE, LOGO_NORMALIZED_SIDE))
            out = io.BytesIO()
            img.save(out, format="PNG", optimize=True)
            return out.getvalue()
    except LogoError:
        raise
    except Exception as exc:  # noqa: BLE001 - any decoder failure is an invalid upload
        raise LogoError("فایل لوگو معتبر نیست.") from exc


def draw_mark(canv, x: float, y: float, size: float) -> None:
    canv.saveState()
    canv.setLineCap(1)
    canv.setLineJoin(1)
    for points, color, width in ((_AXES, MUTED, 0.09), (_TREND, INK, 0.1), (_ARROW, INK, 0.1)):
        canv.setStrokeColor(color)
        canv.setLineWidth(size * width)
        path = canv.beginPath()
        path.moveTo(x + points[0][0] * size, y + points[0][1] * size)
        for px, py in points[1:]:
            path.lineTo(x + px * size, y + py * size)
        canv.drawPath(path, stroke=1, fill=0)
    canv.restoreState()


def mark_png(side: int = 128) -> bytes:
    from PIL import ImageDraw

    img = Image.new("RGBA", (side, side), (255, 255, 255, 0))
    draw = ImageDraw.Draw(img)

    def pts(points):
        return [(px * side, (1 - py) * side) for px, py in points]

    draw.line(pts(_AXES), fill=(110, 110, 120, 255), width=max(2, int(side * 0.09)), joint="curve")
    for points in (_TREND, _ARROW):
        draw.line(pts(points), fill=(30, 35, 50, 255), width=max(2, int(side * 0.1)), joint="curve")
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def _fit(text: str, font: str, size: float, width: float) -> str:
    if pdfmetrics.stringWidth(shaped(text), font, size) <= width:
        return text
    while text and pdfmetrics.stringWidth(shaped(text + "…"), font, size) > width:
        text = text[:-1]
    return text + "…"


def logo_bytes(value: str | None) -> bytes | None:
    """Decode the stored normalized PNG data URL; corrupt values are ignored, not fatal."""
    import base64
    import binascii

    if not value or ";base64," not in value:
        return None
    try:
        return base64.b64decode(value.split(";base64,", 1)[1], validate=True)
    except (binascii.Error, ValueError):
        return None


def branding_for(
    db,
    company_id: str,
    user,
    title: str,
    *,
    period_label: str | None = None,
    version=None,
    draft: bool = False,
) -> Branding:
    from . import models as m

    company = db.get(m.Company, company_id)
    return Branding(
        company_name=company.name,
        report_title=str(title),
        national_id=getattr(company, "national_id", None),
        economic_code=getattr(company, "economic_code", None),
        logo_png=logo_bytes(getattr(company, "logo", None)),
        period_label=period_label,
        preparer=getattr(user, "name", None),
        version=None if version is None else str(version),
        draft=draft,
        tz=getattr(company, "timezone", None) or "Asia/Tehran",
    )


# ---------------- PDF ----------------

def pdf_margins() -> dict:
    return {
        "rightMargin": 18 * mm,
        "leftMargin": 18 * mm,
        "topMargin": 18 * mm + HEADER_HEIGHT,
        "bottomMargin": 12 * mm + FOOTER_HEIGHT,
    }


def _letterhead(canv, doc, brand: Branding, page: int, total: int) -> None:
    width, height = doc.pagesize
    left, right = doc.leftMargin, width - doc.rightMargin
    top = height - 14 * mm
    canv.saveState()
    # Right: system mark and name.
    mark = 12 * mm
    draw_mark(canv, right - mark, top - mark, mark)
    canv.setFillColor(MUTED)
    canv.setFont(FONT_REGULAR, 8)
    canv.drawRightString(right, top - mark - 4 * mm, shaped(SYSTEM_NAME))
    # Left: company logo.
    if brand.logo_png:
        reader = ImageReader(io.BytesIO(brand.logo_png))
        iw, ih = reader.getSize()
        scale = min(30 * mm / iw, 14 * mm / ih)
        canv.drawImage(reader, left, top - ih * scale, iw * scale, ih * scale, mask="auto")
    # Center: title, company, identity, period.
    cx = width / 2
    span = right - left - 2 * 34 * mm
    lines = [
        (brand.report_title, FONT_MEDIUM, 13, INK),
        (brand.company_name, FONT_MEDIUM, 10, INK),
        (brand.identity_label(), FONT_REGULAR, 8, MUTED),
        (brand.period_label or "", FONT_REGULAR, 8, MUTED),
    ]
    y = top - 4 * mm
    for text, font, size, color in lines:
        if not text:
            continue
        canv.setFillColor(color)
        canv.setFont(font, size)
        canv.drawCentredString(cx, y, shaped(_fit(text, font, size, span)))
        y -= size * 1.6
    canv.setStrokeColor(LINE)
    canv.setLineWidth(0.6)
    canv.line(left, height - 12 * mm - HEADER_HEIGHT, right, height - 12 * mm - HEADER_HEIGHT)
    # Footer.
    fy = 12 * mm
    canv.line(left, fy + 6 * mm, right, fy + 6 * mm)
    canv.setFillColor(MUTED)
    canv.setFont(FONT_REGULAR, 7.5)
    canv.drawRightString(right, fy, shaped(_fit(brand.footer_meta(), FONT_REGULAR, 7.5, right - left - 40 * mm)))
    page_label = f"صفحهٔ {page} از {total}".translate(PERSIAN_DIGITS)
    canv.drawString(left, fy, shaped(page_label))
    if brand.draft:
        canv.setFillColor(MUTED)
        canv.setFillAlpha(0.12)
        canv.setFont(FONT_MEDIUM, 72)
        canv.translate(width / 2, height / 2)
        canv.rotate(35)
        canv.drawCentredString(0, 0, shaped(DRAFT_LABEL))
    canv.restoreState()


def branded_canvas(brand: Branding, doc_ref: list):
    """Canvas class deferring letterheads until the total page count is known."""

    class _Canvas(rl_canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._pages: list[dict] = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._pages)
            for number, state in enumerate(self._pages, start=1):
                self.__dict__.update(state)
                _letterhead(self, doc_ref[0], brand, number, total)
                super().showPage()
            super().save()

    return _Canvas


def build_pdf(doc, story: list, brand: Branding) -> None:
    register_fonts()
    doc.build(story, canvasmaker=branded_canvas(brand, [doc]))


# ---------------- Excel ----------------

COVER_TITLE = "سربرگ"


def _header_text(value: str) -> str:
    return value.replace("&", "&&")[:80]


def add_cover_sheet(book, brand: Branding) -> None:
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Font

    sheet = book.create_sheet(COVER_TITLE, 0)
    sheet.sheet_view.rightToLeft = True
    if not getattr(book, "write_only", False):
        default = book["Sheet"] if "Sheet" in book.sheetnames else None
        if default is not None and default.max_row == 1 and default["A1"].value is None:
            book.remove(default)
    rows = [
        (brand.report_title, True),
        (brand.company_name, True),
        (brand.identity_label(), False),
        (brand.period_label or "", False),
        (brand.footer_meta(), False),
        (DRAFT_LABEL if brand.draft else "", True),
        (SYSTEM_NAME, False),
    ]
    for text, bold in rows:
        if getattr(book, "write_only", False):
            cell = WriteOnlyCell(sheet, value=text)
            cell.data_type = "s"
            cell.font = Font(bold=bold)
            sheet.append([cell])
        else:
            sheet.append([text])
            cell = sheet.cell(row=sheet.max_row, column=1)
            cell.data_type = "s"
            cell.font = Font(bold=bold)
    logo = XLImage(io.BytesIO(brand.logo_png or mark_png()))
    logo.width = logo.height = 64
    sheet.add_image(logo, "C1")


def finalize_workbook(book, brand: Branding) -> None:
    """Apply print header/footer to every sheet; call just before save."""
    for sheet in book.worksheets:
        sheet.oddHeader.right.text = _header_text(SYSTEM_NAME)
        sheet.oddHeader.center.text = _header_text(brand.report_title)
        sheet.oddHeader.left.text = _header_text(brand.company_name + (f" — {DRAFT_LABEL}" if brand.draft else ""))
        sheet.oddFooter.right.text = _header_text(brand.footer_meta())
        sheet.oddFooter.left.text = "&P / &N"

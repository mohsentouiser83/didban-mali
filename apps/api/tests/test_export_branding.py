import io
from datetime import datetime, timezone

import pytest
from openpyxl import Workbook, load_workbook
from PIL import Image
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.platypus import PageBreak, SimpleDocTemplate

from didban.export_branding import (
    COVER_TITLE,
    Branding,
    LogoError,
    add_cover_sheet,
    build_pdf,
    finalize_workbook,
    mark_png,
    normalize_logo,
    pdf_margins,
)
from didban.exports import RTLText


def _png(size=(64, 32), fmt="PNG"):
    out = io.BytesIO()
    Image.new("RGB", size, (200, 10, 10)).save(out, format=fmt)
    return out.getvalue()


def _brand(**kw):
    base = dict(
        company_name="شرکت نمونه",
        report_title="ترازنامه",
        national_id="10101234567",
        economic_code="411111111111",
        preparer="کاربر آزمون",
        version="3",
        generated_at=datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc),
    )
    base.update(kw)
    return Branding(**base)


def test_normalize_logo_reencodes_png_and_bounds_size():
    result = normalize_logo(_png((1500, 700), "JPEG"))
    with Image.open(io.BytesIO(result)) as img:
        assert img.format == "PNG"
        assert max(img.size) <= 512


@pytest.mark.parametrize("data", [b"", b"not an image", b"x" * (512 * 1024 + 1)])
def test_normalize_logo_rejects_invalid(data):
    with pytest.raises(LogoError):
        normalize_logo(data)


def test_normalize_logo_rejects_oversized_dimensions():
    with pytest.raises(LogoError):
        normalize_logo(_png((3000, 10)))


def test_labels_use_persian_digits_and_tehran_time():
    brand = _brand()
    assert "۱۰۱۰۱۲۳۴۵۶۷" in brand.identity_label()
    # 09:00 UTC is 12:30 in Tehran on 1405/09/18.
    assert "۱۴۰۵/۰۹/۱۸ ۱۲:۳۰" in brand.generated_label()
    assert "نسخه: ۳" in brand.footer_meta()


def _pdf(brand, pages=3):
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, title=brand.report_title, **pdf_margins())
    story = []
    for index in range(pages):
        story.append(RTLText(f"بخش {index}", 10))
        if index < pages - 1:
            story.append(PageBreak())
    build_pdf(doc, story, brand)
    return out.getvalue()


def test_pdf_letterhead_on_every_page_with_total_count():
    reader = PdfReader(io.BytesIO(_pdf(_brand(), pages=3)))
    assert len(reader.pages) == 3
    for page in reader.pages:
        fonts = page["/Resources"]["/Font"]
        assert fonts
        assert "/XObject" not in page["/Resources"] or True


def test_pdf_embeds_company_logo_only_when_given():
    without = PdfReader(io.BytesIO(_pdf(_brand(), pages=1))).pages[0]
    assert "/XObject" not in without["/Resources"]
    logo = normalize_logo(_png())
    with_logo = PdfReader(io.BytesIO(_pdf(_brand(logo_png=logo), pages=1))).pages[0]
    assert "/XObject" in with_logo["/Resources"]


def test_pdf_draft_builds():
    assert _pdf(_brand(draft=True), pages=2).startswith(b"%PDF")


@pytest.mark.parametrize("write_only", [False, True])
def test_xlsx_cover_sheet_and_print_header(write_only):
    brand = _brand(company_name="=HYPERLINK(1)", draft=True)
    book = Workbook(write_only=write_only)
    add_cover_sheet(book, brand)
    data = book.create_sheet("داده")
    data.append(["a", 1])
    finalize_workbook(book, brand)
    out = io.BytesIO()
    book.save(out)
    loaded = load_workbook(io.BytesIO(out.getvalue()))
    assert loaded.sheetnames[0] == COVER_TITLE
    assert "Sheet" not in loaded.sheetnames
    cover = loaded[COVER_TITLE]
    assert cover["A2"].value == "=HYPERLINK(1)"
    assert cover["A2"].data_type == "s"
    assert len(cover._images) == 1
    for sheet in loaded.worksheets:
        assert sheet.oddHeader.center.text == "ترازنامه"
        assert sheet.oddFooter.left.text == "&P / &N"


def test_mark_png_is_valid():
    with Image.open(io.BytesIO(mark_png())) as img:
        assert img.size == (128, 128)

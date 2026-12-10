"""Payroll output documents: group bank-transfer files and printable payslips.

Read-only: these exports never change slips, runs or journals.
"""

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal
from typing import Any

from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, SimpleDocTemplate, Spacer
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .errors import require
from .exports import FONT_MEDIUM, MUTED, RTLText, _sheet, _table, display_date, localized, register_fonts
from .payroll_models import Employee, PayrollRun, PayrollSlip
from .security import require_payroll_access
from .services import get_entity

IBAN_RE = re.compile(r"^IR\d{24}$")
_FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

EARNINGS = (
    ("base_pay", "حقوق پایه"),
    ("housing_pay", "حق مسکن"),
    ("grocery_pay", "بن خواربار"),
    ("marital_pay", "حق تأهل"),
    ("child_pay", "حق اولاد"),
    ("tenure_pay", "پایه سنوات"),
    ("overtime_pay", "اضافه‌کار"),
    ("night_work_pay", "شب‌کاری"),
    ("holiday_work_pay", "تعطیل‌کاری"),
    ("shift_pay", "نوبت‌کاری"),
    ("bonus_amount", "پاداش"),
    ("arrears_amount", "مابهالتفاوت حقوق معوق"),
)
DEDUCTIONS = (
    ("employee_insurance", "بیمه سهم کارگر"),
    ("payroll_tax", "مالیات حقوق"),
    ("absence_deduction", "کسر غیبت"),
    ("advance_payment", "مساعده"),
    ("loan_installment", "قسط وام"),
    ("other_deductions", "سایر کسورات"),
)
TIMESHEET = (
    ("work_days", "روز کارکرد"),
    ("overtime_hours", "ساعت اضافه‌کار"),
    ("paid_leave_days", "مرخصی با حقوق"),
    ("unpaid_leave_days", "مرخصی بدون حقوق"),
    ("absence_days", "روز غیبت"),
)


def _dec(value: Any) -> Decimal:
    try:
        return Decimal(str(value or "0"))
    except Exception:  # noqa: BLE001 - malformed stored value is treated as zero for display only
        return Decimal(0)


def normalize_iban(value: str | None) -> str:
    raw = (value or "").translate(_FA_DIGITS).upper().replace(" ", "").replace("-", "")
    if raw.isdigit() and len(raw) == 24:
        raw = "IR" + raw
    return raw


def iban_is_valid(iban: str) -> bool:
    if not IBAN_RE.match(iban):
        return False
    rearranged = iban[4:] + iban[:4]
    numeric = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(numeric) % 97 == 1


def _run_label(run: PayrollRun) -> str:
    for attr in ("title", "name", "label"):
        value = getattr(run, attr, None)
        if value:
            return str(value)
    year = getattr(run, "jalali_year", None) or getattr(run, "year", None)
    month = getattr(run, "jalali_month", None) or getattr(run, "month", None)
    if year and month:
        return localized(f"{year}/{int(month):02d}")
    return "لیست حقوق"


def _run_rows(db: Session, company: str, user: m.User, run_id: str):
    require_payroll_access(db, company, user)
    run = get_entity(db, PayrollRun, company, run_id)
    rows = db.execute(
        select(PayrollSlip, Employee)
        .join(
            Employee,
            (Employee.company_id == PayrollSlip.company_id) & (Employee.id == PayrollSlip.employee_id),
        )
        .where(PayrollSlip.company_id == company, PayrollSlip.payroll_run_id == run_id)
        .order_by(Employee.employee_code.asc())
    ).all()
    return run, rows


# ---------------- Bank group transfer ----------------


def bank_transfer_rows(db: Session, company: str, user: m.User, run_id: str) -> tuple[PayrollRun, list[dict]]:
    """Payable rows for a group transfer; refuses the whole file if any payee lacks a valid IBAN."""
    run, rows = _run_rows(db, company, user, run_id)
    items: list[dict] = []
    invalid: list[str] = []
    for slip, emp in rows:
        amount = _dec(slip.net_pay)
        if amount <= 0 or slip.status == "paid":
            continue
        iban = normalize_iban(emp.iban)
        if not iban_is_valid(iban):
            invalid.append(f"{emp.first_name} {emp.last_name}")
            continue
        items.append(
            {
                "row": len(items) + 1,
                "iban": iban,
                "amount": str(amount.quantize(Decimal(1))),
                "first_name": emp.first_name,
                "last_name": emp.last_name,
                "national_id": emp.national_id or "",
                "employee_code": emp.employee_code,
                "bank_name": emp.bank_name or "",
                "description": f"حقوق {_run_label(run)}",
            }
        )
    require(
        not invalid,
        "payroll_iban_invalid",
        "شماره شبای این کارکنان ناموجود یا نامعتبر است: "
        + "، ".join(invalid[:10])
        + (f" و {len(invalid) - 10} نفر دیگر" if len(invalid) > 10 else ""),
        409,
    )
    require(
        bool(items),
        "payroll_nothing_payable",
        "در این لیست مبلغ پرداخت‌نشده‌ای برای انتقال بانکی وجود ندارد.",
        409,
    )
    return run, items


BANK_HEADERS = (
    ("row", "ردیف"),
    ("iban", "شماره شبا"),
    ("amount", "مبلغ (ریال)"),
    ("first_name", "نام"),
    ("last_name", "نام خانوادگی"),
    ("national_id", "کد ملی"),
    ("employee_code", "کد پرسنلی"),
    ("bank_name", "بانک"),
    ("description", "شرح"),
)


def bank_transfer_xlsx(db: Session, company: str, user: m.User, run_id: str) -> tuple[str, bytes]:
    run, items = bank_transfer_rows(db, company, user, run_id)
    book = Workbook()
    book.remove(book.active)
    _sheet(
        book,
        "انتقال گروهی",
        [label for _key, label in BANK_HEADERS],
        ([item[key] for key, _label in BANK_HEADERS] for item in items),
        overflow=[],
    )
    total = sum(Decimal(item["amount"]) for item in items)
    _sheet(
        book,
        "جمع",
        ["شرح", "مقدار"],
        [("تعداد", len(items)), ("جمع مبلغ (ریال)", str(total)), ("لیست حقوق", _run_label(run))],
        overflow=[],
    )
    out = io.BytesIO()
    book.save(out)
    return f"bank-transfer-{run.id[:8]}.xlsx", out.getvalue()


def bank_transfer_csv(db: Session, company: str, user: m.User, run_id: str) -> tuple[str, bytes]:
    run, items = bank_transfer_rows(db, company, user, run_id)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([label for _key, label in BANK_HEADERS])
    for item in items:
        writer.writerow([item[key] for key, _label in BANK_HEADERS])
    return f"bank-transfer-{run.id[:8]}.csv", ("\ufeff" + buffer.getvalue()).encode("utf-8")


# ---------------- Payslips ----------------


def _slip_story(run: PayrollRun, slip: PayrollSlip, emp: Employee, company_name: str) -> list:
    width = A4[0] - 36 * mm
    story: list = [
        RTLText("فیش حقوقی " + _run_label(run), 15, FONT_MEDIUM),
        RTLText(company_name, 11, FONT_MEDIUM),
        Spacer(1, 3 * mm),
    ]
    info = [
        ("نام و نام خانوادگی", f"{emp.first_name} {emp.last_name}"),
        ("کد پرسنلی", emp.employee_code),
        ("کد ملی", emp.national_id or "ناموجود"),
        ("شماره بیمه", emp.insurance_number or "ناموجود"),
        ("سمت", emp.job_title or "ناموجود"),
        ("تاریخ استخدام", display_date(emp.hire_date) if emp.hire_date else "ناموجود"),
    ]
    story.append(
        _table(
            [[RTLText("مقدار", 9, FONT_MEDIUM), RTLText("مشخصات", 9, FONT_MEDIUM)]]
            + [[RTLText(localized(v), 9), RTLText(k, 9)] for k, v in info],
            [width * 0.6, width * 0.4],
        )
    )
    story.append(Spacer(1, 3 * mm))
    story.append(
        _table(
            [[RTLText("مقدار", 9, FONT_MEDIUM), RTLText("کارکرد", 9, FONT_MEDIUM)]]
            + [[RTLText(localized(getattr(slip, key)), 9), RTLText(label, 9)] for key, label in TIMESHEET],
            [width * 0.6, width * 0.4],
        )
    )
    story.append(Spacer(1, 3 * mm))

    earnings = [(label, getattr(slip, key)) for key, label in EARNINGS if _dec(getattr(slip, key)) != 0]
    deductions = [(label, getattr(slip, key)) for key, label in DEDUCTIONS if _dec(getattr(slip, key)) != 0]
    length = max(len(earnings), len(deductions), 1)
    earnings += [("", None)] * (length - len(earnings))
    deductions += [("", None)] * (length - len(deductions))
    rows = [
        [
            RTLText("مبلغ", 9, FONT_MEDIUM),
            RTLText("کسورات", 9, FONT_MEDIUM),
            RTLText("مبلغ", 9, FONT_MEDIUM),
            RTLText("مزایا", 9, FONT_MEDIUM),
        ]
    ]
    for (e_label, e_val), (d_label, d_val) in zip(earnings, deductions, strict=True):
        rows.append(
            [
                RTLText("" if d_val is None else localized(d_val, amount=True), 9),
                RTLText(d_label, 9),
                RTLText("" if e_val is None else localized(e_val, amount=True), 9),
                RTLText(e_label, 9),
            ]
        )
    rows.append(
        [
            RTLText(localized(slip.total_deductions, amount=True), 9, FONT_MEDIUM),
            RTLText("جمع کسورات", 9, FONT_MEDIUM),
            RTLText(localized(slip.gross_pay, amount=True), 9, FONT_MEDIUM),
            RTLText("جمع مزایا", 9, FONT_MEDIUM),
        ]
    )
    story.append(_table(rows, [width * 0.2, width * 0.3, width * 0.2, width * 0.3]))
    story.extend(
        [
            Spacer(1, 4 * mm),
            RTLText("خالص پرداختی: " + localized(slip.net_pay, amount=True) + " ریال", 13, FONT_MEDIUM),
            RTLText(
                "بیمه سهم کارفرما: " + localized(slip.employer_insurance, amount=True) + " ریال",
                9,
                color=MUTED,
            ),
            RTLText(
                "وضعیت پرداخت: " + ("پرداخت‌شده" if slip.status == "paid" else "پرداخت‌نشده"), 9, color=MUTED
            ),
        ]
    )
    if _dec(slip.uncollected_deductions) > 0:
        story.append(
            RTLText(
                "کسورات وصول‌نشده: " + localized(slip.uncollected_deductions, amount=True) + " ریال",
                9,
                color=MUTED,
            )
        )
    return story


def _render_pdf(db: Session, company: str, user: m.User, title: str, stories: list[list]) -> bytes:
    from .export_branding import branding_for, build_pdf, pdf_margins

    register_fonts()
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, **pdf_margins(), title=title, lang="fa-IR")
    story: list = []
    for index, part in enumerate(stories):
        if index:
            story.append(PageBreak())
        story.extend(part)
    build_pdf(doc, story, branding_for(db, company, user, title))
    return out.getvalue()


def payslips_pdf(db: Session, company: str, user: m.User, run_id: str) -> tuple[str, bytes]:
    run, rows = _run_rows(db, company, user, run_id)
    require(bool(rows), "payroll_run_empty", "این لیست حقوق فیشی ندارد.", 409)
    company_name = db.get(m.Company, company).name
    stories = [_slip_story(run, slip, emp, company_name) for slip, emp in rows]
    return f"payslips-{run.id[:8]}.pdf", _render_pdf(db, company, user, "فیش‌های حقوقی", stories)


def payslip_pdf(db: Session, company: str, user: m.User, run_id: str, slip_id: str) -> tuple[str, bytes]:
    run, rows = _run_rows(db, company, user, run_id)
    match = next(((slip, emp) for slip, emp in rows if slip.id == slip_id), None)
    require(match is not None, "payroll_slip_not_found", "فیش در این لیست حقوق پیدا نشد.", 404)
    slip, emp = match
    company_name = db.get(m.Company, company).name
    return (
        f"payslip-{emp.employee_code}-{run.id[:8]}.pdf",
        _render_pdf(db, company, user, "فیش حقوقی", [_slip_story(run, slip, emp, company_name)]),
    )

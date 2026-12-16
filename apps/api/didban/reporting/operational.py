"""Standard operational schedules over posted journals and domain report services."""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Literal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.budgets import purchases
from didban.errors import InvalidInputError, NotFoundError
from didban.fixed_assets import reconciliation as assets
from didban.inventory import reports as stock
from didban.ledger import ledger_reports, statement_rows
from didban.ledger.journal_inputs import money
from didban.ledger.statement_rows import Entry, ReportRow, Section
from didban.persistence.models import Branch, FiscalPeriod
from didban.persistence.purchase_invoice_models import PurchaseInvoicePayable, PurchaseReturnPosting
from didban.persistence.sales_dispatch_models import SalesDispatchLine
from didban.persistence.sales_invoice_models import SalesReturnPosting
from didban.settlement import service as settlements
from didban.treasury import checks, commitments

Kind = Literal[
    "sales",
    "purchase-invoices",
    "sales-discounts",
    "trade-returns",
    "item-margins",
    "stock-movements",
    "stock-valuation",
    "receivables-aging",
    "payables-aging",
    "checks",
    "treasury-commitments",
    "fixed-assets",
    "payroll",
    "tax",
    "purchase-budget",
    "branch-performance",
]

TITLES: dict[Kind, str] = {
    "sales": "فروش شناسایی‌شده",
    "purchase-invoices": "صورتحساب‌های ثبت‌شدهٔ خرید",
    "sales-discounts": "تخفیفات ثبت‌شدهٔ فروش",
    "trade-returns": "برگشت از خرید و فروش",
    "item-margins": "حاشیهٔ سود اولیهٔ کالا هنگام تحویل",
    "stock-movements": "گردش موجودی ملکی",
    "stock-valuation": "ارزش ناخالص موجودی ملکی",
    "receivables-aging": "سن مطالبات",
    "payables-aging": "سن بدهی‌های تجاری",
    "checks": "سررسید چک‌ها",  # noqa: RUF001
    "fixed-assets": "تطبیق دارایی‌های ثابت",
    "treasury-commitments": "برنامهٔ زمانی تعهدات خزانه",
    "payroll": "گردش ثبت‌شدهٔ حقوق و دستمزد",
    "tax": "گردش حساب‌های مالیاتی",
    "purchase-budget": "عملکرد بودجهٔ خرید",
    "branch-performance": "عملکرد ثبت‌شدهٔ شعبه",
}
SALES_DISCOUNT_ACCOUNT_PREFIX = "60103"
MODULES: dict[Kind, tuple[str, ...]] = {
    "sales": ("sales",),
    "purchase-invoices": ("purchasing",),
    "sales-discounts": ("sales",),
    "trade-returns": ("purchasing", "sales"),
    "item-margins": ("sales", "inventory"),
    "stock-movements": ("inventory",),
    "stock-valuation": ("inventory",),
    "receivables-aging": ("sales", "settlements", "counterparties"),
    "payables-aging": ("purchasing", "settlements", "counterparties"),
    "checks": ("treasury",),
    "treasury-commitments": ("treasury",),
    "fixed-assets": ("fixed_assets",),
    "payroll": ("payroll",),
    "tax": ("tax",),
    "purchase-budget": ("budgets",),
    "branch-performance": ("branches",),
}
AGING = {
    "current": "سررسید نشده",
    "1_30": "۱ تا ۳۰ روز",  # noqa: RUF001
    "31_60": "۳۱ تا ۶۰ روز",
    "61_90": "۶۱ تا ۹۰ روز",
    "over_90": "بیش از ۹۰ روز",
    "no_due_date": "بدون سررسید",
}

type Output = tuple[list[Section], tuple[str, ...]]


def _journal_row(
    entry: Entry, label: str, amount: str, source_id: uuid.UUID | None = None
) -> ReportRow:
    return ReportRow(
        label,
        change_irr=amount,
        reference=entry.journal.number,
        document_date=entry.revision.document_date,
        branch_id=entry.revision.branch_id,
        account_id=entry.line.account_id if source_id is None else None,
        journal_id=entry.journal.id,
        journal_version=entry.revision.version,
        source_id=source_id,
    )


def _summary(rows: list[ReportRow]) -> Section:
    return Section(
        "خلاصه", [ReportRow("جمع", change_irr=str(sum(int(row.change_irr or 0) for row in rows)))]
    )


def _posted_documents(
    session: Session, access: CompanyAccess, kind: Kind, entries: list[Entry]
) -> Output:
    journals = {entry.journal.id: entry for entry in entries}
    if not journals:
        return [], ()
    if kind == "purchase-invoices":
        model = PurchaseInvoicePayable
        records = session.scalars(
            select(model)
            .where(model.company_id == access.company_id, model.journal_id.in_(journals))
            .order_by(model.invoice_id)
        )
        rows = [
            _journal_row(
                journals[row.journal_id],
                row.invoice_reference,
                money(row.amount_irr),
                row.invoice_id,
            )
            for row in records
        ]
        return [_summary(rows), Section(TITLES[kind], rows)], ("purchase_invoice_face_amounts",)
    sections = []
    for model, label, components in (
        (SalesReturnPosting, "برگشت از فروش", ("receivable_reduction_irr", "customer_credit_irr")),
        (PurchaseReturnPosting, "برگشت از خرید", ("payable_reduction_irr", "supplier_claim_irr")),
    ):
        records = session.scalars(
            select(model)
            .where(model.company_id == access.company_id, model.journal_id.in_(journals))
            .order_by(model.return_id)
        )
        rows = [
            _journal_row(
                journals[row.journal_id],
                label,
                money(row.sale_value_irr) if isinstance(row, SalesReturnPosting)
                else str(sum(int(getattr(row, field)) for field in components)),
                row.return_id,
            )
            for row in records
        ]
        sections.append(Section(label, rows))
    return sections, ()


def _item_margins(session: Session, access: CompanyAccess, entries: list[Entry]) -> Output:
    by_dispatch = {
        entry.journal.sales_dispatch_id: entry
        for entry in entries
        if entry.journal.sales_dispatch_id is not None
    }
    if not by_dispatch:
        return [], ("initial_delivery_margin_only",)
    model = SalesDispatchLine
    lines = session.scalars(
        select(model)
        .where(model.company_id == access.company_id, model.dispatch_id.in_(by_dispatch))
        .order_by(model.item_id, model.dispatch_id, model.dispatch_line_id)
    )
    by_item: dict[uuid.UUID, list[ReportRow]] = defaultdict(list)
    for line in lines:
        entry = by_dispatch[line.dispatch_id]
        revenue, cost = int(line.revenue_irr), int(line.cost_irr)
        by_item[line.item_id].append(
            ReportRow(
                "فروش، بهای اولیه و حاشیهٔ تحویل",
                opening_irr=str(revenue),
                change_irr=str(-cost),
                closing_irr=str(revenue - cost),
                reference=entry.journal.number,
                document_date=entry.revision.document_date,
                journal_id=entry.journal.id,
                journal_version=entry.revision.version,
                source_id=line.dispatch_line_id,
                branch_id=entry.revision.branch_id,
            )
        )
    return [Section(str(item_id), rows) for item_id, rows in by_item.items()], (
        "initial_delivery_margin_only",
    )


def _stock(
    session: Session, access: CompanyAccess, basis: ledger_reports.Basis, kind: Kind
) -> Output:
    filters = stock.StockFilters(branch_id=basis.branch_id)
    if kind == "stock-movements":
        movements = stock.stock_cardex(
            session,
            access,
            filters=filters,
            start_date=basis.start_date,
            end_date=basis.end_date,
        )
        rows = [
            ReportRow(
                str(item.item_id),
                change_irr=money(-item.value_irr if item.direction == "out" else item.value_irr),
                reference=str(item.entry_id),
                document_date=item.document_date,
                source_id=item.source_document_id,
                journal_id=item.journal_id,
                branch_id=item.branch_id,
                status=item.movement_kind,
            )
            for item in movements
        ]
        return [_summary(rows), Section(TITLES[kind], rows)], ("owned_stock_gross_value",)

    events = stock.owned_stock_events(access, filters, basis.end_date).c
    amount = func.sum(case((events.direction == "out", -events.value_irr), else_=events.value_irr))
    query = (
        select(events.item_id, events.warehouse_id, events.branch_id, amount)
        .group_by(
            events.item_id,
            events.warehouse_id,
            events.branch_id,
        )
        .order_by(events.item_id, events.warehouse_id, events.branch_id)
    )
    rows = [
        ReportRow(
            str(item_id), closing_irr=money(value), reference=str(warehouse_id), branch_id=branch_id
        )
        for item_id, warehouse_id, branch_id, value in session.execute(query)
    ]
    total = sum(int(row.closing_irr or 0) for row in rows)
    return [
        Section("خلاصه", [ReportRow("ارزش ناخالص", closing_irr=str(total))]),
        Section(TITLES[kind], rows),
    ], ("owned_stock_gross_value",)


def _aging(
    session: Session, access: CompanyAccess, basis: ledger_reports.Basis, kind: Kind
) -> Output:
    items = settlements.open_items(
        session,
        access,
        direction="receipt" if kind == "receivables-aging" else "payment",
        as_of=basis.end_date,
        branch_id=basis.branch_id,
    )
    groups: dict[str, list[ReportRow]] = defaultdict(list)
    for item in items:
        groups[item.aging_bucket].append(
            ReportRow(
                item.counterparty_name,
                closing_irr=item.open_irr,
                reference=item.invoice_reference,
                document_date=item.due_date,
                source_id=item.invoice_id,
                status=item.aging_bucket,
            )
        )
    totals = [
        ReportRow(label, closing_irr=str(sum(int(row.closing_irr or 0) for row in groups[key])))
        for key, label in AGING.items()
    ]
    reasons = ("missing_invoice_due_date",) if groups["no_due_date"] else ()
    return [
        Section("خلاصه", totals),
        *(Section(AGING[key], rows) for key, rows in groups.items() if rows),
    ], reasons


def _budget(session: Session, access: CompanyAccess, basis: ledger_reports.Basis) -> Output:
    period = (
        session.get(FiscalPeriod, (access.company_id, basis.fiscal_year))
        if basis.fiscal_year
        else None
    )
    if period is None or (period.start_date, period.end_date) != (basis.start_date, basis.end_date):
        raise InvalidInputError(
            "purchase budget requires a full configured fiscal year", field_name="start_date"
        )
    try:
        result = purchases.variance(
            session,
            access,
            purchases.Scope(period.fiscal_year, basis.branch_id),
            scenario_version=None,
        )
    except NotFoundError:
        return [], ("missing_purchase_budget",)
    approved = result.approved[0] if result.approved else None
    original = result.original[0] if result.original else None
    actual = result.usage.actual_irr
    return [
        Section(
            TITLES["purchase-budget"],
            [
                ReportRow(
                    "بودجهٔ مصوب نخست", closing_irr=money(original.limit_irr) if original else None
                ),
                ReportRow(
                    "بودجهٔ مصوب جاری",
                    closing_irr=money(approved.limit_irr) if approved else None,
                    reference=str(approved.version) if approved else None,
                ),
                ReportRow("عملکرد خالص", closing_irr=money(actual)),
                ReportRow("تعهدات باز", closing_irr=money(result.usage.committed_irr)),
                ReportRow(
                    "بودجهٔ در دسترس",
                    closing_irr=money(result.usage.available(approved.limit_irr))
                    if approved
                    else None,
                ),
            ],
        )
    ], () if approved else ("missing_purchase_budget",)


def _ledger_schedule(
    session: Session,
    access: CompanyAccess,
    kind: Kind,
    entries: list[Entry],
) -> Output:
    if kind == "branch-performance":
        branch_ids = {entry.revision.branch_id for entry in entries} - {None}
        branches = dict(
            session.execute(
                select(Branch.id, Branch.name).where(
                    Branch.company_id == access.company_id, Branch.id.in_(branch_ids)
                )
            )
            .tuples()
            .all()
        )
        groups: dict[uuid.UUID | None, list[Entry]] = defaultdict(list)
        for entry in entries:
            groups[entry.revision.branch_id].append(entry)
        return [
            Section(
                branches.get(branch_id, "بدون شعبه"),
                [
                    ReportRow(row.label, change_irr=row.change_irr, branch_id=branch_id)
                    for row in statement_rows.financial_rows("profit-and-loss", scope)[0].rows
                ],
            )
            for branch_id, scope in sorted(groups.items(), key=lambda item: str(item[0]))
        ], ()

    prefixes = {
        "sales": ("601", "602"),
        "sales-discounts": (SALES_DISCOUNT_ACCOUNT_PREFIX,),
        "payroll": ("10403", "30202", "30203", "30204", "40201", "80201", "80202", "80203"),
        "tax": ("10401", "10402", "30201", "30202", "30205", "30401", "80501"),
    }[kind]
    sign = -1 if kind == "sales" else 1
    closing = statement_rows.closing_ids_for(entries)
    rows = [
        _journal_row(entry, entry.line.account_title, str(sign * entry.debit))
        for entry in entries
        if entry.line.account_code.startswith(prefixes) and entry.journal.id not in closing
    ]
    return [_summary(rows), Section(TITLES[kind], rows)], ()


def _commitments(
    session: Session, access: CompanyAccess, basis: ledger_reports.Basis,
) -> Output:
    rows = commitments.list_commitments(
        session, access, kind=None, due_through=None, offset=0, limit=None,
        overlaps_from=basis.start_date, overlaps_through=basis.end_date, branch_id=basis.branch_id,
    )
    return [Section(
        TITLES["treasury-commitments"],
        [
            ReportRow(
                row.reference, change_irr=row.amount_irr, reference=row.kind,
                document_date=row.document_date, interval_end_date=row.maturity_date,
                source_id=row.id, branch_id=row.branch_id, status=row.status,
            )
            for row in rows
        ],
    )], ("commitment_status_at_calculation",)


def generate(  # noqa: PLR0911 - each source owns its reporting contract
    session: Session,
    access: CompanyAccess,
    basis: ledger_reports.Basis,
    kind: Kind,
) -> Output:
    for module in MODULES[kind]:
        access.require(module, "view")
    if kind in {"receivables-aging", "payables-aging"}:
        return _aging(session, access, basis, kind)
    if kind in {"stock-movements", "stock-valuation"}:
        return _stock(session, access, basis, kind)
    if kind == "treasury-commitments":
        return _commitments(session, access, basis)
    if kind == "checks":
        rows = checks.list_checks(
            session,
            access,
            due_from=basis.start_date,
            due_through=basis.end_date,
            direction=None,
            branch_id=basis.branch_id,
            offset=0,
            limit=None,
        )
        return [
            Section(
                TITLES[kind],
                [
                    ReportRow(
                        "چک دریافتی" if row.direction == "receipt" else "چک پرداختی",
                        closing_irr=row.amount_irr,
                        reference=row.reference,
                        document_date=row.due_date,
                        branch_id=row.branch_id,
                        source_id=row.id,
                        status=row.status,
                    )
                    for row in rows
                ],
            )
        ], ("check_status_at_calculation",)
    if kind == "fixed-assets":
        if basis.branch_id is not None:
            raise InvalidInputError(
                "fixed asset reconciliation uses the authorized company scope",
                field_name="branch_id",
            )
        result = assets.reconciliation(session, access, basis.end_date)
        return [
            Section(
                TITLES[kind],
                [
                    ReportRow(
                        row.account_title,
                        opening_irr=row.register_irr,
                        change_irr=row.difference_irr,
                        closing_irr=row.ledger_irr,
                        reference=row.account_code,
                        account_id=row.account_id,
                        status=row.control,
                    )
                    for row in result.accounts
                ],
            )
        ], result.coverage_limits
    if kind == "purchase-budget":
        return _budget(session, access, basis)
    all_entries = statement_rows.entries(session, access, basis)
    activity = [
        entry for entry in all_entries if not entry.before and not entry.revision.is_opening
    ]
    if kind in {"purchase-invoices", "trade-returns"}:
        return _posted_documents(session, access, kind, activity)
    if kind == "item-margins":
        return _item_margins(session, access, activity)
    if kind == "branch-performance":
        return _ledger_schedule(session, access, kind, all_entries)
    return _ledger_schedule(session, access, kind, activity)

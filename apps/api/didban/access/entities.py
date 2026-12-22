"""Business registers and the module permissions used before D58.

The parent records the legacy grant for a data-preserving migration. It is
not an inheritance rule for an explicitly configured access profile.
"""

# Persian business entity names are intentional.
# ruff: noqa: RUF001
from __future__ import annotations

from collections.abc import Iterable
from typing import Final

# identifier: (legacy module, Persian register name, supported actions)
ENTITIES: Final = {
    "access_profiles": ("members", "پروفایل‌های دسترسی", "view create edit export"),
    "access_audit": ("members", "سابقهٔ دسترسی", "view export"),
    "tax_units": ("company_settings", "واحدهای مالیاتی", "view edit export"),
    "document_numbering": ("company_settings", "شماره‌گذاری اسناد", "view edit export"),
    "document_templates": ("company_settings", "قالب اسناد", "view edit export"),
    "currencies": ("company_settings", "ارزها", "view edit export"),
    "exchange_rates": ("company_settings", "نرخ ارز", "view edit"),
    "model_usage": ("company_settings", "مصرف مدل", "view"),
    "account_roles": ("chart_of_accounts", "حساب‌های پیش‌فرض", "view edit"),
    "journal_range_locks": ("periods", "قفل بازهٔ اسناد", "view create approve"),
    "fiscal_close_cases": ("reconciliation", "موارد بستن دوره", "view create edit approve"),
    "close_packages": ("reports", "بستهٔ بستن دوره", "view create approve export"),
    "opening_balances": ("journals", "مانده‌های افتتاحیه", "view create import"),
    "period_adjustments": ("journals", "تعدیلات دوره", "view create edit"),
    "projects": ("dimensions", "پروژه‌ها", "view create edit delete import export"),
    "cost_centers": ("dimensions", "مراکز هزینه", "view create edit delete import export"),
    "sales_channels": ("dimensions", "کانال‌های فروش", "view create edit delete import export"),
    "commercial_profiles": ("counterparties", "مشخصات تجاری طرف حساب", "view edit"),
    "purchase_orders": ("purchasing", "سفارش‌های خرید", "view create approve import export"),
    "sales_orders": ("sales", "سفارش‌های فروش", "view create approve import export"),
    "purchase_invoices": ("purchasing", "فاکتورهای خرید کالا", "view create approve import export"),
    "service_purchase_invoices": (
        "purchasing",
        "فاکتورهای خرید خدمات",
        "view create approve import export",
    ),
    "sales_invoices": (
        "sales",
        "فاکتورهای فروش",
        "view create approve import export approve_discount",
    ),
    "purchase_returns": ("purchasing", "برگشت از خرید", "view create approve export"),
    "sales_returns": ("sales", "برگشت از فروش", "view create approve export"),
    "sales_quotes": ("sales", "پیش‌فاکتورهای فروش", "view create approve"),
    "purchase_requisitions": ("purchasing", "درخواست‌های خرید", "view create approve"),
    "supplier_quotes": ("purchasing", "پیشنهادهای تأمین‌کننده", "view create"),
    "purchase_shipments": ("purchasing", "محموله‌های خرید", "view create"),
    "purchase_workflow": ("purchasing", "گردش خرید", "view"),
    "sales_commissions": ("sales", "پورسانت فروش", "view create approve_commission"),
    "commercial_contracts": ("sales", "قراردادهای تجاری", "view create"),
    "price_rules": ("sales", "قواعد قیمت‌گذاری", "view create"),
    "customer_credit": ("sales", "اعتبار مشتریان", "view approve"),
    "stock_receipts": ("inventory", "رسید انبار", "view create approve export"),
    "stock_dispatches": ("inventory", "حواله انبار", "view create approve export"),
    "stock_balances": ("inventory", "موجودی و کاردکس انبار", "view export"),
    "stock_documents": ("inventory", "اسناد گردش انبار", "view export"),
    "stock_monitoring": ("inventory", "پایش موجودی انبار", "view export"),
    "inventory_profiles": ("inventory", "مشخصات موجودی کالا", "view create edit"),
    "item_units": ("inventory", "واحدهای جایگزین کالا", "view create"),
    "item_barcodes": ("inventory", "بارکدهای کالا", "view create"),
    "stock_lots": ("inventory", "سری‌ها و بچ کالا", "view create edit"),
    "stocktakes": ("inventory", "انبارگردانی", "view create approve"),
    "stock_reservations": ("inventory", "رزروهای موجودی", "view create edit"),
    "stock_transfers": ("inventory", "انتقال‌های انبار", "view create approve"),
    "consignments": ("inventory", "کالاهای امانی", "view create approve"),
    "stock_allowances": ("inventory", "تعدیلات ارزش موجودی", "view create approve"),
    "stock_promotions": ("inventory", "هدایای کالایی", "view create approve"),
    "stock_quality": ("inventory", "قرنطینه و وضعیت کیفی", "view create edit"),
    "replenishment": ("inventory", "سیاست و پیشنهاد تأمین", "view edit import"),
    "purchase_costs": ("inventory", "هزینه‌های خرید", "view create approve export"),
    "linked_purchase_costs": ("inventory", "اصلاح هزینه‌های خرید", "view create approve"),
    "purchase_transit": ("inventory", "کالای خرید در راه", "view create approve"),
    "opening_inventory": ("inventory", "موجودی افتتاحیه", "view import approve"),
    "customer_receipts": ("settlements", "دریافت از مشتریان", "view create approve import export"),
    "supplier_payments": (
        "settlements",
        "پرداخت به تأمین‌کنندگان",
        "view create approve import export",
    ),
    "receivables": ("settlements", "مطالبات باز", "view export"),
    "payables": ("settlements", "بدهی‌های باز", "view export"),
    "payment_promises": ("settlements", "وعده‌های پرداخت", "view edit"),
    "settlement_adjustments": ("settlements", "تعدیلات تسویه", "view create approve"),
    "advance_applications": ("settlements", "تخصیص پیش‌دریافت و پیش‌پرداخت", "view create approve"),
    "opening_invoices": ("settlements", "مطالبات و بدهی‌های افتتاحیه", "view import"),
    "treasury_transfers": ("treasury", "انتقال وجه", "view create approve"),
    "checkbooks": ("treasury", "دسته‌چک‌ها", "view create export"),
    "checks": ("treasury", "چک‌ها", "view create approve import export"),
    "treasury_documents": ("treasury", "اسناد عملیات نقدی", "view create approve"),
    "payment_channels": ("treasury", "کانال‌های پرداخت", "view create"),
    "channel_receipts": ("treasury", "دریافت‌های کانال پرداخت", "view create approve"),
    "treasury_commitments": ("treasury", "تسهیلات و تعهدات", "view create"),
    "cash_activity": ("treasury", "گردش بانک و صندوق", "view"),
    "cash_balances": ("treasury", "ماندهٔ نقدینگی", "view approve"),
    "liquidity_floor": ("treasury", "کف نقدینگی", "view edit"),
    "cash_forecasts": ("treasury", "پیش‌بینی نقدینگی", "view create"),
    "invoice_revaluation": ("treasury", "تسعیر صورت‌حساب‌ها", "view create approve"),
    "instrument_revaluation": ("treasury", "تسعیر بانک و صندوق", "view create approve"),
    "employees": ("payroll", "کارکنان", "view create edit delete import export"),
    "employment_agreements": ("payroll", "قراردادهای استخدامی", "view create edit import export"),
    "attendance": ("payroll", "کارکرد کارکنان", "view create edit import export"),
    "payslips": ("payroll", "فیش‌های حقوق", "view create approve post"),
    "payroll_payments": ("payroll", "پرداخت حقوق", "view create edit approve post export"),
    "employee_loans": ("payroll", "وام و مساعده کارکنان", "view create approve post"),
    "payroll_remittances": ("payroll", "پرداخت کسورات حقوق", "view create approve post"),
    "insurance_lists": ("payroll", "لیست بیمه", "view create approve export"),
    "payroll_tax_lists": ("payroll", "لیست مالیات حقوق", "view create approve export"),
    "asset_categories": ("fixed_assets", "گروه‌های دارایی ثابت", "view create"),
    "asset_register": ("fixed_assets", "دارایی‌های ثابت", "view create edit"),
    "asset_custody": ("fixed_assets", "تحویل و جابه‌جایی دارایی", "view edit"),
    "asset_depreciation": ("fixed_assets", "استهلاک دارایی", "view create approve"),
    "asset_retirement": ("fixed_assets", "واگذاری دارایی", "view create edit approve"),
    "asset_impairment": ("fixed_assets", "کاهش ارزش دارایی", "view create approve"),
    "asset_reconciliation": ("fixed_assets", "مغایرت دارایی ثابت", "view"),
    "bank_statement_lines": ("reconciliation", "گردش صورتحساب بانکی", "view create import export"),
    "bank_reconciliation": ("reconciliation", "تطبیق بانک", "view edit approve export"),
    "inventory_reconciliation": ("reconciliation", "مغایرت انبار", "view"),
    "counterparty_reconciliation": ("reconciliation", "مغایرت طرف حساب", "view"),
    "payout_reconciliation": ("reconciliation", "مغایرت درگاه پرداخت", "view"),
    "vat_rules": ("tax", "قواعد ارزش افزوده", "view create edit approve"),
    "vat_reconciliation": ("tax", "مغایرت ارزش افزوده", "view"),
    "fiscal_comparisons": ("tax", "تطبیق صورتحساب مالیاتی", "view import approve"),
    "standard_reports": ("reports", "گزارش‌های استاندارد", "view export"),
    "report_studio": ("reports", "گزارش‌ساز و داشبورد", "view create edit delete approve export"),
    "report_deliveries": ("reports", "تحویل گزارش", "view create edit export"),
    "finance_automation": ("reports", "خودکارسازی مالی", "view create edit"),
    "finance_work_cases": ("reports", "موارد پیگیری مالی", "view create edit"),
    "collection_review": ("reports", "تحلیل وصول مطالبات", "view create"),
    "profitability": ("reports", "تحلیل سودآوری", "view"),
    "delivery_margin": ("reports", "تحلیل حاشیه تحویل", "view"),
    "discount_scenarios": ("reports", "تحلیل تخفیف", "view"),
    "idle_stock": ("reports", "تحلیل موجودی راکد", "view"),
    "replenishment_analysis": ("reports", "تحلیل تأمین", "view"),
    "data_readiness": ("reports", "آمادگی داده‌ها", "view"),
    "financial_explanations": ("reports", "توضیحات مالی", "view"),
}

ENTITY_ACTIONS: Final = {
    entity: frozenset(actions.split()) for entity, (_, _, actions) in ENTITIES.items()
}
ENTITY_PARENT: Final = {entity: parent for entity, (parent, _, _) in ENTITIES.items()}
ENTITY_LABELS: Final = {entity: label for entity, (_, label, _) in ENTITIES.items()}


def parent_module(entity: str) -> str:
    return ENTITY_PARENT.get(entity, entity)


def expand_legacy_permissions(
    permissions: Iterable[tuple[str, str]],
) -> frozenset[tuple[str, str]]:
    """Expand only historical module grants to the corresponding entity operations."""
    granted = set(permissions)
    for entity, parent in ENTITY_PARENT.items():
        for action in ENTITY_ACTIONS[entity]:
            # Some legacy tables exported under view authority.
            legacy_action = (
                "view"
                if action == "export"
                and parent
                in {
                    "sales",
                    "purchasing",
                    "inventory",
                }
                else action
            )
            if (parent, legacy_action) in granted:
                granted.add((entity, action))
    return frozenset(granted)

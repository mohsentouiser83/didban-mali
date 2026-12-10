"""Internal domain contracts and multi-domain event payloads.

Defines explicit typed boundaries for cross-domain flows (journal posting side-effects,
draft discard notifications, outbox job dispatch, and read-only AI analytical queries)
without introducing runtime overhead or circular service imports.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class JournalPostedEvent:
    """Immutable fact emitted inside the posting transaction after NativeJournal flush."""

    company_id: str
    journal_id: str
    draft_id: str
    draft_version: int
    period_id: str
    posting_date: date
    sequence: int
    digest: str
    actor_id: str
    snapshot: dict[str, Any]
    permission_provenance: dict[str, Any]


@dataclass(frozen=True, slots=True)
class DraftDiscardedEvent:
    """Fact emitted when an unposted accounting draft is discarded."""

    company_id: str
    draft_id: str
    actor_id: str
    reason: str
    previous_version: int


@dataclass(frozen=True, slots=True)
class ProcessingJobEvent:
    """Outbox worker dispatch contract with lease and fence metadata."""

    company_id: str
    job_id: str
    session_id: str
    fence: int
    attempt: int


class JournalPostingListener(Protocol):
    """Contract for domain listeners reacting within the posting transaction."""

    def on_journal_posted(self, event: JournalPostedEvent) -> None:
        """Apply deterministic domain side-effects for a newly posted journal."""


class AnalyticalReadBoundary(Protocol):
    """Marker protocol for strictly read-only analytical and AI evidence services."""

    def assert_read_only(self) -> bool:
        """Confirm the provider performs no financial or state-mutating writes."""


DOMAIN_OWNERSHIP: dict[str, dict[str, Any]] = {
    "platform": {
        "description": "نصب، هویت، نشست، شرکت، عضویت، مجوز، ممیزی، صف outbox و تنظیمات پایه",
        "models": ["models.py", "document_archive_models.py", "numbering_models.py"],
        "services": ["services.py", "security.py", "module_access.py", "worker.py", "numbering_service.py"],
        "allowed_dependencies": [],
    },
    "ledger_and_period": {
        "description": "دفتر اصلی بومی، کدینگ ۴ سطحی، پیش‌نویس، ثبت قطعی، برگشت/جایگزین، دفاتر الکترونیک و دوره مالی",
        "models": ["accounting_models.py", "accounting_setup_models.py", "posting_models.py", "closing_models.py", "period_lock_models.py", "period_checklist_models.py"],
        "services": ["accounting_service.py", "accounting_setup_service.py", "posting_service.py", "closing_service.py", "period_lock_service.py", "electronic_ledgers_service.py"],
        "allowed_dependencies": ["platform", "inventory", "commercial", "treasury", "payroll"],
    },
    "commercial": {
        "description": "پیش‌فاکتور، فاکتور تجاری چندردیفی (D24–D34)، مرجوعی، قرنطینه، اعتبار، قرارداد و مؤدیان",
        "models": ["commercial_models.py", "commercial_doc_models.py", "native_invoice_models.py", "contract_models.py", "moadian_models.py"],
        "services": ["commercial_service.py", "commercial_doc_service.py", "commercial_templates_service.py", "native_invoice_service.py", "contract_service.py", "moadian_service.py"],
        "allowed_dependencies": ["platform", "ledger_and_period", "inventory"],
    },
    "counterparty": {
        "description": "کارت طرف‌حساب، نقش‌های چندگانه، کنترل سقف اعتبار و تطبیق حساب طرف‌حساب",
        "models": ["commercial_models.py", "counterparty_reconciliation_models.py"],
        "services": ["counterparty_service.py", "commercial_service.py", "counterparty_reconciliation_service.py"],
        "allowed_dependencies": ["platform", "ledger_and_period"],
    },
    "inventory": {
        "description": "کالا، واحد، انبار، اتصال کالا به انبار، رسید و خروج، FIFO، کاردکس و انبارگردانی",
        "models": ["inventory_models.py"],
        "services": ["inventory_service.py", "warehouse_voucher_service.py", "stocktaking_service.py"],
        "allowed_dependencies": ["platform", "ledger_and_period"],
    },
    "treasury": {
        "description": "بانک، صندوق، تنخواه، کارت‌خوان، چک، دسته‌چک، سند خزانه، تخصیص و تطبیق بانکی",
        "models": ["treasury_models.py", "cheque_models.py", "petty_cash_models.py", "native_bank_match_models.py", "group_match_models.py", "manual_group_models.py"],
        "services": ["treasury_service.py", "cheque_service.py", "petty_cash_service.py", "native_bank_match_service.py", "reconciliation_service.py", "group_match_service.py", "manual_group_service.py"],
        "allowed_dependencies": ["platform", "ledger_and_period", "commercial"],
    },
    "payroll": {
        "description": "کارکنان، کارگاه بیمه، قرارداد کار، کارکرد، فیش حقوقی، مالیات/بیمه حقوق و پرداخت حقوق",
        "models": ["payroll_models.py"],
        "services": ["payroll_service.py", "payroll_engine.py", "payroll_exports.py", "personnel_service.py"],
        "allowed_dependencies": ["platform", "ledger_and_period"],
    },
    "documents_and_ingestion": {
        "description": "ورود Excel/CSV، آرشیو مدارک، تفسیر ساختار، سؤال پایدار، نوبت پردازش و خروجی",
        "models": ["models.py", "document_archive_models.py", "document_thread_models.py"],
        "services": ["ingestion.py", "normalization.py", "source_intake.py", "workflow.py", "table_import_service.py", "document_archive_service.py", "document_thread_service.py"],
        "allowed_dependencies": ["platform", "ledger_and_period", "commercial", "inventory"],
    },
    "reporting_and_analysis": {
        "description": "صورت‌های مالی، گزارش‌ساز، ابعاد، سودآوری پروژه، پیش‌بینی نقدینگی، سناریو و کنترل",
        "models": ["native_reporting_models.py", "report_builder_models.py", "dimensions_models.py", "native_forecast_models.py", "native_scenario_models.py", "native_control_models.py", "control_models.py"],
        "services": ["native_reporting_service.py", "report_studio_service.py", "report_builder_service.py", "dimensions_service.py", "project_profitability_service.py", "native_forecast_service.py", "native_scenario_service.py", "sales_overview_service.py", "control_service.py", "native_control_service.py", "financial_decomposition_service.py"],
        "allowed_dependencies": ["platform", "ledger_and_period", "commercial", "inventory", "treasury", "payroll"],
    },
    "bot_and_ai": {
        "description": "اتصال تلگرام/بله، دریافت/استخراج رسانه، تأیید مستقل بات، درگاه مدل و دستیار تحلیلی/عملیاتی",
        "models": ["bot_intake_models.py", "bot_extraction_models.py", "bot_posting_models.py", "bot_notification_models.py"],
        "services": ["bot_service.py", "bot_intake_service.py", "bot_extraction_service.py", "bot_posting_service.py", "model_gateway.py", "analytical_orchestrator.py", "analytical_explanations.py", "financial_evidence_service.py", "operational_orchestrator.py", "assistant_service.py"],
        "allowed_dependencies": ["platform", "ledger_and_period", "commercial", "treasury", "reporting_and_analysis"],
    },
}

ENTITY_CONTRACTS: dict[str, dict[str, Any]] = {
    "CommercialCounterparty": {
        "table": "commercial_counterparties",
        "owner": "counterparty",
        "kind": "master",
        "lifecycle": ("active", "inactive"),
        "relations": ["commercial_counterparty_roles", "commercial_documents", "treasury_documents", "cheques"],
    },
    "ProformaInvoice": {
        "table": "proforma_invoices",
        "owner": "commercial",
        "kind": "nonfinancial_source",
        "lifecycle": ("draft", "issued", "conversion_pending", "converted", "expired", "cancelled"),
        "relations": ["commercial_documents.proforma_id"],
    },
    "CommercialDocument": {
        "table": "commercial_documents",
        "owner": "commercial",
        "kind": "commercial_source",
        "lifecycle": ("draft", "posted", "partially_returned", "fully_returned", "reversed", "discarded"),
        "relations": ["commercial_document_lines", "native_journals", "native_invoices", "commercial_returns"],
    },
    "CommercialDocumentLine": {
        "table": "commercial_document_lines",
        "owner": "commercial",
        "kind": "commercial_source_line",
        "lifecycle": ("immutable_after_post",),
        "relations": ["commercial_documents", "inventory_movements.document_line_id", "native_journal_lines"],
    },
    "CommercialReturn": {
        "table": "commercial_returns",
        "owner": "commercial",
        "kind": "commercial_source",
        "lifecycle": ("draft", "posted", "reversed", "discarded"),
        "relations": ["commercial_documents", "commercial_return_lines", "counterparty_credits"],
    },
    "CounterpartyCredit": {
        "table": "counterparty_credits",
        "owner": "commercial",
        "kind": "credit_balance",
        "lifecycle": ("open", "partially_used", "consumed", "refunded", "reversed"),
        "relations": ["commercial_returns", "counterparty_credit_applications"],
    },
    "OperationDraft": {
        "table": "accounting_operations",
        "owner": "ledger_and_period",
        "kind": "immutable_origin",
        "lifecycle": ("created",),
        "relations": ["accounting_drafts", "native_invoices", "inventory_movements"],
    },
    "Draft": {
        "table": "accounting_drafts",
        "owner": "ledger_and_period",
        "kind": "versioned_draft",
        "lifecycle": ("draft", "posted", "discarded"),
        "relations": ["native_journals", "accounting_operations"],
    },
    "NativeJournal": {
        "table": "native_journals",
        "owner": "ledger_and_period",
        "kind": "immutable_fact",
        "lifecycle": ("posted", "reversed_by_link", "replaced_by_link"),
        "relations": ["native_journal_lines", "inventory_movements", "treasury_documents"],
    },
    "InventoryMovement": {
        "table": "inventory_movements",
        "owner": "inventory",
        "kind": "immutable_fact",
        "lifecycle": ("posted",),
        "relations": ["inventory_items", "inventory_warehouses", "native_journals", "accounting_operations"],
    },
    "NativeInvoice": {
        "table": "native_invoices",
        "owner": "commercial",
        "kind": "settlement_metadata",
        "lifecycle": ("active", "reversed_source"),
        "relations": ["accounting_operations", "native_invoice_terms", "native_invoice_allocations", "treasury_allocations"],
    },
    "TreasuryDocument": {
        "table": "treasury_documents",
        "owner": "treasury",
        "kind": "treasury_source",
        "lifecycle": ("draft", "posted", "reversed"),
        "relations": ["treasury_tool_lines", "native_journals"],
    },
    "TreasuryAllocation": {
        "table": "treasury_allocations",
        "owner": "treasury",
        "kind": "allocation",
        "lifecycle": ("reserved_draft", "effective_posted", "reversed"),
        "relations": ["treasury_tool_lines", "native_invoices"],
    },
    "Cheque": {
        "table": "cheques",
        "owner": "treasury",
        "kind": "treasury_instrument",
        "lifecycle": ("received", "issued", "deposited", "cleared", "returned", "endorsed", "cancelled"),
        "relations": ["cheque_events", "cheque_clearances", "treasury_tool_lines"],
    },
}

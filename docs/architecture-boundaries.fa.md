> طبقه‌بندی مستند — ۲۰۲۶/۱۲/۰۸: مرجع جاری معماری و مرز دامنه‌ها بر مبنای کد `apps/api/didban` و `apps/web`. این سند نقشهٔ مالکیت و قواعد وابستگی را تعیین می‌کند و جایگزین قرارداد مالی یا گزارش وضعیت اجرا نیست.

# مرزهای دامنه و قراردادهای معماری (فاز ۱)

این سند مرز دامنه‌های موجود در مونولیت ماژولار دیدبان مالی را بر اساس کد واقعی مشخص می‌کند و جلوی ایجاد coupling تازه، چرخه‌های import جدید و دسترسی دورزننده به لایه‌های حساس را می‌گیرد.

---

## ۱. لایه‌بندی مجاز در بک‌اند (`apps/api/didban`)

| لایه | ماژول‌ها | مسئولیت مجاز | موارد ممنوع |
|---|---|---|---|
| **API / Routes** | `api.py`، `http.py`، `routes/*.py` | اعتبارسنجی ورودی (`*_schemas.py`)، نشست/CSRF/Idempotency (`access`, `mutate`)، کنترل مجوز endpoint، فراخوانی سرویس و قالب پاسخ | نوشتن منطق مالی یا محاسبهٔ مبلغ/موجودی؛ افزودن import تازه به `*_models.py` یا `db.py` |
| **Application / Orchestration** | `posting_service.py`، `workflow.py`، `worker.py`، `operational_orchestrator.py`، `analytical_orchestrator.py` | هماهنگی use case، مرز تراکنش، کنترل نسخه و `digest`، مدیریت `lease`/`fence` | دورزدن مجوز جاری در زمان commit؛ ثبت قطعی یا تأیید گزارش از متن آزاد AI |
| **Domain Services** | `*_service.py`، `payroll_engine.py`، `finance.py`، `reconciliation.py` | قواعد قطعی مالی، `Decimal`، کنترل‌های دامنه و تولید اثر/پیش‌نویس | import کردن `routes/*` یا `api.py`؛ ایجاد چرخهٔ جدید بین سرویس‌ها |
| **Data Access & Schema** | `db.py`، `models.py`، `*_models.py`، `schema_readiness.py` | تعریف مدل‌های ORM، قیود شرکت/تغییرناپذیری، `Money` و سیاست‌های RLS | اجرای قواعد تجاری یا دسترسی مستقیم به مدل دامنهٔ دیگر بدون سرویس مالک |

---

## ۲. نقشهٔ مالکیت دامنه‌ها (بر مبنای کد واقعی)

| دامنه | مالکیت مدل/جدول شاخص | سرویس‌های اصلی | وابستگی‌های مجاز |
|---|---|---|---|
| **پلتفرم و هسته (`platform`)** | `models.py` (`users`, `login_sessions`, `companies`, `memberships`, `outbox_jobs`, `idempotency_keys`, `audit_events`)، `numbering_models.py` | `services.py`، `security.py`، `module_access.py`، `worker.py`، `numbering_service.py` | ندارد (پایهٔ مشترک) |
| **دفتر و دوره (`ledger_and_period`)** | `accounting_models.py`، `accounting_setup_models.py`، `posting_models.py`، `closing_models.py`، `period_lock_models.py`، `period_checklist_models.py` | `accounting_service.py`، `accounting_setup_service.py`، `posting_service.py`، `closing_service.py`، `period_lock_service.py`، `electronic_ledgers_service.py` | `platform` و فراخوانی قراردادهای ثبت پس از تایید (`inventory`, `commercial`, `treasury`, `payroll`) |
| **خریدوفروش و مؤدیان (`commercial`)** | `commercial_models.py`، `commercial_doc_models.py`، `native_invoice_models.py`، `contract_models.py`، `moadian_models.py` | `commercial_service.py`، `commercial_doc_service.py`، `native_invoice_service.py`، `contract_service.py`، `moadian_service.py` | `platform`، `ledger_and_period`، `inventory` |
| **طرف‌حساب (`counterparty`)** | `commercial_models.py` (`CommercialCounterparty`, `CommercialCounterpartyRole`)، `counterparty_reconciliation_models.py` | `commercial_service.py`، `counterparty_reconciliation_service.py` | `platform`، `ledger_and_period` |
| **موجودی و انبار (`inventory`)** | `inventory_models.py` (`InventoryItem`, `InventoryUnit`, `InventoryWarehouse`, `InventoryWarehouseItem`, `InventoryMovement`) | `inventory_service.py`، `warehouse_voucher_service.py`، `stocktaking_service.py` | `platform`، `ledger_and_period` |
| **خزانه، چک و تطبیق (`treasury`)** | `treasury_models.py`، `cheque_models.py`، `petty_cash_models.py`، `native_bank_match_models.py`، `group_match_models.py`، `manual_group_models.py` | `treasury_service.py`، `cheque_service.py`، `petty_cash_service.py`، `native_bank_match_service.py`، `reconciliation_service.py`، `group_match_service.py`، `manual_group_service.py` | `platform`، `ledger_and_period`، `commercial` |
| **حقوق و پرسنل (`payroll`)** | `payroll_models.py` (`Employee`, `EmployeeContract`, `CompanyPayrollWorkshop`, `PayrollRun`, `PayrollSlip`, `PersonnelRecord`) | `payroll_service.py`، `payroll_engine.py`، `payroll_exports.py`، `personnel_service.py` | `platform`، `ledger_and_period` |
| **اسناد و ورود داده (`documents_and_ingestion`)** | `models.py` (`ProcessingSession`, `SourceFile`, `SourceRow`, `Interpretation`, `ProcessingIssue`)، `import_models.py` (`ImportSession`, `ImportFile`, `ImportFileProfile`, `ImportInterpretation`, `ImportValidation`, `ImportQuestion`, `ImportConfirmation`, `ImportRowEvidence`)، `document_archive_models.py`، `document_thread_models.py` | `ingestion.py`، `normalization.py`، `source_intake.py`، `workflow.py`، `table_import_service.py`، `import_profile_service.py`، `import_interpretation_service.py`، `routes/imports.py`، `document_archive_service.py`، `document_thread_service.py` | `platform`، `ledger_and_period`، `commercial`، `inventory`، `payroll` فقط با مجوز مستقل |
| **گزارش و تحلیل (`reporting_and_analysis`)** | `native_reporting_models.py`، `report_builder_models.py`، `dimensions_models.py`، `native_forecast_models.py`، `native_scenario_models.py`، `native_control_models.py`، `control_models.py` | `native_reporting_service.py`، `report_studio_service.py`، `report_builder_service.py`، `dimensions_service.py`، `project_profitability_service.py`، `native_forecast_service.py`، `native_scenario_service.py`، `control_service.py`، `financial_decomposition_service.py` | `platform`، `ledger_and_period`، `commercial`، `inventory`، `treasury`، `payroll` (فقط خواندنی برای گزارش‌ها) |
| **بات و AI (`bot_and_ai`)** | `bot_intake_models.py`، `bot_extraction_models.py`، `bot_posting_models.py`، `bot_notification_models.py` | `bot_service.py`، `bot_intake_service.py`، `bot_extraction_service.py`، `bot_posting_service.py`، `model_gateway.py`، `analytical_orchestrator.py`، `analytical_explanations.py`، `financial_evidence_service.py`، `operational_orchestrator.py`، `assistant_service.py` | `platform`، `reporting_and_analysis` (تحلیل فقط خواندنی)؛ برای تهیهٔ پیش‌نویس یا ثبت از مسیر صریح `posting_service` (فقط `bot_posting_service`) |

---

## ۳. قراردادهای چنددامنه‌ای واقعی

قراردادهای تایپ‌شده در [domain_contracts.py](file:///Users/mohsentouiserkani/Projects/didban-mali/apps/api/didban/domain_contracts.py) تعریف شده‌اند:

1. **ثبت قطعی سند (`JournalPostedEvent`)**:
   در تراکنش واحد `posting_service.post_batch` پس از ثبت `NativeJournal` و `NativeJournalLine`، آثار قطعی در دامنه‌های `inventory` (`add_posted_movement`)، `commercial` (`on_commercial_journal_posted`)، `payroll` (`on_payroll_payment_posted`) و `treasury` (`on_treasury_journal_posted`) با حفظ تاریخچه و بدون تکرار اعمال می‌شوند.
2. **کنارگذاشتن پیش‌نویس (`DraftDiscardedEvent`)**:
   `posting_service.discard_draft` وضعیت پیش‌فاکتور در حال تبدیل (`conversion_pending`) را از طریق `on_commercial_draft_discarded` به حالت قبلی بازمی‌گرداند.
3. **صف پردازش پس‌زمینه (`ProcessingJobEvent`)**:
   `worker.py` با `lease`، `fence` افزایشی و بازاعتبارسنجی مجوز در لحظهٔ اجرا، کارهای `outbox_jobs` را به `workflow.process` تحویل می‌دهد.
4. **مرز خواندنی AI (`AnalyticalReadBoundary`)**:
   ماژول‌های تحلیلی و دستیار (`analytical_orchestrator.py`، `analytical_explanations.py`، `financial_evidence_service.py`، `financial_decomposition_service.py`، `assistant_service.py`) حق import کردن سرویس‌های تغییردهندهٔ مالی (`posting_service`، `treasury_service`، `commercial_doc_service`، `inventory_service`، `payroll_service`، `closing_service`) را ندارند. `operational_orchestrator.py` نیز تنها می‌تواند پیش‌نویس آماده کند و مجاز به فراخوانی `posting_service.post_batch` یا `native_statement_approval_service` نیست.

---

## ۴. ضمانت اجرایی و قابلیت‌های بازنشسته

- **آزمون معماری**: [test_architecture_boundaries.py](file:///Users/mohsentouiserkani/Projects/didban-mali/apps/api/tests/test_architecture_boundaries.py) به‌صورت خودکار با تحلیل AST تمام فایل‌های `apps/api/didban/` موارد زیر را کنترل می‌کند:
  1. نبود هرگونه import از `routes/*` یا `api.py` به داخل سرویس‌ها.
  2. نبود دسترسی سرویس‌های تحلیلی/AI به سرویس‌های تغییردهندهٔ مالی یا فراخوانی ثبت نهایی/تأیید گزارش.
  3. جلوگیری از افزودن چرخهٔ ۲طرفهٔ جدید فراتر از فهرست مشخص ۲۵ چرخهٔ میراثی (چرخهٔ `commercial_doc_service ↔ inventory_service` در فاز ۲ حذف شد).
  4. جلوگیری از افزودن import مستقیم تازه از `routes/*` به `*_models.py` یا `db.py` فراتر از ۳۲ مورد مستند فعلی.
  5. نبود ماژول‌ها یا مسیرهای بازنشستهٔ `company_groups` و `consolidation`.

---

## ۵. قرارداد مالکیت، چرخهٔ عمر و روابط entityهای بازرگانی (فاز ۲)

مرجع کد این جدول در `ENTITY_CONTRACTS` درون [domain_contracts.py](file:///Users/mohsentouiserkani/Projects/didban-mali/apps/api/didban/domain_contracts.py) نگهداری می‌شود:

| موجودیت / جدول | مالک | نوع | چرخهٔ عمر | روابط و پیوندهای کلیدی |
|---|---|---|---|---|
| `CommercialCounterparty` (`commercial_counterparties`) | `counterparty` | منبع اصلی | `active` / `inactive` | نقش‌های چندگانه (`commercial_counterparty_roles`)؛ مرجع در فاکتور، خزانه و چک |
| `ProformaInvoice` (`proforma_invoices`) | `commercial` | منبع غیرمالی | `draft` / `issued` → `conversion_pending` → `converted` / `expired` / `cancelled` | در تبدیل به `commercial_documents.proforma_id` و `converted_operation_id` وصل می‌شود |
| `CommercialDocument` (`commercial_documents`) | `commercial` | منبع تجاری | `draft` → `posted` / `discarded` → `partially_returned` / `fully_returned` / `reversed` | FK به دوره و طرف‌حساب؛ مرجع `native_journals` و `native_invoices` |
| `CommercialDocumentLine` (`commercial_document_lines`) | `commercial` | ردیف تجاری | ثابت پس از ثبت | پیوند به `inventory_movements.document_line_id` و `native_journal_lines` |
| `CommercialReturn` (`commercial_returns`) | `commercial` | منبع مرجوعی | `draft` → `posted` / `discarded` / `reversed` | کاهش ماندهٔ فاکتور و ایجاد `counterparty_credits` |
| `CounterpartyCredit` (`counterparty_credits`) | `commercial` | مانده اعتبار | `open` → `partially_used` → `consumed` / `refunded` / `reversed` | اعمال به فاکتور دیگر از طریق `counterparty_credit_applications` |
| `OperationDraft` (`accounting_operations`) | `ledger_and_period` | منشأ تغییرناپذیر | `created` | یکتایی `(company_id, kind, source_reference)`؛ پیوند ۱ به ۱ با `accounting_drafts` |
| `Draft` (`accounting_drafts`) | `ledger_and_period` | پیش‌نویس نسخه‌دار | `draft` → `posted` / `discarded` | تأیید نسخه و `digest` در `posting_service.post_batch` |
| `NativeJournal` (`native_journals`) | `ledger_and_period` | واقعیت تغییرناپذیر | `posted` (اصلاح با `reversal_of` / `replacement_of`) | سطرهای `native_journal_lines`، `inventory_movements` و `treasury_documents` |
| `InventoryMovement` (`inventory_movements`) | `inventory` | واقعیت تغییرناپذیر | `posted` | FK مرکب به کالا، انبار، سند قطعی و عملیات |
| `NativeInvoice` (`native_invoices`) | `commercial` | متادیتای تسویه | `active` / `reversed_source` | پیوند ۱ به ۱ با `accounting_operations`؛ مبنای تخصیص خزانه |
| `TreasuryDocument` (`treasury_documents`) | `treasury` | منبع خزانه | `draft` → `posted` / `reversed` | دربرگیرندهٔ `treasury_tool_lines` و متصل به `native_journals` |
| `TreasuryAllocation` (`treasury_allocations`) | `treasury` | تخصیص | `reserved_draft` → `effective_posted` / `reversed` | پیوند چندبه‌چند بین `treasury_tool_lines` و `native_invoices` |
| `Cheque` (`cheques`) | `treasury` | ابزار خزانه | `received`/`issued` → `deposited` → `cleared`/`returned`/`endorsed`/`cancelled` | تاریخچه در `cheque_events` و تسویهٔ بانکی در `cheque_clearances` |

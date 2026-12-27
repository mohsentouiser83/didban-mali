"""ORM registry. Every mapped table is imported here."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Integer,
    SmallInteger,
    String,
    Text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.integrations.models import ProviderRequest, ProviderRequestEvent
from didban.persistence.assistant_models import (
    AssistantRequest,
    AssistantRequestEvent,
    AssistantThread,
)
from didban.persistence.automation_models import FinanceAutomationRule, FinanceAutomationRun
from didban.persistence.base import Base, _created, _uuid
from didban.persistence.check_models import Checkbook, CheckCancellation, TreasuryCheck
from didban.persistence.commission_models import SalesCommissionPosting, SalesCommissionTerm
from didban.persistence.commitment_models import LoanInstallment, TreasuryCommitment
from didban.persistence.currency_rate_models import (
    CurrencyRate,
    CurrencyRateConfirmation,
    FxInvoiceRevaluation,
)
from didban.persistence.delivery_models import ReportDelivery
from didban.persistence.finance_work_models import FinanceWorkCase, FinanceWorkEvent
from didban.persistence.fiscal_close_models import (
    FiscalCarryforward,
    FiscalCloseCase,
    FiscalCloseCaseEvent,
)
from didban.persistence.fixed_asset_models import (
    FixedAsset,
    FixedAssetCategory,
    FixedAssetCustody,
    FixedAssetDepreciation,
    FixedAssetImpairment,
    FixedAssetProduction,
    FixedAssetPurchaseUnit,
    FixedAssetRetirement,
    FixedAssetService,
)
from didban.persistence.intake_models import InvoiceIntakeSource, InvoiceIntakeVersion
from didban.persistence.inventory_ledger_models import (
    InventoryAdjustmentConsumption,
    InventoryCarriedLandedCost,
    InventoryCostLayer,
    InventoryItemBarcode,
    InventoryItemProfile,
    InventoryLandedCostConsumption,
    InventoryLayerAdjustment,
    InventoryLayerConsumption,
    InventoryLot,
    InventoryMovement,
    InventoryPostingCounter,
    InventoryReservation,
    InventoryStockBalance,
    InventoryUnitConversion,
    InventoryValuationAllowance,
    PurchaseCostDocument,
    PurchaseCostLine,
)
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.liquidity_models import (
    CashBalanceVerification,
    CashForecastSnapshot,
    OperatingCashFloor,
)
from didban.persistence.master_data_models import (
    CompanyCurrency,
    CounterpartyCommercialProfile,
    MasterDataRecord,
    MeasurementUnit,
    OpeningBalanceInput,
)
from didban.persistence.messenger_models import MessengerPairing
from didban.persistence.payroll_models import (
    EmployeeLoan,
    EmployeeLoanEvent,
    EmploymentAgreement,
    MonthlyWork,
    PayrollAnnualRules,
    PayrollAttendance,
    PayrollBenefitApproval,
    PayrollDeductionList,
    PayrollDeductionListApproval,
    PayrollPayment,
    PayrollSlip,
)
from didban.persistence.period_close_package_models import (
    PeriodClosePackage,
    PeriodClosePackageApproval,
    PeriodClosePackageJournal,
)
from didban.persistence.purchase_budget_models import (
    PurchaseBudget,
    PurchaseBudgetApproval,
    PurchaseBudgetOrderDecision,
    PurchaseBudgetVersion,
)
from didban.persistence.purchase_invoice_models import (
    PurchaseInvoiceAllocation,
    PurchaseInvoicePayable,
    PurchaseReturnPosting,
)
from didban.persistence.reconciliation_models import (
    BankStatementLine,
    ReconciliationExplanation,
    ReconciliationMatch,
    ReconciliationMatchReversal,
)
from didban.persistence.sales_dispatch_models import (
    SalesDispatchAllocation,
    SalesDispatchLine,
    SalesDispatchPosted,
)
from didban.persistence.sales_invoice_models import (
    CustomerPaymentPromise,
    SalesInvoiceAllocation,
    SalesInvoiceDeliveryAllocation,
    SalesInvoiceDeliveryObligation,
    SalesInvoiceReceivable,
    SalesReturnPosting,
)
from didban.persistence.settlement_models import (
    AdvanceApplication,
    OpeningInvoice,
    Settlement,
    SettlementAllocation,
    SettlementPosting,
)
from didban.persistence.stage2_models import (
    CommercialContract,
    CommercialPriceRule,
    InventoryAdjustment,
    InventoryConsignment,
    InventoryLotSerial,
    InventoryReplenishmentPolicy,
    InventoryStocktake,
    InventoryStocktakeLine,
    InventoryValuationAction,
    LegacyCommercialCreditLimit,
    ReplenishmentSuggestion,
    SettlementAdjustment,
    TradeReturn,
    TradeReturnLine,
)
from didban.persistence.studio_models import StudioReport, StudioReportApproval, StudioReportVersion
from didban.persistence.tax_models import FiscalInvoiceComparison, VatRuleApproval, VatRuleVersion
from didban.persistence.trade_document_models import (
    PurchaseInvoiceWithdrawal,
    TradeDocument,
    TradeDocumentLine,
    TradeDocumentMatch,
)
from didban.persistence.trade_models import (
    PurchaseOrderApproval,
    PurchaseRequisition,
    PurchaseShipment,
    PurchaseShipmentEvent,
    PurchaseSupplierQuote,
    SalesOrderConfirmation,
    SalesQuote,
    SalesQuoteConversion,
    TradeOrder,
    TradeOrderLine,
)
from didban.persistence.treasury_models import (
    TreasuryChannel,
    TreasuryChannelReceipt,
    TreasuryChannelReceiptVoid,
    TreasuryDocument,
    TreasuryPayoutAllocation,
    TreasuryPosting,
    TreasuryTransfer,
    TreasuryTransferReversal,
)
from didban.workbooks.models import WorkbookImport, WorkbookImportVersion


class OutboxMessage(Base):
    """Durable external or background work with a stable request identity."""

    __tablename__ = "outbox_messages"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID | None] = _uuid()
    topic: Mapped[str] = mapped_column(String(120))
    request_key: Mapped[str] = mapped_column(String(200))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20))
    attempts: Mapped[int] = mapped_column(Integer)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Organization(Base):
    """The single organization of a private installation."""

    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = _created()


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    display_name: Mapped[str] = mapped_column(String(120))
    passphrase_hash: Mapped[str] = mapped_column(Text)
    is_installation_admin: Mapped[bool] = mapped_column(Boolean)
    is_active: Mapped[bool] = mapped_column(Boolean)
    failed_attempts: Mapped[int] = mapped_column(Integer)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    user_id: Mapped[uuid.UUID] = _uuid()
    token_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created()
    last_seen_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    organization_id: Mapped[uuid.UUID] = _uuid()
    name: Mapped[str] = mapped_column(String(200))
    profile: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class Branch(Base):
    __tablename__ = "branches"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean)
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()


class Membership(Base):
    __tablename__ = "memberships"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    user_id: Mapped[uuid.UUID] = _uuid()
    branch_scope: Mapped[str] = mapped_column(String(10))
    is_active: Mapped[bool] = mapped_column(Boolean)
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()


class AccessProfile(Base):
    __tablename__ = "access_profiles"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    permissions: Mapped[list[list[str]]] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(Integer)


class MembershipProfile(Base):
    __tablename__ = "membership_profiles"

    company_id: Mapped[uuid.UUID] = _uuid()
    membership_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    profile_id: Mapped[str] = mapped_column(String(40), primary_key=True)


class MembershipBranch(Base):
    __tablename__ = "membership_branches"

    company_id: Mapped[uuid.UUID] = _uuid()
    membership_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    branch_id: Mapped[uuid.UUID] = _uuid(primary_key=True)


class PermissionOverride(Base):
    __tablename__ = "permission_overrides"

    company_id: Mapped[uuid.UUID] = _uuid()
    membership_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    module: Mapped[str] = mapped_column(String(40), primary_key=True)
    action: Mapped[str] = mapped_column(String(20), primary_key=True)
    effect: Mapped[str] = mapped_column(String(5))
    granted_by: Mapped[uuid.UUID] = _uuid()
    granted_at: Mapped[datetime] = _created()


class AccessAuditEvent(Base):
    __tablename__ = "access_audit_events"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID | None] = _uuid()
    actor_user_id: Mapped[uuid.UUID | None] = _uuid()
    subject_user_id: Mapped[uuid.UUID | None] = _uuid()
    event: Mapped[str] = mapped_column(String(60))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created()


class SystemActivity(Base):
    __tablename__ = "system_activity"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID | None] = _uuid()
    actor_user_id: Mapped[uuid.UUID | None] = _uuid()
    channel: Mapped[str] = mapped_column(String(16))
    operation: Mapped[str] = mapped_column(String(300))
    method: Mapped[str | None] = mapped_column(String(8))
    status_code: Mapped[int | None] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CompanySettings(Base):
    """Current company settings (D24). Each version is snapshotted."""

    __tablename__ = "company_settings"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(10))
    legal_name: Mapped[str] = mapped_column(String(200))
    national_id: Mapped[str | None] = mapped_column(String(11))
    registration_number: Mapped[str | None] = mapped_column(String(20))
    owner_national_code: Mapped[str | None] = mapped_column(String(10))
    economic_code: Mapped[str | None] = mapped_column(String(14))
    postal_code: Mapped[str | None] = mapped_column(String(10))
    address: Mapped[str | None] = mapped_column(String(500))
    phone: Mapped[str | None] = mapped_column(String(30))
    display_unit: Mapped[str] = mapped_column(String(3))
    fiscal_year_start_month: Mapped[int] = mapped_column(SmallInteger)
    fiscal_calendar_locked: Mapped[bool] = mapped_column(Boolean)
    letterhead_footer: Mapped[str | None] = mapped_column(String(500))
    separate_posting_approval: Mapped[bool] = mapped_column(Boolean)
    logo_storage_key: Mapped[str | None] = mapped_column(String(200))
    logo_sha256: Mapped[str | None] = mapped_column(String(64))
    logo_content_type: Mapped[str | None] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer)
    updated_by: Mapped[uuid.UUID] = _uuid()
    updated_at: Mapped[datetime] = _created()


class CompanySettingsVersion(Base):
    __tablename__ = "company_settings_versions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class BranchInsuranceUnit(Base):
    __tablename__ = "branch_insurance_units"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    branch_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    insurance_code: Mapped[str] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer)
    updated_by: Mapped[uuid.UUID] = _uuid()
    updated_at: Mapped[datetime] = _created()


class BranchTaxUnit(Base):
    __tablename__ = "branch_tax_units"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    branch_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    tax_branch_code: Mapped[str] = mapped_column(String(10))
    postal_code: Mapped[str | None] = mapped_column(String(10))
    address: Mapped[str | None] = mapped_column(String(500))
    version: Mapped[int] = mapped_column(Integer)
    updated_by: Mapped[uuid.UUID] = _uuid()
    updated_at: Mapped[datetime] = _created()


class DocumentNumberSeries(Base):
    """Numbering for one document type in one fiscal year (D24)."""

    __tablename__ = "document_number_series"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    document_type: Mapped[str] = mapped_column(String(40), primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    prefix: Mapped[str] = mapped_column(String(10))
    digits: Mapped[int] = mapped_column(SmallInteger)
    last_number: Mapped[int] = mapped_column(BigInteger)
    version: Mapped[int] = mapped_column(Integer)
    updated_by: Mapped[uuid.UUID] = _uuid()
    updated_at: Mapped[datetime] = _created()


class IssuedDocumentNumber(Base):
    __tablename__ = "issued_document_numbers"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    document_type: Mapped[str] = mapped_column(String(40), primary_key=True)
    source_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger)
    sequence: Mapped[int] = mapped_column(BigInteger)
    number: Mapped[str] = mapped_column(String(30))
    issued_by: Mapped[uuid.UUID] = _uuid()
    issued_at: Mapped[datetime] = _created()


class ArchivedDocumentTemplate(Base):
    """Read-only installation evidence from the retired per-document settings."""

    __tablename__ = "document_templates"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    document_type: Mapped[str] = mapped_column(String(40), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    show_logo: Mapped[bool] = mapped_column(Boolean)
    show_tax_identity: Mapped[bool] = mapped_column(Boolean)
    footer: Mapped[str | None] = mapped_column(String(500))
    version: Mapped[int] = mapped_column(Integer)
    updated_by: Mapped[uuid.UUID] = _uuid()
    updated_at: Mapped[datetime] = _created()


class CompanyChart(Base):
    """The template and template version a company's chart started from (D25)."""

    __tablename__ = "company_charts"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    template_code: Mapped[str] = mapped_column(String(40))
    template_version: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class ChartAccount(Base):
    """A group, general ledger, or subsidiary account (D25)."""

    __tablename__ = "chart_accounts"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    level: Mapped[str] = mapped_column(String(10))
    code: Mapped[str] = mapped_column(String(6))
    parent_id: Mapped[uuid.UUID | None] = _uuid()
    title: Mapped[str] = mapped_column(String(200))
    normal_balance: Mapped[str | None] = mapped_column(String(6))
    detail1_type: Mapped[str | None] = mapped_column(String(20))
    detail1_required: Mapped[bool] = mapped_column(Boolean, default=False)
    detail2_type: Mapped[str | None] = mapped_column(String(20))
    detail2_required: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    has_postings: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()


class ChartAccountRole(Base):
    """An operating role mapped to exactly one subsidiary account (D25)."""

    __tablename__ = "chart_account_roles"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    role: Mapped[str] = mapped_column(String(40), primary_key=True)
    account_id: Mapped[uuid.UUID] = _uuid()
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_by: Mapped[uuid.UUID] = _uuid()
    updated_at: Mapped[datetime] = _created()


class FiscalPeriod(Base):
    """A general ledger posting period spanning the company's fiscal year."""

    __tablename__ = "fiscal_periods"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    requires_opening_sequence: Mapped[bool] = mapped_column(Boolean, server_default=true())
    is_closed: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()


class FiscalPeriodEvent(Base):
    """Append-only audit history of a period's creation and lock changes."""

    __tablename__ = "fiscal_period_events"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    action: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str | None] = mapped_column(String(500))
    actor_id: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class JournalRangeLock(Base):
    __tablename__ = "journal_range_locks"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    start_sequence: Mapped[int | None] = mapped_column(BigInteger)
    end_sequence: Mapped[int | None] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(String(500))
    actor_id: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class JournalRangeReopen(Base):
    __tablename__ = "journal_range_reopens"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    lock_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    reason: Mapped[str] = mapped_column(String(500))
    actor_id: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class FiscalMonth(Base):
    """A monthly posting lock inside a fiscal year (D30)."""

    __tablename__ = "fiscal_months"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    month: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = _created()


class FiscalMonthEvent(Base):
    """Append-only audit history of a month's creation and lock changes."""

    __tablename__ = "fiscal_month_events"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    month: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    action: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str | None] = mapped_column(String(500))
    actor_id: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


REGISTRY: tuple[type[Base], ...] = (
    SalesCommissionTerm,
    SalesCommissionPosting,
    FiscalPeriod,
    FiscalPeriodEvent,
    JournalRangeLock,
    JournalRangeReopen,
    FiscalMonth,
    FiscalMonthEvent,
    OutboxMessage,
    Organization,
    User,
    AuthSession,
    Company,
    Branch,
    Membership,
    MembershipBranch,
    AccessProfile,
    MembershipProfile,
    PermissionOverride,
    AccessAuditEvent,
    SystemActivity,
    CompanySettings,
    CompanySettingsVersion,
    BranchTaxUnit,
    BranchInsuranceUnit,
    DocumentNumberSeries,
    IssuedDocumentNumber,
    ArchivedDocumentTemplate,
    CompanyChart,
    ChartAccount,
    ChartAccountRole,
    CompanyCurrency,
    MasterDataRecord,
    MeasurementUnit,
    OpeningBalanceInput,
    CounterpartyCommercialProfile,
    TradeOrder,
    TradeOrderLine,
    PurchaseOrderApproval,
    PurchaseShipment,
    PurchaseShipmentEvent,
    SalesOrderConfirmation,
    PurchaseRequisition,
    PurchaseSupplierQuote,
    SalesQuote,
    SalesQuoteConversion,
    TradeDocument,
    TradeDocumentLine,
    TradeDocumentMatch,
    PurchaseInvoiceWithdrawal,
    Journal,
    JournalVersion,
    JournalLine,
    PurchaseReceiptLayer,
    PurchaseInvoicePayable,
    PurchaseInvoiceAllocation,
    PurchaseReturnPosting,
    SalesDispatchPosted,
    SalesDispatchLine,
    SalesDispatchAllocation,
    SalesInvoiceReceivable,
    CustomerPaymentPromise,
    SalesInvoiceAllocation,
    SalesReturnPosting,
    SalesInvoiceDeliveryObligation,
    SalesInvoiceDeliveryAllocation,
    OpeningInvoice,
    Settlement,
    SettlementPosting,
    AdvanceApplication,
    SettlementAllocation,
    InventoryItemProfile,
    InventoryUnitConversion,
    InventoryItemBarcode,
    InventoryLot,
    InventoryPostingCounter,
    InventoryMovement,
    InventoryCostLayer,
    InventoryLayerConsumption,
    InventoryLandedCostConsumption,
    InventoryCarriedLandedCost,
    InventoryLayerAdjustment,
    InventoryAdjustmentConsumption,
    InventoryValuationAllowance,
    InventoryReservation,
    InventoryStockBalance,
    PurchaseCostDocument,
    PurchaseCostLine,
    TradeReturn,
    TradeReturnLine,
    InventoryStocktake,
    InventoryStocktakeLine,
    InventoryAdjustment,
    InventoryLotSerial,
    InventoryConsignment,
    InventoryValuationAction,
    CommercialContract,
    CommercialPriceRule,
    LegacyCommercialCreditLimit,
    SettlementAdjustment,
    ReplenishmentSuggestion,
    InventoryReplenishmentPolicy,
    WorkbookImport,
    WorkbookImportVersion,
    BankStatementLine,
    ReconciliationMatch,
    ReconciliationMatchReversal,
    ReconciliationExplanation,
    TreasuryTransfer,
    TreasuryPosting,
    TreasuryTransferReversal,
    Checkbook,
    TreasuryCheck,
    CheckCancellation,
    TreasuryCommitment,
    CashBalanceVerification,
    CashForecastSnapshot,
    OperatingCashFloor,
    EmployeeLoan,
    EmployeeLoanEvent,
    EmploymentAgreement,
    PayrollAttendance,
    MonthlyWork,
    PayrollAnnualRules,
    PayrollBenefitApproval,
    PayrollSlip,
    PayrollPayment,
    PayrollDeductionList,
    PayrollDeductionListApproval,
    FixedAsset,
    FixedAssetCategory,
    FixedAssetCustody,
    FixedAssetDepreciation,
    FixedAssetImpairment,
    FixedAssetProduction,
    FixedAssetPurchaseUnit,
    FixedAssetRetirement,
    FixedAssetService,
    FiscalCarryforward,
    FiscalCloseCase,
    FiscalCloseCaseEvent,
    PeriodClosePackage,
    PeriodClosePackageApproval,
    PeriodClosePackageJournal,
    AssistantThread,
    AssistantRequest,
    AssistantRequestEvent,
    InvoiceIntakeSource,
    InvoiceIntakeVersion,
    FinanceAutomationRule,
    FinanceAutomationRun,
    MessengerPairing,
    ReportDelivery,
    FinanceWorkCase,
    FinanceWorkEvent,
    StudioReport,
    StudioReportVersion,
    StudioReportApproval,
    FiscalInvoiceComparison,
    VatRuleApproval,
    VatRuleVersion,
    PurchaseBudget,
    PurchaseBudgetApproval,
    PurchaseBudgetOrderDecision,
    PurchaseBudgetVersion,
    LoanInstallment,
    TreasuryDocument,
    TreasuryChannel,
    TreasuryChannelReceipt,
    TreasuryChannelReceiptVoid,
    TreasuryPayoutAllocation,
    CurrencyRate,
    CurrencyRateConfirmation,
    FxInvoiceRevaluation,
    ProviderRequest,
    ProviderRequestEvent,
)

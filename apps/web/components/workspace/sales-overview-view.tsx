"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import {
  BankIcon,
  ChartBarIcon,
  CoinsIcon,
  CreditCardIcon,
  FunnelSimpleIcon,
  PackageIcon,
  ReceiptIcon,
  StorefrontIcon,
  TrendUpIcon,
  UsersThreeIcon,
  XIcon,
} from "@phosphor-icons/react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Badge } from "@/components/ui/badge";
import { Button, ButtonLink } from "@/components/ui/button";
import { ColumnFilteredTable, type ListColumn } from "@/components/ui/column-filtered-table";
import { EmptyState, ErrorState, LoadingState, StatusMessage } from "@/components/ui/content-states";
import { Field } from "@/components/ui/field";
import { MetricCardFrame } from "@/components/ui/financial/stat-cards";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { Select, type SelectOption } from "@/components/ui/select";
import { TableCell, TableRow, TableRowHeader } from "@/components/ui/table";
import { Tabs, type TabItem } from "@/components/ui/tabs";
import { docStatusLabel } from "@/hooks/use-commercial-documents";
import { useResource } from "@/hooks/use-resource";
import { useWorkspace } from "@/hooks/workspace";
import {
  buildSalesOverviewUrl,
  type SalesByCounterpartyRow,
  type SalesByItemRow,
  type SalesBySettlementRow,
  type SalesByWarehouseRow,
  type SalesInvoiceRow,
  type SalesOverviewFilters,
  type SalesOverviewResponse,
  type SalesSettlementType,
} from "@/lib/sales-overview";
import { amount, cn, displayDate, persian } from "@/lib/utils";
import { NoCompany, PageHeader, Panel } from "./page-parts";

type BreakdownTab = "items" | "counterparties" | "warehouses" | "settlement" | "invoices";

const SETTLEMENT_BADGE: Record<SalesSettlementType, { label: string; tone: "success" | "warning" | "primary" }> = {
  cash: { label: "نقدی", tone: "success" },
  on_account: { label: "نسیه", tone: "warning" },
  mixed: { label: "ترکیبی", tone: "primary" },
};

const PAYMENT_FILTER_OPTIONS: SelectOption[] = [
  { value: "", label: "همه روش‌های تسویه" },
  { value: "cash", label: "فقط فاکتورهای نقدی" },
  { value: "on_account", label: "فقط فاکتورهای نسیه (غیرنقدی)" },
  { value: "mixed", label: "فقط فاکتورهای ترکیبی" },
  { value: "mode:cash", label: "دارای پرداخت نقدی" },
  { value: "mode:non_cash", label: "دارای بخش غیرنقدی (نسیه / چک)" },
];

const INITIAL_FILTERS: SalesOverviewFilters = {
  periodId: "",
  dateFrom: "",
  dateTo: "",
  paymentFilter: "",
  counterpartyId: "",
  itemId: "",
  warehouseId: "",
};

export function SalesOverviewView() {
  const { company, user } = useWorkspace();
  return company ? <SalesOverviewContent key={`${user?.id}-${company.id}`} companyId={company.id} /> : <NoCompany />;
}

function SalesOverviewContent({ companyId }: { companyId: string }) {
  const { periods, unit } = useWorkspace();
  const [filters, setFilters] = useState<SalesOverviewFilters>(INITIAL_FILTERS);
  const [activeTab, setActiveTab] = useState<BreakdownTab>("items");
  const [selectedLabels, setSelectedLabels] = useState<{ counterparty?: string; item?: string; warehouse?: string }>({});

  const url = buildSalesOverviewUrl(companyId, filters);
  const report = useResource<SalesOverviewResponse>(url);
  const data = report.data;

  const unitLabel = unit === "IRR" ? "ریال" : "تومان";
  const fmt = (val: string | number | null | undefined) => amount(val == null ? "0" : String(val), unit);
  const fmtOptional = (val: string | number | null | undefined) => (val == null ? "ناموجود" : amount(String(val), unit));

  const periodOptions: SelectOption[] = [
    { value: "", label: "همه دوره‌های مالی" },
    ...periods.map((p) => ({ value: p.id, label: p.name })),
  ];

  const counterpartyOptions: SelectOption[] = useMemo(() => {
    const map = new Map<string, string>();
    for (const row of data?.by_counterparty ?? []) {
      map.set(
        row.counterparty_id,
        row.counterparty_code ? `${row.counterparty_name} (${row.counterparty_code})` : row.counterparty_name,
      );
    }
    if (filters.counterpartyId && !map.has(filters.counterpartyId) && selectedLabels.counterparty) {
      map.set(filters.counterpartyId, selectedLabels.counterparty);
    }
    return [
      { value: "", label: "همه طرف‌حساب‌ها" },
      ...Array.from(map.entries()).map(([id, label]) => ({ value: id, label })),
    ];
  }, [data?.by_counterparty, filters.counterpartyId, selectedLabels.counterparty]);

  const itemOptions: SelectOption[] = useMemo(() => {
    const map = new Map<string, string>();
    for (const row of data?.by_item ?? []) {
      if (!row.item_id) continue;
      map.set(row.item_id, row.item_code ? `${row.item_name} (${row.item_code})` : row.item_name);
    }
    if (filters.itemId && !map.has(filters.itemId) && selectedLabels.item) {
      map.set(filters.itemId, selectedLabels.item);
    }
    return [
      { value: "", label: "همه کالاها و خدمات" },
      ...Array.from(map.entries()).map(([id, label]) => ({ value: id, label })),
    ];
  }, [data?.by_item, filters.itemId, selectedLabels.item]);

  const warehouseOptions: SelectOption[] = useMemo(() => {
    const map = new Map<string, string>();
    for (const row of data?.by_warehouse ?? []) {
      if (!row.warehouse_id) continue;
      map.set(row.warehouse_id, row.warehouse_code ? `${row.warehouse_name} (${row.warehouse_code})` : row.warehouse_name);
    }
    if (filters.warehouseId && !map.has(filters.warehouseId) && selectedLabels.warehouse) {
      map.set(filters.warehouseId, selectedLabels.warehouse);
    }
    return [
      { value: "", label: "همه انبارها" },
      ...Array.from(map.entries()).map(([id, label]) => ({ value: id, label })),
    ];
  }, [data?.by_warehouse, filters.warehouseId, selectedLabels.warehouse]);

  const hasActiveFilters = Boolean(
    filters.periodId ||
      filters.dateFrom ||
      filters.dateTo ||
      filters.paymentFilter ||
      filters.counterpartyId ||
      filters.itemId ||
      filters.warehouseId,
  );

  const summary = data?.summary;
  const netSalesNum = Number(summary?.net_sales_irr || 0);
  const cashNum = Number(summary?.cash_amount_irr || 0);
  const nonCashNum = Number(summary?.non_cash_amount_irr || 0);
  const totalSettlement = cashNum + nonCashNum;
  const cashShare = totalSettlement > 0 ? Math.round((cashNum / totalSettlement) * 1000) / 10 : 0;
  const nonCashShare = totalSettlement > 0 ? Math.round((nonCashNum / totalSettlement) * 1000) / 10 : 0;

  const chartData = useMemo(
    () =>
      (data?.by_date ?? []).map((row) => ({
        label: displayDate(row.date),
        cash: Number(row.cash_amount_irr || 0),
        nonCash: Number(row.non_cash_amount_irr || 0),
        total: Number(row.net_amount_irr || 0),
      })),
    [data?.by_date],
  );

  const tabItems: TabItem<BreakdownTab>[] = [
    {
      id: "items",
      label: "بر اساس کالا و خدمت",
      icon: PackageIcon,
      badge: data ? persian(data.by_item.length) : undefined,
    },
    {
      id: "counterparties",
      label: "بر اساس طرف‌حساب",
      icon: UsersThreeIcon,
      badge: data ? persian(data.by_counterparty.length) : undefined,
    },
    {
      id: "warehouses",
      label: "بر اساس انبار",
      icon: StorefrontIcon,
      badge: data ? persian(data.by_warehouse.length) : undefined,
    },
    {
      id: "settlement",
      label: "نقدی و غیرنقدی",
      icon: CreditCardIcon,
      badge: data ? persian(data.by_settlement.filter((s) => s.invoice_count > 0).length) : undefined,
    },
    {
      id: "invoices",
      label: "فهرست فاکتورها",
      icon: ReceiptIcon,
      badge: data ? persian(data.invoices.length) : undefined,
    },
  ];

  const itemColumns: ListColumn<SalesByItemRow>[] = [
    { label: "کد", value: (r) => r.item_code || "—" },
    { label: "کالا / خدمت", value: (r) => r.item_name },
    { label: "نوع", value: (r) => (r.line_kind === "goods" ? "کالا" : "خدمات") },
    { label: "واحد", value: (r) => r.unit },
    { label: "تعداد فروش", numeric: true, value: (r) => persian(r.quantity_sold) },
    { label: "برگشتی", numeric: true, value: (r) => persian(r.quantity_returned) },
    { label: "خالص تعداد", numeric: true, value: (r) => persian(r.net_quantity) },
    { label: `تخفیف (${unitLabel})`, numeric: true, value: (r) => fmt(r.discount_irr) },
    { label: `فروش خالص (${unitLabel})`, numeric: true, value: (r) => fmt(r.net_amount_irr) },
    { label: `بهای تمام‌شده (${unitLabel})`, numeric: true, value: (r) => fmtOptional(r.cost_irr) },
    { label: `سود ناخالص (${unitLabel})`, numeric: true, value: (r) => fmtOptional(r.gross_profit_irr) },
    { label: "سهم", numeric: true, value: (r) => `${persian(r.share_pct)}٪` },
  ];

  const counterpartyColumns: ListColumn<SalesByCounterpartyRow>[] = [
    { label: "کد", value: (r) => r.counterparty_code || "—" },
    { label: "طرف‌حساب", value: (r) => r.counterparty_name },
    { label: "تعداد فاکتور", numeric: true, value: (r) => persian(r.invoice_count) },
    { label: `فروش خالص (${unitLabel})`, numeric: true, value: (r) => fmt(r.net_amount_irr) },
    { label: `برگشتی (${unitLabel})`, numeric: true, value: (r) => fmt(r.returns_total_irr) },
    { label: `نقدی (${unitLabel})`, numeric: true, value: (r) => fmt(r.cash_amount_irr) },
    { label: `غیرنقدی (${unitLabel})`, numeric: true, value: (r) => fmt(r.non_cash_amount_irr) },
    { label: `چک (${unitLabel})`, numeric: true, value: (r) => fmt(r.cheque_amount_irr) },
    { label: `نسیه (${unitLabel})`, numeric: true, value: (r) => fmt(r.on_account_amount_irr) },
    { label: `مانده باز (${unitLabel})`, numeric: true, value: (r) => fmt(r.open_balance_irr) },
    { label: "سهم", numeric: true, value: (r) => `${persian(r.share_pct)}٪` },
  ];

  const warehouseColumns: ListColumn<SalesByWarehouseRow>[] = [
    { label: "کد", value: (r) => r.warehouse_code || "—" },
    { label: "انبار", value: (r) => r.warehouse_name },
    { label: "تعداد فاکتور", numeric: true, value: (r) => persian(r.invoice_count) },
    { label: "تنوع کالا", numeric: true, value: (r) => persian(r.item_count) },
    { label: "تعداد فروش", numeric: true, value: (r) => persian(r.quantity_sold) },
    { label: "برگشتی", numeric: true, value: (r) => persian(r.quantity_returned) },
    { label: "خالص تعداد", numeric: true, value: (r) => persian(r.net_quantity) },
    { label: `فروش خالص (${unitLabel})`, numeric: true, value: (r) => fmt(r.net_amount_irr) },
    { label: `بهای تمام‌شده (${unitLabel})`, numeric: true, value: (r) => fmtOptional(r.cost_irr) },
    { label: `سود ناخالص (${unitLabel})`, numeric: true, value: (r) => fmtOptional(r.gross_profit_irr) },
    { label: "سهم", numeric: true, value: (r) => `${persian(r.share_pct)}٪` },
  ];

  const settlementColumns: ListColumn<SalesBySettlementRow>[] = [
    { label: "روش تسویه", value: (r) => r.label },
    { label: "تعداد فاکتور", numeric: true, value: (r) => persian(r.invoice_count) },
    { label: `فروش خالص (${unitLabel})`, numeric: true, value: (r) => fmt(r.net_amount_irr) },
    { label: `نقدی (${unitLabel})`, numeric: true, value: (r) => fmt(r.cash_amount_irr) },
    { label: `جمع غیرنقدی (${unitLabel})`, numeric: true, value: (r) => fmt(r.non_cash_amount_irr) },
    { label: `چک (${unitLabel})`, numeric: true, value: (r) => fmt(r.cheque_amount_irr) },
    { label: `نسیه (${unitLabel})`, numeric: true, value: (r) => fmt(r.on_account_amount_irr) },
    { label: `تهاتر اعتبار (${unitLabel})`, numeric: true, value: (r) => fmt(r.applied_credit_irr) },
    { label: "سهم", numeric: true, value: (r) => `${persian(r.share_pct)}٪` },
  ];

  const invoiceColumns: ListColumn<SalesInvoiceRow>[] = [
    { label: "شماره فاکتور", value: (r) => r.number },
    { label: "تاریخ", value: (r) => displayDate(r.issue_date) },
    { label: "طرف‌حساب", value: (r) => r.counterparty_name },
    { label: "روش تسویه", value: (r) => SETTLEMENT_BADGE[r.settlement_type].label },
    { label: "وضعیت", value: (r) => docStatusLabel[r.status as keyof typeof docStatusLabel] || r.status },
    { label: `مبلغ خالص (${unitLabel})`, numeric: true, value: (r) => fmt(r.net_amount_irr) },
    { label: `نقدی (${unitLabel})`, numeric: true, value: (r) => fmt(r.cash_amount_irr) },
    { label: `غیرنقدی (${unitLabel})`, numeric: true, value: (r) => fmt(r.non_cash_amount_irr) },
    { label: `برگشتی (${unitLabel})`, numeric: true, value: (r) => fmt(r.returns_total_irr) },
  ];

  const salesEmpty = !data || data.summary.invoice_count === 0;
  const showCreateInvoice = !report.loading && !report.error && salesEmpty && !hasActiveFilters;

  return (
    <div className="space-y-6">
      <PageHeader
        title="مرور و تحلیل فروش"
        icon={ChartBarIcon}
        action={
          <div className="flex flex-wrap gap-2">
            <ButtonLink href="/receivables" variant="secondary" className="gap-1.5">
              <ReceiptIcon size={18} aria-hidden />
              فاکتورهای فروش
            </ButtonLink>
            {showCreateInvoice && (
              <ButtonLink href="/receivables/new">ثبت فاکتور فروش جدید</ButtonLink>
            )}
          </div>
        }
      />

      <Panel
        title="فیلترهای گزارش فروش"
        action={
          hasActiveFilters ? (
            <Button
              variant="ghost"
              className="h-8 gap-1 px-2.5 text-xs text-muted hover:text-foreground"
              onClick={() => setFilters(INITIAL_FILTERS)}
            >
              <XIcon size={14} aria-hidden />
              پاک کردن فیلترها
            </Button>
          ) : undefined
        }
      >
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          <Field id="sales-period" label="دوره مالی">
            <Select
              id="sales-period"
              value={filters.periodId}
              onValueChange={(periodId) => setFilters((prev) => ({ ...prev, periodId }))}
              options={periodOptions}
              {...ENTITY_CREATE_PROPS.period}
            />
          </Field>

          <Field id="sales-date-from" label="از تاریخ">
            <PersianDatePicker
              id="sales-date-from"
              value={filters.dateFrom}
              onChange={(dateFrom) => setFilters((prev) => ({ ...prev, dateFrom }))}
              placeholder="از تاریخ..."
            />
          </Field>

          <Field id="sales-date-to" label="تا تاریخ">
            <PersianDatePicker
              id="sales-date-to"
              value={filters.dateTo}
              onChange={(dateTo) => setFilters((prev) => ({ ...prev, dateTo }))}
              placeholder="تا تاریخ..."
            />
          </Field>

          <Field id="sales-payment-filter" label="نوع تسویه (نقدی / غیرنقدی)">
            <Select
              id="sales-payment-filter"
              value={filters.paymentFilter}
              onValueChange={(paymentFilter) => setFilters((prev) => ({ ...prev, paymentFilter }))}
              options={PAYMENT_FILTER_OPTIONS}
            />
          </Field>

          <Field id="sales-counterparty-filter" label="طرف‌حساب">
            <Select
              id="sales-counterparty-filter"
              searchable
              searchPlaceholder="جستجوی طرف‌حساب..."
              value={filters.counterpartyId}
              onValueChange={(counterpartyId) => {
                const label = counterpartyOptions.find((o) => o.value === counterpartyId)?.label;
                setSelectedLabels((prev) => ({ ...prev, counterparty: label }));
                setFilters((prev) => ({ ...prev, counterpartyId }));
              }}
              options={counterpartyOptions}
              {...ENTITY_CREATE_PROPS.counterparty}
            />
          </Field>

          <Field id="sales-item-filter" label="کالا / خدمت">
            <Select
              id="sales-item-filter"
              searchable
              searchPlaceholder="جستجوی کالا یا خدمت..."
              value={filters.itemId}
              onValueChange={(itemId) => {
                const label = itemOptions.find((o) => o.value === itemId)?.label;
                setSelectedLabels((prev) => ({ ...prev, item: label }));
                setFilters((prev) => ({ ...prev, itemId }));
              }}
              options={itemOptions}
              {...ENTITY_CREATE_PROPS.item}
            />
          </Field>

          <Field id="sales-warehouse-filter" label="انبار">
            <Select
              id="sales-warehouse-filter"
              searchable
              searchPlaceholder="جستجوی انبار..."
              value={filters.warehouseId}
              onValueChange={(warehouseId) => {
                const label = warehouseOptions.find((o) => o.value === warehouseId)?.label;
                setSelectedLabels((prev) => ({ ...prev, warehouse: label }));
                setFilters((prev) => ({ ...prev, warehouseId }));
              }}
              options={warehouseOptions}
              {...ENTITY_CREATE_PROPS.warehouse}
            />
          </Field>
        </div>
      </Panel>

      {report.loading ? (
        <LoadingState label="در حال محاسبه مرور فروش" />
      ) : report.error ? (
        <ErrorState message={report.error.message} />
      ) : salesEmpty ? (
        <Panel>
          <EmptyState
            title="فروش ثبت‌شده‌ای مطابق این فیلترها یافت نشد"
            description="برای مشاهده تحلیل فروش بر اساس کالا، طرف‌حساب و روش تسویه، ابتدا فاکتور فروش را ثبت و قطعی کنید یا فیلترها را تغییر دهید."
            action={
              hasActiveFilters && (
                <Button variant="secondary" onClick={() => setFilters(INITIAL_FILTERS)}>
                  <FunnelSimpleIcon size={16} aria-hidden />
                  حذف فیلترها
                </Button>
              )
            }
          />
        </Panel>
      ) : (
        <>
          {/* Level 1: KPI Cards */}
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCardFrame>
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <span className="grid size-10 shrink-0 place-items-center rounded-control bg-primary-soft text-primary">
                    <TrendUpIcon size={22} weight="duotone" aria-hidden />
                  </span>
                  <h2 className="text-sm font-medium text-muted">فروش خالص</h2>
                </div>
                <Badge tone="neutral">{persian(summary?.invoice_count || 0)} فاکتور</Badge>
              </div>
              <p className="mt-4 text-2xl font-medium tabular-nums text-foreground">
                {fmt(summary?.net_sales_irr)} <span className="text-xs font-normal text-muted">{unitLabel}</span>
              </p>
              <p className="mt-2 text-xs text-muted">
                خالص پس از برگشتی: <span className="font-medium text-foreground">{fmt(summary?.effective_net_sales_irr)} {unitLabel}</span>
              </p>
            </MetricCardFrame>

            <MetricCardFrame>
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <span className="grid size-10 shrink-0 place-items-center rounded-control bg-success/10 text-success">
                    <CoinsIcon size={22} weight="duotone" aria-hidden />
                  </span>
                  <h2 className="text-sm font-medium text-muted">فروش نقدی</h2>
                </div>
                <Badge tone="success">{persian(cashShare)}٪</Badge>
              </div>
              <p className="mt-4 text-2xl font-medium tabular-nums text-foreground">
                {fmt(summary?.cash_amount_irr)} <span className="text-xs font-normal text-muted">{unitLabel}</span>
              </p>
              <p className="mt-2 text-xs text-muted">
                {persian(summary?.cash_invoice_count || 0)} فاکتور تمام‌نقدی و {persian(summary?.mixed_invoice_count || 0)} فاکتور ترکیبی
              </p>
            </MetricCardFrame>

            <MetricCardFrame>
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <span className="grid size-10 shrink-0 place-items-center rounded-control bg-warning/10 text-warning">
                    <CreditCardIcon size={22} weight="duotone" aria-hidden />
                  </span>
                  <h2 className="text-sm font-medium text-muted">فروش غیرنقدی</h2>
                </div>
                <Badge tone="warning">{persian(nonCashShare)}٪</Badge>
              </div>
              <p className="mt-4 text-2xl font-medium tabular-nums text-foreground">
                {fmt(summary?.non_cash_amount_irr)} <span className="text-xs font-normal text-muted">{unitLabel}</span>
              </p>
              <p className="mt-2 text-xs text-muted">
                نسیه: {fmt(summary?.on_account_amount_irr)} | چک: {fmt(summary?.cheque_amount_irr)}
              </p>
            </MetricCardFrame>

            <MetricCardFrame>
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <span className="grid size-10 shrink-0 place-items-center rounded-control bg-lilac-soft text-primary">
                    <BankIcon size={22} weight="duotone" aria-hidden />
                  </span>
                  <h2 className="text-sm font-medium text-muted">سود ناخالص برآوردی</h2>
                </div>
                {Number(summary?.returns_total_irr || 0) > 0 && (
                  <Badge tone="danger">برگشتی: {fmt(summary?.returns_total_irr)}</Badge>
                )}
              </div>
              <p className="mt-4 text-2xl font-medium tabular-nums text-foreground">
                {fmtOptional(summary?.gross_profit_irr)}{" "}
                {summary?.gross_profit_irr != null && <span className="text-xs font-normal text-muted">{unitLabel}</span>}
              </p>
              <p className="mt-2 text-xs text-muted">
                بهای تمام‌شده: {fmtOptional(summary?.cost_total_irr)} | تخفیف: {fmt(summary?.discount_total_irr)}
              </p>
            </MetricCardFrame>
          </div>

          {/* Level 2: Visual Breakdown + Trend Chart */}
          <div className="grid gap-6 lg:grid-cols-12">
            <Panel title="سهم نقدی و غیرنقدی از فروش" className="lg:col-span-5">
              <div className="space-y-4">
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-xs text-muted">
                    <span>نقدی ({persian(cashShare)}٪)</span>
                    <span>غیرنقدی ({persian(nonCashShare)}٪)</span>
                  </div>
                  <div className="flex h-3 w-full overflow-hidden rounded-full bg-canvas border border-border">
                    <div
                      className="bg-emerald-500 transition-all duration-300 motion-reduce:transition-none"
                      style={{ width: `${cashShare}%` }}
                    />
                    <div
                      className="bg-amber-500 transition-all duration-300 motion-reduce:transition-none"
                      style={{ width: `${nonCashShare}%` }}
                    />
                  </div>
                </div>

                <div className="space-y-2.5 pt-2">
                  {data.by_settlement.map((row) => {
                    const meta = SETTLEMENT_BADGE[row.settlement_type];
                    return (
                      <div
                        key={row.settlement_type}
                        className="flex items-center justify-between rounded-xl border border-border/70 bg-canvas/50 px-3.5 py-2.5"
                      >
                        <div className="flex items-center gap-2.5">
                          <Badge tone={meta.tone}>{row.label}</Badge>
                          <span className="text-xs text-muted">{persian(row.invoice_count)} فاکتور</span>
                        </div>
                        <div className="text-end">
                          <div className="text-sm font-medium tabular-nums text-foreground">
                            {fmt(row.net_amount_irr)} {unitLabel}
                          </div>
                          <div className="text-[11px] text-muted">{persian(row.share_pct)}٪ از کل فروش</div>
                        </div>
                      </div>
                    );
                  })}
                </div>

                {netSalesNum > 0 && Number(summary?.vat_total_irr || 0) > 0 && (
                  <StatusMessage tone="primary">
                    مالیات بر ارزش افزوده کل: {fmt(summary?.vat_total_irr)} {unitLabel}
                  </StatusMessage>
                )}
              </div>
            </Panel>

            <Panel title="روند فروش نقدی در برابر غیرنقدی" className="lg:col-span-7">
              {chartData.length === 0 ? (
                <p className="py-12 text-center text-sm text-muted">داده‌ای برای نمایش روند زمانی وجود ندارد.</p>
              ) : (
                <div className="h-64 w-full" dir="ltr">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData} margin={{ top: 8, right: 12, left: 12, bottom: 4 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" vertical={false} />
                      <XAxis
                        dataKey="label"
                        tick={{ fontSize: 11, fill: "var(--color-muted)" }}
                        axisLine={{ stroke: "var(--color-border)" }}
                        tickLine={false}
                      />
                      <YAxis
                        tickFormatter={(v) => Number(v).toLocaleString("fa-IR")}
                        tick={{ fontSize: 11, fill: "var(--color-muted)" }}
                        axisLine={false}
                        tickLine={false}
                        width={85}
                      />
                      <Tooltip
                        formatter={(value, name) => [
                          `${fmt(Number(value || 0))} ${unitLabel}`,
                          name === "cash" ? "نقدی" : "غیرنقدی",
                        ]}
                        contentStyle={{
                          borderRadius: "12px",
                          border: "1px solid var(--color-border)",
                          backgroundColor: "var(--color-surface)",
                          direction: "rtl",
                          fontSize: "12px",
                        }}
                      />
                      <Bar dataKey="cash" name="cash" stackId="sales" fill="#10b981" radius={[0, 0, 0, 0]} />
                      <Bar dataKey="nonCash" name="nonCash" stackId="sales" fill="#f59e0b" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Panel>
          </div>

          {/* Level 3: Detailed Breakdowns */}
          <Panel
            title="گزارش تفصیلی فروش"
            action={
              <Tabs
                items={tabItems}
                value={activeTab}
                onChange={setActiveTab}
                variant="segmented"
                size="sm"
                ariaLabel="تفکیک گزارش فروش"
              />
            }
          >
            {activeTab === "items" && (
              <ColumnFilteredTable
                label="فروش بر اساس کالا و خدمت"
                columns={itemColumns}
                rows={data.by_item}
                emptyTitle="ردیف کالایی در این بازه ثبت نشده است"
                renderRow={(row) => (
                  <TableRow key={row.key}>
                    <TableCell dir="ltr" className="font-mono text-xs text-muted">
                      {row.item_code || "—"}
                    </TableCell>
                    <TableRowHeader>
                      {row.item_id ? (
                        <button
                          type="button"
                          onClick={() => setFilters((prev) => ({ ...prev, itemId: row.item_id ?? "" }))}
                          className="text-start font-medium text-foreground hover:text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded"
                        >
                          {row.item_name}
                        </button>
                      ) : (
                        row.item_name
                      )}
                    </TableRowHeader>
                    <TableCell>
                      <Badge tone={row.line_kind === "goods" ? "primary" : "neutral"}>
                        {row.line_kind === "goods" ? "کالا" : "خدمات"}
                      </Badge>
                    </TableCell>
                    <TableCell>{row.unit}</TableCell>
                    <TableCell numeric>{persian(row.quantity_sold)}</TableCell>
                    <TableCell numeric className={cn(row.quantity_returned > 0 && "text-danger")}>
                      {persian(row.quantity_returned)}
                    </TableCell>
                    <TableCell numeric className="font-medium">
                      {persian(row.net_quantity)}
                    </TableCell>
                    <TableCell numeric>{fmt(row.discount_irr)}</TableCell>
                    <TableCell numeric className="font-medium">
                      {fmt(row.net_amount_irr)}
                    </TableCell>
                    <TableCell numeric>{fmtOptional(row.cost_irr)}</TableCell>
                    <TableCell numeric className="font-medium text-success">
                      {fmtOptional(row.gross_profit_irr)}
                    </TableCell>
                    <TableCell numeric>{persian(row.share_pct)}٪</TableCell>
                  </TableRow>
                )}
              />
            )}

            {activeTab === "counterparties" && (
              <ColumnFilteredTable
                label="فروش بر اساس طرف‌حساب"
                columns={counterpartyColumns}
                rows={data.by_counterparty}
                emptyTitle="فروشی برای طرف‌حساب‌ها ثبت نشده است"
                renderRow={(row) => (
                  <TableRow key={row.counterparty_id}>
                    <TableCell dir="ltr" className="font-mono text-xs text-muted">
                      {row.counterparty_code || "—"}
                    </TableCell>
                    <TableRowHeader>
                      <button
                        type="button"
                        onClick={() => setFilters((prev) => ({ ...prev, counterpartyId: row.counterparty_id }))}
                        className="text-start font-medium text-foreground hover:text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded"
                      >
                        {row.counterparty_name}
                      </button>
                    </TableRowHeader>
                    <TableCell numeric>{persian(row.invoice_count)}</TableCell>
                    <TableCell numeric className="font-medium">
                      {fmt(row.net_amount_irr)}
                    </TableCell>
                    <TableCell numeric className={cn(Number(row.returns_total_irr) > 0 && "text-danger")}>
                      {fmt(row.returns_total_irr)}
                    </TableCell>
                    <TableCell numeric className="text-success">
                      {fmt(row.cash_amount_irr)}
                    </TableCell>
                    <TableCell numeric className="text-warning">
                      {fmt(row.non_cash_amount_irr)}
                    </TableCell>
                    <TableCell numeric>{fmt(row.cheque_amount_irr)}</TableCell>
                    <TableCell numeric>{fmt(row.on_account_amount_irr)}</TableCell>
                    <TableCell numeric className="font-medium">
                      {fmt(row.open_balance_irr)}
                    </TableCell>
                    <TableCell numeric>{persian(row.share_pct)}٪</TableCell>
                  </TableRow>
                )}
              />
            )}

            {activeTab === "warehouses" && (
              <ColumnFilteredTable
                label="فروش بر اساس انبار"
                columns={warehouseColumns}
                rows={data.by_warehouse}
                emptyTitle="فروشی به تفکیک انبار ثبت نشده است"
                renderRow={(row) => (
                  <TableRow key={row.key}>
                    <TableCell dir="ltr" className="font-mono text-xs text-muted">
                      {row.warehouse_code || "—"}
                    </TableCell>
                    <TableRowHeader>
                      {row.warehouse_id ? (
                        <button
                          type="button"
                          onClick={() => {
                            const label = row.warehouse_code ? `${row.warehouse_name} (${row.warehouse_code})` : row.warehouse_name;
                            setSelectedLabels((prev) => ({ ...prev, warehouse: label }));
                            setFilters((prev) => ({ ...prev, warehouseId: row.warehouse_id ?? "" }));
                          }}
                          className="text-start font-medium text-foreground hover:text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded"
                        >
                          {row.warehouse_name}
                        </button>
                      ) : (
                        <span className="text-muted">{row.warehouse_name}</span>
                      )}
                    </TableRowHeader>
                    <TableCell numeric>{persian(row.invoice_count)}</TableCell>
                    <TableCell numeric>{persian(row.item_count)}</TableCell>
                    <TableCell numeric>{persian(row.quantity_sold)}</TableCell>
                    <TableCell numeric className={cn(row.quantity_returned > 0 && "text-danger")}>
                      {persian(row.quantity_returned)}
                    </TableCell>
                    <TableCell numeric className="font-medium">
                      {persian(row.net_quantity)}
                    </TableCell>
                    <TableCell numeric className="font-medium">
                      {fmt(row.net_amount_irr)}
                    </TableCell>
                    <TableCell numeric>{fmtOptional(row.cost_irr)}</TableCell>
                    <TableCell numeric className="font-medium text-success">
                      {fmtOptional(row.gross_profit_irr)}
                    </TableCell>
                    <TableCell numeric>{persian(row.share_pct)}٪</TableCell>
                  </TableRow>
                )}
              />
            )}

            {activeTab === "settlement" && (
              <ColumnFilteredTable
                label="فروش بر اساس روش تسویه"
                columns={settlementColumns}
                rows={data.by_settlement}
                emptyTitle="داده‌ای برای تفکیک روش تسویه موجود نیست"
                renderRow={(row) => {
                  const meta = SETTLEMENT_BADGE[row.settlement_type];
                  return (
                    <TableRow key={row.settlement_type}>
                      <TableRowHeader>
                        <Badge tone={meta.tone}>{row.label}</Badge>
                      </TableRowHeader>
                      <TableCell numeric>{persian(row.invoice_count)}</TableCell>
                      <TableCell numeric className="font-medium">
                        {fmt(row.net_amount_irr)}
                      </TableCell>
                      <TableCell numeric className="text-success">
                        {fmt(row.cash_amount_irr)}
                      </TableCell>
                      <TableCell numeric className="text-warning">
                        {fmt(row.non_cash_amount_irr)}
                      </TableCell>
                      <TableCell numeric>{fmt(row.cheque_amount_irr)}</TableCell>
                      <TableCell numeric>{fmt(row.on_account_amount_irr)}</TableCell>
                      <TableCell numeric>{fmt(row.applied_credit_irr)}</TableCell>
                      <TableCell numeric>{persian(row.share_pct)}٪</TableCell>
                    </TableRow>
                  );
                }}
              />
            )}

            {activeTab === "invoices" && (
              <ColumnFilteredTable
                label="فهرست فاکتورهای فروش"
                columns={invoiceColumns}
                rows={data.invoices}
                emptyTitle="فاکتوری یافت نشد"
                renderRow={(row) => {
                  const meta = SETTLEMENT_BADGE[row.settlement_type];
                  return (
                    <TableRow key={row.id}>
                      <TableRowHeader>
                        <Link
                          href={`/receivables?reference=${encodeURIComponent(row.number)}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          prefetch={false}
                          className="font-medium text-primary hover:underline"
                        >
                          <bdi>{row.number}</bdi>
                        </Link>
                      </TableRowHeader>
                      <TableCell className="whitespace-nowrap">{displayDate(row.issue_date)}</TableCell>
                      <TableCell>{row.counterparty_name}</TableCell>
                      <TableCell>
                        <Badge tone={meta.tone}>{meta.label}</Badge>
                      </TableCell>
                      <TableCell>
                        {docStatusLabel[row.status as keyof typeof docStatusLabel] || row.status}
                      </TableCell>
                      <TableCell numeric className="font-medium">
                        {fmt(row.net_amount_irr)}
                      </TableCell>
                      <TableCell numeric className="text-success">
                        {fmt(row.cash_amount_irr)}
                      </TableCell>
                      <TableCell numeric className="text-warning">
                        {fmt(row.non_cash_amount_irr)}
                      </TableCell>
                      <TableCell numeric className={cn(Number(row.returns_total_irr) > 0 && "text-danger")}>
                        {fmt(row.returns_total_irr)}
                      </TableCell>
                    </TableRow>
                  );
                }}
              />
            )}
          </Panel>
        </>
      )}
    </div>
  );
}

"use client";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import {
  ENTITY_OPTIONS,
  TABLE_ONLY_METRICS,
  WIDGET_TYPE_OPTIONS,
  type StudioBasisType,
  type StudioEntityType,
  type StudioWidgetSpec,
  type StudioWidgetType,
} from "@/lib/report-studio";
import { useState } from "react";

const METRIC_OPTIONS: Record<StudioEntityType, { value: string; label: string }[]> = {
  invoices: [
    { value: "sales_total", label: "مجموع فروش" },
    { value: "sales_unpaid", label: "مانده وصول‌نشده فروش" },
    { value: "sales_overdue", label: "فاکتورهای سررسیدگذشته" },
    { value: "invoice_count", label: "تعداد کل فاکتورها" },
  ],
  ledger: [
    { value: "journal_lines", label: "ردیف‌های دفتر روزنامه" },
    { value: "statement_metrics", label: "شاخص‌های صورت مالی" },
    { value: "statement_accounts", label: "مانده حساب‌های صورت مالی" },
    { value: "daily_cash", label: "گردش روزانه نقد واردشده" },
    { value: "revenue", label: "درآمد کل دفتر" },
    { value: "expense", label: "هزینه‌های جاری دفتر" },
    { value: "pre_tax_profit", label: "سود پیش از مالیات" },
    { value: "cash", label: "مانده نقد و بانک" },
    { value: "ar_ledger", label: "مطالبات تجاری دفتری" },
    { value: "revenue_vs_expense", label: "مقایسه درآمد و هزینه" },
  ],
  parties: [
    { value: "top_debtors", label: "بزرگ‌ترین بدهکاران" },
    { value: "top_creditors", label: "بزرگ‌ترین بستانکاران" },
  ],
  cheques: [
    { value: "cheques_in_transit", label: "چک‌های دریافتنی در جریان" },
    { value: "cheques_payable", label: "چک‌های پرداختنی نزد دیگران" },
    { value: "cheques_bounced", label: "چک‌های برگشتی" },
    { value: "cheques_maturity", label: "سررسید چک‌ها" },
  ],
  payroll: [
    { value: "imported_payroll", label: "حقوق و کسورات واردشده" },
  ],
  inventory: [
    { value: "stock_value", label: "ارزش ریالی موجودی انبار" },
  ],
  dimensions: [
    { value: "dimension_totals", label: "درآمد و هزینه به تفکیک مرکز هزینه" },
  ],
};

function WidgetConfigForm({
  initialWidget,
  sectionBasis = "all",
  onSave,
  onCancel,
}: {
  initialWidget?: StudioWidgetSpec | null;
  sectionBasis?: StudioBasisType;
  onSave: (widget: StudioWidgetSpec) => void;
  onCancel: () => void;
}) {
  const [title, setTitle] = useState(initialWidget?.title || "ویجت جدید");
  const [type, setType] = useState<StudioWidgetType>(initialWidget?.type || "kpi_card");
  const [entity, setEntity] = useState<StudioEntityType>(initialWidget?.entity || "invoices");
  const [metric, setMetric] = useState(initialWidget?.metric || "sales_total");
  const [groupBy, setGroupBy] = useState<StudioWidgetSpec["group_by"]>(
    initialWidget?.group_by || "none",
  );
  const [limit, setLimit] = useState<number>(initialWidget?.limit ?? 8);
  const [direction, setDirection] = useState<"all" | "sales" | "purchases">(
    initialWidget?.filters?.direction || "sales",
  );
  const [overdueOnly, setOverdueOnly] = useState(
    initialWidget?.filters?.overdue_only || false,
  );
  const [color, setColor] = useState(initialWidget?.color || "primary");

  function filterMetricsForBasis(options: { value: string; label: string }[]) {
    return options.filter((opt) => {
      if (opt.value === "imported_payroll" && sectionBasis !== "all" && sectionBasis !== "payroll") {
        return false;
      }
      if (opt.value === "daily_cash" && sectionBasis !== "all" && sectionBasis !== "bank") {
        return false;
      }
      return true;
    });
  }

  function handleEntityChange(newEntity: StudioEntityType) {
    setEntity(newEntity);
    const validMetrics = filterMetricsForBasis(METRIC_OPTIONS[newEntity] || []);
    if (validMetrics.length > 0) {
      const nextMetric = validMetrics[0].value;
      setMetric(nextMetric);
      if (TABLE_ONLY_METRICS.has(nextMetric)) {
        setType("data_table");
      }
    }
  }

  function handleMetricChange(newMetric: string) {
    setMetric(newMetric);
    if (TABLE_ONLY_METRICS.has(newMetric)) {
      setType("data_table");
    }
  }

  function handleSave() {
    const safeType: StudioWidgetType = TABLE_ONLY_METRICS.has(metric) ? "data_table" : type;
    const safeLimit = Math.min(50, Math.max(1, Number.isFinite(limit) ? Math.trunc(limit) : 8));
    const spec: StudioWidgetSpec = {
      id: initialWidget?.id || `w-${Date.now()}`,
      title: title.trim() || "ویجت بدون عنوان",
      type: safeType,
      entity,
      metric,
      group_by: groupBy,
      limit: safeLimit,
      unit: initialWidget?.unit || "IRR",
      color,
      col_span: initialWidget?.col_span,
      filters: {
        direction,
        overdue_only: overdueOnly,
      },
    };
    onSave(spec);
  }

  const currentMetricOptions = filterMetricsForBasis(METRIC_OPTIONS[entity] || []);
  const isTableOnlyMetric = TABLE_ONLY_METRICS.has(metric);
  const availableWidgetTypes = isTableOnlyMetric
    ? WIDGET_TYPE_OPTIONS.filter((opt) => opt.value === "data_table")
    : WIDGET_TYPE_OPTIONS;

  return (
    <div className="space-y-4 py-2">
      <Field id="w-title" label="عنوان ویجت">
        <Input
          id="w-title"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          required
        />
      </Field>

      <div className="grid grid-cols-2 gap-4">
        <Field id="w-type" label="نوع ویجت" required>
          <Select
            id="w-type"
            value={isTableOnlyMetric ? "data_table" : type}
            onValueChange={(val) => setType(val as StudioWidgetType)}
            options={availableWidgetTypes}
          />
        </Field>

        <Field id="w-entity" label="انتیتی منبع" required>
          <Select
            id="w-entity"
            value={entity}
            onValueChange={(val) => handleEntityChange(val as StudioEntityType)}
            options={ENTITY_OPTIONS}
          />
        </Field>
      </div>

      <div className="grid grid-cols-2 gap-4">
        <Field id="w-metric" label="شاخص محاسباتی" required>
          <Select
            id="w-metric"
            value={metric}
            onValueChange={handleMetricChange}
            options={currentMetricOptions}
          />
        </Field>

        <Field id="w-groupby" label="گروه‌بندی">
          <Select
            id="w-groupby"
            value={groupBy}
            onValueChange={(val) => setGroupBy(val as StudioWidgetSpec["group_by"])}
            options={[
              { value: "none", label: "بدون گروه‌بندی" },
              { value: "month", label: "ماهانه" },
              { value: "direction", label: "بر اساس فروش/خرید" },
              { value: "status", label: "بر اساس وضعیت" },
              { value: "party", label: "به تفکیک طرف‌حساب" },
              { value: "category", label: "به تفکیک دسته‌بندی" },
            ]}
          />
        </Field>
      </div>

      <Field id="w-limit" label="حداکثر تعداد ردیف / مورد">
        <Input
          id="w-limit"
          type="number"
          min={1}
          max={50}
          value={limit}
          onChange={(e) => setLimit(Number(e.target.value) || 8)}
        />
      </Field>

      {entity === "invoices" && (
        <div className="grid grid-cols-2 gap-4 rounded-control border border-border/60 bg-neutral-soft/30 p-3">
          <Field id="w-dir" label="دامنه فاکتور">
            <Select
              id="w-dir"
              value={direction}
              onValueChange={(val) => setDirection(val as "all" | "sales" | "purchases")}
              options={[
                { value: "all", label: "همه فاکتورها" },
                { value: "sales", label: "فقط فروش" },
                { value: "purchases", label: "فقط خرید" },
              ]}
            />
          </Field>

          <div className="flex items-center pt-6">
            <Checkbox
              id="w-overdue-checkbox"
              label="فقط سررسیدگذشته"
              checked={overdueOnly}
              onCheckedChange={(checked) => setOverdueOnly(Boolean(checked))}
            />
          </div>
        </div>
      )}

      <Field id="w-color" label="تم رنگی ویجت" required>
        <Select
          id="w-color"
          value={color}
          onValueChange={setColor}
          options={[
            { value: "primary", label: "امضای دیدبان (بنفش)" },
            { value: "emerald", label: "سبز موفقیت (درآمد/مثبت)" },
            { value: "amber", label: "کهربایی هشدار (مطالبات معوق)" },
            { value: "rose", label: "قرمز هزینه و بدهی" },
          ]}
        />
      </Field>

      <div className="flex flex-wrap justify-end gap-2 pt-4 border-t border-border/60">
        <Button variant="ghost" onClick={onCancel}>
          انصراف
        </Button>
        <Button variant="primary" className="w-full" onClick={handleSave}>
          ذخیره ویجت
        </Button>
      </div>
    </div>
  );
}

export function WidgetConfigDialog({
  open,
  onOpenChange,
  initialWidget,
  sectionBasis = "all",
  onSave,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialWidget?: StudioWidgetSpec | null;
  sectionBasis?: StudioBasisType;
  onSave: (widget: StudioWidgetSpec) => void;
}) {
  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title={initialWidget ? "ویرایش ویجت" : "افزودن ویجت جدید"}
    >
      {open && (
        <WidgetConfigForm
          key={initialWidget?.id || "new-widget"}
          initialWidget={initialWidget}
          sectionBasis={sectionBasis}
          onSave={(widget) => {
            onSave(widget);
            onOpenChange(false);
          }}
          onCancel={() => onOpenChange(false)}
        />
      )}
    </Drawer>
  );
}

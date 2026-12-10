"use client";
import { WalletIcon as HeaderIcon } from "@phosphor-icons/react";
import { DetailField } from "@/components/ui/field-layout";
import { Button, ButtonLink } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  StatusMessage,
} from "@/components/ui/content-states";
import { Drawer } from "@/components/ui/drawer";
import { CashChart } from "@/components/ui/financial/financial-chart";
import { StatCards } from "@/components/ui/financial/stat-cards";
import {
  useCashDayNavigation,
  useFinancialView,
} from "@/hooks/use-financial-view";
import { useResource } from "@/hooks/use-resource";
import {
  firstShortageDay,
  reliableBalance,
  type ChequeDueSummary,
} from "@/lib/cash-position";
import { amount, displayDate, persian } from "@/lib/utils";
import {
  CaretLeftIcon,
  CaretRightIcon,
  ArrowDownLeftIcon,
  ArrowUpRightIcon,
  ArrowsLeftRightIcon,
  WalletIcon,
} from "@phosphor-icons/react";
import {
  NoCompany,
  NoResult,
  PageHeader,
  Panel,
} from "./page-parts";

function money(value: string | null | undefined, unit: "IRR" | "TOMAN") {
  return `${amount(value ?? null, unit)} ${unit === "IRR" ? "ریال" : "تومان"}`;
}

function ShortageAlert({ unit }: { unit: "IRR" | "TOMAN" }) {
  const view = useFinancialView("forecast");
  const forecast = view.manifest?.details.forecast;
  if (!forecast || forecast.status === "unavailable") return null;
  const day = firstShortageDay(forecast.days);
  if (!day) return null;
  return (
    <div className="mb-5">
      <StatusMessage tone="danger">
        <p>
          کمبود نقدینگی: طبق آخرین پیش‌بینی، ماندهٔ نقد در {displayDate(day.date)} به{" "}
          <span className="tabular-nums">{money(day.balance, unit)}</span> می‌رسد.
          {forecast.status === "limited" && " این پیش‌بینی محدود است و فقط جریان‌های تاریخ‌دار معلوم را در نظر می‌گیرد."}
        </p>
        <ButtonLink variant="ghost" href="/cashflow/forecast" className="mt-2">
          مشاهدهٔ پیش‌بینی ۳۰روزه
        </ButtonLink>
      </StatusMessage>
    </div>
  );
}

function ChequesPanel({
  cash,
  unit,
}: {
  cash: string | null | undefined;
  unit: "IRR" | "TOMAN";
}) {
  const view = useFinancialView("summary", false);
  const path = view.workspace.companyPath("cheques/due-summary?horizon_days=30");
  const summary = useResource<ChequeDueSummary>(path);
  const reliable = reliableBalance(cash, summary.data);
  return (
    <Panel
      title="چک‌های در جریان تا ۳۰ روز آینده"
      className="mt-5"
      action={
        <ButtonLink variant="ghost" href="/settlements/cheques">
          چک‌های صیادی
        </ButtonLink>
      }
    >
      {summary.loading ? (
        <LoadingState />
      ) : summary.error ? (
        <ErrorState message={summary.error.message} />
      ) : !summary.data ? (
        <EmptyState compact title="اطلاعات چک موجود نیست" />
      ) : (
        <>
          <dl className="grid gap-3 sm:grid-cols-3">
            <DetailField
              label={`دریافتنی (${persian(summary.data.receivable.count)} فقره)`}
              icon={ArrowDownLeftIcon}
              value={money(summary.data.receivable.amount, unit)}
            />
            <DetailField
              label={`پرداختنی (${persian(summary.data.payable.count)} فقره)`}
              icon={ArrowUpRightIcon}
              value={money(summary.data.payable.amount, unit)}
            />
            <DetailField
              label="ماندهٔ قابل اتکا (برآوردی)"
              icon={WalletIcon}
              value={reliable === null ? "قابل محاسبه نیست" : money(reliable, unit)}
            />
          </dl>
          <p className="mt-4 text-xs leading-6 text-muted">
            ماندهٔ قابل اتکا = ماندهٔ بانک + چک‌های دریافتنیِ وصول‌نشده − چک‌های پرداختنیِ پاس‌نشده با سررسید تا
            {" "}{displayDate(summary.data.horizon_end)}. این عدد برآورد است، سند مالی ایجاد نمی‌کند و احتمال برگشت چک را در نظر نمی‌گیرد.
            {(summary.data.receivable.overdue_count > 0 || summary.data.payable.overdue_count > 0) &&
              ` شامل ${persian(summary.data.receivable.overdue_count)} چک دریافتنی و ${persian(summary.data.payable.overdue_count)} چک پرداختنیِ سررسیدگذشته است.`}
          </p>
        </>
      )}
    </Panel>
  );
}

export function CashflowView() {
  const view = useFinancialView();
  const days = view.manifest?.details.daily_cash || [];
  const {
    selected,
    setSelected,
    hasPreviousDay,
    hasNextDay,
    previousDay,
    nextDay,
  } = useCashDayNavigation(days);
  const unit = view.workspace.unit;
  if (!view.workspace.company) return <NoCompany />;
  const selectDate = (date: string) =>
    setSelected(days.find((day) => day.date === date) ?? null);
  return (
    <>
      <PageHeader
        icon={HeaderIcon}
        title="نقدینگی دوره"
        action={
          <div className="flex flex-wrap gap-2">
            <ButtonLink variant="secondary" href="/cashflow/forecast">
              پیش‌بینی ۳۰روزه نقدینگی
            </ButtonLink>
            <ButtonLink variant="ghost" href="/reports">
              گزارش‌ها
            </ButtonLink>
          </div>
        }
      />
      <ShortageAlert unit={unit} />
      {view.loading ? (
        <LoadingState />
      ) : view.error ? (
        <ErrorState message={view.error.message} />
      ) : !view.manifest ? (
        <NoResult />
      ) : (
        <>
          <StatCards
            metrics={view.reportMetrics}
            items={[
              { key: "cash", label: "مانده بانک" },
              { key: "cash_inflow", label: "واریز بانک در دوره" },
              { key: "cash_outflow", label: "برداشت بانک در دوره" },
            ]}
          />
          <Panel title="مانده روزانه" className="mt-5">
            <CashChart unit={unit} days={days} onSelectDay={selectDate} />
            {!!days.length && (
              <div className="mt-5 flex flex-wrap items-end gap-3 border-t border-border pt-4">
                <Field id="cash-day" label="بررسی یک روز">
                  <Select
                    id="cash-day"
                    value={selected?.date ?? ""}
                    onValueChange={selectDate}
                    placeholder="انتخاب روز"
                    searchable={days.length > 10}
                    options={days.map((day) => ({
                      value: day.date,
                      label: displayDate(day.date),
                    }))}
                  />
                </Field>
                <p className="text-xs text-muted">یا روی نقطهٔ نمودار کلیک کنید.</p>
              </div>
            )}
          </Panel>
          <ChequesPanel cash={view.metrics.cash?.value} unit={unit} />
          <Panel title="حساب‌های بانکی" className="mt-5">
            <div className="divide-y divide-border">
              {view.manifest.details.bank_balances?.length ? (
                view.manifest.details.bank_balances.map((bank) => (
                  <div
                    key={bank.account}
                    className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0"
                  >
                    <span>{bank.account}</span>
                    <div className="flex flex-wrap items-center gap-3">
                      <div className="text-end">
                        <span className="tabular-nums">
                          {money(bank.balance ?? bank.value, unit)}
                        </span>
                        {bank.reason && (
                          <p className="text-xs text-muted">{bank.reason}</p>
                        )}
                      </div>
                      <ButtonLink
                        variant="ghost"
                        href={`/reconciliation?bank_account=${encodeURIComponent(bank.account)}`}
                        aria-label={`تطبیق بانک و دفتر ${bank.account}`}
                      >
                        تطبیق
                      </ButtonLink>
                    </div>
                  </div>
                ))
              ) : (
                <EmptyState compact title="حساب بانکی موجود نیست" />
              )}
            </div>
          </Panel>
        </>
      )}
      <Drawer
        footer={
          selected && (
            <div className="flex w-full items-center justify-between gap-3">
              <Button
                variant="secondary"
                disabled={!hasPreviousDay}
                onClick={previousDay}
              >
                <CaretRightIcon size={17} />
                روز قبل
              </Button>
              <Button
                variant="secondary"
                disabled={!hasNextDay}
                onClick={nextDay}
              >
                روز بعد
                <CaretLeftIcon size={17} />
              </Button>
            </div>
          )
        }
        title={selected ? `جزئیات ${displayDate(selected.date)}` : "جزئیات روز"}
        open={!!selected}
        onOpenChange={(open) => {
          if (!open) setSelected(null);
        }}
      >
        {selected && (
          <dl className="space-y-3">
            {[
              { label: "مانده پایان روز", value: selected.balance, icon: WalletIcon },
              { label: "ورودی", value: selected.inflow, icon: ArrowDownLeftIcon },
              { label: "خروجی", value: selected.outflow, icon: ArrowUpRightIcon },
              { label: "خالص گردش", value: selected.net, icon: ArrowsLeftRightIcon },
            ].map(({ label, value, icon }) => (
              <DetailField
                key={label}
                label={label}
                icon={icon}
                value={money(value, unit)}
              />
            ))}
          </dl>
        )}
      </Drawer>
    </>
  );
}

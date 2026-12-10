"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingState } from "@/components/ui/content-states";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { Select } from "@/components/ui/select";
import { useAccountOptions } from "@/hooks/use-accounting";
import { useCommand } from "@/hooks/use-command";
import { useResource } from "@/hooks/use-resource";
import { useWorkspace } from "@/hooks/workspace";
import { isAccountPostable } from "@/lib/account-catalogue";
import { tehranToday } from "@/lib/date-utils";
import { amount, persian } from "@/lib/utils";

type Component = "eydi_amount" | "sanavat_amount" | "leave_settlement_amount";

const COMPONENTS: { key: Component; label: string }[] = [
  { key: "eydi_amount", label: "عیدی" },
  { key: "sanavat_amount", label: "سنوات" },
  { key: "leave_settlement_amount", label: "بازخرید مرخصی" },
];

interface SettlementRecord {
  operation_id: string;
  date: string;
  amount: string;
  draft_state: string | null;
  payment_state: "unpaid" | "payment_draft" | "paid";
}

const DRAFT_STATE_LABELS: Record<string, string> = { draft: "پیشنویس", posted: "ثبت نهایی" };
const PAYMENT_STATE_LABELS: Record<SettlementRecord["payment_state"], string> = {
  unpaid: "پرداختنشده",
  payment_draft: "پیشنویس پرداخت",
  paid: "پرداختشده",
};

interface SettlementPreview {
  calculation_date: string;
  contract: unknown | null;
  settlement: Record<Component, string> & {
    accrued_leave_days: string;
    remaining_leave_days: string;
  };
}

export function EmployeeSettlementDrawer({
  employee,
  onClose,
}: {
  employee: { id: string; full_name?: string } | null;
  onClose: () => void;
}) {
  const workspace = useWorkspace();
  const command = useCommand();
  const companyId = workspace.company?.id ?? "";
  const [date, setDate] = useState(tehranToday());
  const [usedLeave, setUsedLeave] = useState("0");
  const [expenseAccount, setExpenseAccount] = useState("");
  const [payableAccount, setPayableAccount] = useState("");
  const [selected, setSelected] = useState<Component[]>(COMPONENTS.map((c) => c.key));
  const [paying, setPaying] = useState<SettlementRecord | null>(null);
  const [payDate, setPayDate] = useState(tehranToday());
  const [bankAccount, setBankAccount] = useState("");
  const history = useResource<{ items: SettlementRecord[] }>(
    employee && companyId ? `/companies/${companyId}/employees/${employee.id}/settlements` : null,
  );

  const leaveValid = /^\d{1,4}(\.\d{1,2})?$/.test(usedLeave);
  const previewPath =
    employee && companyId && date && leaveValid
      ? `/companies/${companyId}/employees/${employee.id}/settlement?calculation_date=${date}&used_leave_days=${usedLeave}`
      : null;
  const preview = useResource<SettlementPreview>(previewPath);
  const accounts = useAccountOptions(employee ? companyId : "");
  const accountOptions = accounts.items
    .filter((account) => isAccountPostable(account))
    .map((account) => ({ value: account.id, label: `${account.code} · ${account.name}` }));

  const calc = preview.data?.settlement;
  const total = calc
    ? selected.reduce((sum, key) => sum + BigInt(String(calc[key] ?? "0").split(".")[0] || "0"), BigInt(0))
    : BigInt(0);
  const canSubmit =
    !!employee &&
    !!workspace.periodId &&
    !!expenseAccount &&
    !!payableAccount &&
    selected.length > 0 &&
    leaveValid &&
    total > BigInt(0) &&
    !!preview.data?.contract;

  async function submit() {
    if (!employee || !canSubmit) return;
    await command.run(
      `/companies/${companyId}/employees/${employee.id}/settlement-draft`,
      {
        method: "POST",
        body: {
          period_id: workspace.periodId,
          date,
          settlement_expense_account_id: expenseAccount,
          payroll_payable_account_id: payableAccount,
          used_leave_days: usedLeave,
          components: selected,
        },
      },
      () => history.refresh(),
      "پیشنویس سند تسویه حساب پایان کار ایجاد شد و به اسناد حسابداری ارسال گردید.",
    );
  }

  const canPay = !!paying && !!workspace.periodId && !!payDate && !!bankAccount && !!payableAccount;

  async function submitPayment() {
    if (!employee || !paying || !canPay) return;
    await command.run(
      `/companies/${companyId}/employees/${employee.id}/settlements/${paying.operation_id}/payment-draft`,
      {
        method: "POST",
        body: {
          period_id: workspace.periodId,
          date: payDate,
          bank_account_id: bankAccount,
          payroll_payable_account_id: payableAccount,
        },
      },
      () => {
        setPaying(null);
        history.refresh();
      },
      "پیشنویس سند پرداخت تسویه حساب ایجاد شد و به اسناد حسابداری ارسال گردید.",
    );
  }

  function toggle(key: Component, checked: boolean) {
    setSelected((current) => (checked ? [...new Set([...current, key])] : current.filter((k) => k !== key)));
  }

  return (
    <Drawer
      open={!!employee}
      onOpenChange={(open) => !open && onClose()}
      title={`تسویه حساب پایان کار ${employee?.full_name ?? ""}`}
      footer={
        <Button className="w-full" onClick={submit} disabled={!canSubmit} busy={command.busy}>
          ثبت پیشنویس سند تسویه
        </Button>
      }
    >
      <div className="space-y-4">
        <Field id="settle-date" label="تاریخ تسویه" required>
          <PersianDatePicker id="settle-date" value={date} onChange={setDate} />
        </Field>
        <Field
          id="settle-used-leave"
          label="روزهای مرخصی استفادهشده در سال جاری"
          error={leaveValid ? undefined : "عدد معتبر وارد کنید."}
        >
          <Input
            id="settle-used-leave"
            inputMode="decimal"
            value={usedLeave}
            onChange={(e) => setUsedLeave(e.target.value.trim())}
          />
        </Field>

        {preview.loading ? (
          <LoadingState label="در حال محاسبه تسویه..." />
        ) : preview.error ? (
          <ErrorState message={preview.error.message} />
        ) : calc ? (
          <div className="space-y-2 text-sm">
            {!preview.data?.contract && (
              <p role="alert" className="text-danger">برای این کارمند قراردادی ثبت نشده است.</p>
            )}
            {COMPONENTS.map(({ key, label }) => (
              <label key={key} className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={selected.includes(key)}
                    onChange={(e) => toggle(key, e.target.checked)}
                  />
                  {label}
                </span>
                <span>{amount(calc[key], workspace.unit)}</span>
              </label>
            ))}
            <div className="text-xs text-muted">
              ماندهٔ مرخصی: {persian(calc.remaining_leave_days)} روز از {persian(calc.accrued_leave_days)} روز
            </div>
            <div className="flex justify-between font-semibold text-primary">
              <span>جمع قابل تسویه:</span>
              <span>{amount(total.toString(), workspace.unit)}</span>
            </div>
          </div>
        ) : null}

        {accounts.loading ? (
          <LoadingState />
        ) : accounts.error ? (
          <ErrorState message={accounts.error.message} />
        ) : (
          <>
            <Field id="settle-expense" label="حساب هزینه عیدی، سنوات و مرخصی (بدهکار)" required>
              <Select
                id="settle-expense"
                searchable
                value={expenseAccount}
                options={accountOptions}
                onValueChange={setExpenseAccount}
              />
            </Field>
            <Field id="settle-payable" label="حساب حقوق پرداختنی کارمند (بستانکار)" required>
              <Select
                id="settle-payable"
                searchable
                value={payableAccount}
                options={accountOptions}
                onValueChange={setPayableAccount}
              />
            </Field>
          </>
        )}
        <div className="space-y-2 border-t border-line pt-4">
          <h3 className="text-sm font-semibold">سوابق تسویه</h3>
          {history.loading ? (
            <LoadingState />
          ) : history.error ? (
            <ErrorState message={history.error.message} />
          ) : !history.data?.items.length ? (
            <p className="text-xs text-muted">هنوز سند تسویهای برای این کارمند ایجاد نشده است.</p>
          ) : (
            <ul className="space-y-2 text-sm">
              {history.data.items.map((item) => (
                <li key={item.operation_id} className="flex items-center justify-between gap-2">
                  <span>
                    {amount(item.amount, workspace.unit)} ·{" "}
                    {DRAFT_STATE_LABELS[item.draft_state ?? ""] ?? item.draft_state ?? "نامشخص"} ·{" "}
                    {PAYMENT_STATE_LABELS[item.payment_state]}
                  </span>
                  {item.draft_state === "posted" && item.payment_state === "unpaid" && (
                    <Button variant="secondary" onClick={() => setPaying(item)}>
                      پرداخت
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
          {paying && (
            <div className="space-y-3 rounded border border-line p-3">
              <p className="text-sm font-semibold">پرداخت تسویه {amount(paying.amount, workspace.unit)}</p>
              <Field id="settle-pay-date" label="تاریخ پرداخت" required>
                <PersianDatePicker id="settle-pay-date" value={payDate} onChange={setPayDate} />
              </Field>
              <Field id="settle-pay-bank" label="حساب بانک / خزانه پرداختکننده" required>
                <Select
                  id="settle-pay-bank"
                  searchable
                  value={bankAccount}
                  options={accountOptions}
                  onValueChange={setBankAccount}
                />
              </Field>
              <p className="text-xs text-muted">حساب حقوق پرداختنی همان حساب انتخابشده در بالا بدهکار میشود.</p>
              <div className="flex gap-2">
                <Button onClick={submitPayment} disabled={!canPay} busy={command.busy}>
                  ثبت پیشنویس پرداخت
                </Button>
                <Button variant="secondary" onClick={() => setPaying(null)}>
                  انصراف
                </Button>
              </div>
            </div>
          )}
        </div>
        {!workspace.periodId && (
          <p role="alert" className="text-sm text-danger">ابتدا دورهٔ مالی را انتخاب کنید.</p>
        )}
        {command.error && <p role="alert" className="text-sm text-danger">{command.error.message}</p>}
      </div>
    </Drawer>
  );
}

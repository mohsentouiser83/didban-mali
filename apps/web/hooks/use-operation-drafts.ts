"use client";
import { useState } from "react";
import { useWorkspace } from "./workspace";
import { useResource } from "./use-resource";
import { usePagedResource } from "./use-paged-resource";
import { useCommand } from "./use-command";
import { useAccountOptions } from "./use-accounting";
import { isAccountPostable, isTreasuryAccount, treasuryRoleLabel } from "@/lib/account-catalogue";
import type { Counterparty } from "@/lib/commercial";
export interface OperationTemplate {
  kind: string;
  label: string;
  roles: { key: string; label: string; optional?: boolean }[];
  amounts: string[];
  optional_amounts?: string[];
  cheque_event_required: boolean;
}
export const operationAmountLabels: Record<string, string> = {
  amount: "مبلغ",
  vat_amount: "مالیات بر ارزش افزوده",
  fee: "کارمزد",
  gross: "ناخالص حقوق",
  employee_insurance: "بیمه سهم کارمند",
  employer_insurance: "بیمه سهم کارفرما",
  payroll_tax: "مالیات حقوق",
  other_deductions: "سایر کسورات",
  net_pay: "خالص حقوق",
};
export function useOperationDrafts(
  onCreated?: () => void,
  initialKind = "sale_service",
) {
  const workspace = useWorkspace();
  const catalogue = useResource<{ items: OperationTemplate[] }>(
    workspace.companyPath("accounting/operations/catalogue"),
  );
  const accounts = useAccountOptions(workspace.company?.id || "");
  const command = useCommand();
  const [created, setCreated] = useState<string>();
  const [formState, setForm] = useState({
    kind: initialKind,
    period_id: workspace.periodId,
    date: "",
    description: "",
    unit: "IRR",
    party_id: "",
    accounts: {} as Record<string, string>,
    amounts: {} as Record<string, string>,
    cheque_event_id: "",
    endorsee_party_id: "",
    point_of_sale_id: "",
  });
  const form = { ...formState, period_id: workspace.periodId };
  const counterparties = useResource<{ items: Counterparty[] }>(
    workspace.companyPath("commercial/counterparties?limit=200"),
  );
  const counterpartyOptions = (counterparties.data?.items ?? []).map((cp) => ({
    value: cp.id,
    label: `${cp.name} (${cp.code})`,
  }));
  const template = catalogue.data?.items.find(
    (item) => item.kind === form.kind,
  );
  const chequeEvents = usePagedResource<{
    id: string;
    number: string;
    party_id: string;
    amount: string;
    date: string;
    period_id: string;
    endorsee_party_id?: string;
  }>(
    template?.cheque_event_required
      ? workspace.companyPath(
          `accounting/operations/cheque-options?kind=${form.kind}`,
        )
      : null,
  );
  function change(patch: Partial<typeof form>) {
    setForm((old) => ({ ...old, ...patch }));
    command.clearError();
    setCreated(undefined);
  }
  function choose(kind: string) {
    change({ kind, accounts: {}, amounts: {}, cheque_event_id: "", point_of_sale_id: "" });
  }
  function selectAccount(role: string, value: string) {
    change({
      accounts: { ...form.accounts, [role]: value },
    });
  }
  function save() {
    if (!template || !workspace.periodId) return;
    const { point_of_sale_id, ...details } = form;
    void command.run<{ draft: { id: string } }>(
      workspace.companyPath("accounting/operations"),
      {
        body: {
          ...details,
          ...(point_of_sale_id && { point_of_sale_id }),
          description: form.description.trim(),
          party_id: form.party_id.trim(),
          accounts: Object.fromEntries(
            Object.entries(form.accounts).filter(([, value]) => Boolean(value)),
          ),
          amounts: Object.fromEntries(
            template.amounts.map((key) => [key, form.amounts[key] || "0"]),
          ),
          cheque_event_id: form.cheque_event_id || null,
          endorsee_party_id:
            form.kind === "cheque_endorsed"
              ? form.endorsee_party_id || null
              : null,
        },
      },
      (result) => {
        setCreated(result.draft.id);
        onCreated?.();
      },
      "پیش‌نویس عملیات ساخته شد.",
    );
  }
  return {
    workspace,
    catalogue,
    accounts,
    command,
    form,
    template,
    created,
    change,
    choose,
    selectAccount,
    save,
    chequeEvents,
    selectEvent: (id: string) => {
      const event = chequeEvents.data?.items.find((item) => item.id === id);
      if (event)
        change({
          cheque_event_id: id,
          date: event.date,
          period_id: event.period_id,
          party_id: event.party_id,
          unit: "IRR",
          amounts: { amount: event.amount },
          endorsee_party_id: event.endorsee_party_id || "",
        });
    },
    counterpartyOptions,
    accountOptions: accounts.items
      .filter((item) => isAccountPostable(item))
      .map((item) => ({
        value: item.id,
        label: `${item.code} · ${item.name}`,
      })),
    receivableAccountOptions: (() => {
      const filtered = accounts.items.filter(
        (item) => isAccountPostable(item) && (item.role === "trade_receivable" || item.role === "debtors"),
      );
      return (filtered.length ? filtered : accounts.items.filter((item) => isAccountPostable(item))).map((item) => ({
        value: item.id,
        label: `${item.code} · ${item.name}`,
      }));
    })(),
    vatSaleAccountOptions: (() => {
      const filtered = accounts.items.filter(
        (item) => isAccountPostable(item) && item.role === "vat_sale_payable",
      );
      return (filtered.length ? filtered : accounts.items.filter((item) => isAccountPostable(item))).map((item) => ({
        value: item.id,
        label: `${item.code} · ${item.name}`,
      }));
    })(),
    vatPurchaseAccountOptions: (() => {
      const filtered = accounts.items.filter(
        (item) => isAccountPostable(item) && item.role === "vat_purchase_receivable",
      );
      return (filtered.length ? filtered : accounts.items.filter((item) => isAccountPostable(item))).map((item) => ({
        value: item.id,
        label: `${item.code} · ${item.name}`,
      }));
    })(),
    treasuryAccountOptions: accounts.items
      .filter((item) => isAccountPostable(item) && isTreasuryAccount(item))
      .map((item) => ({
        value: item.id,
        label: `${item.code} · ${item.name}${item.role ? ` (${treasuryRoleLabel(item.role)})` : ""}`,
      })),
  };
}

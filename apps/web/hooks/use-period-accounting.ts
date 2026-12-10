"use client";
import { useCallback, useMemo, useState } from "react";
import { TEMPORARY_ACCOUNT_ROLES } from "@/lib/account-catalogue";
import { listItems, type ResourceList } from "@/lib/api";
import type { JournalDraft } from "@/lib/accounting";
import { useWorkspace } from "./workspace";
import { useAccountOptions } from "./use-accounting";
import { useAccountRoles } from "./use-account-roles";
import { useCommand } from "./use-command";
import { useResource } from "./use-resource";

interface TrialBalanceRow {
  account_id: string;
  balance: string;
}

const DEFAULT_REASONS: Record<string, string> = {
  temporary_closing: "بستن خودکار حساب‌های موقت پایان دوره",
  closing: "بستن خودکار حساب‌های موقت پایان دوره",
  profit_transfer: "انتقال ماندهٔ خلاصهٔ سود و زیان به سود (زیان) انباشته",
  permanent_closing: "صدور خودکار سند اختتامیه پایان دوره",
  opening: "صدور خودکار سند افتتاحیه دوره",
};

export function usePeriodAccounting() {
  const workspace = useWorkspace();
  const accounts = useAccountOptions(workspace.company?.id || "");
  const roles = useAccountRoles();
  const roleOf = useCallback(
    (id: string) =>
      roles.resource.data?.items.find((item) => item.account_id === id)?.role ??
      accounts.items.find((item) => item.id === id)?.role,
    [roles.resource.data?.items, accounts.items],
  );
  const command = useCommand();
  const [kind, setKind] = useState("temporary_closing");
  const target = workspace.periodId;
  const current = workspace.periods.find((item) => item.id === target);
  const adjacent = current ? workspace.periods.filter((item) =>
    new Date(`${item.end}T00:00:00Z`).getTime() + 86_400_000 ===
    new Date(`${current.start}T00:00:00Z`).getTime(),
  ) : [];
  const source = current?.previous_period_id || (adjacent.length === 1 ? adjacent[0].id : "");
  const sourcePeriod = workspace.periods.find((item) => item.id === source);
  const isClosing =
    kind === "temporary_closing" ||
    kind === "profit_transfer" ||
    kind === "permanent_closing" ||
    kind === "closing";
  const isTemporaryClosing = kind === "temporary_closing" || kind === "closing";
  const isProfitTransfer = kind === "profit_transfer";
  const period = isClosing ? target : source;
  const [manualResultAccount, setManualResultAccount] = useState<string | null>(null);
  const [manualSelected, setManualSelected] = useState<string[] | null>(null);
  const [reason, setReason] = useState(DEFAULT_REASONS.temporary_closing);
  const [reasonEdited, setReasonEdited] = useState(false);
  const [query, setQuery] = useState("");
  const [created, setCreated] = useState(false);

  const trialBalance = useResource<{ items: TrialBalanceRow[] }>(
    period ? workspace.companyPath(`accounting/trial-balance?period_id=${period}`) : null,
  );
  const drafts = useResource<ResourceList<JournalDraft>>(
    workspace.companyPath("accounting/drafts?limit=15"),
  );

  const closingPayloadKind =
    kind === "permanent_closing" || kind === "profit_transfer" ? kind : "closing";

  const balanceByAccount = useMemo(() => {
    const map = new Map<string, number>();
    for (const row of trialBalance.data?.items || []) {
      map.set(row.account_id, (map.get(row.account_id) ?? 0) + Number(row.balance || 0));
    }
    return map;
  }, [trialBalance.data?.items]);

  const accountOptions = useMemo(() => {
    // Must mirror the server's per-step role rules in closing_service.py.
    const allowed = isTemporaryClosing
      ? new Set(["profit_loss", "equity"])
      : isProfitTransfer
        ? new Set(["equity"])
        : new Set(["equity", "opening_closing"]);
    return accounts.items
      .filter((item) => item.active && allowed.has(roleOf(item.id) || ""))
      .map((item) => ({
        value: item.id,
        label: `${item.code} · ${item.name}`,
        role: roleOf(item.id) || "",
      }));
  }, [accounts.items, roleOf, isTemporaryClosing, isProfitTransfer]);

  const autoResultAccount = useMemo(() => {
    if (isTemporaryClosing) {
      const pl = accountOptions.filter((opt) => opt.role === "profit_loss");
      if (pl.length === 1) return pl[0].value;
    }
    if (kind === "permanent_closing") {
      const oc = accountOptions.filter((opt) => opt.role === "opening_closing");
      if (oc.length === 1) return oc[0].value;
    }
    const eq = accountOptions.filter((opt) => opt.role === "equity" || opt.role === "opening_closing");
    if (eq.length === 1) return eq[0].value;
    return "";
  }, [accountOptions, isTemporaryClosing, kind]);

  const resultAccount = manualResultAccount ?? autoResultAccount;

  const matchingAccounts = useMemo(
    () =>
      accounts.items.filter((item) => {
        if (!item.active) return false;
        const r = roleOf(item.id);
        if (!r) return false;
        if (item.id === resultAccount) return false;
        if (isTemporaryClosing) return TEMPORARY_ACCOUNT_ROLES.has(r);
        if (isProfitTransfer) return r === "profit_loss";
        return !TEMPORARY_ACCOUNT_ROLES.has(r) && r !== "profit_loss" && r !== "opening_closing";
      }),
    [accounts.items, roleOf, isTemporaryClosing, isProfitTransfer, resultAccount],
  );

  const autoSelected = useMemo(() => {
    const nonZero = matchingAccounts
      .filter((item) => (balanceByAccount.get(item.id) ?? 0) !== 0)
      .map((item) => item.id);
    if (nonZero.length > 0) return nonZero;
    return matchingAccounts.map((item) => item.id);
  }, [matchingAccounts, balanceByAccount]);

  const selected = manualSelected ?? autoSelected;

  function save() {
    if (!reason.trim() || !period || (kind === "opening" && !target)) return;
    const apiKind = isClosing ? "closing" : "opening";
    void command.run(
      workspace.companyPath(`accounting/period-${apiKind}-drafts`),
      {
        body:
          isClosing
            ? {
                period_id: period,
                kind: closingPayloadKind,
                account_ids: selected,
                result_account_id: resultAccount,
                reason: reason.trim(),
              }
            : {
                source_period_id: period,
                target_period_id: target,
                account_ids: selected,
                reason: reason.trim(),
              },
      },
      () => {
        setCreated(true);
        drafts.refresh();
      },
      "پیش‌نویس دوره ساخته شد؛ ثبت نهایی نیازمند تأیید است.",
    );
  }

  const prerequisites: string[] = [];
  if (!target) {
    prerequisites.push("دورهٔ مالی مقصد از هدر انتخاب نشده است.");
  }
  if (kind === "opening") {
    if (!source) prerequisites.push("دورهٔ مبدأ (دورهٔ قبلی) به دورهٔ منتخب متصل نیست.");
    else if (sourcePeriod && !sourcePeriod.closed) {
      prerequisites.push(`دورهٔ مبدأ («${sourcePeriod.name}») هنوز قفل نشده است.`);
    }
  }
  if (isClosing && !resultAccount) {
    prerequisites.push(
      kind === "permanent_closing"
        ? "حساب تراز اختتامیه (با نقش حساب افتتاحیه و اختتامیه یا حقوق مالکانه) انتخاب نشده است."
        : isProfitTransfer
          ? "حساب سود (زیان) انباشته (با نقش حقوق مالکانه) انتخاب نشده است."
          : "حساب خلاصهٔ سود و زیان یا سود (زیان) انباشته انتخاب نشده است.",
    );
  }
  if (!selected.length) {
    prerequisites.push("حداقل یک حساب برای بستن یا انتقال مانده انتخاب کنید.");
  }
  const missingRoleCount = selected.filter((id) => !roleOf(id)).length;
  if (missingRoleCount > 0) {
    prerequisites.push("برای برخی حساب‌های انتخابی نقش حساب در صورت‌های مالی تعیین نشده است.");
  }

  const nonZeroSelectedCount = selected.filter((id) => (balanceByAccount.get(id) ?? 0) !== 0).length;
  const estimatedNetBalance = selected.reduce((sum, id) => sum + (balanceByAccount.get(id) ?? 0), 0);

  const latestPeriodDoc = listItems(drafts.data).find(
    (d) =>
      (!target || d.period_id === target) &&
      (d.description.includes("بستن") ||
        d.description.includes("اختتامیه") ||
        d.description.includes("انتقال مانده") ||
        d.description.includes("افتتاح") ||
        (d.operation_kind && ["period_closing", "period_opening", "closing", "opening"].includes(d.operation_kind))),
  ) ?? null;

  return {
    workspace,
    accounts,
    roles,
    command,
    kind,
    isClosing,
    isTemporaryClosing,
    isProfitTransfer,
    period,
    target,
    currentPeriod: current,
    sourcePeriod,
    resultAccount,
    selected,
    reason,
    query,
    created,
    prerequisites,
    nonZeroSelectedCount,
    estimatedNetBalance,
    latestPeriodDoc,
    save,
    roleOf,
    setResultAccount: (value: string) => {
      setManualResultAccount(value);
      setCreated(false);
    },
    setReason: (value: string) => {
      setReason(value);
      setReasonEdited(true);
      setCreated(false);
    },
    setQuery,
    setKind: (value: string) => {
      setKind(value);
      setManualSelected(null);
      setManualResultAccount(null);
      if (!reasonEdited) setReason(DEFAULT_REASONS[value] || "");
      setCreated(false);
      command.clearError();
    },
    toggle: (id: string, checked: boolean) => {
      setCreated(false);
      setManualSelected((old) => {
        const base = old ?? autoSelected;
        return checked
          ? [...new Set([...base, id])]
          : base.filter((item) => item !== id);
      });
    },
    selectAll: () => {
      setManualSelected(matchingAccounts.map((item) => item.id));
      setCreated(false);
    },
    autoSelect: () => {
      setManualSelected(null);
      setCreated(false);
    },
    deselectAll: () => {
      setManualSelected([]);
      setCreated(false);
    },
    visibleAccounts: matchingAccounts.filter(
      (item) => `${item.code} ${item.name}`.includes(query),
    ),
    periodOptions: workspace.periods.map((item) => ({
      value: item.id,
      label: item.name,
    })),
    accountOptions,
  };
}

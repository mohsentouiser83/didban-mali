"use client";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import {
  resolveImportedColumnIndex,
  type ParsedTableImport,
} from "@/components/ui/table";
import { parseImportDate, parseImportNumber, runBatchImport } from "@/lib/excel-import-helpers";
import { tehranToday } from "@/lib/date-utils";
import {
  api,
  listItems,
  type Member,
  type ResourceList,
} from "@/lib/api";
import {
  draftFormValue,
  draftHeaderValidation,
  draftPayload,
  draftValidation,
  emptyDraftLine,
  type AccountingCapabilities,
  type AccountingPermission,
  type DraftFormValue,
  type JournalDraft,
  type JournalDraftLine,
} from "@/lib/accounting";
import { isAccountPostable } from "@/lib/account-catalogue";
import { dimensionKinds, type Dimension } from "@/lib/dimensions";
import { useAccountOptions } from "./use-account-options";
import { useCommand } from "./use-command";
import { fetchCursorList } from "./use-paged-resource";
import { useResource } from "./use-resource";
import { useWorkspace } from "./workspace";

function focusError(errors: Record<string, string>) {
  requestAnimationFrame(() =>
    document
      .getElementById(errors.balance ? "line-0-debit" : Object.keys(errors)[0])
      ?.focus(),
  );
}
export { useAccountOptions };

export function useJournalDrafts(loadList = true, onSaved?: () => void) {
  const workspace = useWorkspace();
  const drafts = useResource<ResourceList<JournalDraft>>(
    loadList ? workspace.companyPath("accounting/drafts") : null,
    { fetcher: fetchCursorList<JournalDraft> },
  );
  const capabilities = useResource<AccountingCapabilities>(
    workspace.companyPath("accounting/capabilities"),
  );
  const accounts = useAccountOptions(workspace.company?.id || "");
  const dimensions = useResource<{ items: Dimension[] }>(
    workspace.companyPath("dimensions/options/all"),
  );
  const command = useCommand();
  const [editing, setEditing] = useState<JournalDraft | null | undefined>();
  const [discarding, setDiscarding] = useState<JournalDraft | null>(null);
  const [discardReason, setDiscardReason] = useState("");
  const [valueState, setValue] = useState<DraftFormValue>(() => draftFormValue());
  const value = { ...valueState, period_id: workspace.periodId };
  const [errors, setErrors] = useState<Record<string, string>>({});
  const totals = draftValidation(value);
  const [replacement, setReplacement] = useState<{
    id: string;
    reason: string;
  } | null>(null);
  function loadNextNumbers() {
    const path = workspace.companyPath("accounting/drafts/next-numbers");
    if (!path) return;
    void api<{ reference_number: string; document_number: string }>(path)
      .then((nums) => {
        setValue((prev) => ({
          ...prev,
          reference_number: prev.reference_number || nums.reference_number,
          document_number: prev.document_number || nums.document_number,
        }));
      })
      .catch(() => {});
  }
  function open(draft: JournalDraft | null) {
    setReplacement(null);
    setEditing(draft);
    setValue(
      draftFormValue(
        draft || undefined,
        workspace.periodId,
      ),
    );
    setErrors({});
    command.clearError();
    if (!draft) loadNextNumbers();
  }
  function change<K extends keyof DraftFormValue>(
    key: K,
    next: DraftFormValue[K],
  ) {
    setValue((previous) => ({ ...previous, [key]: next }));
    setErrors({});
    command.clearError();
  }
  function line(index: number, patch: Partial<JournalDraftLine>) {
    change(
      "lines",
      value.lines.map((item, position) =>
        position === index ? { ...item, ...patch } : item,
      ),
    );
  }
  function validateHeader() {
    const headerErrors = draftHeaderValidation(value);
    setErrors(headerErrors);
    if (Object.keys(headerErrors).length) {
      focusError(headerErrors);
      return false;
    }
    return true;
  }
  function save() {
    const validation = draftValidation(value);
    setErrors(validation.errors);
    if (replacement && !replacement.reason.trim()) {
      setErrors({ "replacement-reason": "دلیل اصلاح لازم است." });
      return;
    }
    if (Object.keys(validation.errors).length) {
      focusError(validation.errors);
      return;
    }
    void command.run<JournalDraft>(
      workspace.companyPath(
        replacement
          ? `accounting/journals/${replacement.id}/replacement-draft`
          : `accounting/drafts${editing ? `/${editing.id}` : ""}`,
      ),
      {
        method: editing ? "PATCH" : "POST",
        body: replacement
          ? { ...draftPayload(value), reason: replacement.reason.trim() }
          : draftPayload(value),
        version: editing?.version,
      },
      () => {
        setEditing(undefined);
        drafts.refresh();
        onSaved?.();
      },
      "پیش‌نویس ذخیره شد.",
    );
  }
  const loading = drafts.loading || capabilities.loading || accounts.loading;
  const error = drafts.error || capabilities.error || accounts.error;
  const hasActiveAccounts = accounts.items.some((account) => isAccountPostable(account));
  const requiresAccounts = !hasActiveAccounts;
  const hasPostableSubsidiaries = accounts.items.some(
    (account) => account.level === "subsidiary" && isAccountPostable(account),
  );
  const requiresPeriod = workspace.periods.length === 0;
  const canPrepare = !!capabilities.data?.can_prepare;
  const canCreateDraft =
    canPrepare && !loading && !error && !requiresAccounts && !requiresPeriod;
  const rows = listItems(drafts.data).map((draft) => ({
    ...draft,
    totals: draftValidation({ ...draft, unit: "IRR" }),
  }));
  return {
    loadNextNumbers,
    discarding,
    discardReason,
    setDiscardReason,
    openDiscard: (draft: JournalDraft) => {
      setDiscarding(draft);
      setDiscardReason("");
      command.clearError();
    },
    closeDiscard: () => {
      if (!command.busy) setDiscarding(null);
    },
    discard: () => {
      if (!discarding || !discardReason.trim()) return;
      void command.run(
        workspace.companyPath(`accounting/drafts/${discarding.id}/discard`),
        { version: discarding.version, body: { reason: discardReason.trim() } },
        () => {
          setDiscarding(null);
          drafts.refresh();
        },
        "پیش‌نویس کنار گذاشته شد.",
      );
    },
    replacement,
    setReplacementReason: (reason: string) =>
      setReplacement((old) => (old ? { ...old, reason } : null)),
    prepareReplacement: (journal: {
      id: string;
      snapshot: {
        period_id: string;
        date: string;
        description: string;
        lines: JournalDraftLine[];
      };
    }) => {
      open(null);
      setReplacement({ id: journal.id, reason: "" });
      setValue((prev) => ({
        ...prev,
        period_id: journal.snapshot.period_id,
        date: journal.snapshot.date,
        description: journal.snapshot.description,
        unit: "IRR",
        lines: journal.snapshot.lines.map((line) => ({
          ...line,
          original_debit: undefined,
          original_credit: undefined,
        })),
      }));
    },
    workspace,
    drafts,
    capabilities,
    accounts,
    command,
    editing,
    value,
    errors,
    totals,
    rows,
    loading,
    error,
    hasActiveAccounts,
    requiresAccounts,
    hasPostableSubsidiaries,
    requiresPeriod,
    canPrepare,
    canCreateDraft,
    refresh: () => {
      drafts.refresh();
      capabilities.refresh();
      accounts.refresh();
      dimensions.refresh();
    },
    accountOptions: accounts.items
      .filter((account) => account.level === "subsidiary" && isAccountPostable(account))
      .map((account) => ({
        value: account.id,
        label: `${account.code} — ${account.name}`,
      })),
    legacyAccountOptions: accounts.items
      .filter((account) => account.level !== "subsidiary" || !isAccountPostable(account))
      .map((account) => ({ value: account.id, label: `${account.code} — ${account.name}`, disabled: true })),
    detailAccountOptions: [
      { value: "none", label: "بدون حساب تفصیلی" },
      ...accounts.items
        .filter((account) => account.level === "detail")
        .map((account) => ({
          value: account.id,
          label: `${account.code} — ${account.name}${account.active ? "" : " (غیرفعال)"}`,
          disabled: !account.active,
        })),
    ],
    dimensionOptions: [
      { value: "none", label: "بدون مرکز هزینه" },
      ...(dimensions.data?.items ?? []).map((dimension) => {
        const kindLabel =
          dimensionKinds.find((kind) => kind.value === dimension.kind)?.label ||
          dimension.kind;
        return {
          value: dimension.id,
          label: `${dimension.code} — ${dimension.name} (${kindLabel})${dimension.active ? "" : " (غیرفعال)"}`,
          disabled: !dimension.active,
        };
      }),
    ],
    open,
    close: () => setEditing(undefined),
    change,
    line,
    validateHeader,
    save,
    addLine: () => change("lines", [...value.lines, emptyDraftLine()]),
    removeLine: (index: number) =>
      change(
        "lines",
        value.lines.filter((_, position) => position !== index),
      ),
    importFromExcel: async (parsed: ParsedTableImport) => {
      if (!canPrepare || !workspace.company || !workspace.periodId || !parsed.rows.length) return;
      const docIdx = resolveImportedColumnIndex(parsed, "document_number", ["شماره سند", "سند", "document_number", "doc_no"]);
      const dateIdx = resolveImportedColumnIndex(parsed, "date", ["تاریخ", "تاریخ سند", "date"]);
      const descIdx = resolveImportedColumnIndex(parsed, "description", ["شرح", "شرح سند", "بابت", "description"]);
      const accIdx = resolveImportedColumnIndex(parsed, "account_code", ["کد حساب", "حساب", "کد معین", "account_code", "account"]);
      const debitIdx = resolveImportedColumnIndex(parsed, "debit", ["بدهکار", "debit"]);
      const creditIdx = resolveImportedColumnIndex(parsed, "credit", ["بستانکار", "credit"]);
      const refIdx = resolveImportedColumnIndex(parsed, "reference_number", ["شماره عطف", "عطف", "reference_number", "reference"]);

      const postableSubsidiaries = accounts.items.filter((a) => a.level === "subsidiary" && isAccountPostable(a));
      const detailAccounts = accounts.items.filter((a) => a.level === "detail" && a.active);
      const findAccount = (raw: string) => {
        const key = raw.trim().toLowerCase();
        if (!key) return null;
        return postableSubsidiaries.find((a) => a.code.toLowerCase() === key || a.name.toLowerCase() === key) ?? null;
      };
      const findDetail = (raw: string) => {
        const key = raw.trim().toLowerCase();
        return detailAccounts.find((a) => a.code.toLowerCase() === key || a.name.toLowerCase() === key) ?? null;
      };

      type Group = {
        document_number: string;
        reference_number: string | null;
        date: string;
        description: string;
        lines: { account_id: string; detail_account_id?: string | null; debit: string; credit: string; line_description?: string }[];
      };
      const groups = new Map<string, Group>();
      const fallbackDate = tehranToday();
      let autoSeq = 1;

      for (const row of parsed.rows) {
        const rawAcc = accIdx >= 0 ? String(row[accIdx] ?? "").trim() : "";
        if (!rawAcc) continue;
        const sub = findAccount(rawAcc);
        const det = sub ? null : findDetail(rawAcc);
        const targetSub = sub ?? (det?.parent_id ? postableSubsidiaries.find((a) => a.id === det.parent_id) ?? null : null);
        if (!targetSub) continue;

        const debitVal = debitIdx >= 0 ? parseImportNumber(row[debitIdx]) : 0;
        const creditVal = creditIdx >= 0 ? parseImportNumber(row[creditIdx]) : 0;
        const debit = Number.isFinite(debitVal) && debitVal > 0 ? Math.round(debitVal) : 0;
        const credit = Number.isFinite(creditVal) && creditVal > 0 ? Math.round(creditVal) : 0;
        if (debit === 0 && credit === 0) continue;

        const date = (dateIdx >= 0 ? parseImportDate(row[dateIdx]) : null) ?? fallbackDate;
        const desc = (descIdx >= 0 ? String(row[descIdx] ?? "").trim() : "") || "سند واردشده از اکسل";
        const docNo = docIdx >= 0 ? String(row[docIdx] ?? "").trim() : "";
        const refNo = refIdx >= 0 ? String(row[refIdx] ?? "").trim() || null : null;
        const groupKey = docNo || `${date}|${desc}`;

        let group = groups.get(groupKey);
        if (!group) {
          group = {
            document_number: docNo || `IMP-${Date.now()}-${autoSeq++}`,
            reference_number: refNo,
            date,
            description: desc,
            lines: [],
          };
          groups.set(groupKey, group);
        }
        group.lines.push({
          account_id: targetSub.id,
          detail_account_id: det?.id ?? null,
          debit: String(debit),
          credit: String(credit),
          line_description: desc,
        });
      }

      const items = Array.from(groups.values()).filter((g) => g.lines.length >= 2);
      if (!items.length) {
        toast.error("سند معتبری (با حداقل ۲ ردیف و کد حساب معتبر) در فایل یافت نشد.");
        return;
      }
      const path = workspace.companyPath("accounting/drafts")!;
      await runBatchImport(
        items,
        (item) =>
          api(path, {
            method: "POST",
            body: {
              period_id: workspace.periodId,
              date: item.date,
              description: item.description,
              document_number: item.document_number,
              reference_number: item.reference_number,
              unit: workspace.unit,
              lines: item.lines,
            },
          }),
        "سند حسابداری",
        () => drafts.refresh(),
      );
    },
  };
}
export { useLedgerAccounts } from "./use-ledger-accounts";

export function useAccountingPermissions(
  membershipSnapshot?: ResourceList<Member>,
) {
  const workspace = useWorkspace();
  const owner = workspace.company?.role === "owner";
  const resource = useResource<ResourceList<AccountingPermission>>(
    owner ? workspace.companyPath("accounting/permissions") : null,
  );
  const command = useCommand();
  const refreshPermissions = resource.refresh;
  useEffect(() => {
    if (membershipSnapshot) refreshPermissions();
  }, [membershipSnapshot, refreshPermissions]);
  return {
    owner,
    resource,
    command,
    rows: listItems(resource.data),
    change: (
      permission: AccountingPermission,
      patch: Partial<
        Pick<
          AccountingPermission,
          "post_journal" | "reopen_period" | "view_payroll"
        >
      >,
    ) => {
      void command.run(
        workspace.companyPath(
          `accounting/permissions/${permission.membership_id}`,
        ),
        {
          method: "PATCH",
          version: permission.version,
          body: {
            post_journal: permission.post_journal,
            reopen_period: permission.reopen_period,
            view_payroll: permission.view_payroll,
            manage_payroll_rates: Boolean(permission.manage_payroll_rates),
            ...patch,
          },
        },
        resource.refresh,
        "مجوز حسابداری ذخیره شد.",
      );
    },
  };
}

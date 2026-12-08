"use client";

import { useState } from "react";
import { useCommand } from "./use-command";
import { useResource } from "./use-resource";
import { useWorkspace } from "./workspace";
import type { AccountingCapabilities } from "@/lib/accounting";
import { moduleAllows } from "@/lib/module-access";
import type {
  TreasuryAccountItem,
  TreasuryAccountKind,
  TreasuryChequebookItem,
} from "@/lib/treasury-documents";
import { asciiDigits } from "@/lib/utils";

export function useTreasuryAccounts(enabled = true) {
  const workspace = useWorkspace();
  const capabilities = useResource<AccountingCapabilities>(
    enabled ? workspace.companyPath("accounting/capabilities") : null,
  );
  const roleAllows = capabilities.data?.can_manage_accounts === true;
  const canView = moduleAllows(workspace.company, "treasury", "view", roleAllows);
  const canCreate = moduleAllows(workspace.company, "treasury", "create", roleAllows);
  const canEdit = moduleAllows(workspace.company, "treasury", "edit", roleAllows);
  const resource = useResource<{ items: TreasuryAccountItem[] }>(
    enabled && canView ? workspace.companyPath("treasury/accounts") : null,
  );
  const chequebooks = useResource<{ items: TreasuryChequebookItem[] }>(
    enabled && canView ? workspace.companyPath("treasury/chequebooks") : null,
  );
  const [toggling, setToggling] = useState<TreasuryAccountItem | null>(null);
  const toggleCommand = useCommand();
  const [togglingChequebook, setTogglingChequebook] = useState<TreasuryChequebookItem | null>(null);
  const toggleChequebookCommand = useCommand();

  function confirmToggleActive() {
    if (!toggling) return;
    const active = !toggling.active;
    void toggleCommand.run(
      workspace.companyPath(`treasury/accounts/${toggling.id}`),
      { method: "PATCH", version: toggling.version, body: { active } },
      () => {
        setToggling(null);
        resource.refresh();
      },
      active ? "فعال شد." : "غیرفعال شد.",
    );
  }

  function confirmToggleChequebookActive(onChanged?: () => void) {
    if (!togglingChequebook) return;
    const active = !togglingChequebook.active;
    void toggleChequebookCommand.run(
      workspace.companyPath(`treasury/chequebooks/${togglingChequebook.id}`),
      { method: "PATCH", version: togglingChequebook.version, body: { active } },
      () => {
        setTogglingChequebook(null);
        chequebooks.refresh();
        onChanged?.();
      },
      active ? "دسته‌چک فعال شد." : "دسته‌چک غیرفعال شد.",
    );
  }

  return {
    capabilities,
    canView,
    canCreate,
    canEdit,
    resource,
    chequebooks,
    toggling,
    setToggling,
    toggleCommand,
    confirmToggleActive,
    togglingChequebook,
    setTogglingChequebook,
    toggleChequebookCommand,
    confirmToggleChequebookActive,
  };
}

export function useTreasuryAccountEditor(
  editing: TreasuryAccountItem | null,
  onSaved: () => void,
) {
  const workspace = useWorkspace();
  const command = useCommand();
  const [kind, setKind] = useState<TreasuryAccountKind>(editing?.kind ?? "bank");
  const [fields, setFields] = useState({
    name: editing?.name ?? "",
    active: editing?.active ?? true,
    bank_name: editing?.bank_name ?? "",
    account_number: editing?.account_number ?? "",
    iban: editing?.iban ?? "",
    branch_name: editing?.branch_name ?? "",
    branch_code: editing?.branch_code ?? "",
    custodian_name: editing?.custodian_name ?? "",
    linked_bank_id: editing?.linked_bank_id ?? "",
  });

  function change<K extends keyof typeof fields>(key: K, value: (typeof fields)[K]) {
    setFields((previous) => ({ ...previous, [key]: value }));
    command.clearError();
  }

  function save() {
    const name = fields.name.trim();
    if (!name || (kind === "pos" && !fields.linked_bank_id)) return;
    const bankFields = {
      bank_name: fields.bank_name.trim() || null,
      account_number: fields.account_number.trim() || null,
      iban: fields.iban.trim() || null,
      branch_name: fields.branch_name.trim() || null,
      branch_code: fields.branch_code.trim() || null,
    };
    const pettyFields = {
      custodian_name: fields.custodian_name.trim() || null,
    };
    const specificFields = {
      bank: bankFields,
      petty_cash: pettyFields,
      cash: {},
      pos: editing?.linked_bank_id === fields.linked_bank_id
        ? {}
        : { linked_bank_id: fields.linked_bank_id },
    }[kind];
    const body = { name, active: fields.active, ...specificFields };
    const path = editing ? `treasury/accounts/${editing.id}` : "treasury/accounts";
    void command.run(
      workspace.companyPath(path),
      editing
        ? { method: "PATCH", version: editing.version, body }
        : { method: "POST", body: { kind, ...body } },
      onSaved,
      editing ? "تغییرات ذخیره شد." : "حساب خزانه ثبت شد.",
    );
  }

  return { kind, setKind, fields, change, save, command };
}

export function useChequebookEditor(
  editing: TreasuryChequebookItem | null,
  initialBankId: string,
  onSaved: () => void,
) {
  const workspace = useWorkspace();
  const command = useCommand();
  const [fields, setFields] = useState({
    treasury_account_id: editing?.treasury_account_id ?? initialBankId,
    title: editing?.title ?? "",
    series: editing?.series ?? "",
    start_number: editing?.start_number ?? "",
    end_number: editing?.end_number ?? "",
    notes: editing?.notes ?? "",
    active: editing?.active ?? true,
  });

  function change<K extends keyof typeof fields>(key: K, value: (typeof fields)[K]) {
    setFields((previous) => ({ ...previous, [key]: value }));
    command.clearError();
  }

  const cleanStart = asciiDigits(fields.start_number).trim();
  const cleanEnd = asciiDigits(fields.end_number).trim();
  const validRange =
    /^\d{1,30}$/.test(cleanStart) &&
    /^\d{1,30}$/.test(cleanEnd) &&
    BigInt(cleanEnd) >= BigInt(cleanStart);
  const leafCount = validRange ? Number(BigInt(cleanEnd) - BigInt(cleanStart) + 1n) : null;

  function save() {
    const title = fields.title.trim();
    if (!title || !fields.treasury_account_id || !cleanStart || !cleanEnd) return;
    const baseBody = {
      title,
      series: fields.series.trim() || null,
      start_number: cleanStart,
      end_number: cleanEnd,
      notes: fields.notes.trim() || null,
      active: fields.active,
    };
    const path = editing ? `treasury/chequebooks/${editing.id}` : "treasury/chequebooks";
    void command.run(
      workspace.companyPath(path),
      editing
        ? { method: "PATCH", version: editing.version, body: baseBody }
        : { method: "POST", body: { treasury_account_id: fields.treasury_account_id, ...baseBody } },
      onSaved,
      editing ? "تغییرات دسته‌چک ذخیره شد." : "دسته‌چک ثبت شد.",
    );
  }

  return { fields, change, save, command, leafCount, validRange };
}

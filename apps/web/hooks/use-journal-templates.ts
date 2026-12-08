"use client";

import { useWorkspace } from "./workspace";
import { useResource } from "./use-resource";
import { useCommand } from "./use-command";
import { useAccountOptions } from "./use-accounting";
import { isAccountPostable } from "@/lib/account-catalogue";
import type { Counterparty } from "@/lib/commercial";

export type JournalTemplateAmountMode = "base" | "percent_of_base" | "balance" | "fixed";

export interface JournalTemplateLine {
  account_id: string;
  side: "debit" | "credit";
  amount_mode: JournalTemplateAmountMode;
  rate_pct: string;
  fixed_amount: string;
  description: string;
}

export interface JournalTemplate {
  id: string;
  name: string;
  description: string;
  active: boolean;
  lines: JournalTemplateLine[];
  version: number;
}

export const AMOUNT_MODE_LABELS: Record<JournalTemplateAmountMode, string> = {
  base: "مبلغ پایه",
  percent_of_base: "درصدی از مبلغ پایه",
  balance: "ترازکننده (مانده سند)",
  fixed: "مبلغ ثابت",
};

export function useJournalTemplates(activeOnly = false) {
  const workspace = useWorkspace();
  const query = activeOnly ? "?active_only=true" : "";
  const resource = useResource<{ items: JournalTemplate[] }>(
    workspace.companyPath(`accounting/journal-templates${query}`),
  );
  const accounts = useAccountOptions(workspace.company?.id || "");
  const counterparties = useResource<{ items: Counterparty[] }>(
    workspace.companyPath("commercial/counterparties?limit=200"),
  );
  const command = useCommand();

  const accountOptions = accounts.items
    .filter((item) => isAccountPostable(item))
    .map((item) => ({
      value: item.id,
      label: `${item.code} · ${item.name}`,
    }));

  const accountById = new Map(accounts.items.map((item) => [item.id, item]));

  const counterpartyOptions = (counterparties.data?.items ?? []).map((cp) => ({
    value: cp.id,
    label: `${cp.name} (${cp.code})`,
  }));

  function createTemplate(
    body: { name: string; description: string; active: boolean; lines: JournalTemplateLine[] },
    onSuccess?: () => void,
  ) {
    void command.run(
      workspace.companyPath("accounting/journal-templates"),
      { body },
      () => {
        resource.refresh();
        onSuccess?.();
      },
      "الگوی سند ایجاد شد.",
    );
  }

  function updateTemplate(
    id: string,
    version: number,
    body: { name: string; description: string; active: boolean; lines: JournalTemplateLine[] },
    onSuccess?: () => void,
  ) {
    void command.run(
      workspace.companyPath(`accounting/journal-templates/${id}`),
      { method: "PATCH", body: { expected_version: version, ...body } },
      () => {
        resource.refresh();
        onSuccess?.();
      },
      "الگوی سند به‌روزرسانی شد.",
    );
  }

  function deleteTemplate(id: string, onSuccess?: () => void) {
    void command.run(
      workspace.companyPath(`accounting/journal-templates/${id}`),
      { method: "DELETE" },
      () => {
        resource.refresh();
        onSuccess?.();
      },
      "الگوی سند حذف شد.",
    );
  }

  function createDraftFromTemplate(
    templateId: string,
    body: {
      period_id: string;
      date: string;
      description: string;
      unit: "IRR" | "TOMAN";
      party_id: string;
      base_amount: string;
    },
    onSuccess?: (result: { draft: { id: string } }) => void,
  ) {
    void command.run<{ draft: { id: string } }>(
      workspace.companyPath(`accounting/journal-templates/${templateId}/drafts`),
      { body },
      (result) => {
        onSuccess?.(result);
      },
      "پیش‌نویس سند از الگو ساخته شد.",
    );
  }

  return {
    workspace,
    resource,
    accounts,
    accountOptions,
    accountById,
    counterpartyOptions,
    command,
    createTemplate,
    updateTemplate,
    deleteTemplate,
    createDraftFromTemplate,
  };
}

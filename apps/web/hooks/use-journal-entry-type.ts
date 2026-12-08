"use client";
import { useState } from "react";
import type { JournalTemplate } from "./use-journal-templates";
import { useResource } from "./use-resource";
import { useWorkspace } from "./workspace";

export function useJournalEntryType(open: boolean) {
  const workspace = useWorkspace();
  const [kind, choose] = useState("manual");
  const templates = useResource<{ items: JournalTemplate[] }>(
    open ? workspace.companyPath("accounting/journal-templates?active_only=true") : null,
  );
  const items = templates.data?.items || [];
  const selectedTemplate = kind.startsWith("template:")
    ? items.find((item) => `template:${item.id}` === kind)
    : undefined;

  return {
    kind,
    choose,
    catalogue: templates,
    selectedTemplate,
    options: [
      { value: "manual", label: "ثبت دستی" },
      ...items.map((item) => ({ value: `template:${item.id}`, label: item.name })),
    ],
  };
}

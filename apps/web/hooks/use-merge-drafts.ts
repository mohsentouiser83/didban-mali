"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import type { JournalDraft } from "@/lib/accounting";
import { persian } from "@/lib/utils";
import { useCommand } from "./use-command";
import { useWorkspace } from "./workspace";

export function useMergeDrafts(onMerged: () => void) {
  const workspace = useWorkspace();
  const command = useCommand();
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState("");
  const [description, setDescription] = useState("");
  const [documentNumber, setDocumentNumber] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});

  function openDialog(drafts: JournalDraft[]) {
    if (drafts.length < 2) return;
    const latestDate = drafts
      .map((d) => d.date)
      .sort()
      .at(-1) ?? new Date().toISOString().slice(0, 10);
    setDate(latestDate);
    setDescription(`ادغام ${persian(drafts.length)} سند`);
    setDocumentNumber("");
    setErrors({});
    command.clearError();
    setOpen(true);
    const path = workspace.companyPath("accounting/drafts/next-numbers");
    if (path) {
      void api<{ reference_number: string; document_number: string }>(path)
        .then((nums) => {
          setDocumentNumber((prev) => prev || nums.document_number);
        })
        .catch(() => {});
    }
  }

  function close() {
    if (!command.busy) setOpen(false);
  }

  function submit(drafts: JournalDraft[]) {
    const nextErrors: Record<string, string> = {};
    if (!date) nextErrors["merge-date"] = "تاریخ سند الزامی است.";
    if (!description.trim()) nextErrors["merge-description"] = "شرح سند الزامی است.";
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length || drafts.length < 2) return;
    const path = workspace.companyPath("accounting/drafts/merge");
    if (!path) return;
    void command.run(
      path,
      {
        body: {
          items: drafts.map((d) => ({
            draft_id: d.id,
            expected_version: d.version,
          })),
          period_id: workspace.periodId,
          date,
          description: description.trim(),
          ...(documentNumber.trim()
            ? { document_number: documentNumber.trim() }
            : {}),
        },
      },
      () => {
        setOpen(false);
        onMerged();
      },
      "اسناد منتخب ادغام شدند.",
    );
  }

  return {
    open,
    date,
    setDate: (next: string) => {
      setDate(next);
      setErrors((prev) => ({ ...prev, "merge-date": "" }));
    },
    description,
    setDescription: (next: string) => {
      setDescription(next);
      setErrors((prev) => ({ ...prev, "merge-description": "" }));
    },
    documentNumber,
    setDocumentNumber,
    errors,
    command,
    openDialog,
    close,
    submit,
  };
}

"use client";
import { useState } from "react";
import { useCommand } from "./use-command";
import { useResource } from "./use-resource";
import { useWorkspace } from "./workspace";

export interface JournalRangeLockItem {
  id: string;
  period_id: string;
  kind: "date_range" | "sequence_range";
  from_date: string | null;
  to_date: string | null;
  from_sequence: number | null;
  to_sequence: number | null;
  active: boolean;
  actor_id: string;
  reason: string;
  unlock_reason: string | null;
  unlocked_by: string | null;
  unlocked_at: string | null;
  version: number;
  created_at: string;
}

export interface JournalRangeLockList {
  period_id: string;
  items: JournalRangeLockItem[];
  max_sequence: number;
  period_min_sequence: number | null;
  period_max_sequence: number | null;
  can_lock: boolean;
  can_unlock: boolean;
}

export function useJournalLocks(periodId: string) {
  const w = useWorkspace();
  const base = periodId ? w.companyPath(`financial-periods/${periodId}/journal-locks`) : null;
  const resource = useResource<JournalRangeLockList>(base);
  const command = useCommand();

  const [kind, setKind] = useState<"date_range" | "sequence_range">("date_range");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [fromSequence, setFromSequence] = useState("");
  const [toSequence, setToSequence] = useState("");
  const [reason, setReason] = useState("");

  const [unlockTarget, setUnlockTarget] = useState<JournalRangeLockItem | null>(null);
  const [unlockReason, setUnlockReason] = useState("");

  const canLock = Boolean(resource.data?.can_lock);
  const canUnlock = Boolean(resource.data?.can_unlock);

  const validRange =
    kind === "date_range"
      ? Boolean(fromDate && toDate && fromDate <= toDate)
      : Boolean(
          fromSequence &&
            toSequence &&
            Number(fromSequence) >= 1 &&
            Number(fromSequence) <= Number(toSequence),
        );

  const lockDisabled = command.busy || !canLock || !validRange || !reason.trim();

  function createLock() {
    if (!base || lockDisabled) return;
    const body =
      kind === "date_range"
        ? {
            kind,
            from_date: fromDate,
            to_date: toDate,
            reason: reason.trim(),
          }
        : {
            kind,
            from_sequence: Number(fromSequence),
            to_sequence: Number(toSequence),
            reason: reason.trim(),
          };
    void command.run(
      base,
      { body },
      () => {
        setFromDate("");
        setToDate("");
        setFromSequence("");
        setToSequence("");
        setReason("");
        resource.refresh();
      },
      "اسناد بازهٔ انتخابی دائم (قفل) شدند.",
    );
  }

  function unlock(item: JournalRangeLockItem) {
    if (!base || command.busy || !canUnlock || !unlockReason.trim()) return;
    void command.run(
      `${base}/${item.id}/unlock`,
      {
        version: item.version,
        body: { reason: unlockReason.trim() },
      },
      () => {
        setUnlockTarget(null);
        setUnlockReason("");
        resource.refresh();
      },
      "قفل دائم کردن اسناد بازگشایی شد.",
    );
  }

  return {
    resource,
    command,
    kind,
    setKind,
    fromDate,
    setFromDate,
    toDate,
    setToDate,
    fromSequence,
    setFromSequence,
    toSequence,
    setToSequence,
    reason,
    setReason,
    canLock,
    canUnlock,
    lockDisabled,
    createLock,
    unlockTarget,
    setUnlockTarget,
    unlockReason,
    setUnlockReason,
    unlock,
  };
}

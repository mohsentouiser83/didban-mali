"use client";
import { useState } from "react";
import { useWorkspace } from "./workspace";
import type { Company } from "@/lib/api";
import { useCommand } from "./use-command";

export function useCompanyManagement() {
  const workspace = useWorkspace();
  const command = useCommand();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [businessMode, setBusinessMode] = useState<"trading" | "service">("trading");
  const [allowNegativeInventory, setAllowNegativeInventory] = useState(false);
  const [snapshot, setSnapshot] = useState<Company | null>(null);
  const selected = selectedId
    ? (workspace.companies.find((item) => item.id === selectedId) ?? snapshot)
    : null;

  return {
    workspace,
    command,
    selectedId,
    selected,
    name,
    setName,
    businessMode,
    setBusinessMode,
    allowNegativeInventory,
    setAllowNegativeInventory,
    openCompany: (id: string) => {
      const company = workspace.companies.find((item) => item.id === id);
      setSnapshot(company || null);
      setName(company?.name || "");
      setBusinessMode(company?.business_mode ?? "trading");
      setAllowNegativeInventory(company?.allow_negative_inventory ?? false);
      setSelectedId(id);
      command.clearError();
    },
    closeCompany: () => {
      if (!command.busy) setSelectedId(null);
    },
    save: () => {
      if (!name.trim() || !selected) return;
      void command.run(
        `/companies/${selected.id}`,
        {
          method: "PATCH",
          version: selected.version,
          body: {
            name: name.trim(),
            business_mode: businessMode,
            allow_negative_inventory: allowNegativeInventory,
          },
        },
        () => {
          setSelectedId(null);
          void workspace.refreshCompanies();
        },
        "شرکت ذخیره شد.",
      );
    },
  };
}

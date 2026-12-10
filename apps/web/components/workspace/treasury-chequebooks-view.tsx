"use client";

import { useWorkspace } from "@/hooks/workspace";
import { NoCompany } from "./page-parts";
import { TreasuryChequebooksWorkspace } from "./treasury-chequebooks-panel";

export function TreasuryChequebooksView() {
  const workspace = useWorkspace();
  return workspace.company ? <TreasuryChequebooksWorkspace key={workspace.company.id} /> : <NoCompany />;
}

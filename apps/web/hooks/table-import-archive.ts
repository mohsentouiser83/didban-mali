"use client";

import { createContext } from "react";
import { api } from "@/lib/api";

export type TableImportTarget =
  | "dimensions"
  | "employees"
  | "contracts"
  | "counterparty_statement"
  | "inventory_items"
  | "inventory_warehouses"
  | "cheques"
  | "chart_of_accounts"
  | "journal_drafts"
  | "commercial_invoices"
  | "proformas"
  | "counterparties"
  | "treasury_documents"
  | "petty_cash_expenses"
  | "client_contracts"
  | "warehouse_vouchers"
  | "payroll_runs"
  | "treasury_accounts";

export interface TableImportFieldDef {
  key: string;
  label: string;
  required?: boolean;
  description?: string;
}

export interface MapTableColumnsResponse {
  target_type: string;
  mapping: Record<string, string>;
  source: "ai" | "heuristic_fallback";
  model_state: string;
  reason_code?: string | null;
  fields: TableImportFieldDef[];
}

export type TableImportColumnMapper = (payload: {
  target_type: string;
  headers: string[];
  sample_rows: (string | number)[][];
  fields?: TableImportFieldDef[];
}) => Promise<MapTableColumnsResponse>;

export const TableImportArchiveContext = createContext<((file: File) => Promise<void>) | null>(null);
export const TableImportColumnMapperContext = createContext<TableImportColumnMapper | null>(null);

export async function archiveTableImport(companyId: string, file: File) {
  const body = new FormData();
  body.append("file", file);
  await api(`/companies/${companyId}/document-archive/spreadsheets`, { method: "POST", body });
}

export async function mapTableImportColumns(
  companyId: string,
  payload: {
    target_type: string;
    headers: string[];
    sample_rows: (string | number)[][];
    fields?: TableImportFieldDef[];
  },
): Promise<MapTableColumnsResponse> {
  return api<MapTableColumnsResponse>(`/companies/${companyId}/imports/map-columns`, {
    method: "POST",
    body: payload,
  });
}

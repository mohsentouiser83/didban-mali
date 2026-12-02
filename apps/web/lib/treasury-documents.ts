import type { JournalDraftWriteResponse } from "./accounting";

export type TreasuryDirection = "receipt" | "payment";
export type TreasuryToolKind = "cash" | "bank_transfer" | "cheque" | "card" | "other";
export type TreasuryAccountKind = "bank" | "cash" | "petty_cash" | "pos";

export interface TreasuryAccountOption {
  id: string;
  kind: TreasuryAccountKind;
  name: string;
  active: boolean;
  bank_name?: string | null;
  account_number?: string | null;
}

export interface TreasuryAccountOptionsResponse {
  items: TreasuryAccountOption[];
}

export interface TreasuryAccountItem extends TreasuryAccountOption {
  code: string | null;
  bank_name: string | null;
  account_number: string | null;
  iban: string | null;
  branch_name: string | null;
  branch_code: string | null;
  is_official?: boolean;
  custodian_name: string | null;
  linked_bank_id: string | null;
  linked_bank_name: string | null;
  account_active: boolean | null;
  needs_completion: boolean;
  version: number;
}

export interface TreasuryChequebookItem {
  id: string;
  company_id: string;
  treasury_account_id: string;
  bank_account_name: string | null;
  bank_name: string | null;
  title: string;
  series: string | null;
  start_number: string;
  end_number: string;
  leaf_count: number;
  active: boolean;
  notes: string | null;
  version: number;
  created_at: string;
}

export const treasuryKindLabels: Record<TreasuryAccountKind, string> = {
  bank: "بانک",
  cash: "صندوق",
  petty_cash: "تنخواه",
  pos: "کارت‌خوان",
};

export interface TreasuryToolLine {
  id: string;
  company_id: string;
  created_at: string;
  document_id: string;
  line_index: number;
  tool_kind: TreasuryToolKind;
  treasury_account_id: string | null;
  point_of_sale_id?: string | null;
  point_of_sale_name?: string | null;
  cheque_id: string | null;
  bank_movement_id: string | null;
  amount: string;
  allocated_amount: string;
  remaining_amount: string;
  has_payment_proof: boolean;
  reference: string | null;
  due_date: string | null;
}

export interface TreasuryAllocationItem {
  id: string;
  company_id: string;
  created_at: string;
  tool_line_id: string;
  invoice_id: string;
  invoice_reference: string | null;
  amount: string;
  date: string;
  actor_id: string;
  reversed_at: string | null;
  reversed_by: string | null;
  reversal_reason: string | null;
}

export interface TreasuryDocumentItem {
  id: string;
  company_id: string;
  created_at: string;
  direction: TreasuryDirection;
  number: string;
  date: string;
  period_id: string;
  counterparty_id: string;
  counterparty_name: string | null;
  counterparty_code: string | null;
  total_amount: string;
  allocated_amount: string;
  allocatable_amount: string;
  has_payment_proof: boolean;
  original_unit: "IRR" | "TOMAN";
  description: string;
  operation_id: string | null;
  journal_id: string | null;
  state: "draft" | "posted" | "reversed";
  actor_id: string;
  version: number;
  tools: TreasuryToolLine[];
  allocations: TreasuryAllocationItem[];
}

export interface TreasuryDocumentListResponse {
  items: TreasuryDocumentItem[];
}

export interface TreasuryPreparedDraftResponse {
  document: TreasuryDocumentItem;
  draft: JournalDraftWriteResponse;
  operation_id: string;
}

"use client";

import { useCallback, useMemo, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { useWorkspace } from "./workspace";
import { useResource } from "./use-resource";
import { useCommand } from "./use-command";
import { asciiDigits, isoDate } from "@/lib/utils";

export interface CounterpartyCandidate {
  id: string;
  code: string;
  name: string;
  national_id?: string;
  phone?: string;
  credit_limit_irr?: string;
  transaction_count: number;
  debit_total: string;
  credit_total: string;
  current_balance: string;
  direction: "debtor" | "creditor" | "settled";
}

export interface StatementRow {
  date: string;
  reference: string;
  debit: string;
  credit: string;
  description: string;
}

export interface CounterpartyLedgerEntry {
  id: string;
  journal_id?: string;
  journal_sequence?: number;
  date: string;
  reference: string;
  description: string;
  account_code: string;
  debit: string;
  credit: string;
  running_balance: string;
  source_kind: string;
}

export interface CounterpartyLedger {
  counterparty: {
    id: string;
    code: string;
    name: string;
    national_id?: string;
    phone?: string;
    credit_limit_irr?: string;
  };
  entries: CounterpartyLedgerEntry[];
  totals: {
    debit_total: string;
    credit_total: string;
    net_balance: string;
    raw_balance: string;
    direction: "debtor" | "creditor" | "settled";
    entry_count: number;
  };
}

export type ReconciliationStatus = "open" | "reviewed" | "disputed" | "completed" | "reconciled";
export type DecisionStatus = "reviewed" | "disputed" | "completed";

export interface ReconciliationRunSummaryRow {
  id: string;
  counterparty_id: string;
  party_name: string;
  as_of_date: string;
  book_balance: string;
  statement_balance: string;
  discrepancy: string;
  matched_count: number;
  open_book_count: number;
  open_statement_count: number;
  status: ReconciliationStatus | string;
  notes?: string;
  created_at?: string | null;
}

export interface ReconciliationRunResult extends ReconciliationRunSummaryRow {
  company_id: string;
  payload: {
    as_of_date: string;
    counterparty: { id: string; code: string; name: string };
    tolerance_days: number;
    matched_items: Array<{
      type: string;
      label: string;
      book_item: CounterpartyLedgerEntry;
      statement_item: StatementRow;
      matched_amount: string;
    }>;
    discrepancy_items: Array<{
      type: string;
      label: string;
      book_item: CounterpartyLedgerEntry;
      statement_item: StatementRow;
      difference: string;
    }>;
    open_in_book: Array<CounterpartyLedgerEntry & { nature: string }>;
    open_in_statement: Array<StatementRow & { id: string; nature: string }>;
    summary: {
      book_debit_total: string;
      book_credit_total: string;
      book_balance: string;
      book_direction: string;
      statement_debit_total: string;
      statement_credit_total: string;
      statement_balance: string;
      statement_direction?: "debtor" | "creditor" | "settled";
      discrepancy: string;
      discrepancy_direction?: "book_higher" | "statement_higher" | "none";
      is_fully_reconciled: boolean;
      matched_count: number;
      open_book_count: number;
      open_statement_count: number;
      discrepancy_count: number;
    };
  };
}

const DATE_PATTERN = /^\d{4}[-/]\d{1,2}[-/]\d{1,2}$/;

/** Normalize a user-entered amount: Persian/Arabic digits, thousands separators and spaces. */
export function normalizeAmount(value: unknown): string {
  const raw = asciiDigits(String(value ?? ""))
    .replace(/[,٬،\s\u200c]/g, "")
    .replace(/^\((.*)\)$/, "-$1");
  return raw === "" ? "0" : raw;
}

export function normalizeDate(value: unknown): string {
  return asciiDigits(String(value ?? "").trim()).replace(/-/g, "/");
}

function isNumeric(value: string) {
  return /^-?\d+(\.\d+)?$/.test(value);
}

function splitLine(line: string): string[] {
  // Comma is never a column separator: Excel copies amounts like 100,000,000.
  const separator = line.includes("\t") ? "\t" : line.includes(";") ? ";" : line.includes("|") ? "|" : null;
  return (separator ? line.split(separator) : [line]).map((part) => part.trim());
}

/** Split a signed amount into debit/credit. Negative values are credits. */
function signedToSides(value: string): { debit: string; credit: string } {
  if (!isNumeric(value)) return { debit: value, credit: "0" };
  return value.startsWith("-") ? { debit: "0", credit: value.slice(1) } : { debit: value, credit: "0" };
}

/**
 * Parse a table copied from Excel or a statement.
 * Supported layouts:
 *   date, reference, debit, credit[, description]
 *   date, reference, signed amount[, description]
 * Header rows (first cell not a date) are skipped.
 */
export function parseStatementText(text: string): StatementRow[] {
  const rows: StatementRow[] = [];
  for (const line of text.split(/\r?\n/)) {
    if (!line.trim()) continue;
    const parts = splitLine(line);
    const date = normalizeDate(parts[0]);
    if (parts.length < 3 || !DATE_PATTERN.test(date)) continue;
    const reference = parts[1] ?? "";
    const third = normalizeAmount(parts[2]);
    const fourth = parts[3] !== undefined ? normalizeAmount(parts[3]) : undefined;
    if (fourth !== undefined && isNumeric(fourth)) {
      rows.push({ date, reference, debit: third, credit: fourth, description: parts.slice(4).join(" ").trim() });
    } else {
      rows.push({ date, reference, ...signedToSides(third), description: parts.slice(3).join(" ").trim() });
    }
  }
  return rows;
}

/** Return a Persian validation message for a statement row, or null when valid. */
export function validateStatementRow(row: StatementRow): string | null {
  if (!DATE_PATTERN.test(normalizeDate(row.date))) return "تاریخ معتبر نیست.";
  const debit = normalizeAmount(row.debit);
  const credit = normalizeAmount(row.credit);
  if (!isNumeric(debit) || !isNumeric(credit)) return "مبلغ باید عدد باشد.";
  if (Number(debit) < 0 || Number(credit) < 0) return "مبلغ منفی مجاز نیست.";
  if (Number(debit) > 0 && Number(credit) > 0) return "هر ردیف فقط بدهکار یا بستانکار داشته باشد.";
  if (Number(debit) === 0 && Number(credit) === 0) return "مبلغ ردیف صفر است.";
  return null;
}

function swapSides(row: StatementRow): StatementRow {
  return { ...row, debit: row.credit, credit: row.debit };
}

export function useCounterpartyReconciliation(initialPartyId = "") {
  const workspace = useWorkspace();
  const [selectedPartyId, setSelectedPartyIdState] = useState<string>(initialPartyId);
  const [asOfDate, setAsOfDate] = useState<string>(isoDate(new Date()));
  const [toleranceDays, setToleranceDays] = useState<number>(7);
  const [statementSource, setStatementSource] = useState<"manual" | "paste" | "excel" | "none">("none");
  const [statementRows, setStatementRows] = useState<StatementRow[]>([]);
  /** "party": statement columns are from the counterparty's books (their debit = our credit). */
  const [perspective, setPerspective] = useState<"party" | "ours">("party");
  const [activeRun, setActiveRun] = useState<ReconciliationRunResult | null>(null);
  const [runLoading, setRunLoading] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [rawPastedText, setRawPastedText] = useState("");

  const candidates = useResource<{ items: CounterpartyCandidate[] }>(
    workspace.companyPath("counterparties/reconciliation-candidates"),
  );

  const ledger = useResource<CounterpartyLedger>(
    selectedPartyId
      ? workspace.companyPath(`counterparties/${selectedPartyId}/statement-ledger?as_of_date=${asOfDate}`)
      : null,
  );

  const history = useResource<{ items: ReconciliationRunSummaryRow[] }>(
    selectedPartyId
      ? workspace.companyPath(`counterparties/reconciliations?counterparty_id=${encodeURIComponent(selectedPartyId)}`)
      : workspace.companyPath("counterparties/reconciliations"),
  );

  const reconcileCommand = useCommand();
  const decideCommand = useCommand();

  const clearRows = useCallback(() => {
    setStatementRows([]);
    setRawPastedText("");
    setStatementSource("none");
  }, []);

  /** Changing the counterparty discards rows and results that belong to the previous one. */
  const setSelectedPartyId = useCallback(
    (partyId: string) => {
      setSelectedPartyIdState((previous) => {
        if (previous !== partyId) {
          clearRows();
          setActiveRun(null);
          setRunError(null);
        }
        return partyId;
      });
    },
    [clearRows],
  );

  const parsePastedTable = (text: string) => {
    setRawPastedText(text);
    const parsed = parseStatementText(text);
    if (parsed.length > 0) {
      setStatementRows(parsed);
      setStatementSource("paste");
    }
    return parsed.length;
  };

  const addManualRow = (row: StatementRow) => {
    setStatementRows((prev) => [...prev, { ...row, date: normalizeDate(row.date) }]);
    setStatementSource((prev) => (prev === "none" ? "manual" : prev));
  };

  const updateRow = (index: number, patch: Partial<StatementRow>) => {
    setStatementRows((prev) => prev.map((row, i) => (i === index ? { ...row, ...patch } : row)));
  };

  const removeRow = (index: number) => {
    setStatementRows((prev) => prev.filter((_, i) => i !== index));
  };

  const rowErrors = useMemo(() => statementRows.map(validateStatementRow), [statementRows]);
  const hasRowErrors = rowErrors.some(Boolean);
  const canReconcile = !!selectedPartyId && !!asOfDate && !hasRowErrors && workspace.canWrite;

  const executeReconcile = async () => {
    if (!canReconcile) return;
    const rows = statementRows.map((row) => {
      const normalized = {
        ...row,
        date: normalizeDate(row.date),
        debit: normalizeAmount(row.debit),
        credit: normalizeAmount(row.credit),
      };
      // The server compares statement credit with our debit, i.e. it expects the party's perspective.
      return perspective === "ours" ? swapSides(normalized) : normalized;
    });
    const result = await reconcileCommand.run<ReconciliationRunResult>(
      workspace.companyPath("counterparties/reconcile"),
      {
        body: {
          counterparty_id: selectedPartyId,
          as_of_date: asOfDate,
          tolerance_days: toleranceDays,
          statement_rows: rows,
        },
      },
    );
    if (result) {
      setActiveRun(result);
      void history.refresh();
    }
    return result;
  };

  /** Load the full run (with payload) from the details API; history rows have no payload. */
  const openRun = async (runId: string) => {
    setRunLoading(true);
    setRunError(null);
    try {
      const path = workspace.companyPath(`counterparties/reconciliations/${runId}`);
      if (!path) return null;
      const run = await api<ReconciliationRunResult>(path);
      setActiveRun(run);
      return run;
    } catch (error) {
      setRunError(error instanceof ApiError ? error.message : "جزئیات تطبیق دریافت نشد.");
      return null;
    } finally {
      setRunLoading(false);
    }
  };

  const decideRun = async (runId: string, status: DecisionStatus, notes: string) => {
    const result = await decideCommand.run<{ id: string; status: string; notes?: string }>(
      workspace.companyPath(`counterparties/reconciliations/${runId}/decide`),
      { body: { run_id: runId, status, notes } },
    );
    if (result) {
      setActiveRun((prev) =>
        prev && prev.id === runId ? { ...prev, status: result.status, notes: result.notes ?? notes } : prev,
      );
      void history.refresh();
    }
    return result;
  };

  return {
    workspace,
    selectedPartyId,
    setSelectedPartyId,
    asOfDate,
    setAsOfDate,
    toleranceDays,
    setToleranceDays,
    statementSource,
    setStatementSource,
    statementRows,
    setStatementRows,
    perspective,
    setPerspective,
    rawPastedText,
    parsePastedTable,
    addManualRow,
    updateRow,
    removeRow,
    clearRows,
    rowErrors,
    hasRowErrors,
    canReconcile,
    candidates,
    ledger,
    history,
    activeRun,
    setActiveRun,
    openRun,
    runLoading,
    runError,
    reconcileCommand,
    decideCommand,
    executeReconcile,
    decideRun,
  };
}

export const isFinalStatus = (status: string) => status === "reconciled";

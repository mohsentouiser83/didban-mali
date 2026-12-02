"use client";

import { useState } from "react";
import { useCommand } from "@/hooks/use-command";
import { useResource } from "@/hooks/use-resource";
import { useWorkspace } from "@/hooks/workspace";
import { listItems } from "@/lib/api";
import { addExactAmounts } from "@/lib/financial-presentation";
import { moduleAllows } from "@/lib/module-access";
import type { NativeInvoice } from "@/lib/native-invoices";
import { compareInvoiceAmounts, tehranToday } from "@/lib/native-invoices";
import type { Counterparty } from "@/lib/commercial";
import {
  treasuryKindLabels,
  type TreasuryAccountOptionsResponse,
  type TreasuryAllocationItem,
  type TreasuryChequebookItem,
  type TreasuryDirection,
  type TreasuryDocumentItem,
  type TreasuryDocumentListResponse,
  type TreasuryToolKind,
} from "@/lib/treasury-documents";
import { amount } from "@/lib/utils";

interface ChequeOption {
  id: string;
  number: string;
  direction: string;
  amount: string;
  state: string;
  due_date?: string;
}

interface ReversingTreasuryAllocation {
  allocation: TreasuryAllocationItem;
  documentId: string;
  documentNumber: string;
  documentVersion: number;
}

export interface ToolInputRow {
  key: number;
  tool_kind: TreasuryToolKind;
  treasury_account_id: string;
  cheque_id: string;
  chequebook_id: string;
  cheque_number: string;
  sayad_id: string;
  bank_name: string;
  branch_name: string;
  issuer_name: string;
  issue_date: string;
  due_date: string;
  amount: string;
  reference: string;
}

export const toolLabel: Record<string, string> = {
  cash: "نقد / صندوق / تنخواه",
  bank_transfer: "حواله بانکی",
  cheque: "چک",
  other: "سایر",
};

export const stateLabel: Record<string, string> = {
  draft: "پیش‌نویس",
  posted: "ثبت‌شده",
  reversed: "برگشت‌خورده",
};

export function useTreasuryDocuments(options?: { creationOnly?: boolean; onCreated?: () => void }) {
  const workspace = useWorkspace();
  const canView = moduleAllows(workspace.company, "treasury", "view");
  const canCreate = moduleAllows(workspace.company, "treasury", "create", workspace.canWrite);
  const canDelete = moduleAllows(workspace.company, "treasury", "delete", workspace.canWrite);
  const canCreateParty = moduleAllows(workspace.company, "commercial", "create",
    workspace.company?.role === "owner" || workspace.company?.role === "finance_manager",
  );
  const docs = useResource<TreasuryDocumentListResponse>(!options?.creationOnly && canView ? workspace.companyPath("treasury/documents") : null);
  const accounts = useResource<TreasuryAccountOptionsResponse>(canView ? workspace.companyPath("treasury/accounts/options?active_only=true") : null);
  const counterparties = useResource<{ items: Counterparty[] }>(workspace.companyPath("commercial/counterparties?limit=100"));
  const invoices = useResource<{ items: NativeInvoice[] }>(workspace.companyPath("accounting/native-invoices?limit=100"));
  const cheques = useResource<{ items: ChequeOption[] }>(workspace.companyPath("cheques?limit=50"));
  const chequebooks = useResource<{ items: TreasuryChequebookItem[] }>(canView ? workspace.companyPath("treasury/chequebooks?active_only=true") : null);
  const cmd = useCommand();

  const [createOpen, setCreateOpen] = useState(false);
  const [createClientError, setCreateClientError] = useState("");
  const [allocDoc, setAllocDoc] = useState<TreasuryDocumentItem | null>(null);
  const [reversingAlloc, setReversingAlloc] = useState<ReversingTreasuryAllocation | null>(null);
  const [partyQuickCreateOpen, setPartyQuickCreateOpen] = useState(false);
  const [viewingParty, setViewingParty] = useState<Counterparty | null>(null);

  // Create form state
  const [direction, setDirection] = useState<TreasuryDirection>("receipt");
  const [docDate, setDocDate] = useState(tehranToday);
  const [partyId, setPartyId] = useState("");
  const [description, setDescription] = useState("");
  const [tools, setTools] = useState<ToolInputRow[]>([
    {
      key: 1,
      tool_kind: "bank_transfer",
      treasury_account_id: "",
      cheque_id: "",
      chequebook_id: "",
      cheque_number: "",
      sayad_id: "",
      bank_name: "",
      branch_name: "",
      issuer_name: "",
      issue_date: "",
      due_date: "",
      amount: "",
      reference: "",
    },
  ]);

  // Allocate tool form state
  const [selectedToolId, setSelectedToolId] = useState("");
  const [selectedInvoiceId, setSelectedInvoiceId] = useState("");
  const [allocAmount, setAllocAmount] = useState("");
  const [reverseReason, setReverseReason] = useState("");

  const cpOptions = listItems(counterparties.data).map((c) => ({ value: c.id, label: `${c.name} (${c.code})` }));
  const cpNames = Object.fromEntries(listItems(counterparties.data).map((c) => [c.id, c.name]));
  const treasuryAccounts = listItems(accounts.data);
  const taOptions = (kind: TreasuryToolKind) => treasuryAccounts
    .filter((account) => {
      if (account.kind === "pos") return false;
      if (kind === "bank_transfer" || kind === "cheque") return account.kind === "bank";
      if (kind === "cash") return account.kind === "cash" || account.kind === "petty_cash";
      return true;
    })
    .map((account) => {
      const prefix = treasuryKindLabels[account.kind] || "";
      const detail = account.bank_name
        ? ` (${account.bank_name}${account.account_number ? ` - ${account.account_number}` : ""})`
        : "";
      return {
        value: account.id,
        label: `${prefix} · ${account.name}${detail}`,
      };
    });
  const chequebookOptions = listItems(chequebooks.data).map((cb) => ({
    value: cb.id,
    label: `${cb.title}${cb.bank_account_name ? ` (${cb.bank_account_name})` : ""} [${cb.start_number}–${cb.end_number}]`,
  }));
  const invNames = Object.fromEntries(listItems(invoices.data).map((i) => [i.id, i.reference]));

  const eligibleCheques = listItems(cheques.data).filter((ch) =>
    ch.direction === (direction === "receipt" ? "received" : "issued"),
  );
  const chequeOptions = [
    { value: "", label: "ثبت بدون اتصال به رکورد چک صیادی" },
    ...eligibleCheques.map((ch) => ({
      value: ch.id,
      label: `چک ${ch.number} — ${amount(ch.amount)} ریال`,
    })),
  ];

  const allocInvOptions = allocDoc
    ? listItems(invoices.data)
        .filter((inv) => {
          const expectedDir = allocDoc.direction === "receipt" ? "sale" : "purchase";
          if (inv.direction !== expectedDir) return false;
          const matchesParty =
            inv.party_record_id === allocDoc.counterparty_id ||
            inv.party_id === allocDoc.counterparty_id ||
            (!!allocDoc.counterparty_code && inv.party_id === allocDoc.counterparty_code) ||
            (!!allocDoc.counterparty_name && inv.party_name === allocDoc.counterparty_name);
          if (!matchesParty) return false;
          return compareInvoiceAmounts(inv.remaining, "0") > 0;
        })
        .map((i) => ({
          value: i.id,
          label: `${i.reference} — مانده باز: ${amount(i.remaining)} ریال`,
        }))
    : [];

  function validateCreateDetails() {
    if (!workspace.periodId) {
      setCreateClientError("دوره مالی را انتخاب کنید.");
      return false;
    }
    if (!docDate) {
      setCreateClientError("تاریخ سند را وارد کنید.");
      return false;
    }
    if (!partyId) {
      setCreateClientError("طرف حساب را انتخاب کنید.");
      return false;
    }
    setCreateClientError("");
    return true;
  }

  function submitCreate() {
    const periodId = workspace.periodId;
    if (!validateCreateDetails() || !periodId) return;
    if (
      tools.length === 0 ||
      tools.some((t) => {
        const val = Number(t.amount.trim());
        return !t.amount.trim() || !Number.isFinite(val) || val <= 0;
      })
    ) {
      setCreateClientError("مبلغ همهٔ اقلام دریافت و پرداخت باید بیشتر از صفر باشد.");
      return;
    }
    setCreateClientError("");
    void cmd.run<TreasuryDocumentItem>(
      workspace.companyPath("treasury/documents"),
      {
        body: {
          direction,
          date: docDate,
          period_id: periodId,
          party_id: partyId,
          unit: "IRR",
          description: description.trim(),
          tools: tools.map((t) => ({
            tool_kind: t.tool_kind,
            treasury_account_id: t.treasury_account_id || null,
            cheque_id: t.cheque_id || null,
            ...(t.tool_kind === "cheque" && !t.cheque_id && {
              chequebook_id: t.chequebook_id || null,
              cheque_number: t.cheque_number.trim() || null,
              sayad_id: t.sayad_id.trim() || null,
              bank_name: t.bank_name.trim() || null,
              branch_name: t.branch_name.trim() || null,
              issuer_name: t.issuer_name.trim() || null,
              issue_date: t.issue_date || null,
            }),
            due_date: t.due_date || null,
            amount: t.amount.trim(),
            reference: t.reference.trim() || null,
          })),
        },
      },
      () => {
        setCreateOpen(false);
        if (!options?.creationOnly) docs.refresh();
        options?.onCreated?.();
      },
      "پیش‌نویس سند خزانه ثبت شد.",
    );
  }

  function submitAllocate() {
    if (!allocDoc || !selectedToolId || !selectedInvoiceId) return;
    void cmd.run<TreasuryDocumentItem>(
      workspace.companyPath(`treasury/documents/${allocDoc.id}/allocations`),
      {
        version: allocDoc.version,
        body: {
          tool_line_id: selectedToolId,
          invoice_id: selectedInvoiceId,
          amount: allocAmount.trim(),
        },
      },
      (updatedDoc) => {
        if (updatedDoc && docs.data) {
          docs.replace?.({
            items: docs.data.items.map((item) =>
              item.id === updatedDoc.id ? updatedDoc : item,
            ),
          });
        }
        setAllocDoc(null);
        docs.refresh();
      },
      "تخصیص ابزار خزانه به فاکتور ثبت شد.",
    );
  }

  function submitReverse() {
    if (!reversingAlloc || !reverseReason.trim()) return;
    void cmd.run<TreasuryDocumentItem>(
      workspace.companyPath(`treasury/allocations/${reversingAlloc.allocation.id}/reverse`),
      {
        version: reversingAlloc.documentVersion,
        body: { reason: reverseReason.trim() },
      },
      (updatedDoc) => {
        if (updatedDoc && docs.data) {
          docs.replace?.({
            items: docs.data.items.map((item) =>
              item.id === updatedDoc.id ? updatedDoc : item,
            ),
          });
        }
        setReversingAlloc(null);
        setReverseReason("");
        docs.refresh();
      },
      "تخصیص خزانه برگشت داده شد.",
    );
  }

  const isReverseVersionConflict = cmd.error?.code === "version_conflict";

  const docRows = (docs.data?.items ?? []).map((doc) => {
    const remainder = doc.allocations
      .filter((allocation) => !allocation.reversed_at)
      .reduce<string | null>((remaining, allocation) => addExactAmounts(remaining, `-${allocation.amount}`), doc.total_amount);
    const allocatableVal = doc.allocatable_amount ?? (
      remainder !== null && compareInvoiceAmounts(remainder, "0") < 0 ? "0" : remainder
    );
    return {
      doc,
      allocatableVal,
      firstAvailableTool: doc.tools.find((tool) => compareInvoiceAmounts(tool.remaining_amount ?? tool.amount, "0") > 0),
      canAllocate: canCreate && doc.state !== "reversed" && compareInvoiceAmounts(allocatableVal, "0") > 0,
      hasProof: doc.has_payment_proof ?? false,
    };
  });

  return {
    workspace,
    canView,
    canCreate,
    canDelete,
    canCreateParty,
    docs,
    counterparties,
    cmd,
    createOpen,
    setCreateOpen,
    createClientError,
    setCreateClientError,
    allocDoc,
    setAllocDoc,
    reversingAlloc,
    setReversingAlloc,
    partyQuickCreateOpen,
    setPartyQuickCreateOpen,
    viewingParty,
    setViewingParty,
    direction,
    setDirection,
    docDate,
    setDocDate,
    partyId,
    setPartyId,
    description,
    setDescription,
    tools,
    setTools,
    selectedToolId,
    setSelectedToolId,
    selectedInvoiceId,
    setSelectedInvoiceId,
    allocAmount,
    setAllocAmount,
    reverseReason,
    setReverseReason,
    cpOptions,
    cpNames,
    taOptions,
    chequebookOptions,
    invNames,
    chequeOptions,
    allocInvOptions,
    submitCreate,
    validateCreateDetails,
    submitAllocate,
    submitReverse,
    isReverseVersionConflict,
    docRows,
  };
}

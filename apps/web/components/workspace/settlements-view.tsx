"use client";

import { TableRowAction, TableRowActions } from "@/components/ui/table-row-actions";
import { ArrowsLeftRightIcon, ArrowCounterClockwiseIcon, PlusIcon, TextAaIcon } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button, ButtonLink } from "@/components/ui/button";
import { ColumnFilteredTable, type ListColumn } from "@/components/ui/column-filtered-table";
import { ErrorState, LoadingState } from "@/components/ui/content-states";
import { Dialog } from "@/components/ui/dialog";
import { Drawer } from "@/components/ui/drawer";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { Textarea } from "@/components/ui/input";
import {
  TableCell,
  TableRow,
  TableRowHeader,
  resolveImportedColumnIndex,
  type ParsedTableImport,
} from "@/components/ui/table";
import { useSettlementList, type SettlementRow } from "@/hooks/use-settlement-list";
import { api, type Allocation } from "@/lib/api";
import type { Counterparty } from "@/lib/commercial";
import { tehranToday } from "@/lib/date-utils";
import { parseImportDate, parseImportNumber, runBatchImport } from "@/lib/excel-import-helpers";
import { useCommand } from "@/hooks/use-command";
import { useWorkspace } from "@/hooks/workspace";
import { moduleAllows } from "@/lib/module-access";
import { amount, displayDate } from "@/lib/utils";
import { useState } from "react";
import { NoCompany, PageHeader, Panel } from "./page-parts";
import { TreasuryDocumentTable } from "./treasury-document-table";
import { TreasuryDocumentDialogs } from "./treasury-documents-panel";

export function SettlementsView() {
  const { company, user } = useWorkspace();
  return company ? <SettlementList key={`${user?.id}:${company.id}`} /> : <NoCompany />;
}

function SettlementList() {
  const workspace = useWorkspace();
  const canViewAllocations = moduleAllows(workspace.company, "cashflow", "view");
  const canReverseAllocation = canViewAllocations && moduleAllows(workspace.company, "cashflow", "delete", workspace.canWrite);
  const { allocations, treasury, rows } = useSettlementList(canViewAllocations);
  const command = useCommand();
  const [reversing, setReversing] = useState<Allocation | null>(null);
  const [reason, setReason] = useState("");
  const [treasuryId, setTreasuryId] = useState<string | null>(null);
  const shownTreasury = treasury.docRows.filter(({ doc }) => doc.id === treasuryId);
  const columns: ListColumn<SettlementRow>[] = [
    { label: "شماره / مرجع", value: (row) => row.reference },
    { label: "نوع", value: (row) => row.kind },
    { label: "تاریخ", value: (row) => displayDate(row.date) },
    { label: "طرف‌حساب", value: (row) => row.counterparty },
    { label: "مرجع بانکی", value: (row) => row.bankReference },
    { label: `مبلغ (${workspace.unit === "IRR" ? "ریال" : "تومان"})`, numeric: true, value: (row) => amount(row.amount, workspace.unit) },
    { label: "وضعیت", value: (row) => row.status },
    { label: "عملیات", srOnly: true },
  ];
  const resources = [allocations, treasury.docs];

  const handleImportExcel = async (parsed: ParsedTableImport) => {
    if (!treasury.canCreate || !workspace.company || !workspace.periodId || !parsed.rows.length) return;
    const dirIdx = resolveImportedColumnIndex(parsed, "direction", ["نوع", "جهت", "direction", "kind"]);
    const dateIdx = resolveImportedColumnIndex(parsed, "date", ["تاریخ", "date"]);
    const partyIdx = resolveImportedColumnIndex(parsed, "party_name", ["طرف حساب", "طرف‌حساب", "مشتری", "تامین کننده", "party", "party_name"]);
    const accIdx = resolveImportedColumnIndex(parsed, "treasury_account", ["حساب خزانه", "بانک", "صندوق", "حساب", "treasury_account"]);
    const amtIdx = resolveImportedColumnIndex(parsed, "amount", ["مبلغ", "amount"]);
    const refIdx = resolveImportedColumnIndex(parsed, "bank_reference", ["مرجع", "مرجع بانکی", "شماره پیگیری", "bank_reference", "reference"]);
    const descIdx = resolveImportedColumnIndex(parsed, "description", ["شرح", "بابت", "description"]);

    const [cpResp, trResp] = await Promise.all([
      api<{ items: Counterparty[] }>(`/companies/${workspace.company.id}/commercial/counterparties?active_only=true&limit=200`).catch(() => ({ items: [] as Counterparty[] })),
      api<{ items: { id: string; kind: string; name: string; code?: string | null }[] }>(`/companies/${workspace.company.id}/treasury/accounts?active_only=true`).catch(() => ({ items: [] as { id: string; kind: string; name: string; code?: string | null }[] })),
    ]);
    const cpList = cpResp.items ?? [];
    const trList = trResp.items ?? [];
    const fallbackAccount = trList[0];

    const payloads: Record<string, unknown>[] = [];
    const fallbackDate = tehranToday();

    for (const row of parsed.rows) {
      const rawParty = partyIdx >= 0 ? String(row[partyIdx] ?? "").trim() : "";
      const amtVal = amtIdx >= 0 ? parseImportNumber(row[amtIdx]) : NaN;
      if (!rawParty || !Number.isFinite(amtVal) || amtVal <= 0) continue;

      const cp = cpList.find((c) => c.code.toLowerCase() === rawParty.toLowerCase() || c.name.toLowerCase() === rawParty.toLowerCase());
      const rawAcc = accIdx >= 0 ? String(row[accIdx] ?? "").trim().toLowerCase() : "";
      const acc = (rawAcc ? trList.find((a) => a.name.toLowerCase() === rawAcc || (a.code ?? "").toLowerCase() === rawAcc) : null) ?? fallbackAccount;
      if (!acc) continue;

      const rawDir = dirIdx >= 0 ? String(row[dirIdx] ?? "").trim().toLowerCase() : "";
      const direction = rawDir.includes("پرداخت") || rawDir.includes("payment") ? "payment" : "receipt";
      const date = (dateIdx >= 0 ? parseImportDate(row[dateIdx]) : null) ?? fallbackDate;
      const ref = refIdx >= 0 ? String(row[refIdx] ?? "").trim() || null : null;
      const desc = descIdx >= 0 ? String(row[descIdx] ?? "").trim() : "";

      payloads.push({
        direction,
        date,
        period_id: workspace.periodId,
        party_id: cp ? cp.code : rawParty,
        unit: workspace.unit,
        description: desc,
        tools: [{
          tool_kind: acc.kind === "bank" ? "bank_transfer" : "cash",
          treasury_account_id: acc.id,
          amount: String(Math.round(amtVal)),
          reference: ref,
        }],
        allocations: [],
      });
    }

    await runBatchImport(
      payloads,
      (body) => api(`/companies/${workspace.company!.id}/treasury/documents`, { method: "POST", body }),
      "سند دریافت و پرداخت",
      () => {
        treasury.docs.refresh();
        allocations.refresh();
      },
    );
  };

  return (
    <>
      <PageHeader icon={ArrowsLeftRightIcon} title="دریافت و پرداخت" action={
        <div className="flex flex-wrap gap-2">
          {treasury.canCreate && (
            <ButtonLink href="/settlements/new">
              <PlusIcon size={18} aria-hidden />ثبت دریافت یا پرداخت
            </ButtonLink>
          )}
        </div>
      } />
      <Panel>
        {resources.map((resource, index) => resource.error && (
          <ErrorState key={index} message={resource.error.message} />
        ))}
        {resources.some((resource) => resource.loading) ? (
          <LoadingState label="در حال دریافت اسناد دریافت و پرداخت" variant="table" />
        ) : (
          <ColumnFilteredTable
            label="دریافت و پرداخت"
            columns={columns}
            rows={rows}
            emptyTitle="هنوز دریافت یا پرداختی ثبت نشده است"
            importTarget="treasury_documents"
            onImport={treasury.canCreate ? handleImportExcel : undefined}
            renderRow={(row) => {
              const { source } = row;
              return (
                <TableRow key={row.id}>
                  <TableRowHeader><bdi>{row.reference}</bdi></TableRowHeader>
                  <TableCell>{row.kind}</TableCell>
                  <TableCell className="whitespace-nowrap">{displayDate(row.date)}</TableCell>
                  <TableCell>{row.counterparty}</TableCell>
                  <TableCell><bdi>{row.bankReference}</bdi></TableCell>
                  <TableCell numeric className="whitespace-nowrap">{amount(row.amount, workspace.unit)}</TableCell>
                  <TableCell><Badge>{row.status}</Badge></TableCell>
                  <TableCell>
                    <TableRowActions label={`عملیات ${row.reference}`}>
                      {source.kind === "treasury" ? (
                      <TableRowAction onClick={() => setTreasuryId(source.row.doc.id)} kind="view">جزئیات</TableRowAction>
                    ) : canReverseAllocation && !source.allocation.reversed_at && (
                      <TableRowAction
                        onClick={() => {
                            setReversing(source.allocation);
                            setReason("");
                            command.clearError();
                        }}
                        icon={<ArrowCounterClockwiseIcon size={16} aria-hidden />}
                        danger
                      >
                        برگشت
                      </TableRowAction>
                    )}
                    </TableRowActions>
                  </TableCell>
                </TableRow>
              );
            }}
          />
        )}
      </Panel>
      <Drawer title="جزئیات سند خزانه" open={!!treasuryId} onOpenChange={(open) => !open && setTreasuryId(null)} className="sm:max-w-4xl">
        <TreasuryDocumentTable view={{ ...treasury, docRows: shownTreasury }} hideJournalLink />
      </Drawer>
      <TreasuryDocumentDialogs view={treasury} showNavigation={false} />
      <Dialog
        title="برگشت تخصیص"
        open={!!reversing}
        onOpenChange={(open) => {
          if (!open) setReversing(null);
        }}
      >
        <Form
          fieldErrors={command.error?.fields}
          onSubmit={(event) => {
            event.preventDefault();
            if (reversing)
              void command.run(
                workspace.companyPath(`allocations/${reversing.id}/reversals`),
                {
                  body: {
                    reason: reason.trim(),
                    expected_version: reversing.version,
                  },
                  version: reversing.version,
                },
                () => {
                  setReversing(null);
                  allocations.refresh();
                },
                "برگشت ثبت شد.",
              );
          }}
        >
          <Field id="reversal-reason" label="دلیل برگشت" icon={TextAaIcon}>
            <Textarea
              id="reversal-reason"
              required
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </Field>
          <FormMessage error>{command.error?.message}</FormMessage>
          <Button type="submit" variant="danger" busy={command.busy}>
            ثبت برگشت
          </Button>
        </Form>
      </Dialog>
    </>
  );
}

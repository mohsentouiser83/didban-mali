"use client";

import { TableRowAction, TableRowActions } from "@/components/ui/table-row-actions";
import { ReceiptIcon, PlusIcon } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button, ButtonLink } from "@/components/ui/button";
import { ErrorState, LoadingState, StatusMessage } from "@/components/ui/content-states";
import { Drawer } from "@/components/ui/drawer";
import { DetailField } from "@/components/ui/field-layout";
import { ColumnFilteredTable, type ListColumn } from "@/components/ui/column-filtered-table";
import {
  TableCell,
  TableRow,
  TableRowHeader,
  resolveImportedColumnIndex,
  type ParsedTableImport,
} from "@/components/ui/table";
import { api } from "@/lib/api";
import type { Counterparty } from "@/lib/commercial";
import { tehranToday } from "@/lib/date-utils";
import { parseImportDate, parseImportNumber, runBatchImport } from "@/lib/excel-import-helpers";
import { useInvoiceList, type InvoiceListRow } from "@/hooks/use-invoice-list";
import { useWorkspace } from "@/hooks/workspace";
import { moduleAllows } from "@/lib/module-access";
import { amount, displayDate } from "@/lib/utils";
import { CommercialAdjustmentEditors } from "./commercial/commercial-adjustment-editors";
import { CommercialDocumentLists } from "./commercial/commercial-document-lists";
import { CounterpartyProfileDrawer, CounterpartyQuickDrawer } from "./commercial/counterparty-profile-drawer";
import { NativeInvoiceAllocationDialog } from "./native-invoice-allocation-dialog";
import { NativeInvoiceDetail } from "./native-invoice-detail";
import { NativeInvoiceReminderDialog } from "./native-invoice-reminder-dialog";
import { NativeInvoiceSourceDialog } from "./native-invoice-source-dialog";
import { NativeInvoiceTermsDialog } from "./native-invoice-terms-dialog";
import { NoCompany, PageHeader, Panel } from "./page-parts";

interface InvoicePageProps {
  direction: "sales" | "purchases";
  operationId?: string;
  partyId?: string;
  initialReference?: string;
}

export function InvoicesView(props: InvoicePageProps) {
  const { company, user } = useWorkspace();
  return company ? (
    <InvoiceList key={JSON.stringify([user?.id, company.id, props])} {...props} />
  ) : <NoCompany />;
}

function InvoiceList({ direction, operationId, partyId, initialReference }: InvoicePageProps) {
  const { rows, native, commercial, imported, selected, setSelected } = useInvoiceList(direction, operationId);
  const unit = imported.workspace.unit;
  const canCreate = moduleAllows(native.workspace.company, "commercial", "create", native.workspace.canWrite);
  const title = direction === "sales" ? "فاکتورهای فروش" : "فاکتورهای خرید";
  const formattedAmount = (value: string | null) => amount(value, unit);
  const unitLabel = unit === "IRR" ? "ریال" : "تومان";
  const columns: ListColumn<InvoiceListRow>[] = [
    { label: "شماره / مرجع", value: (row) => row.reference },
    { label: "منبع", value: (row) => row.origin },
    { label: "تاریخ", value: (row) => displayDate(row.date) },
    { label: "طرف‌حساب", value: (row) => row.party },
    { label: "سررسید", value: (row) => displayDate(row.due) },
    { label: "وعدهٔ پرداخت", value: (row) => row.expected },
    { label: `مبلغ (${unitLabel})`, numeric: true, value: (row) => formattedAmount(row.amount) },
    { label: `مانده (${unitLabel})`, numeric: true, value: (row) => formattedAmount(row.balance) },
    { label: "وضعیت", value: (row) => row.status },
    { label: "عملیات", srOnly: true },
  ];
  const resources = [native.report, commercial.docs, imported];
  const loading = resources.some((resource) => resource.loading);
  const preferredInvoice = native.preferredInvoice;
  const reference = initialReference || (preferredInvoice && (
    rows.find(({ source }) => source.kind === "commercial" && source.native?.id === preferredInvoice.id)?.reference
    ?? preferredInvoice.reference
  ));

  function open(row: InvoiceListRow) {
    const { source } = row;
    if (source.kind === "native") native.select(source.invoice.id);
    if (source.kind === "imported") setSelected(source.invoice);
    if (source.kind === "commercial") {
      commercial.cmd.clearError();
      commercial.setRetQuantities({});
      commercial.setRetConditions({});
      commercial.setRetReason("");
      commercial.setDetailDoc(source.invoice);
    }
  }

  const handleImportExcel = async (parsed: ParsedTableImport) => {
    const company = native.workspace.company;
    const periodId = native.workspace.periodId;
    if (!canCreate || !company || !periodId || !parsed.rows.length) return;

    const refIdx = resolveImportedColumnIndex(parsed, "vendor_reference", ["شماره فاکتور", "شماره", "مرجع", "invoice_number", "vendor_reference"]);
    const issueIdx = resolveImportedColumnIndex(parsed, "issue_date", ["تاریخ", "تاریخ صدور", "issue_date", "date"]);
    const dueIdx = resolveImportedColumnIndex(parsed, "due_date", ["سررسید", "تاریخ سررسید", "due_date"]);
    const partyIdx = resolveImportedColumnIndex(parsed, "party_name", ["طرف حساب", "طرف‌حساب", "مشتری", "فروشنده", "خریدار", "party", "party_name"]);
    const itemIdx = resolveImportedColumnIndex(parsed, "item_description", ["شرح", "شرح کالا", "کالا", "خدمت", "item_description", "description"]);
    const qtyIdx = resolveImportedColumnIndex(parsed, "quantity", ["تعداد", "مقدار", "quantity", "qty"]);
    const priceIdx = resolveImportedColumnIndex(parsed, "unit_price", ["بهای واحد", "فی", "قیمت واحد", "مبلغ", "unit_price", "price", "amount"]);
    const discIdx = resolveImportedColumnIndex(parsed, "discount", ["تخفیف", "discount"]);

    const cpResp = await api<{ items: Counterparty[] }>(
      `/companies/${company.id}/commercial/counterparties?active_only=true&limit=200`,
    ).catch(() => ({ items: [] as Counterparty[] }));
    const cpList = cpResp.items ?? [];
    const resolvePartyCode = (raw: string) => {
      const key = raw.trim().toLowerCase();
      const found = cpList.find((c) => c.code.toLowerCase() === key || c.name.toLowerCase() === key);
      return found ? found.code : raw.trim();
    };

    type DocGroup = {
      vendor_reference?: string;
      issue_date: string;
      due_date: string | null;
      party_id: string;
      lines: { line_kind: "service"; description: string; quantity: number; unit_price: string; discount: string }[];
    };
    const groups = new Map<string, DocGroup>();
    const fallbackDate = tehranToday();
    const docDirection = direction === "sales" ? "sale" : "purchase";

    for (const row of parsed.rows) {
      const rawParty = partyIdx >= 0 ? String(row[partyIdx] ?? "").trim() : "";
      const desc = itemIdx >= 0 ? String(row[itemIdx] ?? "").trim() : "";
      const priceVal = priceIdx >= 0 ? parseImportNumber(row[priceIdx]) : NaN;
      if (!rawParty || !desc || !Number.isFinite(priceVal) || priceVal < 0) continue;

      const qtyVal = qtyIdx >= 0 ? parseImportNumber(row[qtyIdx]) : 1;
      const discVal = discIdx >= 0 ? parseImportNumber(row[discIdx]) : 0;
      const issue_date = (issueIdx >= 0 ? parseImportDate(row[issueIdx]) : null) ?? fallbackDate;
      const due_date = dueIdx >= 0 ? parseImportDate(row[dueIdx]) : null;
      const ref = refIdx >= 0 ? String(row[refIdx] ?? "").trim() : "";
      const key = ref || `${issue_date}|${rawParty}`;

      let grp = groups.get(key);
      if (!grp) {
        grp = {
          vendor_reference: ref || undefined,
          issue_date,
          due_date,
          party_id: resolvePartyCode(rawParty),
          lines: [],
        };
        groups.set(key, grp);
      }
      grp.lines.push({
        line_kind: "service",
        description: desc,
        quantity: Number.isFinite(qtyVal) && qtyVal > 0 ? qtyVal : 1,
        unit_price: String(Math.round(priceVal)),
        discount: Number.isFinite(discVal) && discVal > 0 ? String(Math.round(discVal)) : "0",
      });
    }

    await runBatchImport(
      Array.from(groups.values()),
      (body) =>
        api(`/companies/${company.id}/commercial/documents`, {
          method: "POST",
          body: {
            ...body,
            direction: docDirection,
            period_id: periodId,
            currency: unit,
            invoice_discount: "0",
            additions: [],
            settlement_type: "on_account",
          },
        }),
      direction === "sales" ? "فاکتور فروش" : "فاکتور خرید",
      () => {
        commercial.docs.refresh();
        native.report.refresh();
      },
    );
  };

  return (
    <>
      <PageHeader title={title} icon={ReceiptIcon} action={
        <div className="flex flex-wrap gap-2">
          {canCreate && (
            <>
              <ButtonLink href={direction === "sales" ? "/receivables/new" : "/payables/new"}>
                <PlusIcon size={18} aria-hidden />فاکتور جدید
              </ButtonLink>
              {!!native.candidateOptions.length && (
                <Button variant="secondary" onClick={() => native.openTerms()}>
                  {native.preferredCandidate ? `ثبت فاکتور از سند ${native.preferredCandidate.reference}` : "ثبت فاکتور از سند حسابداری"}
                </Button>
              )}
            </>
          )}
        </div>
      } />
      <Panel>
        {resources.map((resource, index) => resource.error && (
          <ErrorState key={index} message={resource.error.message} />
        ))}
        {loading ? <LoadingState variant="table" label="در حال دریافت فاکتورها" /> : (
          <ColumnFilteredTable
            label={title}
            columns={columns}
            rows={rows}
            emptyTitle="هنوز فاکتوری ثبت نشده است"
            importTarget="commercial_invoices"
            onImport={canCreate ? handleImportExcel : undefined}
            initialFilters={{
              ...(reference ? { 0: { textCondition: reference } } : {}),
              ...(partyId ? { 3: { selectedValues: new Set(rows.filter((row) => row.partyIds.includes(partyId)).map((row) => row.party)) } } : {}),
            }}
            renderRow={(row) => (
              <TableRow key={row.id}>
                <TableRowHeader><bdi>{row.reference}</bdi></TableRowHeader>
                <TableCell>{row.origin}</TableCell>
                <TableCell className="whitespace-nowrap">{displayDate(row.date)}</TableCell>
                <TableCell>{row.party}</TableCell>
                <TableCell className="whitespace-nowrap">{displayDate(row.due)}</TableCell>
                <TableCell className="whitespace-nowrap">{row.expected}</TableCell>
                <TableCell numeric className="whitespace-nowrap">{formattedAmount(row.amount)}</TableCell>
                <TableCell numeric className="whitespace-nowrap">
                  {formattedAmount(row.balance)}
                  {row.reason && <span className="block text-xs text-muted">{row.reason}</span>}
                </TableCell>
                <TableCell><Badge>{row.status}</Badge></TableCell>
                <TableCell>
                  <TableRowActions label={`عملیات ${row.reference}`}>
                    <TableRowAction onClick={() => open(row)} kind="view">جزئیات</TableRowAction>
                    {row.source.kind === "commercial" && row.source.native && (
                      <TableRowAction
                        onClick={() => {
                            if (row.source.kind === "commercial" && row.source.native)
                                native.select(row.source.native.id);
                        }}
                        kind="view"
                      >
                        جزئیات دفتر
                      </TableRowAction>
                    )}
                  </TableRowActions>
                </TableCell>
              </TableRow>
            )}
          />
        )}
      </Panel>
      <Drawer title="جزئیات فاکتور ورودی" open={!!selected} onOpenChange={(open) => !open && setSelected(null)}>
        {selected && (
          <dl className="space-y-4">
            <DetailField label="شماره فاکتور" value={selected.reference} />
            <DetailField label="طرف‌حساب" value={selected.party_id} />
            <DetailField label="تاریخ صدور" value={displayDate(selected.date)} />
            <DetailField label="سررسید" value={displayDate(selected.due_date)} />
            <DetailField label={`مبلغ (${unitLabel})`} value={formattedAmount(selected.amount)} />
            <DetailField label={`مانده (${unitLabel})`} value={formattedAmount(selected.remaining)} />
            {selected.reason && <StatusMessage>{selected.reason}</StatusMessage>}
          </dl>
        )}
      </Drawer>
      <NativeInvoiceDetail view={native} listMode />
      <NativeInvoiceSourceDialog view={native} />
      <NativeInvoiceReminderDialog view={native} />
      <NativeInvoiceTermsDialog view={native} />
      <NativeInvoiceAllocationDialog view={native} />
      <CommercialAdjustmentEditors view={commercial}>
        {commercial.detailDoc && commercial.detailDoc.status !== "draft" && (
          <CommercialDocumentLists view={commercial} documentId={commercial.detailDoc.id} />
        )}
      </CommercialAdjustmentEditors>
      <CounterpartyQuickDrawer
        open={commercial.partyQuickCreateOpen}
        initialMode="create"
        onOpenChange={commercial.setPartyQuickCreateOpen}
        onCreated={(party) => {
          commercial.counterparties.refresh();
          commercial.setPartyId(party.id);
        }}
      />
      {commercial.viewingParty && (
        <CounterpartyProfileDrawer showNavigation={false} party={commercial.viewingParty} onClose={() => commercial.setViewingParty(null)} />
      )}
    </>
  );
}

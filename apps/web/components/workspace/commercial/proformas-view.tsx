"use client";
import { TableRowAction, TableRowActions } from "@/components/ui/table-row-actions";
import { useState } from "react";
import { FilesIcon } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { ButtonLink } from "@/components/ui/button";
import { ErrorState, LoadingState } from "@/components/ui/content-states";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Drawer } from "@/components/ui/drawer";
import { Pagination } from "@/components/ui/pagination";
import {
  Table,
  TableBody,
  TableCell,
  TableEmptyCell,
  TableHead,
  TableHeader,
  TableRow,
  TableRowHeader,
  TableSelectAllHead,
  TableSelectCell,
} from "@/components/ui/table";
import { tehranToday } from "@/lib/native-invoices";
import { useTableSelection } from "@/hooks/use-table-selection";
import { useWorkspace } from "@/hooks/workspace";
import { useProformas } from "@/hooks/use-commercial";
import { api } from "@/lib/api";
import { runBatchRowAction } from "@/lib/table-batch";
import type { Proforma } from "@/lib/commercial";
import { amount, displayDate, persian } from "@/lib/utils";
import { NoCompany, PageHeader, Panel } from "../page-parts";
import { ProformaConversion } from "./proforma-conversion";
import { ProformaEditor } from "./proforma-editor";

const statuses: Record<string, string> = {
  draft: "پیش‌نویس",
  issued: "صادرشده",
  conversion_pending: "در انتظار ثبت سند",
  converted: "تبدیل‌شده",
  expired: "منقضی",
  cancelled: "لغوشده",
};
const units = { IRR: "ریال", TOMAN: "تومان" };

export function ProformasView() {
  const { company, user } = useWorkspace();
  if (!company) return <NoCompany />;
  return <ProformasWorkspace key={`${user?.id}:${company.id}`} />;
}

const deletableStatuses = new Set(["draft", "issued", "expired", "cancelled"]);

function ProformasWorkspace() {
  const view = useProformas();
  const [conversion, setConversion] = useState<Proforma>();
  const [converted, setConverted] = useState(false);
  const [deleting, setDeleting] = useState<Proforma>();
  const items = view.resource.data?.items ?? [];
  const selection = useTableSelection(items, {
    getRowId: (row) => row.id,
    isSelectable: (row) => view.canPrepare && deletableStatuses.has(row.status),
  });
  return (
    <>
      <PageHeader title="پیش‌فاکتورها" icon={FilesIcon} action={
        view.canPrepare && <ButtonLink href="/commercial/proformas/new">پیش‌فاکتور جدید</ButtonLink>
      } />
      {converted && (
        <Panel>
          <ButtonLink href="/accounting" variant="secondary">مشاهدهٔ پیش‌نویس در اسناد</ButtonLink>
        </Panel>
      )}
      <Panel>
        {view.resource.loading ? <LoadingState /> : view.resource.error ? (
          <ErrorState message={view.resource.error.message} />
        ) : (
          <>
            <Table
              title="پیش‌فاکتورها"
              importTarget="proformas"
              onImport={view.canPrepare ? view.importFromExcel : undefined}
              batchSelection={
                view.canPrepare
                  ? {
                      selectedCount: selection.selectedCount,
                      selectedRows: selection.selectedRows,
                      onClear: selection.clear,
                      actions: [
                        {
                          id: "delete",
                          label: "حذف انتخاب‌شده‌ها",
                          kind: "delete",
                          danger: true,
                          confirm: {
                            title: (selected) => `حذف ${persian(selected.length)} پیش‌فاکتور`,
                            description: "پیش‌فاکتورهای انتخاب‌شده حذف می‌شوند.",
                            confirmLabel: "حذف",
                          },
                          onAction: async (selected) => {
                            const { succeededIds } = await runBatchRowAction(
                              selected,
                              (row) =>
                                api(view.workspace.companyPath(`commercial/proformas/${row.id}`)!, {
                                  method: "DELETE",
                                  version: row.version,
                                }),
                              {
                                getId: (row) => row.id,
                                itemLabel: "پیش‌فاکتور",
                                verb: "حذف",
                                onDone: view.resource.refresh,
                              },
                            );
                            selection.removeIds(succeededIds);
                          },
                        },
                      ],
                    }
                  : undefined
              }
            >
              <TableHeader><TableRow>
                {view.canPrepare && (
                  <TableSelectAllHead
                    checked={selection.headerChecked}
                    onCheckedChange={(checked) => selection.toggleAll(checked)}
                    disabled={selection.selectableRows.length === 0}
                  />
                )}
                <TableHead>شماره</TableHead><TableHead>مشتری</TableHead>
                <TableHead>تاریخ صدور</TableHead><TableHead>اعتبار تا</TableHead>
                <TableHead numeric>مبلغ</TableHead><TableHead>وضعیت</TableHead>
                <TableHead>عملیات</TableHead>
              </TableRow></TableHeader>
              <TableBody>
                {items.map((row) => (
                  <TableRow key={row.id} selected={selection.isSelected(row)}>
                    {view.canPrepare && (
                      <TableSelectCell
                        selectable={deletableStatuses.has(row.status)}
                        checked={selection.isSelected(row)}
                        onCheckedChange={(checked) => selection.toggleRow(row, checked)}
                        label={`انتخاب پیش‌فاکتور ${row.number}`}
                      />
                    )}
                    <TableRowHeader><bdi>{row.number}</bdi></TableRowHeader>
                    <TableCell>
                      <span>{row.party_name ? `${row.party_name} (${row.party_code || row.party_id})` : <bdi>{row.party_id}</bdi>}</span>
                      {row.direction === "purchase" && (
                        <Badge tone="neutral" className="ms-1.5 text-[11px]">خرید (تاریخی)</Badge>
                      )}
                    </TableCell>
                    <TableCell className="whitespace-nowrap">{displayDate(row.date)}</TableCell>
                    <TableCell className="whitespace-nowrap">{row.expiry_date ? displayDate(row.expiry_date) : "—"}</TableCell>
                    <TableCell numeric className="whitespace-nowrap">{amount(row.total_amount)} {units[row.currency]}</TableCell>
                    <TableCell>
                      <Badge tone={row.status === "converted" ? "success" : row.status === "conversion_pending" ? "primary" : row.status === "cancelled" ? "neutral" : "warning"}>
                        {statuses[row.status] ?? row.status}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      <TableRowActions label={`عملیات ${row.number}`}>
                        <TableRowAction
                          aria-label={`مشاهده پیش‌فاکتور ${row.number}`}
                          onClick={() => view.open(row, true)}
                          kind="view"
                        >
                          مشاهده
                        </TableRowAction>
                        {view.base && (
                          <TableRowAction
                            href={`/api/v1${view.base}/${row.id}/export`}
                            download
                            kind="download"
                          >
                            خروجی PDF
                          </TableRowAction>
                        )}
                        {view.canPrepare && row.direction === "sale" && ["draft", "issued"].includes(row.status) &&
                          <TableRowAction
                            aria-label={`ویرایش پیش‌فاکتور ${row.number}`}
                            href={`/commercial/proformas/${row.id}/edit`}
                            kind="edit"
                          >
                            ویرایش
                          </TableRowAction>}
                        {view.canPrepare && view.capabilities.data?.posting_available &&
                          row.direction === "sale" && row.status === "issued" &&
                          (!row.expiry_date || row.expiry_date >= tehranToday()) && (
                            <TableRowAction onClick={() => setConversion(row)}>تبدیل به فاکتور فروش</TableRowAction>
                          )}
                        {row.status === "conversion_pending" && row.converted_draft_id && (
                          <TableRowAction
                            href={`/accounting?review_draft=${encodeURIComponent(row.converted_draft_id)}`}
                          >
                            پیش‌نویس در اسناد
                          </TableRowAction>
                        )}
                        {row.status === "converted" && (
                          <TableRowAction
                            href={`/receivables${row.converted_operation_id ? `?operation=${encodeURIComponent(row.converted_operation_id)}` : ""}`}
                          >
                            {row.converted_document_number ? `فاکتور ${row.converted_document_number}` : "فاکتور فروش"}
                          </TableRowAction>
                        )}
                        {view.canPrepare && deletableStatuses.has(row.status) && (
                          <TableRowAction
                            aria-label={`حذف پیش‌فاکتور ${row.number}`}
                            onClick={() => setDeleting(row)}
                            kind="delete"
                            danger
                          >
                            حذف
                          </TableRowAction>
                        )}

                      </TableRowActions>
                    </TableCell>
                  </TableRow>
                ))}
                {!items.length && (
                  <TableEmptyCell colSpan={view.canPrepare ? 8 : 7} title="پیش‌فاکتوری ثبت نشده است" />
                )}
              </TableBody>
            </Table>
            <Pagination {...view.pagination} />
          </>
        )}
      </Panel>
      {conversion && (
        <ProformaConversion key={conversion.id} row={conversion} onClose={() => setConversion(undefined)}
          onComplete={() => {
            setConversion(undefined);
            setConverted(true);
            view.resource.refresh();
          }} />
      )}
      {view.editor && (view.editor.readOnly && view.editor.row && view.base ? (
        <ProformaDetail row={view.editor.row} exportHref={`/api/v1${view.base}/${view.editor.row.id}/export`}
          onClose={view.close} />
      ) : (
        <ProformaEditor row={view.editor.row} busy={view.command.busy} error={view.command.error?.message}
          partyQuery={view.partyQuery} partyOptions={view.partyOptions} partyError={view.partyError} itemOptions={view.itemOptions}
          discountTemplates={view.discountTemplates} additionTemplates={view.additionTemplates}
          isServiceMode={view.isServiceMode}
          canManageParties={view.canManageAccounts}
          onPartyCreated={() => view.refreshParties()}
          onPartySearch={view.setPartyQuery} onClose={view.close} onSave={view.save} />
      ))}
      {deleting && (
        <ConfirmDialog
          open
          onOpenChange={(open) => { if (!open) setDeleting(undefined); }}
          title="حذف پیش‌فاکتور"
          busy={view.command.busy}
          onConfirm={() => {
            view.remove(deleting, () => setDeleting(undefined));
          }}
        >
          <p className="text-sm text-muted">
            آیا از حذف پیش‌فاکتور <bdi>{deleting.number}</bdi> مطمئن هستید؟
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}

function ProformaDetail({ row, exportHref, onClose }: {
  row: Proforma; exportHref: string; onClose: () => void;
}) {
  return (
    <Drawer open onOpenChange={onClose} className="max-w-3xl"
      title={`پیش‌فاکتور ${row.number}`}
      footer={<ButtonLink href={exportHref} download variant="secondary">دریافت PDF</ButtonLink>}>
      <div className="space-y-4">
        <dl className="grid gap-3 sm:grid-cols-2">
          <div><dt className="text-muted">طرف‌حساب</dt><dd>{row.party_name ? `${row.party_name} (${row.party_code || row.party_id})` : <bdi>{row.party_id}</bdi>}</dd></div>
          <div><dt className="text-muted">تاریخ صدور</dt><dd>{displayDate(row.date)}</dd></div>
          <div><dt className="text-muted">اعتبار تا</dt><dd>{row.expiry_date ? displayDate(row.expiry_date) : "—"}</dd></div>
          <div><dt className="text-muted">مبلغ کل</dt><dd>{amount(row.total_amount)} {units[row.currency]}</dd></div>
        </dl>
        <Table>
          <TableHeader><TableRow><TableHead>شرح</TableHead><TableHead numeric>تعداد</TableHead>
            <TableHead numeric>بهای واحد</TableHead><TableHead numeric>تخفیف</TableHead>
            <TableHead numeric>مبلغ ردیف</TableHead></TableRow></TableHeader>
          <TableBody>{row.lines.map((line) => (
            <TableRow key={line.line_id}>
              <TableRowHeader>{line.description || "—"}</TableRowHeader><TableCell numeric>{persian(line.quantity)}</TableCell>
              <TableCell numeric>{amount(line.unit_price)}</TableCell><TableCell numeric>{amount(line.discount)}</TableCell>
              <TableCell numeric>{amount(line.total)}</TableCell>
            </TableRow>
          ))}</TableBody>
        </Table>
        {row.terms && <p className="whitespace-pre-wrap">{row.terms}</p>}
      </div>
    </Drawer>
  );
}

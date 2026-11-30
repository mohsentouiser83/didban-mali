"use client";

import { ClipboardTextIcon, PlusIcon } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingState, StatusMessage } from "@/components/ui/content-states";
import { Drawer } from "@/components/ui/drawer";
import { CursorPagination } from "@/components/ui/pagination";
import { Table, TableBody, TableCell, TableEmptyCell, TableHead, TableHeader, TableRow, TableRowHeader } from "@/components/ui/table";
import { TableRowAction, TableRowActions } from "@/components/ui/table-row-actions";
import { useStocktaking } from "@/hooks/use-stocktaking";
import { useWorkspace } from "@/hooks/workspace";
import { canViewPath } from "@/lib/module-access";
import { stocktakingStates, type StocktakingOptions } from "@/lib/stocktaking";
import { displayDate, persian } from "@/lib/utils";
import { NoCompany, PageHeader, Panel } from "./page-parts";
import { StocktakingForm } from "./stocktaking-form";

export function StocktakingView() {
  const workspace = useWorkspace();
  if (!workspace.company) return <NoCompany />;
  return (
    <StocktakingList
      key={`${workspace.user?.id}:${workspace.company.id}:${workspace.periodId}`}
      hasPeriod={workspace.periods.some((period) => period.id === workspace.periodId)}
      canReview={canViewPath(workspace.company, "/accounting")}
    />
  );
}

function StocktakingList({ canReview, hasPeriod }: { canReview: boolean; hasPeriod: boolean }) {
  const view = useStocktaking();
  const { stocktakings, options } = view;

  return (
    <>
      <PageHeader
        title="انبارگردانی"
        icon={ClipboardTextIcon}
        action={options.data?.can_create && (
          <Button onClick={view.open}>
            <PlusIcon aria-hidden size={18} />
            انبارگردانی جدید
          </Button>
        )}
      />
      {options.error && <ErrorState message={options.error.message} />}
      <Panel>
        {stocktakings.loading ? (
          <LoadingState variant="table" />
        ) : stocktakings.error ? (
          <ErrorState message={stocktakings.error.message} />
        ) : (
          <>
            <Table aria-label="فهرست انبارگردانی" title="فهرست انبارگردانی" columnControls={false}>
              <TableHeader>
                <TableRow>
                  <TableHead>شماره سند</TableHead>
                  <TableHead>تاریخ</TableHead>
                  <TableHead>انبار</TableHead>
                  <TableHead numeric>اقلام شمارش‌شده</TableHead>
                  <TableHead>مغایرت (کسری / اضافه)</TableHead>
                  <TableHead>شماره مرجع</TableHead>
                  <TableHead>شرح</TableHead>
                  <TableHead>وضعیت</TableHead>
                  {canReview && <TableHead>عملیات</TableHead>}
                </TableRow>
              </TableHeader>
              <TableBody>
                {stocktakings.data?.items.length ? stocktakings.data.items.map((row) => (
                  <TableRow key={row.id}>
                    <TableRowHeader><bdi>{row.source_reference}</bdi></TableRowHeader>
                    <TableCell>{displayDate(row.date)}</TableCell>
                    <TableCell>{row.warehouse_name}</TableCell>
                    <TableCell numeric>{persian(row.counted_item_count)}</TableCell>
                    <TableCell>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {row.shortage_count > 0 && (
                          <Badge tone="danger">{persian(row.shortage_count)} کسری</Badge>
                        )}
                        {row.surplus_count > 0 && (
                          <Badge tone="success">{persian(row.surplus_count)} اضافه</Badge>
                        )}
                      </div>
                    </TableCell>
                    <TableCell><bdi>{row.reference || "—"}</bdi></TableCell>
                    <TableCell className="max-w-64 whitespace-normal wrap-anywhere">{row.description}</TableCell>
                    <TableCell>
                      <Badge tone={stocktakingStates[row.state].tone}>
                        {stocktakingStates[row.state].label}
                      </Badge>
                    </TableCell>
                    {canReview && (
                      <TableCell>
                        {row.state === "draft" && row.draft_id ? (
                          <TableRowActions label={`عملیات سند ${row.source_reference}`}>
                            <TableRowAction kind="view" href={`/accounting?review_draft=${encodeURIComponent(row.draft_id)}`}>
                              مشاهده پیش‌نویس
                            </TableRowAction>
                          </TableRowActions>
                        ) : "—"}
                      </TableCell>
                    )}
                  </TableRow>
                )) : <TableEmptyCell colSpan={canReview ? 9 : 8} title="هنوز سندی برای انبارگردانی ثبت نشده است." />}
              </TableBody>
            </Table>
            <CursorPagination {...stocktakings} />
          </>
        )}
      </Panel>
      {view.editor.generation > 0 && options.data && (
        options.data.warehouses.length ? (
          <StocktakingForm
            key={view.editor.generation}
            open={view.editor.open}
            options={options.data}
            onClose={view.close}
            onCreated={view.onCreated}
          />
        ) : (
          <StocktakingPrerequisites
            open={view.editor.open}
            hasPeriod={hasPeriod}
            options={options.data}
            onClose={view.close}
          />
        )
      )}
    </>
  );
}

function StocktakingPrerequisites({ options, open, onClose }: {
  options: StocktakingOptions;
  open: boolean;
  hasPeriod: boolean;
  onClose: () => void;
}) {
  return (
    <Drawer open={open} title="انبارگردانی جدید" onOpenChange={(next) => { if (!next) onClose(); }}>
      {!options.warehouses.length && <StatusMessage>انبار فعال تعریف کنید.</StatusMessage>}
    </Drawer>
  );
}

"use client";
import { TableRowAction, TableRowActions } from "@/components/ui/table-row-actions";
import {
  CalendarBlankIcon as HeaderIcon,
  CalendarBlankIcon,
  LockIcon,
  LockOpenIcon,
  PencilSimpleIcon,
  PlusIcon,
  TextAaIcon,
} from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingState } from "@/components/ui/content-states";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Drawer } from "@/components/ui/drawer";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { CursorPagination } from "@/components/ui/pagination";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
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
import {
  usePeriodManagement,
  periodDateRangeStatus,
} from "@/hooks/use-period-management";
import { useTableSelection } from "@/hooks/use-table-selection";
import { useWorkspace } from "@/hooks/workspace";
import { api, listItems, type Period } from "@/lib/api";
import { runBatchRowAction } from "@/lib/table-batch";
import { displayDate, persian } from "@/lib/utils";
import { NoCompany, PageHeader, Panel } from "./page-parts";

const rangeLabels = {
  upcoming: { label: "پیش‌رو", tone: "neutral" as const },
  current: { label: "بازه جاری", tone: "primary" as const },
  expired: { label: "تاریخ پایان گذشته", tone: "neutral" as const },
};

function blockReason(period: Period): string | null {
  if (period.closed) return "دوره قفل‌شده است؛ ابتدا از «بستن و افتتاح دوره» بازگشایی کنید.";
  if (period.in_use) return "دارای اسناد یا سوابق مالی وابسته — قابل حذف نیست.";
  return null;
}

function PeriodWorkspace() {
  const {
    workspace,
    canCreate,
    canEdit,
    canDelete,
    resource,
    command,
    creating,
    editing,
    deleting,
    name,
    start,
    end,
    setDeleting,
    setName,
    setStart,
    setEnd,
    openCreate,
    openEdit,
    closeCreate,
    save,
    remove,
  } = usePeriodManagement();

  const items = listItems(resource.data);
  const selection = useTableSelection(items, {
    getRowId: (period) => period.id,
    isSelectable: (period) => canDelete && !period.closed && !period.in_use,
  });

  if (!workspace.company) return <NoCompany />;

  return (
    <>
      <PageHeader
        icon={HeaderIcon}
        title="دوره‌های مالی"
        action={
          canCreate && (
            <Button onClick={openCreate}>
              <PlusIcon size={18} aria-hidden />
              دوره جدید
            </Button>
          )
        }
      />
      <Panel>
        {resource.loading ? (
          <LoadingState />
        ) : resource.error ? (
          <ErrorState
            message={resource.error.message}
          />
        ) : (
          <>
            <Table
              title="دوره‌های مالی"
              batchSelection={
                canDelete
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
                            title: (selected) => `حذف ${persian(selected.length)} دوره مالی`,
                            description: "دوره‌های مالی انتخاب‌شده حذف می‌شوند. فقط دوره‌های باز و بدون سند قابل حذف هستند.",
                            confirmLabel: "حذف",
                          },
                          onAction: async (selected) => {
                            const { succeededIds } = await runBatchRowAction(
                              selected,
                              (period) =>
                                api(workspace.companyPath(`financial-periods/${period.id}`)!, {
                                  method: "DELETE",
                                  version: period.version,
                                }),
                              {
                                getId: (period) => period.id,
                                itemLabel: "دوره مالی",
                                verb: "حذف",
                                onDone: () => {
                                  resource.refresh();
                                  workspace.refreshPeriods();
                                },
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
              <TableHeader>
                <TableRow>
                  {canDelete && (
                    <TableSelectAllHead
                      checked={selection.headerChecked}
                      onCheckedChange={(checked) => selection.toggleAll(checked)}
                      disabled={selection.selectableRows.length === 0}
                    />
                  )}
                  <TableHead>نام دوره</TableHead>
                  <TableHead>از تاریخ</TableHead>
                  <TableHead>تا تاریخ</TableHead>
                  <TableHead>وضعیت بازهٔ زمانی</TableHead>
                  <TableHead>وضعیت قفل ثبت سند</TableHead>
                  <TableHead>عملیات</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {items.length ? (
                  items.map((period) => {
                    const range = rangeLabels[periodDateRangeStatus(period)];
                    const locked = Boolean(period.closed);
                    const isHeaderSelected = workspace.periodId === period.id;
                    const deleteBlocked = Boolean(period.in_use || locked);
                    const deleteReason = blockReason(period);
                    return (
                      <TableRow key={period.id} selected={selection.isSelected(period)}>
                        {canDelete && (
                          <TableSelectCell
                            selectable={!deleteBlocked}
                            checked={selection.isSelected(period)}
                            onCheckedChange={(checked) => selection.toggleRow(period, checked)}
                            label={`انتخاب ${period.name}`}
                          />
                        )}
                        <TableRowHeader>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-medium text-foreground">{period.name}</span>
                            {isHeaderSelected && (
                              <Badge tone="primary">دوره فعلی هدر</Badge>
                            )}
                            {period.in_use && (
                              <Badge tone="neutral">دارای سابقه</Badge>
                            )}
                          </div>
                        </TableRowHeader>
                        <TableCell className="whitespace-nowrap">
                          {displayDate(period.start)}
                        </TableCell>
                        <TableCell className="whitespace-nowrap">
                          {displayDate(period.end)}
                        </TableCell>
                        <TableCell>
                          <Badge tone={range.tone}>{range.label}</Badge>
                        </TableCell>
                        <TableCell>
                          <Badge tone={locked ? "warning" : "success"}>
                            {locked ? (
                              <>
                                <LockIcon size={14} className="me-1" aria-hidden />
                                قفل‌شده (بسته)
                              </>
                            ) : (
                              <>
                                <LockOpenIcon size={14} className="me-1" aria-hidden />
                                باز برای ثبت
                              </>
                            )}
                          </Badge>
                        </TableCell>
                        <TableCell>
                          <div className="flex flex-col items-start gap-1">
                            <TableRowActions label={`عملیات ${period.name}`}>
                              <TableRowAction
                                href={`/accounting/period-end?period_id=${period.id}`}
                              >
                                {locked ? "بازگشایی دوره" : "بستن دوره"}
                              </TableRowAction>
                              {canEdit && (
                                <TableRowAction
                                  disabled={locked}
                                  onClick={() => openEdit(period)}
                                  icon={<PencilSimpleIcon size={14} aria-hidden />}
                                >
                                  ویرایش
                                </TableRowAction>
                              )}
                              {canDelete && (
                                <TableRowAction
                                  onClick={() => {
                                      setDeleting(period);
                                      command.clearError();
                                  }}
                                  disabled={deleteBlocked}
                                  aria-label={deleteReason
                                      ? `${period.name}: ${deleteReason}`
                                      : `حذف ${period.name}`}
                                  kind="delete"
                                  danger
                                >
                                  حذف
                                </TableRowAction>
                              )}
                            </TableRowActions>
                          </div>
                        </TableCell>
                      </TableRow>
                    );
                  })
                ) : (
                  <TableEmptyCell colSpan={canDelete ? 7 : 6} title="هنوز دوره مالی تعریف نشده است" />
                )}
              </TableBody>
            </Table>
            <CursorPagination {...resource} />
          </>
        )}
      </Panel>

      <Drawer
        title={editing ? `ویرایش دوره: ${editing.name}` : "دوره مالی جدید"}
        open={creating}
        onOpenChange={(open) => {
          if (!open) closeCreate();
        }}
      >
        <Form
          fieldErrors={command.error?.fields}
          onSubmit={(event) => {
            event.preventDefault();
            save();
          }}
        >
          <Field id="period-name" label="نام دوره" icon={TextAaIcon} required>
            <Input
              id="period-name"
              required
              maxLength={120}
              disabled={command.busy || Boolean(editing?.closed)}
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field id="period-start" label="از تاریخ" icon={CalendarBlankIcon} required>
              <PersianDatePicker
                id="period-start"
                value={start}
                disabled={command.busy || Boolean(editing?.in_use || editing?.closed)}
                onChange={setStart}
              />
            </Field>
            <Field id="period-end" label="تا تاریخ" icon={CalendarBlankIcon} required>
              <PersianDatePicker
                id="period-end"
                value={end}
                disabled={command.busy || Boolean(editing?.in_use || editing?.closed)}
                onChange={setEnd}
              />
            </Field>
          </div>
          <FormMessage error>{command.error?.message}</FormMessage>
          <Button
            type="submit"
            busy={command.busy}
            disabled={!name.trim() || !start || !end || Boolean(editing?.closed)}
          >
            {editing ? "ذخیره تغییرات دوره" : "ایجاد دوره مالی"}
          </Button>
        </Form>
      </Drawer>

      <ConfirmDialog
        title="دوره مالی حذف شود؟"
        open={!!deleting}
        onOpenChange={(open) => {
          if (!open) setDeleting(null);
        }}
        busy={command.busy}
        onConfirm={remove}
      >
        <p className="font-medium text-main">{deleting?.name}</p>
        {deleting && (deleting.in_use || deleting.closed) && (
          <div className="rounded-lg bg-danger/10 p-3 text-xs text-danger">
            {blockReason(deleting)}
          </div>
        )}
        <FormMessage error>{command.error?.message}</FormMessage>
      </ConfirmDialog>
    </>
  );
}

export function PeriodsView() {
  const workspace = useWorkspace();
  if (!workspace.company) return <NoCompany />;
  return (
    <PeriodWorkspace key={`${workspace.user?.id}:${workspace.company.id}`} />
  );
}

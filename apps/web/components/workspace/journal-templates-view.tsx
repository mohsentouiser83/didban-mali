"use client";

import { useState } from "react";
import { FileTextIcon, PencilSimpleIcon, PlusIcon, TrashIcon } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/content-states";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Drawer } from "@/components/ui/drawer";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { AmountInput, Input, Textarea } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import { DataTable, type DataTableColumn } from "@/components/ui/table";
import {
  AMOUNT_MODE_LABELS,
  useJournalTemplates,
  type JournalTemplate,
  type JournalTemplateAmountMode,
  type JournalTemplateLine,
} from "@/hooks/use-journal-templates";
import { moduleAllows } from "@/lib/module-access";
import { api } from "@/lib/api";
import { runBatchRowAction } from "@/lib/table-batch";
import { persian } from "@/lib/utils";
import { NoCompany, PageHeader, Panel } from "./page-parts";

function emptyLine(side: "debit" | "credit" = "debit", mode: JournalTemplateAmountMode = "base"): JournalTemplateLine {
  return {
    account_id: "",
    side,
    amount_mode: mode,
    rate_pct: "0",
    fixed_amount: "0",
    description: "",
  };
}

export function JournalTemplatesView() {
  const view = useJournalTemplates();
  const { company, canWrite } = view.workspace;
  const canCreate = moduleAllows(company, "accounting", "create", canWrite);
  const canEdit = moduleAllows(company, "accounting", "edit", canWrite);
  const canDelete = moduleAllows(company, "accounting", "delete", canWrite);

  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editing, setEditing] = useState<JournalTemplate | null>(null);
  const [deleting, setDeleting] = useState<JournalTemplate | null>(null);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [active, setActive] = useState(true);
  const [lines, setLines] = useState<JournalTemplateLine[]>([
    emptyLine("debit", "balance"),
    emptyLine("credit", "base"),
  ]);

  if (!company) return <NoCompany />;

  function openNew() {
    view.command.clearError();
    setEditing(null);
    setName("");
    setDescription("");
    setActive(true);
    setLines([emptyLine("debit", "balance"), emptyLine("credit", "base")]);
    setDrawerOpen(true);
  }

  function openEdit(row: JournalTemplate) {
    view.command.clearError();
    setEditing(row);
    setName(row.name);
    setDescription(row.description);
    setActive(row.active);
    setLines(row.lines.length >= 2 ? row.lines.map((l) => ({ ...l })) : [emptyLine("debit", "balance"), emptyLine("credit", "base")]);
    setDrawerOpen(true);
  }

  function updateLine(index: number, patch: Partial<JournalTemplateLine>) {
    setLines((prev) => prev.map((line, i) => (i === index ? { ...line, ...patch } : line)));
  }

  function save() {
    const payload = {
      name: name.trim(),
      description: description.trim(),
      active,
      lines: lines.map((line) => ({
        ...line,
        rate_pct: line.amount_mode === "percent_of_base" ? line.rate_pct || "0" : "0",
        fixed_amount: line.amount_mode === "fixed" ? line.fixed_amount || "0" : "0",
      })),
    };
    if (editing) {
      view.updateTemplate(editing.id, editing.version, payload, () => setDrawerOpen(false));
    } else {
      view.createTemplate(payload, () => setDrawerOpen(false));
    }
  }

  const items = view.resource.data?.items ?? [];

  const columns: DataTableColumn<JournalTemplate>[] = [
    {
      key: "name",
      header: "نام الگو",
      render: (row) => (
        <div>
          <p className="font-medium text-ink">{row.name}</p>
          {row.description && <p className="text-xs text-muted">{row.description}</p>}
        </div>
      ),
    },
    {
      key: "lines",
      header: "تعداد ردیف",
      render: (row) => <span className="tabular-nums">{persian(row.lines.length)} ردیف</span>,
    },
    {
      key: "active",
      header: "وضعیت",
      render: (row) => (
        <Badge tone={row.active ? "success" : "neutral"}>
          {row.active ? "فعال" : "غیرفعال"}
        </Badge>
      ),
    },
    {
      key: "actions",
      header: "",
      align: "end",
      render: (row) => (
        <div className="flex items-center justify-end gap-2">
          {canEdit && (
            <Button variant="ghost" onClick={() => openEdit(row)} aria-label={`ویرایش ${row.name}`}>
              <PencilSimpleIcon className="h-4 w-4" />
            </Button>
          )}
          {canDelete && (
            <Button variant="ghost" onClick={() => setDeleting(row)} aria-label={`حذف ${row.name}`}>
              <TrashIcon className="h-4 w-4 text-danger" />
            </Button>
          )}
        </div>
      ),
    },
  ];

  return (
    <>
      <PageHeader
        title="الگوهای سند حسابداری"
        icon={FileTextIcon}
        action={
          canCreate ? (
            <Button onClick={openNew}>
              <PlusIcon className="h-4 w-4" />
              الگوی جدید
            </Button>
          ) : null
        }
      />

      <Panel>
        {view.resource.loading || view.accounts.loading ? (
          <LoadingState />
        ) : view.resource.error || view.accounts.error ? (
          <ErrorState message={(view.resource.error || view.accounts.error)!.message} />
        ) : items.length === 0 ? (
          <EmptyState
            title="هنوز الگوی سندی تعریف نشده است"
            description="برای ثبت سریع اسناد پرتکرار این شرکت (مثل فروش با ارزش افزوده، هزینه‌ها یا تنخواه) الگوی دلخواه خود را بسازید."
          />
        ) : (
          <DataTable
            columns={columns}
            data={items}
            batchSelection={
              canDelete
                ? {
                    actions: [
                      {
                        id: "delete",
                        label: "حذف انتخاب‌شده‌ها",
                        kind: "delete",
                        danger: true,
                        confirm: {
                          title: (selected) => `حذف ${persian(selected.length)} الگوی سند`,
                          description: "الگوهای انتخاب‌شده حذف می‌شوند. اسناد ساخته‌شدهٔ قبلی تغییر نمی‌کنند.",
                          confirmLabel: "حذف",
                        },
                        onAction: async (selected) => {
                          const base = view.workspace.companyPath("accounting/journal-templates");
                          if (!base) return;
                          await runBatchRowAction(
                            selected,
                            (row) => api(`${base}/${row.id}`, { method: "DELETE" }),
                            {
                              itemLabel: "الگوی سند",
                              verb: "حذف",
                              onDone: view.resource.refresh,
                            },
                          );
                        },
                      },
                    ],
                  }
                : undefined
            }
          />
        )}
      </Panel>

      <Drawer
        title={editing ? "ویرایش الگوی سند" : "الگوی سند جدید"}
        open={drawerOpen}
        onOpenChange={(open) => {
          if (!open && !view.command.busy) setDrawerOpen(false);
        }}
        className="sm:max-w-2xl"
      >
        <Form
          onSubmit={(event) => {
            event.preventDefault();
            save();
          }}
          fieldErrors={view.command.error?.fields}
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <Field id="jt-name" label="نام الگو" required>
              <Input
                id="jt-name"
                required
                maxLength={120}
                placeholder="مثلاً: فروش خدمات با ۱۰٪ ارزش افزوده"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </Field>
            <Field id="jt-active" label="وضعیت">
              <Select
                id="jt-active"
                value={active ? "active" : "inactive"}
                onValueChange={(v) => setActive(v === "active")}
                options={[
                  { value: "active", label: "فعال" },
                  { value: "inactive", label: "غیرفعال" },
                ]}
              />
            </Field>
          </div>
          <Field id="jt-desc" label="شرح پیش‌فرض سند">
            <Textarea
              id="jt-desc"
              maxLength={500}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </Field>

          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium text-ink">ردیف‌های الگو</span>
              <Button
                type="button"
                variant="secondary"
                onClick={() => setLines((prev) => [...prev, emptyLine("credit", "percent_of_base")])}
                disabled={lines.length >= 20}
              >
                <PlusIcon className="h-4 w-4" />
                افزودن ردیف
              </Button>
            </div>
            {lines.map((line, index) => (
              <div key={index} className="space-y-3 rounded-2xl border border-line bg-surface-subtle/50 p-3">
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field id={`jt-line-acc-${index}`} label="حساب" required>
                    <Select
                      id={`jt-line-acc-${index}`}
                      searchable
                      searchPlaceholder="جستجوی حساب..."
                      placeholder="انتخاب حساب"
                      value={line.account_id}
                      options={view.accountOptions}
                      onValueChange={(v) => updateLine(index, { account_id: v })}
                      {...ENTITY_CREATE_PROPS.account}
                    />
                  </Field>
                  <Field id={`jt-line-side-${index}`} label="طرف حسابداری" required>
                    <Select
                      id={`jt-line-side-${index}`}
                      value={line.side}
                      onValueChange={(v) => updateLine(index, { side: v as "debit" | "credit" })}
                      options={[
                        { value: "debit", label: "بدهکار" },
                        { value: "credit", label: "بستانکار" },
                      ]}
                    />
                  </Field>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field id={`jt-line-mode-${index}`} label="نحوه محاسبه مبلغ" required>
                    <Select
                      id={`jt-line-mode-${index}`}
                      value={line.amount_mode}
                      onValueChange={(v) =>
                        updateLine(index, { amount_mode: v as JournalTemplateAmountMode })
                      }
                      options={Object.entries(AMOUNT_MODE_LABELS).map(([value, label]) => ({
                        value,
                        label,
                      }))}
                    />
                  </Field>
                  {line.amount_mode === "percent_of_base" ? (
                    <Field id={`jt-line-rate-${index}`} label="درصد از مبلغ پایه" required>
                      <Input
                        id={`jt-line-rate-${index}`}
                        type="number"
                        step="0.01"
                        min="0"
                        max="100"
                        value={line.rate_pct}
                        onChange={(e) => updateLine(index, { rate_pct: e.target.value })}
                      />
                    </Field>
                  ) : line.amount_mode === "fixed" ? (
                    <Field id={`jt-line-fixed-${index}`} label="مبلغ ثابت (ریال)" required>
                      <AmountInput
                        id={`jt-line-fixed-${index}`}
                        value={line.fixed_amount}
                        onValueChange={(v) => updateLine(index, { fixed_amount: v })}
                      />
                    </Field>
                  ) : (
                    <Field id={`jt-line-desc-${index}`} label="شرح ردیف (اختیاری)">
                      <Input
                        id={`jt-line-desc-${index}`}
                        maxLength={500}
                        value={line.description}
                        onChange={(e) => updateLine(index, { description: e.target.value })}
                      />
                    </Field>
                  )}
                </div>
                {lines.length > 2 && (
                  <div className="flex justify-end">
                    <Button
                      type="button"
                      variant="ghost"
                      onClick={() => setLines((prev) => prev.filter((_, i) => i !== index))}
                    >
                      حذف ردیف
                    </Button>
                  </div>
                )}
              </div>
            ))}
          </div>

          <FormMessage error>{view.command.error?.message}</FormMessage>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setDrawerOpen(false)}>
              انصراف
            </Button>
            <Button type="submit" busy={view.command.busy}>
              {editing ? "ذخیره تغییرات" : "ایجاد الگو"}
            </Button>
          </div>
        </Form>
      </Drawer>

      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={(open) => {
          if (!open) setDeleting(null);
        }}
        title="حذف الگوی سند"
        busy={view.command.busy}
        onConfirm={() => {
          if (deleting) {
            view.deleteTemplate(deleting.id, () => setDeleting(null));
          }
        }}
      >
        {deleting ? `آیا از حذف الگوی «${deleting.name}» مطمئن هستید؟ اسناد ساخته‌شدهٔ قبلی تغییر نمی‌کنند.` : ""}
      </ConfirmDialog>
    </>
  );
}

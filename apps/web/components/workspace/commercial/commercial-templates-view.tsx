"use client";

import { useState } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";
import { PencilSimpleIcon, PercentIcon, PlusIcon, TrashIcon } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataTable, type DataTableColumn } from "@/components/ui/table";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Drawer } from "@/components/ui/drawer";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/content-states";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { AmountInput, Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import { Tabs } from "@/components/ui/tabs";
import { useAccountOptions } from "@/hooks/use-accounting";
import { useCommand } from "@/hooks/use-command";
import { useResource } from "@/hooks/use-resource";
import { useWorkspace } from "@/hooks/workspace";
import { isAccountPostable } from "@/lib/account-catalogue";
import type {
  CommercialTemplate,
  CommercialTemplateCalcType,
  CommercialTemplateScope,
} from "@/lib/commercial-documents";
import { moduleAllows } from "@/lib/module-access";
import { api } from "@/lib/api";
import { runBatchRowAction } from "@/lib/table-batch";
import { amount, asciiDigits, persian } from "@/lib/utils";
import { NoCompany, PageHeader, Panel } from "../page-parts";

type TemplateKind = "discount" | "addition";

const SCOPE_LABELS: Record<CommercialTemplateScope, string> = {
  both: "فروش و خرید",
  sale: "فقط فروش",
  purchase: "فقط خرید",
};

interface TemplateFormState {
  title: string;
  scope: CommercialTemplateScope;
  calc_type: CommercialTemplateCalcType;
  rate_pct: string;
  amount: string;
  account_id: string;
  active: boolean;
  description: string;
}

function emptyForm(kind: TemplateKind, row?: CommercialTemplate): TemplateFormState {
  return {
    title: row?.title ?? "",
    scope: row?.scope ?? "both",
    calc_type: row?.calc_type ?? (kind === "discount" ? "percent" : "fixed"),
    rate_pct: row?.rate_pct ?? "0",
    amount: row?.amount_irr ?? "0",
    account_id: row?.account_id ?? "",
    active: row?.active ?? true,
    description: row?.description ?? "",
  };
}

export function CommercialTemplatesView() {
  const { company, canWrite } = useWorkspace();
  if (!company) return <NoCompany />;
  return <CommercialTemplatesInner companyId={company.id} canCreate={moduleAllows(company, "commercial", "create", canWrite)} canEdit={moduleAllows(company, "commercial", "edit", canWrite)} canDelete={moduleAllows(company, "commercial", "delete", canWrite)} />;
}

function CommercialTemplatesInner({
  companyId,
  canCreate,
  canEdit,
  canDelete,
}: {
  companyId: string;
  canCreate: boolean;
  canEdit: boolean;
  canDelete: boolean;
}) {
  const workspace = useWorkspace();
  const [kind, setKind] = useState<TemplateKind>("discount");
  const discounts = useResource<{ items: CommercialTemplate[] }>(
    workspace.companyPath("commercial/discount-templates"),
  );
  const additions = useResource<{ items: CommercialTemplate[] }>(
    workspace.companyPath("commercial/addition-templates"),
  );
  const accounts = useAccountOptions(companyId);
  const cmd = useCommand();

  const [editing, setEditing] = useState<{ kind: TemplateKind; row?: CommercialTemplate } | null>(null);
  const methods = useForm<TemplateFormState>({ defaultValues: emptyForm("discount") });
  const calcType = useWatch({ control: methods.control, name: "calc_type" });
  const titleValue = useWatch({ control: methods.control, name: "title" });
  const [deleting, setDeleting] = useState<{ kind: TemplateKind; row: CommercialTemplate } | null>(null);

  const postableAccounts = accounts.items.filter((a) => isAccountPostable(a));
  const accountOptions = [
    { value: "none", label: "بدون حساب پیش‌فرض" },
    ...postableAccounts.map((a) => ({ value: a.id, label: `${a.code} — ${a.name}` })),
  ];

  const activeResource = kind === "discount" ? discounts : additions;
  const rows = activeResource.data?.items ?? [];

  function openCreate(targetKind: TemplateKind) {
    cmd.clearError();
    methods.reset(emptyForm(targetKind));
    setEditing({ kind: targetKind });
  }

  function openEdit(targetKind: TemplateKind, row: CommercialTemplate) {
    cmd.clearError();
    methods.reset(emptyForm(targetKind, row));
    setEditing({ kind: targetKind, row });
  }

  function save(values: TemplateFormState) {
    if (!editing) return;
    const endpoint = editing.kind === "discount" ? "commercial/discount-templates" : "commercial/addition-templates";
    const body = {
      title: values.title.trim(),
      scope: values.scope,
      calc_type: values.calc_type,
      rate_pct: values.calc_type === "percent" ? asciiDigits(values.rate_pct).trim() || "0" : "0",
      amount: values.calc_type === "fixed" ? asciiDigits(values.amount).trim() || "0" : "0",
      currency: "IRR",
      account_id: values.account_id || null,
      active: values.active,
      description: values.description.trim(),
    };
    const url = editing.row
      ? workspace.companyPath(`${endpoint}/${editing.row.id}`)
      : workspace.companyPath(endpoint);
    void cmd.run(
      url,
      {
        method: editing.row ? "PATCH" : "POST",
        version: editing.row?.version,
        body,
      },
      () => {
        setEditing(null);
        if (editing.kind === "discount") discounts.refresh();
        else additions.refresh();
      },
      editing.row ? "الگو به‌روزرسانی شد." : "الگوی جدید ثبت شد.",
    );
  }

  function confirmDelete() {
    if (!deleting) return;
    const endpoint = deleting.kind === "discount" ? "commercial/discount-templates" : "commercial/addition-templates";
    void cmd.run(
      workspace.companyPath(`${endpoint}/${deleting.row.id}`),
      { method: "DELETE", version: deleting.row.version },
      () => {
        setDeleting(null);
        if (deleting.kind === "discount") discounts.refresh();
        else additions.refresh();
      },
      "الگو حذف شد.",
    );
  }

  const columns: DataTableColumn<CommercialTemplate>[] = [
    { key: "title", header: "عنوان الگو", render: (r) => <span className="font-medium">{r.title}</span> },
    { key: "scope", header: "دامنه", render: (r) => SCOPE_LABELS[r.scope] },
    {
      key: "value",
      header: "مقدار",
      render: (r) => (
        <span className="tabular-nums">
          {r.calc_type === "percent" ? `${persian(r.rate_pct)}٪` : `${amount(r.amount_irr)} ریال`}
        </span>
      ),
    },
    {
      key: "account_name",
      header: "حساب پیش‌فرض",
      render: (r) => <span className="text-muted">{r.account_name || "—"}</span>,
    },
    {
      key: "active",
      header: "وضعیت",
      render: (r) => <Badge tone={r.active ? "success" : "neutral"}>{r.active ? "فعال" : "غیرفعال"}</Badge>,
    },
    {
      key: "actions",
      header: "عملیات",
      render: (r) => (
        <div className="flex items-center gap-1">
          {canEdit && (
            <Button
              variant="ghost"
              className="size-8 p-0"
              aria-label={`ویرایش ${r.title}`}
              onClick={() => openEdit(kind, r)}
            >
              <PencilSimpleIcon size={16} />
            </Button>
          )}
          {canDelete && (
            <Button
              variant="ghost"
              className="size-8 p-0 text-danger"
              aria-label={`حذف ${r.title}`}
              onClick={() => setDeleting({ kind, row: r })}
            >
              <TrashIcon size={16} />
            </Button>
          )}
        </div>
      ),
    },
  ];

  const kindLabel = kind === "discount" ? "الگوی تخفیف" : "الگوی اضافات";

  return (
    <>
      <PageHeader
        title="الگوهای تخفیف و اضافات"
        icon={PercentIcon}
        action={
          canCreate ? (
            <Button onClick={() => openCreate(kind)}>
              <PlusIcon size={16} aria-hidden /> تعریف {kindLabel}
            </Button>
          ) : undefined
        }
      />
      <Panel>
        <div className="space-y-4">
          <Tabs
            value={kind}
            onChange={setKind}
            items={[
              { id: "discount", label: "الگوهای تخفیف" },
              { id: "addition", label: "الگوهای اضافات" },
            ]}
          />
          {activeResource.loading ? (
            <LoadingState label={`در حال دریافت فهرست ${kindLabel}…`} />
          ) : activeResource.error ? (
            <ErrorState message={activeResource.error.message} />
          ) : rows.length === 0 ? (
            <EmptyState
              title={`هنوز ${kindLabel} تعریف نشده است.`}
              description="با تعریف الگو می‌توانید هنگام صدور فاکتور و پیش‌فاکتور آن را سریع انتخاب کنید."
            />
          ) : (
            <DataTable
              data={rows}
              columns={columns}
              title={kindLabel}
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
                            title: (selected) => `حذف ${persian(selected.length)} ${kindLabel}`,
                            description: "آیا از حذف موارد انتخاب‌شده مطمئن هستید؟",
                            confirmLabel: "حذف",
                          },
                          onAction: async (selected) => {
                            const endpoint =
                              kind === "discount"
                                ? "commercial/discount-templates"
                                : "commercial/addition-templates";
                            const base = workspace.companyPath(endpoint);
                            if (!base) return;
                            await runBatchRowAction(
                              selected,
                              (row) => api(`${base}/${row.id}`, { method: "DELETE", version: row.version }),
                              {
                                itemLabel: kindLabel,
                                verb: "حذف",
                                onDone: () => {
                                  if (kind === "discount") discounts.refresh();
                                  else additions.refresh();
                                },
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
        </div>
      </Panel>

      {editing && (
        <Drawer
          open
          onOpenChange={(open) => { if (!open && !cmd.busy) setEditing(null); }}
          title={
            editing.row
              ? `ویرایش ${editing.kind === "discount" ? "الگوی تخفیف" : "الگوی اضافات"}`
              : `تعریف ${editing.kind === "discount" ? "الگوی تخفیف" : "الگوی اضافات"}`
          }
        >
          <Form
            className="space-y-4"
            methods={methods}
            onSubmit={methods.handleSubmit(save)}
          >
            <Field id="tpl-title" name="title" label="عنوان الگو" required>
              <Input
                id="tpl-title"
                maxLength={150}
                {...methods.register("title", {
                  validate: (v) => Boolean(v.trim()) || "این مورد را وارد کنید.",
                })}
              />
            </Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field id="tpl-scope" name="scope" label="دامنه کاربرد" required>
                <Controller
                  control={methods.control}
                  name="scope"
                  render={({ field }) => (
                    <Select
                      id="tpl-scope"
                      value={field.value}
                      onValueChange={(v) => field.onChange(v as CommercialTemplateScope)}
                      options={[
                        { value: "both", label: "فروش و خرید" },
                        { value: "sale", label: "فقط فروش" },
                        { value: "purchase", label: "فقط خرید" },
                      ]}
                    />
                  )}
                />
              </Field>
              <Field id="tpl-calc" name="calc_type" label="نوع محاسبه" required>
                <Controller
                  control={methods.control}
                  name="calc_type"
                  render={({ field }) => (
                    <Select
                      id="tpl-calc"
                      value={field.value}
                      onValueChange={(v) => field.onChange(v as CommercialTemplateCalcType)}
                      options={[
                        { value: "percent", label: "درصدی (٪)" },
                        { value: "fixed", label: "مبلغ ثابت (ریال)" },
                      ]}
                    />
                  )}
                />
              </Field>
            </div>
            {calcType === "percent" ? (
              <Field id="tpl-rate" name="rate_pct" label="درصد (۰ تا ۱۰۰)" required>
                <Input
                  id="tpl-rate"
                  inputMode="decimal"
                  {...methods.register("rate_pct", {
                    validate: (v) => Boolean(v.trim()) || "این مورد را وارد کنید.",
                  })}
                />
              </Field>
            ) : (
              <Field id="tpl-amount" name="amount" label="مبلغ ثابت (ریال)" required>
                <Controller
                  control={methods.control}
                  name="amount"
                  render={({ field }) => (
                    <AmountInput
                      id="tpl-amount"
                      value={field.value}
                      onValueChange={field.onChange}
                    />
                  )}
                />
              </Field>
            )}
            <Field id="tpl-account" name="account_id" label="حساب پیش‌فرض در کدینگ (اختیاری)">
              <Controller
                control={methods.control}
                name="account_id"
                render={({ field }) => (
                  <Select
                    id="tpl-account"
                    searchable
                    value={field.value || "none"}
                    onValueChange={(v) => field.onChange(v === "none" ? "" : v)}
                    options={accountOptions}
                    {...ENTITY_CREATE_PROPS.account}
                  />
                )}
              />
            </Field>
            <Field id="tpl-active" name="active" label="وضعیت">
              <Controller
                control={methods.control}
                name="active"
                render={({ field }) => (
                  <Select
                    id="tpl-active"
                    value={field.value ? "active" : "inactive"}
                    onValueChange={(v) => field.onChange(v === "active")}
                    options={[
                      { value: "active", label: "فعال" },
                      { value: "inactive", label: "غیرفعال" },
                    ]}
                  />
                )}
              />
            </Field>
            <Field id="tpl-desc" name="description" label="توضیحات (اختیاری)">
              <Input
                id="tpl-desc"
                maxLength={300}
                {...methods.register("description")}
              />
            </Field>
            <FormMessage error>{cmd.error?.message}</FormMessage>
            <Button type="submit" busy={cmd.busy} disabled={!titleValue?.trim()}>
              {editing.row ? "ذخیره تغییرات" : "ثبت الگو"}
            </Button>
          </Form>
        </Drawer>
      )}

      {deleting && (
        <ConfirmDialog
          open
          onOpenChange={(open) => { if (!open && !cmd.busy) setDeleting(null); }}
          title="حذف الگو"
          busy={cmd.busy}
          onConfirm={confirmDelete}
        >
          آیا از حذف «{deleting.row.title}» مطمئن هستید؟
        </ConfirmDialog>
      )}
    </>
  );
}

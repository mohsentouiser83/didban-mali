import type { useCommercialDocuments } from "@/hooks/use-commercial-documents";
import { ErrorState } from "@/components/ui/content-states";
import { EditableRowList } from "@/components/ui/editable-row-list";
import { Field } from "@/components/ui/field";
import { AmountInput, Input } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { Select } from "@/components/ui/select";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import { amount, persian } from "@/lib/utils";
import { CommercialDocumentLines } from "./commercial-document-lines";

export function CommercialDocumentDetails({ view }: { view: ReturnType<typeof useCommercialDocuments> }) {
  const {
    counterparties,
    inventory,
    issueDate,
    setIssueDate,
    partyId,
    setPartyId,
    setWarehouseId,
    invoiceDiscount,
    setInvoiceDiscount,
    additions,
    setAdditions,
    discountTemplates,
    additionTemplates,
    applyDiscountTemplate,
    addAdditionFromTemplate,
    addCustomAddition,
    docDesc,
    setDocDesc,
    cpOptions,
    whOptions,
    effectiveWarehouseId,
    totals,
    clearClientError,
  } = view;
  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5 sm:col-span-2">
          {counterparties.error && <ErrorState message={counterparties.error.message} />}
          <Field id="cd-party" name="party_id" label="طرف حساب" required>
            <Select
              id="cd-party"
              searchable
              value={partyId}
              onValueChange={(v) => {
                setPartyId(v);
                clearClientError("party_id");
              }}
              options={cpOptions}
              disabled={counterparties.loading}
              placeholder={counterparties.loading ? "در حال دریافت طرف‌حساب‌ها…" : "انتخاب طرف‌حساب"}
              quickCreateLabel="طرف‌حساب جدید"
              onQuickCreate={() => view.setPartyQuickCreateOpen(true)}
            />
          </Field>
        </div>
        {totals.hasGoods && (
          <Field id="cd-wh" name="warehouse_id" label="انبار" required>
            <Select
              id="cd-wh"
              disabled={inventory.loading}
              placeholder={inventory.loading ? "در حال دریافت انبارها…" : "انتخاب انبار"}
              value={effectiveWarehouseId}
              onValueChange={(v) => {
                setWarehouseId(v);
                clearClientError("warehouse_id");
              }}
              options={whOptions}
              {...ENTITY_CREATE_PROPS.warehouse}
            />
          </Field>
        )}
        <Field id="cd-issue-date" name="issue_date" label="تاریخ صدور" required>
          <PersianDatePicker
            id="cd-issue-date"
            label="تاریخ صدور"
            value={issueDate}
            onChange={(v) => {
              setIssueDate(v);
              clearClientError("issue_date", "due_date");
            }}
          />
        </Field>
        <Field id="cd-inv-disc" name="invoice_discount" label="تخفیف کل فاکتور (ریال)">
          <div className="space-y-2">
            <AmountInput
              id="cd-inv-disc"
              value={invoiceDiscount}
              onValueChange={(v) => {
                setInvoiceDiscount(v);
                clearClientError("invoice_discount", "on_account_amount");
              }}
            />
            {discountTemplates.length > 0 && (
              <Select
                id="cd-inv-disc-tpl"
                aria-label="انتخاب الگوی تخفیف"
                value=""
                placeholder="اعمال از الگوی تخفیف…"
                options={discountTemplates.map((t) => ({
                  value: t.id,
                  label:
                    t.calc_type === "percent"
                      ? `${t.title} (${persian(t.rate_pct)}٪)`
                      : `${t.title} (${amount(t.amount_irr)} ریال)`,
                }))}
                onValueChange={(tplId) => {
                  const found = discountTemplates.find((t) => t.id === tplId);
                  if (found) applyDiscountTemplate(found);
                }}
              />
            )}
          </div>
        </Field>
      </div>

      <Field id="cd-desc" name="description" label="شرح سند">
        <Input id="cd-desc" value={docDesc} onChange={(e) => setDocDesc(e.target.value)} />
      </Field>
      {totals.hasGoods && inventory.error && <ErrorState message={inventory.error.message} />}
      <CommercialDocumentLines view={view} />

      <EditableRowList
        title="اضافات فاکتور (حمل، بسته‌بندی و…)"
        items={additions}
        getKey={(row) => row.key}
        className="rounded-panel border border-border bg-canvas/50 p-4"
        addLabel="افزودن ردیف اضافات دستی"
        rowTitle={(_, idx) => `اضافات ${persian(idx + 1)}`}
        headerExtra={
          additionTemplates.length > 0 ? (
            <div className="w-56">
              <Select
                id="cd-add-tpl"
                aria-label="افزودن از الگوی اضافات"
                value=""
                placeholder="افزودن از الگوی اضافات…"
                options={additionTemplates.map((t) => ({
                  value: t.id,
                  label:
                    t.calc_type === "percent"
                      ? `${t.title} (${persian(t.rate_pct)}٪)`
                      : `${t.title} (${amount(t.amount_irr)} ریال)`,
                }))}
                onValueChange={(tplId) => {
                  const found = additionTemplates.find((t) => t.id === tplId);
                  if (found) addAdditionFromTemplate(found);
                }}
              />
            </div>
          ) : undefined
        }
        onAdd={addCustomAddition}
        onRemove={(row) => setAdditions((prev) => prev.filter((a) => a.key !== row.key))}
        renderRow={(row, idx) => (
          <div className="grid items-start gap-2 sm:grid-cols-12">
            <div className="sm:col-span-5">
              <Field id={`cd-add-title-${idx}`} label="عنوان">
                <Input
                  id={`cd-add-title-${idx}`}
                  value={row.title}
                  onChange={(e) =>
                    setAdditions((prev) =>
                      prev.map((a) => (a.key === row.key ? { ...a, title: e.target.value } : a)),
                    )
                  }
                />
              </Field>
            </div>
            <div className="sm:col-span-4">
              <Field id={`cd-add-type-${idx}`} label="نوع محاسبه">
                <Select
                  id={`cd-add-type-${idx}`}
                  value={row.calc_type}
                  onValueChange={(v) =>
                    setAdditions((prev) =>
                      prev.map((a) =>
                        a.key === row.key ? { ...a, calc_type: v as "percent" | "fixed" } : a,
                      ),
                    )
                  }
                  options={[
                    { value: "fixed", label: "مبلغ ثابت (ریال)" },
                    { value: "percent", label: "درصدی (٪)" },
                  ]}
                />
              </Field>
            </div>
            <div className="sm:col-span-3">
              {row.calc_type === "percent" ? (
                <Field id={`cd-add-pct-${idx}`} label="درصد">
                  <Input
                    id={`cd-add-pct-${idx}`}
                    value={row.rate_pct}
                    onChange={(e) =>
                      setAdditions((prev) =>
                        prev.map((a) => (a.key === row.key ? { ...a, rate_pct: e.target.value } : a)),
                      )
                    }
                  />
                </Field>
              ) : (
                <Field id={`cd-add-amt-${idx}`} label="مبلغ (ریال)">
                  <AmountInput
                    id={`cd-add-amt-${idx}`}
                    value={row.amount}
                    onValueChange={(v) =>
                      setAdditions((prev) =>
                        prev.map((a) => (a.key === row.key ? { ...a, amount: v } : a)),
                      )
                    }
                  />
                </Field>
              )}
            </div>
          </div>
        )}
        footer={
          additions.length > 0 ? (
            <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs text-muted">
              <span>جمع اضافات: <strong className="tabular-nums text-foreground">{amount(totals.additionsTotal.toString())} ریال</strong></span>
              <span>مبلغ قابل پرداخت با اضافات: <strong className="tabular-nums text-primary">{totals.payableTotal !== null ? `${amount(totals.payableTotal.toString())} ریال` : "—"}</strong></span>
            </div>
          ) : undefined
        }
      />
    </>
  );
}

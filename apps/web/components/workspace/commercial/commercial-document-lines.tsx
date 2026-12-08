import type { useCommercialDocuments } from "@/hooks/use-commercial-documents";
import { EditableRowList } from "@/components/ui/editable-row-list";
import { Field, FieldError } from "@/components/ui/field";
import { AmountInput, Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import { emptyLine } from "@/hooks/use-commercial-documents";
import { amount, persian } from "@/lib/utils";

export function CommercialDocumentLines({ view }: { view: ReturnType<typeof useCommercialDocuments> }) {
  const {
    isServiceMode,
    lines,
    setLines,
    lineErrors,
    setLineErrors,
    goodsItems,
    inventory,
    itemOptions,
    whOptions,
    effectiveWarehouseId,
    discountTemplates,
    totals,
    clearClientError,
  } = view;
  return (
    <EditableRowList
      title="ردیف‌های فاکتور"
      items={lines}
      getKey={(line) => line.key}
      className="rounded-xl border border-border p-3"
      onAdd={() => {
        setLines((prev) => [...prev, emptyLine(Date.now(), isServiceMode ? "service" : "goods")]);
        clearClientError("invoice_discount", "on_account_amount");
      }}
      canRemove={lines.length > 1}
      onRemove={(line) => {
        setLines((prev) => prev.filter((r) => r.key !== line.key));
        setLineErrors((prev) => {
          const copy = { ...prev };
          delete copy[line.key];
          return copy;
        });
        clearClientError("invoice_discount", "on_account_amount");
      }}
      renderRow={(line, index) => {
        const lErr = lineErrors[line.key] ?? {};
        const rowNumber = persian(index + 1);
        return (
          <>
            <div className="grid gap-2 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4">
                {!isServiceMode && (
                  <>
                    <Field id={`cd-line-${index}-kind`} label={`نوع ردیف ${rowNumber}`}>
                      <Select
                        id={`cd-line-${index}-kind`}
                        value={line.line_kind}
                        onValueChange={(v) => {
                          const nextKind = v as "goods" | "service";
                          setLines((prev) =>
                            prev.map((r) =>
                              r.key === line.key
                                ? { ...r, line_kind: nextKind, item_id: nextKind === "service" ? "" : r.item_id }
                                : r,
                            ),
                          );
                          setLineErrors((prev) => {
                            const copy = { ...prev };
                            delete copy[line.key];
                            return copy;
                          });
                          clearClientError(
                            "warehouse_id",
                            "revenue_account_id",
                            "cost_account_id",
                            "service_revenue_account_id",
                            "expense_account_id",
                          );
                        }}
                        options={[
                          { value: "goods", label: "کالا" },
                          { value: "service", label: "خدمت" },
                        ]}
                      />
                    </Field>
                    {line.line_kind === "goods" && (
                      <>
                        <Field id={`cd-line-${index}-item`} label={`کالای ردیف ${rowNumber}`} required>
                          <Select
                            id={`cd-line-${index}-item`}
                            aria-invalid={Boolean(lErr.item_id) || undefined}
                            searchable
                            disabled={inventory.loading}
                            placeholder={inventory.loading ? "در حال دریافت کالاها…" : "انتخاب کالا"}
                            value={line.item_id}
                            {...ENTITY_CREATE_PROPS.item}
                            onValueChange={(v) => {
                              const picked = goodsItems.find((i) => i.id === v);
                              setLines((prev) =>
                                prev.map((r) =>
                                  r.key === line.key
                                    ? {
                                        ...r,
                                        item_id: v,
                                        description: r.description.trim() ? r.description : picked?.name || "",
                                        vat_rate_pct: picked?.is_vat_subject ? "10" : "0",
                                      }
                                    : r,
                                ),
                              );
                              setLineErrors((prev) => ({
                                ...prev,
                                [line.key]: { ...prev[line.key], item_id: undefined, vat_rate_pct: undefined },
                              }));
                            }}
                            options={itemOptions}
                          />
                        </Field>
                        <Field id={`cd-line-${index}-wh`} label="انبار ردیف">
                          <Select
                            id={`cd-line-${index}-wh`}
                            searchable
                            disabled={inventory.loading}
                            placeholder="انبار پیش‌فرض فاکتور"
                            value={line.warehouse_id || effectiveWarehouseId || ""}
                            onValueChange={(v) => {
                              setLines((prev) =>
                                prev.map((r) => (r.key === line.key ? { ...r, warehouse_id: v } : r)),
                              );
                              clearClientError("warehouse_id");
                            }}
                            options={whOptions}
                          />
                        </Field>
                      </>
                    )}
                  </>
                )}
                <Field id={`cd-line-${index}-desc`} label={`شرح ردیف ${rowNumber}`}>
                  <Input
                    id={`cd-line-${index}-desc`}
                    placeholder="شرح کالا یا خدمت"
                    value={line.description}
                    onChange={(e) =>
                      setLines((prev) => prev.map((r) => (r.key === line.key ? { ...r, description: e.target.value } : r)))
                    }
                  />
                </Field>
                <Field id={`cd-line-${index}-qty`} label={`تعداد ردیف ${rowNumber}`} required>
                  <Input
                    id={`cd-line-${index}-qty`}
                    aria-invalid={Boolean(lErr.quantity) || undefined}
                    placeholder="تعداد"
                    type="number"
                    min={1}
                    value={line.quantity}
                    onChange={(e) => {
                      setLines((prev) => prev.map((r) => (r.key === line.key ? { ...r, quantity: e.target.value } : r)));
                      setLineErrors((prev) => ({
                        ...prev,
                        [line.key]: { ...prev[line.key], quantity: undefined },
                      }));
                      clearClientError("invoice_discount", "on_account_amount");
                    }}
                  />
                </Field>
                <Field id={`cd-line-${index}-price`} label={`فی ردیف ${rowNumber}`} required>
                  <AmountInput
                    id={`cd-line-${index}-price`}
                    aria-invalid={Boolean(lErr.unit_price) || undefined}
                    placeholder="مبلغ واحد"
                    value={line.unit_price}
                    onValueChange={(v) => {
                      setLines((prev) => prev.map((r) => (r.key === line.key ? { ...r, unit_price: v } : r)));
                      setLineErrors((prev) => ({
                        ...prev,
                        [line.key]: { ...prev[line.key], unit_price: undefined },
                      }));
                      clearClientError("invoice_discount", "on_account_amount");
                    }}
                  />
                </Field>
                <Field id={`cd-line-${index}-disc`} label={`تخفیف ردیف ${rowNumber}`}>
                  <div className="space-y-1.5">
                    <AmountInput
                      id={`cd-line-${index}-disc`}
                      aria-invalid={Boolean(lErr.line_discount) || undefined}
                      placeholder="مبلغ تخفیف"
                      value={line.line_discount}
                      onValueChange={(v) => {
                        setLines((prev) => prev.map((r) => (r.key === line.key ? { ...r, line_discount: v } : r)));
                        setLineErrors((prev) => ({
                          ...prev,
                          [line.key]: { ...prev[line.key], line_discount: undefined },
                        }));
                        clearClientError("invoice_discount", "on_account_amount");
                      }}
                    />
                    {discountTemplates.length > 0 && (
                      <Select
                        id={`cd-line-${index}-disc-tpl`}
                        aria-label={`الگوی تخفیف ردیف ${rowNumber}`}
                        value=""
                        placeholder="الگوی تخفیف…"
                        options={discountTemplates.map((t) => ({
                          value: t.id,
                          label:
                            t.calc_type === "percent"
                              ? `${t.title} (${persian(t.rate_pct)}٪)`
                              : `${t.title} (${amount(t.amount_irr)} ریال)`,
                        }))}
                        onValueChange={(tplId) => {
                          const found = discountTemplates.find((t) => t.id === tplId);
                          if (!found) return;
                          const qtyNum = Number(line.quantity || "1") || 1;
                          const priceNum = Number((line.unit_price || "0").replace(/[^\d]/g, "")) || 0;
                          const grossLine = qtyNum * priceNum;
                          const discVal =
                            found.calc_type === "percent"
                              ? String(Math.round((grossLine * Number(found.rate_pct || 0)) / 100))
                              : String(found.amount_irr || "");
                          setLines((prev) =>
                            prev.map((r) => (r.key === line.key ? { ...r, line_discount: discVal } : r)),
                          );
                          clearClientError("invoice_discount", "on_account_amount");
                        }}
                      />
                    )}
                  </div>
                </Field>
                <Field id={`cd-line-${index}-vat`} label="ارزش افزوده (٪)">
                  <Input
                    id={`cd-line-${index}-vat`}
                    aria-invalid={Boolean(lErr.vat_rate_pct) || undefined}
                    placeholder="VAT ٪"
                    inputMode="decimal"
                    dir="ltr"
                    value={line.vat_rate_pct ?? ""}
                    onChange={(e) => {
                      const v = e.target.value;
                      setLines((prev) => prev.map((r) => (r.key === line.key ? { ...r, vat_rate_pct: v } : r)));
                      setLineErrors((prev) => ({
                        ...prev,
                        [line.key]: { ...prev[line.key], vat_rate_pct: undefined },
                      }));
                      clearClientError("on_account_amount");
                    }}
                  />
                </Field>
              </div>
              {(lErr.item_id || lErr.quantity || lErr.unit_price || lErr.line_discount || lErr.vat_rate_pct) && (
                <div className="space-y-1">
                  <FieldError>{lErr.item_id}</FieldError>
                  <FieldError>{lErr.quantity}</FieldError>
                  <FieldError>{lErr.unit_price}</FieldError>
                  <FieldError>{lErr.line_discount}</FieldError>
                  <FieldError>{lErr.vat_rate_pct}</FieldError>
                </div>
              )}
            </>
          );
        }}
      footer={
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-canvas/70 px-3 py-2 text-xs">
          <span className="text-muted">
            جمع ناخالص: <span className="tabular-nums text-foreground">{amount(totals.grossTotal.toString())} ریال</span>
            {" · "}
            تخفیف‌ها:{" "}
            <span className="tabular-nums text-foreground">
              {amount((totals.lineDiscountTotal + (totals.invoiceDiscount ?? 0n)).toString())} ریال
            </span>
          </span>
          <span className="font-medium text-foreground">
            مبلغ خالص فاکتور:{" "}
            <span className="tabular-nums text-primary">
              {totals.netTotal !== null ? `${amount(totals.netTotal.toString())} ریال` : "—"}
            </span>
            {totals.vatTotal > 0n && (
              <>
                {" · "}
                ارزش افزوده: <span className="tabular-nums">{amount(totals.vatTotal.toString())} ریال</span>
                {" · "}
                قابل پرداخت:{" "}
                <span className="tabular-nums text-primary">
                  {totals.payableTotal !== null ? `${amount(totals.payableTotal.toString())} ریال` : "—"}
                </span>
              </>
            )}
          </span>
        </div>
      }
    />
  );
}

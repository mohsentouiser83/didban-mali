"use client";
import { useRef, useState } from "react";
import { useResource } from "@/hooks/use-resource";
import { useWorkspace } from "@/hooks/workspace";
import { Drawer } from "@/components/ui/drawer";
import { EditableRowList } from "@/components/ui/editable-row-list";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { AmountInput, Input, Textarea } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { SearchSelect } from "@/components/ui/search-select";
import { Select, type SelectOption } from "@/components/ui/select";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import { WizardActions, WizardStepPanel, WizardStepper } from "@/components/ui/wizard";
import { emptyProformaLine, proformaForm } from "@/hooks/use-commercial";
import type { Counterparty, Proforma, ProformaAdditionForm, ProformaForm, ProformaLineForm } from "@/lib/commercial";
import type { CommercialTemplate } from "@/lib/commercial-documents";
import { amount, asciiDigits, persian } from "@/lib/utils";

function parseBigIntDigits(raw: string): bigint {
  const digits = asciiDigits(raw || "").replace(/[^\d]/g, "");
  if (!digits) return BigInt(0);
  try {
    return BigInt(digits);
  } catch {
    return BigInt(0);
  }
}

function isValidPercent(raw: string): boolean {
  const normalized = asciiDigits(raw || "").trim();
  if (!normalized) return true;
  if (!/^\d+(\.\d+)?$/.test(normalized)) return false;
  const num = Number(normalized);
  return Number.isFinite(num) && num >= 0 && num <= 100;
}

function computePercentAmount(base: bigint, ratePctRaw: string): bigint {
  const normalized = asciiDigits(ratePctRaw || "0").trim();
  const pct = Number(normalized || "0");
  if (!Number.isFinite(pct) || pct <= 0 || base <= BigInt(0)) return BigInt(0);
  const clamped = Math.min(pct, 100);
  const bps = BigInt(Math.round(clamped * 100));
  return (base * bps + BigInt(5000)) / BigInt(10000);
}

function resolveLineGross(line: ProformaLineForm): bigint {
  const qty = parseBigIntDigits(line.quantity || "0");
  const price = parseBigIntDigits(line.unit_price || "0");
  return qty * price;
}

function resolveLineDiscount(line: ProformaLineForm): bigint {
  if (line.discount_calc_type === "percent") {
    return computePercentAmount(resolveLineGross(line), line.discount_rate_pct || "0");
  }
  return parseBigIntDigits(line.discount || "0");
}

function resolveInvoiceDiscount(form: ProformaForm, lineSubtotal: bigint): bigint {
  if (form.invoice_discount_calc_type === "percent") {
    return computePercentAmount(lineSubtotal, form.invoice_discount_rate_pct || "0");
  }
  return parseBigIntDigits(form.invoice_discount || "0");
}

const proformaWizardSteps = [
  { id: "details", label: "اطلاعات پایه و اقلام" },
  { id: "summary", label: "تخفیف، اضافات و صدور" },
] as const;

export function ProformaEditor(props: {
  row?: Proforma;
  busy: boolean;
  error?: string;
  partyQuery: string;
  partyOptions: SelectOption[];
  partyError?: string;
  itemOptions: SelectOption[];
  discountTemplates?: CommercialTemplate[];
  additionTemplates?: CommercialTemplate[];
  isServiceMode?: boolean;
  canManageParties?: boolean;
  onPartyCreated?: (created: Counterparty) => void;
  onPartySearch: (value: string) => void;
  onClose: () => void;
  onSave: (form: ProformaForm) => void;
}) {
  return (
    <Drawer open onOpenChange={props.onClose} className="max-w-3xl"
      title={props.row ? "ویرایش پیش‌فاکتور" : "پیش‌فاکتور جدید"}>
      <ProformaFormBody {...props} />
    </Drawer>
  );
}

export function ProformaFormBody({ row, busy, error, partyQuery, partyOptions, partyError, itemOptions,
  discountTemplates = [], additionTemplates = [],
  isServiceMode, onPartySearch, onSave }: {
  row?: Proforma;
  busy: boolean;
  error?: string;
  partyQuery: string;
  partyOptions: SelectOption[];
  partyError?: string;
  itemOptions: SelectOption[];
  discountTemplates?: CommercialTemplate[];
  additionTemplates?: CommercialTemplate[];
  isServiceMode?: boolean;
  canManageParties?: boolean;
  onPartyCreated?: (created: Counterparty) => void;
  onPartySearch: (value: string) => void;
  onClose?: () => void;
  onSave: (form: ProformaForm) => void;
}) {
  const workspace = useWorkspace();
  const descriptionTemplatesRes = useResource<{ items: { id: string; title: string; body: string }[] }>(
    workspace.companyPath("commercial/description-templates?active_only=true"),
  );
  const descriptionTemplates = descriptionTemplatesRes.data?.items ?? [];
  const [form, setForm] = useState(() => proformaForm(row));
  const [step, setStep] = useState<(typeof proformaWizardSteps)[number]["id"]>("details");
  const stepHeadingRef = useRef<HTMLHeadingElement>(null);
  const isDetailsStep = step === "details";
  const [partyLabel, setPartyLabel] = useState(row?.party_id ?? "");
  const [nextKey, setNextKey] = useState(form.lines.length);
  function update<K extends keyof ProformaForm>(key: K, value: ProformaForm[K]) {
    setForm((previous) => ({ ...previous, [key]: value }));
  }
  function changeLine(line: ProformaLineForm) {
    setForm((previous) => ({
      ...previous, lines: previous.lines.map((current) => current.key === line.key ? line : current),
    }));
  }
  const lineSubtotal = form.lines.reduce((sum, line) => {
    const gross = resolveLineGross(line);
    const disc = resolveLineDiscount(line);
    return sum + (gross > disc ? gross - disc : BigInt(0));
  }, BigInt(0));
  const invDiscCalcType = form.invoice_discount_calc_type ?? "fixed";
  const invDisc = resolveInvoiceDiscount(form, lineSubtotal);
  const invDiscPctValid = invDiscCalcType !== "percent" || isValidPercent(form.invoice_discount_rate_pct || "");
  const netBeforeAdditions = lineSubtotal > invDisc ? lineSubtotal - invDisc : BigInt(0);
  const additionsList = form.additions ?? [];
  const additionsTotal = additionsList.reduce((sum, a) => {
    if (a.calc_type === "percent") {
      return sum + computePercentAmount(netBeforeAdditions, a.rate_pct || "0");
    }
    return sum + parseBigIntDigits(a.amount || "0");
  }, BigInt(0));
  const netTotal = netBeforeAdditions + additionsTotal;
  const step1Valid = !!(form.party_id.trim() && form.date) &&
    (!form.expiry_date || form.expiry_date >= form.date) &&
    form.lines.every((line) => {
      const baseValid = /^[1-9]\d{0,9}$/.test(line.quantity)
        && Number(line.quantity) <= 1_000_000_000
        && /^\d+(\.\d+)?$/.test(line.unit_price)
        && /[1-9]/.test(line.unit_price);
      if (!baseValid) return false;
      if (line.discount_calc_type === "percent") {
        return isValidPercent(line.discount_rate_pct || "");
      }
      const fixedValid = !line.discount || /^\d+(\.\d+)?$/.test(line.discount);
      return fixedValid && resolveLineDiscount(line) <= resolveLineGross(line);
    });
  const valid = step1Valid && invDiscPctValid && invDisc <= lineSubtotal;

  function goToStep(next: (typeof proformaWizardSteps)[number]["id"]) {
    setStep(next);
    requestAnimationFrame(() => stepHeadingRef.current?.focus());
  }

  return (
      <div className="space-y-5">
        <WizardStepper
          steps={proformaWizardSteps}
          currentStep={step}
          ariaLabel="مراحل ثبت پیش‌فاکتور"
        />
        <Form
          aria-labelledby="proforma-wizard-step"
          onSubmit={(event) => {
            event.preventDefault();
            if (isDetailsStep) {
              if (step1Valid) goToStep("summary");
              return;
            }
            if (valid) {
              onSave({
                ...form,
                invoice_discount: invDisc.toString(),
                lines: form.lines.map((line) => ({
                  ...line,
                  discount: resolveLineDiscount(line).toString(),
                })),
              });
            }
          }}
        >
          <WizardStepPanel
            stepKey={step}
            heading={isDetailsStep ? proformaWizardSteps[0].label : proformaWizardSteps[1].label}
            headingId="proforma-wizard-step"
            headingRef={stepHeadingRef}
          >
            {isDetailsStep ? (
              <>
        <div className="grid gap-4 sm:grid-cols-2">
          
          <Field id="proforma-date" label="تاریخ صدور" required>
            <PersianDatePicker id="proforma-date" value={form.date} onChange={(value) => update("date", value)} />
          </Field>
          <Field id="proforma-expiry" label="اعتبار تا" error={form.expiry_date && form.expiry_date < form.date ? "تاریخ اعتبار باید از تاریخ صدور زودتر نباشد." : undefined}>
            <PersianDatePicker id="proforma-expiry" value={form.expiry_date} onChange={(value) => update("expiry_date", value)} />
          </Field>
          <Field id="proforma-party" label="طرف‌حساب" required>
            <SearchSelect id="proforma-party" value={form.party_id} selectedLabel={partyLabel}
              query={partyQuery} onQueryChange={onPartySearch} options={partyOptions}
              error={partyError} searchLabel="جست‌وجوی نام طرف‌حساب"
              {...ENTITY_CREATE_PROPS.counterparty}
              onValueChange={(value, label) => { update("party_id", value); setPartyLabel(label); }} />
          </Field>

        </div>
        <EditableRowList
          title="اقلام پیش‌فاکتور"
          items={form.lines}
          getKey={(line) => line.key}
          addDisabled={form.lines.length >= 100}
          onAdd={() => {
            update("lines", [...form.lines, emptyProformaLine(nextKey)]);
            setNextKey((key) => key + 1);
          }}
          canRemove={form.lines.length > 1}
          onRemove={(line) =>
            update("lines", form.lines.filter((current) => current.key !== line.key))
          }
          renderRow={(line, index) => (
            <ProformaLineFields
              line={line}
              index={index}
              itemOptions={itemOptions}
              discountTemplates={discountTemplates}
              isServiceMode={isServiceMode}
              onChange={changeLine}
            />
          )}
        />
              </>
            ) : (
              <>
        <div className="space-y-2">
          <div className="grid items-end gap-2 sm:grid-cols-12">
            <div className="sm:col-span-4">
              <Field id="proforma-invoice-discount-type" label="نوع تخفیف کل">
                <Select
                  id="proforma-invoice-discount-type"
                  value={invDiscCalcType}
                  onValueChange={(v) =>
                    setForm((previous) => ({
                      ...previous,
                      invoice_discount_calc_type: v as "fixed" | "percent",
                    }))
                  }
                  options={[
                    { value: "fixed", label: "مبلغ ثابت (ریال)" },
                    { value: "percent", label: "درصدی (٪)" },
                  ]}
                />
              </Field>
            </div>
            <div className="sm:col-span-8">
              {invDiscCalcType === "percent" ? (
                <Field
                  id="proforma-invoice-discount-pct"
                  label="درصد تخفیف کل (۰ تا ۱۰۰)"
                  error={!invDiscPctValid ? "درصد تخفیف باید عددی بین ۰ تا ۱۰۰ باشد." : undefined}
                >
                  <Input
                    id="proforma-invoice-discount-pct"
                    inputMode="decimal"
                    dir="ltr"
                    placeholder="مثلاً ۱۰"
                    value={form.invoice_discount_rate_pct ?? ""}
                    onChange={(event) => update("invoice_discount_rate_pct", asciiDigits(event.target.value))}
                  />
                </Field>
              ) : (
                <Field id="proforma-invoice-discount" label="تخفیف کل پیش‌فاکتور (ریال)">
                  <AmountInput
                    id="proforma-invoice-discount"
                    value={form.invoice_discount}
                    maxLength={80}
                    onValueChange={(value) => update("invoice_discount", value)}
                  />
                </Field>
              )}
            </div>
          </div>
          {invDiscCalcType === "percent" && invDiscPctValid && invDisc > BigInt(0) && (
            <p className="text-xs text-muted tabular-nums">
              مبلغ محاسبه‌شده: {amount(invDisc.toString())} ریال
            </p>
          )}
          {discountTemplates.length > 0 && (
            <Select
              id="proforma-discount-template"
              label="اعمال از الگوی تخفیف"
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
                if (!found) return;
                if (found.calc_type === "fixed") {
                  setForm((previous) => ({
                    ...previous,
                    invoice_discount_calc_type: "fixed",
                    invoice_discount: found.amount_irr || "0",
                  }));
                } else {
                  setForm((previous) => ({
                    ...previous,
                    invoice_discount_calc_type: "percent",
                    invoice_discount_rate_pct: found.rate_pct || "0",
                  }));
                }
              }}
            />
          )}
        </div>
        <EditableRowList
          title="اضافات پیش‌فاکتور"
          items={additionsList}
          getKey={(a) => a.key}
          className="rounded-panel border border-border bg-canvas/50 p-3.5"
          addLabel="افزودن ردیف اضافات"
          rowTitle={(_, idx) => `اضافات ${persian(idx + 1)}`}
          headerExtra={
            additionTemplates.length > 0 ? (
              <div className="w-52">
                <Select
                  id="proforma-addition-template"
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
                    if (!found) return;
                    const next: ProformaAdditionForm = {
                      key: Date.now() + additionsList.length,
                      template_id: found.id,
                      title: found.title,
                      calc_type: found.calc_type,
                      rate_pct: found.rate_pct || "0",
                      amount: found.amount_irr || "0",
                      account_id: found.account_id,
                    };
                    update("additions", [...additionsList, next]);
                  }}
                />
              </div>
            ) : undefined
          }
          onAdd={() =>
            update("additions", [
              ...additionsList,
              {
                key: Date.now() + additionsList.length,
                template_id: null,
                title: "",
                calc_type: "fixed",
                rate_pct: "0",
                amount: "0",
                account_id: null,
              },
            ])
          }
          onRemove={(a) =>
            update("additions", additionsList.filter((x) => x.key !== a.key))
          }
          renderRow={(a, idx) => (
            <div className="grid items-end gap-2 sm:grid-cols-11">
              <div className="sm:col-span-5">
                <Field id={`pf-add-title-${idx}`} label="عنوان">
                  <Input
                    id={`pf-add-title-${idx}`}
                    value={a.title}
                    onChange={(e) =>
                      update(
                        "additions",
                        additionsList.map((x) => (x.key === a.key ? { ...x, title: e.target.value } : x)),
                      )
                    }
                  />
                </Field>
              </div>
              <div className="sm:col-span-3">
                <Field id={`pf-add-type-${idx}`} label="نوع محاسبه">
                  <Select
                    id={`pf-add-type-${idx}`}
                    value={a.calc_type}
                    onValueChange={(v) =>
                      update(
                        "additions",
                        additionsList.map((x) =>
                          x.key === a.key ? { ...x, calc_type: v as "percent" | "fixed" } : x,
                        ),
                      )
                    }
                    options={[
                      { value: "fixed", label: "مبلغ ثابت" },
                      { value: "percent", label: "درصدی (٪)" },
                    ]}
                  />
                </Field>
              </div>
              <div className="sm:col-span-3">
                {a.calc_type === "percent" ? (
                  <Field id={`pf-add-pct-${idx}`} label="درصد">
                    <Input
                      id={`pf-add-pct-${idx}`}
                      value={a.rate_pct}
                      onChange={(e) =>
                        update(
                          "additions",
                          additionsList.map((x) => (x.key === a.key ? { ...x, rate_pct: e.target.value } : x)),
                        )
                      }
                    />
                  </Field>
                ) : (
                  <Field id={`pf-add-amt-${idx}`} label="مبلغ (ریال)">
                    <AmountInput
                      id={`pf-add-amt-${idx}`}
                      value={a.amount}
                      onValueChange={(v) =>
                        update(
                          "additions",
                          additionsList.map((x) => (x.key === a.key ? { ...x, amount: v } : x)),
                        )
                      }
                    />
                  </Field>
                )}
              </div>
            </div>
          )}
        />
        <div className="space-y-2">
          {descriptionTemplates.length > 0 && (
            <Field id="proforma-desc-template" label="الگوی آمادهٔ توضیحات">
              <Select
                id="proforma-desc-template"
                searchable
                value=""
                placeholder="انتخاب از الگوهای توضیحات…"
                options={descriptionTemplates.map((t) => ({ value: t.id, label: t.title }))}
                onValueChange={(tplId) => {
                  const found = descriptionTemplates.find((t) => t.id === tplId);
                  if (found) update("terms", found.body);
                }}
              />
            </Field>
          )}
          <Field id="proforma-terms" label="توضیحات">
            <Textarea id="proforma-terms" value={form.terms} maxLength={1000}
              onChange={(event) => update("terms", event.target.value)} />
          </Field>
        </div>
        <div className="grid gap-3 rounded-xl border border-border bg-canvas/60 p-3 text-sm sm:grid-cols-3" aria-live="polite">
          <div>
            <span className="text-xs text-muted">جمع ردیف‌ها: </span>
            <span className="font-medium tabular-nums">{amount(lineSubtotal.toString())} ریال</span>
          </div>
          <div>
            <span className="text-xs text-muted">تخفیف کل: </span>
            <span className="font-medium tabular-nums">{amount(invDisc.toString())} ریال</span>
          </div>
          <div>
            <span className="text-xs text-muted">خالص پیش‌فاکتور: </span>
            <span className="font-semibold text-primary tabular-nums">{amount(netTotal.toString())} ریال</span>
          </div>
        </div>
        <FormMessage error>{error || (invDisc > lineSubtotal ? "تخفیف کل نمی‌تواند از جمع ردیف‌ها بیشتر باشد." : undefined)}</FormMessage>
              </>
            )}
          </WizardStepPanel>
          <WizardActions
            isFirstStep={isDetailsStep}
            isLastStep={!isDetailsStep}
            onPrev={() => goToStep("details")}
            submitLabel={row ? "ذخیره" : "صدور پیش‌فاکتور"}
            busy={busy}
            nextDisabled={!step1Valid}
            submitDisabled={!valid}
          />
        </Form>
      </div>
  );
}

function ProformaLineFields({ line, itemOptions, discountTemplates = [], isServiceMode, onChange }: {
  line: ProformaLineForm;
  index: number;
  itemOptions: SelectOption[];
  discountTemplates?: CommercialTemplate[];
  isServiceMode?: boolean;
  onChange: (line: ProformaLineForm) => void;
}) {
  const id = `proforma-line-${line.key}`;
  const options = [
    { value: "none", label: "بدون کالای انباری" },
    ...itemOptions,
    ...(line.item_id && !itemOptions.some((item) => item.value === line.item_id)
      ? [{ value: line.item_id, label: "کالای ثبت‌شده در پیش‌فاکتور" }] : []),
  ];
  return (
    <div className="grid gap-3 sm:grid-cols-2">
        {!isServiceMode && (
          <Field id={`${id}-item`} label="کالا">
            <Select id={`${id}-item`} value={line.item_id || "none"} options={options}
              {...ENTITY_CREATE_PROPS.item}
              onValueChange={(value) => onChange({ ...line, item_id: value === "none" ? "" : value })} />
          </Field>
        )}
        <Field id={`${id}-quantity`} label="تعداد" required>
          <Input id={`${id}-quantity`} inputMode="numeric" value={persian(line.quantity)} required maxLength={10}
            onChange={(event) => onChange({ ...line, quantity: asciiDigits(event.target.value) })} />
        </Field>
        <Field id={`${id}-price`} label="بهای واحد (ریال)" required>
          <AmountInput id={`${id}-price`} value={line.unit_price} required maxLength={80}
            onValueChange={(value) => onChange({ ...line, unit_price: value })} />
        </Field>
        <div className="sm:col-span-2 space-y-2">
          <div className="grid items-end gap-2 sm:grid-cols-12">
            <div className="sm:col-span-4">
              <Field id={`${id}-discount-type`} label="نوع تخفیف ردیف">
                <Select
                  id={`${id}-discount-type`}
                  value={line.discount_calc_type ?? "fixed"}
                  onValueChange={(v) =>
                    onChange({ ...line, discount_calc_type: v as "fixed" | "percent" })
                  }
                  options={[
                    { value: "fixed", label: "مبلغ ثابت (ریال)" },
                    { value: "percent", label: "درصدی (٪)" },
                  ]}
                />
              </Field>
            </div>
            <div className="sm:col-span-8">
              {line.discount_calc_type === "percent" ? (
                <Field
                  id={`${id}-discount-pct`}
                  label="درصد تخفیف ردیف (۰ تا ۱۰۰)"
                  error={!isValidPercent(line.discount_rate_pct || "") ? "درصد تخفیف باید بین ۰ تا ۱۰۰ باشد." : undefined}
                >
                  <Input
                    id={`${id}-discount-pct`}
                    inputMode="decimal"
                    dir="ltr"
                    placeholder="مثلاً ۱۰"
                    value={line.discount_rate_pct ?? ""}
                    onChange={(event) => onChange({ ...line, discount_rate_pct: asciiDigits(event.target.value) })}
                  />
                </Field>
              ) : (
                <Field
                  id={`${id}-discount`}
                  label="تخفیف کل ردیف (ریال)"
                  error={
                    resolveLineDiscount(line) > resolveLineGross(line)
                      ? "تخفیف ردیف نمی‌تواند از مبلغ کل ردیف بیشتر باشد."
                      : undefined
                  }
                >
                  <AmountInput
                    id={`${id}-discount`}
                    value={line.discount}
                    maxLength={80}
                    onValueChange={(value) => onChange({ ...line, discount: value })}
                  />
                </Field>
              )}
            </div>
          </div>
          {line.discount_calc_type === "percent" &&
            isValidPercent(line.discount_rate_pct || "") &&
            resolveLineDiscount(line) > BigInt(0) && (
              <p className="text-xs text-muted tabular-nums">
                مبلغ تخفیف ردیف: {amount(resolveLineDiscount(line).toString())} ریال
              </p>
            )}
          {discountTemplates.length > 0 && (
            <Select
              id={`${id}-discount-tpl`}
              label="الگوی تخفیف ردیف"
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
                if (found.calc_type === "percent") {
                  onChange({
                    ...line,
                    discount_calc_type: "percent",
                    discount_rate_pct: found.rate_pct || "0",
                  });
                } else {
                  onChange({
                    ...line,
                    discount_calc_type: "fixed",
                    discount: String(found.amount_irr || "0"),
                  });
                }
              }}
            />
          )}
        </div>
        <div className="sm:col-span-2">
          <Field id={`${id}-description`} label="شرح (اختیاری)">
            <Input id={`${id}-description`} value={line.description} maxLength={300}
              onChange={(event) => onChange({ ...line, description: event.target.value })} />
          </Field>
        </div>
    </div>
  );
}

"use client";

import { useMemo, useState } from "react";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { AmountInput, Textarea } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { Select } from "@/components/ui/select";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import { WizardActions, WizardStepPanel } from "@/components/ui/wizard";
import { Button } from "@/components/ui/button";
import { useJournalTemplates, type JournalTemplate } from "@/hooks/use-journal-templates";
import { amount } from "@/lib/utils";

function previewTemplateLines(template: JournalTemplate, rawBase: string) {
  const base = Number(rawBase || 0);
  if (!Number.isFinite(base) || base <= 0) return [];
  let debitTotal = 0;
  let creditTotal = 0;
  const rows: { account_id: string; side: "debit" | "credit"; amount: number; description: string }[] = [];
  let balanceLine: JournalTemplate["lines"][number] | null = null;

  for (const line of template.lines) {
    if (line.amount_mode === "balance") {
      balanceLine = line;
      continue;
    }
    let val = 0;
    if (line.amount_mode === "base") val = base;
    else if (line.amount_mode === "percent_of_base") {
      val = Math.round((base * Number(line.rate_pct || 0)) / 100);
    } else {
      val = Number(line.fixed_amount || 0);
    }
    if (val <= 0) continue;
    if (line.side === "debit") debitTotal += val;
    else creditTotal += val;
    rows.push({ account_id: line.account_id, side: line.side, amount: val, description: line.description });
  }

  if (balanceLine) {
    const diff = balanceLine.side === "debit" ? creditTotal - debitTotal : debitTotal - creditTotal;
    if (diff > 0) {
      rows.push({
        account_id: balanceLine.account_id,
        side: balanceLine.side,
        amount: diff,
        description: balanceLine.description,
      });
    }
  }
  return rows;
}

export function JournalTemplateDraftForm({
  template,
  wizard = false,
  step = "details",
  onNextStep,
  onPrevStep,
  onCreated,
}: {
  template: JournalTemplate;
  wizard?: boolean;
  step?: "details" | "lines";
  onNextStep?: () => void;
  onPrevStep?: () => void;
  onCreated?: () => void;
}) {
  const jt = useJournalTemplates(true);
  const [date, setDate] = useState("");
  const [partyId, setPartyId] = useState("");
  const [description, setDescription] = useState(template.description || template.name);
  const [baseAmount, setBaseAmount] = useState("");
  const [stepErrors, setStepErrors] = useState<Record<string, string>>({});

  const isDetailsStep = !wizard || step === "details";
  const isLinesStep = !wizard || step === "lines";

  const previewRows = useMemo(
    () => previewTemplateLines(template, baseAmount),
    [template, baseAmount],
  );

  return (
    <Form
      fieldErrors={{ ...jt.command.error?.fields, ...stepErrors }}
      onSubmit={(event) => {
        event.preventDefault();
        if (wizard && isDetailsStep) {
          if (!date) {
            setStepErrors({ "jt-draft-date": "این مورد را وارد کنید." });
            return;
          }
          onNextStep?.();
          return;
        }
        if (!jt.workspace.periodId) return;
        jt.createDraftFromTemplate(
          template.id,
          {
            period_id: jt.workspace.periodId,
            date,
            description: description.trim() || template.name,
            unit: "IRR",
            party_id: partyId,
            base_amount: baseAmount || "0",
          },
          () => onCreated?.(),
        );
      }}
    >
      <WizardStepPanel stepKey={wizard ? step : "all"}>
        {isDetailsStep && (
          <>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field id="jt-draft-date" label="تاریخ" error={stepErrors["jt-draft-date"]} required>
                <PersianDatePicker
                  id="jt-draft-date"
                  value={date}
                  onChange={(next) => {
                    setStepErrors((prev) => ({ ...prev, "jt-draft-date": "" }));
                    setDate(next);
                  }}
                />
              </Field>
              <Field id="jt-draft-party" label="طرف حساب (اختیاری)">
                <Select
                  id="jt-draft-party"
                  searchable
                  placeholder="انتخاب طرف حساب"
                  value={partyId}
                  options={jt.counterpartyOptions}
                  onValueChange={setPartyId}
                  {...ENTITY_CREATE_PROPS.counterparty}
                />
              </Field>
            </div>
            <Field id="jt-draft-desc" label="شرح سند">
              <Textarea
                id="jt-draft-desc"
                maxLength={500}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </Field>
          </>
        )}

        {isLinesStep && (
          <>
            <Field id="jt-draft-amount" label="مبلغ پایه (ریال)" required>
              <AmountInput
                id="jt-draft-amount"
                required
                value={baseAmount}
                onValueChange={setBaseAmount}
              />
            </Field>
            {previewRows.length > 0 && (
              <div className="rounded-2xl border border-line bg-surface-subtle/50 p-3 space-y-2">
                <p className="text-xs font-medium text-muted">پیش‌نمایش ردیف‌های سند</p>
                <div className="space-y-1.5 text-sm">
                  {previewRows.map((row, idx) => {
                    const acc = jt.accountById.get(row.account_id);
                    return (
                      <div key={idx} className="flex items-center justify-between gap-3">
                        <span className="truncate text-ink">
                          {acc ? `${acc.code} · ${acc.name}` : row.account_id}
                        </span>
                        <span className="shrink-0 tabular-nums font-medium">
                          {row.side === "debit" ? "بدهکار: " : "بستانکار: "}
                          {amount(String(row.amount))} ریال
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
            <FormMessage error>
              {!jt.workspace.periodId ? "دوره را از هدر انتخاب کنید." : jt.command.error?.message}
            </FormMessage>
          </>
        )}

        {wizard ? (
          <WizardActions
            isFirstStep={isDetailsStep}
            isLastStep={isLinesStep}
            onPrev={() => onPrevStep?.()}
            submitLabel="ساخت پیش‌نویس"
            busy={jt.command.busy}
            submitDisabled={!jt.workspace.canWrite}
          />
        ) : (
          <Button type="submit" busy={jt.command.busy} disabled={!jt.workspace.canWrite}>
            ساخت پیش‌نویس
          </Button>
        )}
      </WizardStepPanel>
    </Form>
  );
}

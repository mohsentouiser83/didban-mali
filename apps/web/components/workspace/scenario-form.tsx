"use client";
import { Button } from "@/components/ui/button";
import { EditableRowList } from "@/components/ui/editable-row-list";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { AmountInput, Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import type { Hypothetical, ScenarioEvent } from "@/lib/cash-scenarios";
import type { ApiError } from "@/lib/api";
import { persian } from "@/lib/utils";
export interface ScenarioFormController {
  local: {
    item: unknown;
    name: string;
    shifts: Record<string, string>;
    hypothetical: Hypothetical[];
  };
  baseline?: { start: string; events: ScenarioEvent[] };
  command: { busy: boolean; error?: ApiError };
  view: { workspace: { unit: "IRR" | "TOMAN" } };
  set: (patch: { name?: string; shifts?: Record<string, string> }) => void;
  save: (onSaved?: () => void) => Promise<unknown>;
  updateHypothetical: (index: number, patch: Partial<Hypothetical>) => void;
  removeHypothetical: (index: number) => void;
  addHypothetical: () => void;
}
import { amount, displayDate } from "@/lib/utils";
export function ScenarioForm({
  controller: c,
  showShifts = true,
  onSaved,
}: {
  controller: ScenarioFormController;
  showShifts?: boolean;
  onSaved: () => void;
}) {
  return (
    <Form
      onSubmit={(event) => {
        event.preventDefault();
        void c.save(onSaved);
      }}
      fieldErrors={c.command.error?.fields}
    >
      <Field id="scenario-name" label="نام سناریو">
        <Input
          id="scenario-name"
          disabled={c.command.busy}
          required
          maxLength={120}
          value={c.local.name}
          onChange={(e) => c.set({ name: e.target.value })}
        />
      </Field>
      {showShifts && (
        <fieldset disabled={c.command.busy} className="space-y-4">
          <legend className="mb-3 font-medium">
            تغییر تاریخ رویدادهای مبنا
          </legend>
          {c.baseline?.events.length === 0 && (
            <p className="text-muted">رویدادی در افق مبنا نیست.</p>
          )}
          {c.baseline?.events.map((event, index) => (
            <div
              key={event.event_id}
              className="grid gap-3 rounded-control border border-border p-3 sm:grid-cols-2"
            >
              <div>
                <p>
                  {event.direction === "receipt" ? "دریافت" : "پرداخت"}{" "}
                  {event.obligation_id}
                </p>
                <p className="mt-1 text-sm text-muted">
                  {amount(event.amount, c.view.workspace.unit)}{" "}
                  {c.view.workspace.unit === "IRR" ? "ریال" : "تومان"} ·{" "}
                  {displayDate(event.date)}
                </p>
              </div>
              <Field id={`shift-${index}`} label="تاریخ در سناریو">
                <PersianDatePicker
                  id={`shift-${index}`}
                  value={c.local.shifts[event.event_id] || event.date}
                  onChange={(date) =>
                    c.set({
                      shifts: { ...c.local.shifts, [event.event_id]: date },
                    })
                  }
                  label={`تاریخ سناریوی رویداد ${index + 1}`}
                />
              </Field>
            </div>
          ))}
        </fieldset>
      )}
      <EditableRowList
        title="دریافت و پرداخت فرضی"
        items={c.local.hypothetical}
        rowDisabled={c.command.busy}
        addLabel="افزودن رویداد فرضی"
        rowTitle={(_, index) => `رویداد فرضی ${persian(index + 1)}`}
        onAdd={c.addHypothetical}
        onRemove={(_, index) => c.removeHypothetical(index)}
        renderRow={(event, index) => (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field id={`hyp-label-${index}`} label="عنوان">
              <Input
                id={`hyp-label-${index}`}
                required
                value={event.label}
                onChange={(e) =>
                  c.updateHypothetical(index, { label: e.target.value })
                }
              />
            </Field>
            <Field id={`hyp-direction-${index}`} label="نوع" required>
              <Select
                id={`hyp-direction-${index}`}
                value={event.direction}
                onValueChange={(value) =>
                  c.updateHypothetical(index, {
                    direction: value as "receipt" | "payment",
                  })
                }
                options={[
                  { value: "receipt", label: "دریافت" },
                  { value: "payment", label: "پرداخت" },
                ]}
              />
            </Field>
            <Field id={`hyp-amount-${index}`} label="مبلغ (ریال)">
              <AmountInput
                id={`hyp-amount-${index}`}
                required
                value={event.amount}
                onValueChange={(amount) =>
                  c.updateHypothetical(index, { amount })
                }
              />
            </Field>
            <Field id={`hyp-date-${index}`} label="تاریخ" required>
              <PersianDatePicker
                id={`hyp-date-${index}`}
                value={event.date}
                onChange={(date) => c.updateHypothetical(index, { date })}
                label={`تاریخ رویداد فرضی ${index + 1}`}
              />
            </Field>
          </div>
        )}
      />
      {c.command.error && (
        <FormMessage error>{c.command.error.message}</FormMessage>
      )}
      <Button
        type="submit"
        disabled={!c.baseline || !c.local.name.trim()}
        busy={c.command.busy}
      >
        محاسبه و ذخیره
      </Button>
    </Form>
  );
}

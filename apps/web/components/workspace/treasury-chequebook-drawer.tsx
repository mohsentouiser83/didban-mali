"use client";

import { useId } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Drawer } from "@/components/ui/drawer";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import { useChequebookEditor } from "@/hooks/use-treasury-account-management";
import type { TreasuryChequebookItem } from "@/lib/treasury-documents";
import { persian } from "@/lib/utils";

interface TreasuryChequebookDrawerProps {
  editing: TreasuryChequebookItem | null;
  initialBankId: string;
  bankOptions: { value: string; label: string }[];
  onClose: () => void;
  onSaved: () => void;
}

export function TreasuryChequebookDrawer({
  editing,
  initialBankId,
  bankOptions,
  onClose,
  onSaved,
}: TreasuryChequebookDrawerProps) {
  const formId = useId();
  const { fields, change, save, command, leafCount, validRange } = useChequebookEditor(
    editing,
    initialBankId,
    onSaved,
  );

  return (
    <Drawer
      open
      onOpenChange={(open) => { if (!open && !command.busy) onClose(); }}
      title={editing ? `ویرایش ${editing.title}` : "تعریف دسته‌چک"}
      footer={
        <Button
          type="submit"
          form={formId}
          busy={command.busy}
          disabled={!fields.title.trim() || !fields.treasury_account_id || !validRange}
        >
          {editing ? "ذخیره تغییرات" : "ثبت دسته‌چک"}
        </Button>
      }
    >
      <Form
        id={formId}
        fieldErrors={command.error?.fields}
        onSubmit={(event) => { event.preventDefault(); save(); }}
        className="space-y-4"
      >
        <Field id="cb-bank" name="treasury_account_id" label="حساب بانکی" required>
          <Select
            id="cb-bank"
            searchable
            value={fields.treasury_account_id}
            options={bankOptions}
            disabled={command.busy || Boolean(editing)}
            {...ENTITY_CREATE_PROPS.treasuryAccount}
            onValueChange={(value) => change("treasury_account_id", value)}
          />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field id="cb-title" name="title" label="عنوان دسته‌چک" required>
            <Input
              id="cb-title"
              required
              maxLength={150}
              placeholder="مثلاً دسته چک ۱ بانک ملت"
              value={fields.title}
              disabled={command.busy}
              onChange={(event) => change("title", event.target.value)}
            />
          </Field>
          <Field id="cb-series" name="series" label="سری چک (اختیاری)">
            <Input
              id="cb-series"
              maxLength={40}
              placeholder="مثلاً الف/۱۲"
              value={fields.series}
              disabled={command.busy}
              onChange={(event) => change("series", event.target.value)}
            />
          </Field>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field id="cb-start" name="start_number" label="از شماره" required>
            <Input
              id="cb-start"
              dir="ltr"
              inputMode="numeric"
              required
              maxLength={30}
              placeholder="101001"
              value={fields.start_number}
              disabled={command.busy}
              onChange={(event) => change("start_number", event.target.value)}
            />
          </Field>
          <Field id="cb-end" name="end_number" label="تا شماره" required>
            <Input
              id="cb-end"
              dir="ltr"
              inputMode="numeric"
              required
              maxLength={30}
              placeholder="101050"
              value={fields.end_number}
              disabled={command.busy}
              onChange={(event) => change("end_number", event.target.value)}
            />
          </Field>
        </div>
        {leafCount !== null && (
          <div className="rounded-control border border-border bg-canvas/50 px-3.5 py-2 text-xs text-muted">
            تعداد برگ‌های دسته‌چک: <b className="text-foreground tabular-nums">{persian(leafCount)} برگ</b>
          </div>
        )}
        <Field id="cb-notes" name="notes" label="توضیحات (اختیاری)">
          <Input
            id="cb-notes"
            maxLength={300}
            value={fields.notes}
            disabled={command.busy}
            onChange={(event) => change("notes", event.target.value)}
          />
        </Field>
        {editing && (
          <Checkbox
            id="cb-active"
            label="دسته‌چک فعال است"
            checked={fields.active}
            disabled={command.busy}
            onCheckedChange={(checked) => change("active", checked)}
          />
        )}
        <FormMessage error>{command.error?.message}</FormMessage>
      </Form>
    </Drawer>
  );
}

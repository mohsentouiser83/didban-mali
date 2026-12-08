"use client";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import type { useMergeDrafts } from "@/hooks/use-merge-drafts";
import type { JournalDraft } from "@/lib/accounting";
import { amount, persian } from "@/lib/utils";

export function MergeDraftsDialog({
  merge,
  drafts,
}: {
  merge: ReturnType<typeof useMergeDrafts>;
  drafts: JournalDraft[];
}) {
  const totalDebit = drafts.reduce(
    (sum, draft) =>
      sum +
      draft.lines.reduce(
        (lineSum, line) => lineSum + BigInt(line.debit || "0"),
        0n,
      ),
    0n,
  );

  return (
    <Dialog
      title={`ادغام ${persian(drafts.length)} سند پیش‌نویس`}
      open={merge.open}
      onOpenChange={(open) => {
        if (!open) merge.close();
      }}
      className="sm:max-w-lg"
    >
      <Form
        onSubmit={(event) => {
          event.preventDefault();
          merge.submit(drafts);
        }}
        className="space-y-4"
      >
        <p className="text-sm text-muted">
          ردیف‌های هم‌حساب و هم‌تفصیلی در یک سند جدید جمع می‌شوند و پیش‌نویس‌های مبدأ کنار گذاشته می‌شوند. جمع بدهکار: {amount(totalDebit.toString())} ریال
        </p>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field id="merge-date" label="تاریخ سند" required error={merge.errors["merge-date"]}>
            <PersianDatePicker
              id="merge-date"
              value={merge.date}
              onChange={merge.setDate}
            />
          </Field>
          <Field id="merge-document-number" label="شماره سند">
            <Input
              id="merge-document-number"
              value={merge.documentNumber}
              onChange={(event) => merge.setDocumentNumber(event.target.value)}
            />
          </Field>
        </div>
        <Field id="merge-description" label="شرح سند" required error={merge.errors["merge-description"]}>
          <Input
            id="merge-description"
            required
            value={merge.description}
            onChange={(event) => merge.setDescription(event.target.value)}
          />
        </Field>
        <FormMessage error>{merge.command.error?.message}</FormMessage>
        <div className="flex flex-wrap gap-2 pt-2">
          <Button type="submit" busy={merge.command.busy}>
            ادغام و ایجاد سند جدید
          </Button>
          <Button
            type="button"
            variant="secondary"
            disabled={merge.command.busy}
            onClick={merge.close}
          >
            انصراف
          </Button>
        </div>
      </Form>
    </Dialog>
  );
}

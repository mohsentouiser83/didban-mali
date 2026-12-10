"use client";

import { useState } from "react";
import { UploadSimpleIcon } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { Field, FormMessage } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { TableImportDialog, type ParsedTableImport } from "@/components/ui/table-import-dialog";
import { useBankStatementImport } from "@/hooks/use-bank-statement-import";
import { useWorkspace } from "@/hooks/workspace";

/** Specialized bank-statement intake inside the bank reconciliation flow. */
export function BankStatementImport({
  defaultAccount = "",
  compact = false,
}: {
  defaultAccount?: string;
  compact?: boolean;
}) {
  const workspace = useWorkspace();
  const importSource = useBankStatementImport();
  const [account, setAccount] = useState(defaultAccount);
  const [open, setOpen] = useState(false);
  const [touched, setTouched] = useState(false);

  if (!workspace.canWrite) return null;
  const trimmed = account.trim();
  const accountError = touched && !trimmed ? "شناسهٔ حساب بانکی را وارد کنید." : undefined;
  const blocked = !workspace.periodId;

  const handleImport = async (data: ParsedTableImport) => {
    // Errors propagate to the import drawer, which keeps it open and shows the server message.
    await importSource(data, trimmed);
  };

  return (
    <section className={compact ? "space-y-3" : "space-y-3 rounded-control border border-border p-4"}>
      {!compact && <h3 className="font-medium">ورود صورتحساب بانک</h3>}
      <Field id="bank-statement-account" label="شناسهٔ حساب بانکی" required error={accountError}>
        <Input
          id="bank-statement-account"
          dir="ltr"
          maxLength={100}
          value={account}
          onChange={(event) => setAccount(event.target.value)}
          onBlur={() => setTouched(true)}
          placeholder="مثلاً 0101-123456-1"
        />
        <p className="text-xs leading-6 text-muted">فایل باید ستون‌های تاریخ، مبلغ و شماره پیگیری یا مرجع را داشته باشد.</p>
      </Field>
      {blocked && <FormMessage error>ابتدا دورهٔ مالی را از سربرگ انتخاب کنید.</FormMessage>}
      <Button
        variant={compact ? "secondary" : "primary"}
        className="gap-2"
        disabled={blocked}
        onClick={() => {
          setTouched(true);
          if (trimmed) setOpen(true);
        }}
      >
        <UploadSimpleIcon size={16} />
        {compact ? "ورود گردش بانک تازه" : "انتخاب فایل اکسل / CSV"}
      </Button>
      <TableImportDialog
        open={open}
        onOpenChange={setOpen}
        onImport={handleImport}
        archiveOriginal={false}
        title={`ورود گردش بانک · ${trimmed}`}
      />
    </section>
  );
}

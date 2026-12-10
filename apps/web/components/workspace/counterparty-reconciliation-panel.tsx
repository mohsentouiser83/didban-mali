"use client";

import { useState, type FormEvent } from "react";
import { ArrowsLeftRightIcon, EyeIcon, LockSimpleIcon, PlusIcon, TrashIcon } from "@phosphor-icons/react";
import {
  isFinalStatus,
  normalizeAmount,
  normalizeDate,
  useCounterpartyReconciliation,
  validateStatementRow,
  type DecisionStatus,
  type ReconciliationRunResult,
  type StatementRow,
} from "@/hooks/use-counterparty-reconciliation";
import { Button, ButtonLink } from "@/components/ui/button";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { Select } from "@/components/ui/select";
import { Input, Textarea } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { Drawer } from "@/components/ui/drawer";
import { StatusBadge } from "@/components/ui/badge";
import { EmptyState, ErrorState, LoadingState, StatusMessage } from "@/components/ui/content-states";
import {
  Table,
  TableBody,
  TableCell,
  TableEmptyCell,
  TableHead,
  TableHeader,
  TableRow,
  TableRowHeader,
} from "@/components/ui/table";
import { TableRowAction, TableRowActions } from "@/components/ui/table-row-actions";
import { Tabs } from "@/components/ui/tabs";
import { WizardActions, WizardStepPanel, WizardStepper } from "@/components/ui/wizard";
import { resolveImportedColumnIndex, type ParsedTableImport } from "@/components/ui/table-import-dialog";
import { PageHeader, Panel } from "./page-parts";
import { amount, displayDate, persian } from "@/lib/utils";

type WizardStepId = "party" | "statement" | "review";
type ResultTab = "open_book" | "open_statement" | "discrepancies" | "matched";

const WIZARD_STEPS = [
  { id: "party", label: "طرف‌حساب و تاریخ" },
  { id: "statement", label: "صورتحساب طرف‌حساب" },
  { id: "review", label: "بازبینی و اجرا" },
] as const;

const STATUS_FILTERS = [
  { value: "", label: "همه وضعیت‌ها" },
  { value: "open", label: "باز" },
  { value: "reviewed", label: "بررسی‌شده" },
  { value: "disputed", label: "دارای اختلاف" },
  { value: "reconciled", label: "نهایی‌شده" },
];

const EMPTY_ROW: StatementRow = { date: "", reference: "", debit: "", credit: "", description: "" };

function directionLabel(direction?: string) {
  if (direction === "debtor") return "بدهکار";
  if (direction === "creditor") return "بستانکار";
  if (direction === "settled") return "تسویه";
  return "";
}

function hasDifference(run: ReconciliationRunResult) {
  return Boolean(run.open_book_count || run.open_statement_count || Number(run.discrepancy || 0) !== 0);
}

function SummaryCard({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "ok" | "warn" }) {
  return (
    <div className="rounded-xl border border-border/80 bg-surface-subtle p-4">
      <p className="text-xs text-muted">{label}</p>
      <p className={`mt-1 text-lg font-semibold ${tone === "ok" ? "text-emerald-600" : tone === "warn" ? "text-amber-600" : ""}`}>
        {value}
      </p>
      {hint && <p className="text-xs text-muted">{hint}</p>}
    </div>
  );
}

export function CounterpartyReconciliationPanel({ initialPartyId }: { initialPartyId?: string } = {}) {
  const recon = useCounterpartyReconciliation(initialPartyId);
  const unit = recon.workspace.unit;

  const [statusFilter, setStatusFilter] = useState("");
  const [wizardOpen, setWizardOpen] = useState(false);
  const [step, setStep] = useState<WizardStepId>("party");
  const [stepError, setStepError] = useState<string | null>(null);
  const [importMessage, setImportMessage] = useState<{ error: boolean; text: string } | null>(null);
  const [newRow, setNewRow] = useState<StatementRow>(EMPTY_ROW);
  const [newRowError, setNewRowError] = useState<string | null>(null);

  const [detailOpen, setDetailOpen] = useState(false);
  const [resultTab, setResultTab] = useState<ResultTab>("open_book");
  const [decisionStatus, setDecisionStatus] = useState<DecisionStatus>("reviewed");
  const [decisionNotes, setDecisionNotes] = useState("");
  const [decisionError, setDecisionError] = useState<string | null>(null);

  const candidates = recon.candidates.data?.items ?? [];
  const hasCandidates = candidates.length > 0;
  const selectedCandidate = candidates.find((c) => c.id === recon.selectedPartyId);
  const runs = (recon.history.data?.items ?? []).filter((run) => !statusFilter || run.status === statusFilter);
  const partyOptions = candidates.map((item) => ({ value: item.id, label: `${item.name} (${item.code})` }));

  // ---------- wizard ----------
  const openWizard = () => {
    setStep("party");
    setStepError(null);
    setImportMessage(null);
    setWizardOpen(true);
  };

  const handleImportStatementExcel = (parsed: ParsedTableImport) => {
    const dateIdx = resolveImportedColumnIndex(parsed, "date", ["تاریخ", "date"]);
    const refIdx = resolveImportedColumnIndex(parsed, "reference", ["شماره", "مدرک", "سند", "فاکتور", "reference", "ref"]);
    const debitIdx = resolveImportedColumnIndex(parsed, "debit", ["بدهکار", "debit"]);
    const creditIdx = resolveImportedColumnIndex(parsed, "credit", ["بستانکار", "credit"]);
    const amountIdx = resolveImportedColumnIndex(parsed, "amount", ["مبلغ", "amount"]);
    const descIdx = resolveImportedColumnIndex(parsed, "description", ["شرح", "توضیحات", "description", "desc"]);
    const cell = (r: unknown[], i: number) => (i >= 0 ? String(r[i] ?? "").trim() : "");

    const rows: StatementRow[] = [];
    for (const r of parsed.rows) {
      let debit = normalizeAmount(cell(r, debitIdx));
      let credit = normalizeAmount(cell(r, creditIdx));
      if (debitIdx < 0 && creditIdx < 0 && amountIdx >= 0) {
        const signed = normalizeAmount(cell(r, amountIdx).replace(/^\((.*)\)$/, "-$1"));
        const negative = signed.startsWith("-");
        debit = negative ? "0" : signed;
        credit = negative ? signed.slice(1) : "0";
      }
      const row = {
        date: normalizeDate(cell(r, dateIdx)),
        reference: cell(r, refIdx),
        debit: debit || "0",
        credit: credit || "0",
        description: cell(r, descIdx),
      };
      if (row.date || row.reference || row.debit !== "0" || row.credit !== "0") rows.push(row);
    }
    if (rows.length) {
      recon.setStatementRows((prev) => [...prev, ...rows]);
      recon.setStatementSource("excel");
      setImportMessage({ error: false, text: `${persian(rows.length)} ردیف از فایل اضافه شد. ردیف‌های نامعتبر در جدول مشخص شده‌اند.` });
    } else {
      setImportMessage({ error: true, text: "ردیف قابل‌استفاده‌ای در فایل پیدا نشد. ستون‌های تاریخ و مبلغ را بررسی کنید." });
    }
  };

  const handlePaste = (text: string) => {
    const count = recon.parsePastedTable(text);
    setImportMessage(
      text.trim() && !count
        ? { error: true, text: "ردیفی تشخیص داده نشد. ستون‌ها باید به ترتیب تاریخ، شماره، بدهکار، بستانکار و شرح باشند." }
        : null,
    );
  };

  const addRow = () => {
    const row = { ...newRow, debit: normalizeAmount(newRow.debit) || "0", credit: normalizeAmount(newRow.credit) || "0" };
    const error = validateStatementRow({ ...row, date: normalizeDate(row.date) });
    if (error) {
      setNewRowError(error);
      return;
    }
    recon.addManualRow(row);
    setNewRow(EMPTY_ROW);
    setNewRowError(null);
  };

  const submitWizard = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setStepError(null);
    if (step === "party") {
      if (!recon.selectedPartyId) return setStepError("طرف‌حساب را انتخاب کنید.");
      if (!recon.asOfDate) return setStepError("تاریخ مبنای صورتحساب را وارد کنید.");
      setStep("statement");
      return;
    }
    if (step === "statement") {
      if (!recon.statementRows.length) return setStepError("حداقل یک ردیف صورتحساب وارد کنید.");
      if (recon.hasRowErrors) return setStepError("ردیف‌های نامعتبر را اصلاح یا حذف کنید.");
      setStep("review");
      return;
    }
    const result = await recon.executeReconcile();
    if (result) {
      setWizardOpen(false);
      setResultTab("open_book");
      setDecisionStatus("reviewed");
      setDecisionNotes("");
      setDecisionError(null);
      setDetailOpen(true);
    }
  };

  // ---------- detail ----------
  const openDetail = (runId: string) => {
    setResultTab("open_book");
    setDecisionError(null);
    setDetailOpen(true);
    void recon.openRun(runId).then((run) => {
      if (!run) return;
      setDecisionStatus(run.status === "disputed" ? "disputed" : "reviewed");
      setDecisionNotes(run.notes || "");
    });
  };

  const submitDecision = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const run = recon.activeRun;
    if (!run) return;
    if (decisionStatus === "completed" && hasDifference(run) && !decisionNotes.trim()) {
      setDecisionError("برای نهایی‌کردن تطبیقی که مغایرت دارد، دلیل یا شرح توافق لازم است.");
      return;
    }
    setDecisionError(null);
    await recon.decideRun(run.id, decisionStatus, decisionNotes.trim());
  };

  const run = recon.activeRun;
  const summary = run?.payload?.summary;

  return (
    <>
      <PageHeader
        title="تطبیق طرف‌حساب‌ها"
        icon={ArrowsLeftRightIcon}
        action={
          recon.workspace.canWrite && hasCandidates ? (
            <Button onClick={openWizard}>
              <PlusIcon size={18} aria-hidden />
              تطبیق جدید
            </Button>
          ) : undefined
        }
      />
      <Panel title="تطبیق صورتحساب طرف‌حساب‌ها">
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:max-w-2xl">
          <Field id="recon-filter-party" label="طرف‌حساب">
            <Select
              id="recon-filter-party"
              value={recon.selectedPartyId}
              onValueChange={(value) => recon.setSelectedPartyId(value)}
              options={[{ value: "", label: "همه طرف‌حساب‌ها" }, ...partyOptions]}
            />
          </Field>
          <Field id="recon-filter-status" label="وضعیت">
            <Select id="recon-filter-status" value={statusFilter} onValueChange={setStatusFilter} options={STATUS_FILTERS} />
          </Field>
        </div>

        {recon.history.loading ? (
          <LoadingState />
        ) : recon.history.error ? (
          <ErrorState message={recon.history.error.message} />
        ) : !hasCandidates && !recon.candidates.loading ? (
          <EmptyState
            title="طرف‌حسابی برای تطبیق تعریف نشده است"
            description="ابتدا مشتری یا تأمین‌کننده را تعریف کنید تا بتوانید صورتحساب او را با دفاتر تطبیق دهید."
            action={<ButtonLink href="/commercial/counterparties">مدیریت طرف‌حساب‌ها</ButtonLink>}
          />
        ) : runs.length === 0 ? (
          <EmptyState
            title={statusFilter || recon.selectedPartyId ? "تطبیقی با این فیلتر پیدا نشد" : "هنوز تطبیقی انجام نشده است"}
            description="صورتحساب ارسالی طرف‌حساب را وارد کنید تا اقلام منطبق، باز و اختلاف‌ها مشخص شوند."
          />
        ) : (
          <Table title="تطبیق‌های طرف‌حساب">
            <TableHeader>
              <TableRow>
                <TableHead>طرف‌حساب</TableHead>
                <TableHead>تاریخ مبنا</TableHead>
                <TableHead>مانده دفاتر</TableHead>
                <TableHead>مانده صورتحساب</TableHead>
                <TableHead>مغایرت</TableHead>
                <TableHead>اقلام باز</TableHead>
                <TableHead>وضعیت</TableHead>
                <TableHead><span className="sr-only">عملیات</span></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {runs.map((item) => (
                <TableRow key={item.id}>
                  <TableRowHeader>{item.party_name}</TableRowHeader>
                  <TableCell>{displayDate(item.as_of_date)}</TableCell>
                  <TableCell>{amount(item.book_balance, unit)}</TableCell>
                  <TableCell>{amount(item.statement_balance, unit)}</TableCell>
                  <TableCell className={Number(item.discrepancy) === 0 ? "font-semibold text-emerald-600" : "font-semibold text-amber-600"}>
                    {amount(item.discrepancy, unit)}
                  </TableCell>
                  <TableCell>{persian(item.open_book_count + item.open_statement_count)}</TableCell>
                  <TableCell><StatusBadge status={item.status} /></TableCell>
                  <TableCell>
                    <TableRowActions label={`عملیات تطبیق ${item.party_name} ${displayDate(item.as_of_date)}`}>
                      <TableRowAction icon={<EyeIcon size={16} />} onClick={() => openDetail(item.id)}>
                        {isFinalStatus(item.status) || !recon.workspace.canWrite ? "مشاهده جزئیات" : "مشاهده و ثبت تصمیم"}
                      </TableRowAction>
                    </TableRowActions>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Panel>

      {/* ---------- New reconciliation wizard ---------- */}
      <Drawer
        title="تطبیق جدید"
        open={wizardOpen}
        onOpenChange={(open) => {
          if (!recon.reconcileCommand.busy) setWizardOpen(open);
        }}
        className="sm:max-w-3xl"
      >
        <Form onSubmit={(event) => void submitWizard(event)}>
          <WizardStepper steps={WIZARD_STEPS} currentStep={step} ariaLabel="مراحل تطبیق" />

          {step === "party" && (
            <WizardStepPanel stepKey="party" heading="طرف‌حساب و تاریخ مبنا" hideHeading>
              <Field id="recon-party" label="طرف‌حساب" required>
                <Select
                  id="recon-party"
                  value={recon.selectedPartyId}
                  onValueChange={(value) => recon.setSelectedPartyId(value)}
                  options={[{ value: "", label: "انتخاب طرف‌حساب…" }, ...partyOptions]}
                />
              </Field>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field id="recon-as-of-date" label="تا تاریخ (مبنای صورتحساب)" required>
                  <PersianDatePicker
                    id="recon-as-of-date"
                    value={recon.asOfDate}
                    onChange={(value) => recon.setAsOfDate(value)}
                    label="تا تاریخ (مبنای صورتحساب)"
                  />
                </Field>
                <Field id="recon-tolerance" label="اختلاف مجاز تاریخ (روز)">
                  <Input
                    id="recon-tolerance"
                    type="number"
                    min={0}
                    max={60}
                    value={recon.toleranceDays}
                    onChange={(event) => recon.setToleranceDays(Math.max(0, Math.min(60, Number(event.target.value) || 0)))}
                  />
                </Field>
              </div>
              {selectedCandidate && (
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                  <SummaryCard
                    label="مانده فعلی در دفاتر"
                    value={amount(selectedCandidate.current_balance, unit)}
                    hint={directionLabel(selectedCandidate.direction)}
                  />
                  <SummaryCard label="گردش بدهکار" value={amount(selectedCandidate.debit_total, unit)} />
                  <SummaryCard label="گردش بستانکار" value={amount(selectedCandidate.credit_total, unit)} />
                </div>
              )}
            </WizardStepPanel>
          )}

          {step === "statement" && (
            <WizardStepPanel stepKey="statement" heading="ورود صورتحساب طرف‌حساب" hideHeading>
              <Field id="recon-perspective" label="ستون‌های بدهکار و بستانکار از دید">
                <Select
                  id="recon-perspective"
                  value={recon.perspective}
                  onValueChange={(value) => recon.setPerspective(value as "party" | "ours")}
                  options={[
                    { value: "party", label: "دفاتر طرف‌حساب (صورتحساب ارسالی او)" },
                    { value: "ours", label: "دفاتر ما" },
                  ]}
                />
              </Field>
              <Field id="recon-paste" label="چسباندن از اکسل">
                <Textarea
                  id="recon-paste"
                  rows={4}
                  dir="ltr"
                  value={recon.rawPastedText}
                  placeholder={"1403/02/10\tINV-101\t100,000,000\t0\tفاکتور\n1403/02/15\tPAY-201\t0\t40,000,000\tحواله"}
                  onChange={(event) => handlePaste(event.target.value)}
                />
              </Field>
              <p className="text-xs leading-6 text-muted">
                ترتیب ستون‌ها: تاریخ، شماره مدرک، بدهکار، بستانکار، شرح. سطر عنوان و جداکنندهٔ هزارگان مشکلی ندارد.
                برای فایل اکسل از دکمهٔ ورود جدول استفاده کنید.
              </p>
              {importMessage && <FormMessage error={importMessage.error}>{importMessage.text}</FormMessage>}

              <div className="grid gap-2 rounded-xl border border-border/80 p-3 sm:grid-cols-[1fr_1fr_1fr_1fr_1.5fr_auto]">
                <Input aria-label="تاریخ ردیف" placeholder="تاریخ" dir="ltr" value={newRow.date} onChange={(e) => setNewRow({ ...newRow, date: e.target.value })} />
                <Input aria-label="شماره مدرک" placeholder="شماره مدرک" value={newRow.reference} onChange={(e) => setNewRow({ ...newRow, reference: e.target.value })} />
                <Input aria-label="بدهکار" placeholder="بدهکار" dir="ltr" inputMode="decimal" value={newRow.debit} onChange={(e) => setNewRow({ ...newRow, debit: e.target.value })} />
                <Input aria-label="بستانکار" placeholder="بستانکار" dir="ltr" inputMode="decimal" value={newRow.credit} onChange={(e) => setNewRow({ ...newRow, credit: e.target.value })} />
                <Input aria-label="شرح" placeholder="شرح" value={newRow.description} onChange={(e) => setNewRow({ ...newRow, description: e.target.value })} />
                <Button type="button" variant="soft" onClick={addRow}>
                  <PlusIcon size={16} aria-hidden />
                  افزودن ردیف
                </Button>
              </div>
              {newRowError && <FormMessage error>{newRowError}</FormMessage>}

              <div className="max-h-[360px] overflow-y-auto">
                <Table title="ردیف‌های صورتحساب" importTarget="counterparty_statement" onImport={handleImportStatementExcel}>
                  <TableHeader>
                    <TableRow>
                      <TableHead>تاریخ</TableHead>
                      <TableHead>شماره مدرک</TableHead>
                      <TableHead>بدهکار</TableHead>
                      <TableHead>بستانکار</TableHead>
                      <TableHead>شرح</TableHead>
                      <TableHead><span className="sr-only">عملیات</span></TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {recon.statementRows.length ? (
                      recon.statementRows.map((row, idx) => (
                        <TableRow key={idx} className={recon.rowErrors[idx] ? "bg-danger-soft/40" : undefined}>
                          <TableCell dir="ltr">{row.date || "—"}</TableCell>
                          <TableCell>{row.reference || "—"}</TableCell>
                          <TableCell>{amount(normalizeAmount(row.debit) || "0", unit)}</TableCell>
                          <TableCell>{amount(normalizeAmount(row.credit) || "0", unit)}</TableCell>
                          <TableCell>
                            {row.description}
                            {recon.rowErrors[idx] && <span className="block text-xs text-danger">{recon.rowErrors[idx]}</span>}
                          </TableCell>
                          <TableCell>
                            <TableRowActions label={`عملیات ردیف ${persian(idx + 1)}`}>
                              <TableRowAction icon={<TrashIcon size={16} />} danger onClick={() => recon.removeRow(idx)}>
                                حذف ردیف
                              </TableRowAction>
                            </TableRowActions>
                          </TableCell>
                        </TableRow>
                      ))
                    ) : (
                      <TableEmptyCell colSpan={6} title="هنوز ردیفی وارد نشده است" />
                    )}
                  </TableBody>
                </Table>
              </div>
              {recon.statementRows.length > 0 && (
                <div className="flex justify-end">
                  <Button type="button" variant="secondary" onClick={recon.clearRows}>
                    پاک‌کردن همه ردیف‌ها
                  </Button>
                </div>
              )}
            </WizardStepPanel>
          )}

          {step === "review" && (
            <WizardStepPanel stepKey="review" heading="بازبینی پیش از اجرا" hideHeading>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <SummaryCard label="طرف‌حساب" value={selectedCandidate?.name ?? "—"} />
                <SummaryCard label="تاریخ مبنا" value={displayDate(recon.asOfDate)} />
                <SummaryCard label="ردیف‌های صورتحساب" value={persian(recon.statementRows.length)} />
                <SummaryCard label="اختلاف مجاز تاریخ" value={`${persian(recon.toleranceDays)} روز`} />
              </div>
              <StatusMessage tone="primary">
                با اجرای تطبیق یک نتیجهٔ «باز» ذخیره می‌شود. هیچ سندی ثبت یا اصلاح نمی‌شود؛ نهایی‌کردن نتیجه تصمیم جداگانه‌ای است.
              </StatusMessage>
              {recon.reconcileCommand.error && <FormMessage error>{recon.reconcileCommand.error.message}</FormMessage>}
            </WizardStepPanel>
          )}

          {stepError && <FormMessage error>{stepError}</FormMessage>}
          <WizardActions
            isFirstStep={step === "party"}
            isLastStep={step === "review"}
            onPrev={() => {
              setStepError(null);
              setStep(step === "review" ? "statement" : "party");
            }}
            submitLabel="اجرای تطبیق"
            busy={recon.reconcileCommand.busy}
            submitDisabled={!recon.canReconcile || !recon.statementRows.length}
          />
        </Form>
      </Drawer>

      {/* ---------- Run detail ---------- */}
      <Drawer
        title={run ? `تطبیق ${run.party_name} — ${displayDate(run.as_of_date)}` : "جزئیات تطبیق"}
        open={detailOpen}
        onOpenChange={(open) => {
          if (!recon.decideCommand.busy) setDetailOpen(open);
        }}
        className="sm:max-w-4xl"
      >
        {recon.runLoading ? (
          <LoadingState />
        ) : recon.runError ? (
          <ErrorState message={recon.runError} />
        ) : run && summary ? (
          <div className="space-y-6">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <SummaryCard label="مانده طبق دفاتر ما" value={amount(summary.book_balance, unit)} hint={directionLabel(summary.book_direction)} />
              <SummaryCard label="مانده صورتحساب طرف‌حساب" value={amount(summary.statement_balance, unit)} hint={directionLabel(summary.statement_direction)} />
              <SummaryCard label="مغایرت خالص" value={amount(run.discrepancy, unit)} tone={Number(run.discrepancy) === 0 ? "ok" : "warn"} />
              <div className="rounded-xl border border-border/80 bg-surface-subtle p-4">
                <p className="text-xs text-muted">وضعیت</p>
                <div className="mt-2"><StatusBadge status={run.status} /></div>
              </div>
            </div>

            {summary.is_fully_reconciled ? (
              <StatusMessage tone="primary">همه اقلام دو طرف منطبق شدند و قلم بازی باقی نمانده است.</StatusMessage>
            ) : (
              <StatusMessage tone="warning">
                {persian(run.open_book_count)} قلم باز در دفاتر ما، {persian(run.open_statement_count)} قلم باز در صورتحساب طرف‌حساب و{" "}
                {persian(summary.discrepancy_count)} اختلاف مبلغ.
              </StatusMessage>
            )}

            <Tabs
              value={resultTab}
              onChange={setResultTab}
              ariaLabel="اقلام نتیجهٔ تطبیق"
              items={[
                { id: "open_book", label: "باز در دفاتر ما", badge: persian(run.payload.open_in_book.length) },
                { id: "open_statement", label: "باز در صورتحساب", badge: persian(run.payload.open_in_statement.length) },
                { id: "discrepancies", label: "اختلاف مبلغ", badge: persian(run.payload.discrepancy_items.length) },
                { id: "matched", label: "منطبق", badge: persian(run.payload.matched_items.length) },
              ]}
            />

            <div role="tabpanel" id={`panel-${resultTab}`} aria-labelledby={`tab-${resultTab}`}>
              {(resultTab === "open_book" || resultTab === "open_statement") && (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>شماره مدرک</TableHead>
                      <TableHead>تاریخ</TableHead>
                      <TableHead>شرح</TableHead>
                      <TableHead>بدهکار</TableHead>
                      <TableHead>بستانکار</TableHead>
                      <TableHead>توضیح</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {(resultTab === "open_book" ? run.payload.open_in_book : run.payload.open_in_statement).length ? (
                      (resultTab === "open_book" ? run.payload.open_in_book : run.payload.open_in_statement).map((item, idx) => (
                        <TableRow key={`${item.id}-${idx}`}>
                          <TableRowHeader>{item.reference || "—"}</TableRowHeader>
                          <TableCell>{displayDate(item.date)}</TableCell>
                          <TableCell>{item.description || "—"}</TableCell>
                          <TableCell>{amount(item.debit, unit)}</TableCell>
                          <TableCell>{amount(item.credit, unit)}</TableCell>
                          <TableCell className="text-xs text-muted">{item.nature}</TableCell>
                        </TableRow>
                      ))
                    ) : (
                      <TableEmptyCell colSpan={6} title="قلم بازی وجود ندارد" />
                    )}
                  </TableBody>
                </Table>
              )}

              {resultTab === "discrepancies" && (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>شماره مدرک</TableHead>
                      <TableHead>تاریخ</TableHead>
                      <TableHead>مبلغ در دفاتر ما</TableHead>
                      <TableHead>مبلغ در صورتحساب</TableHead>
                      <TableHead>اختلاف</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {run.payload.discrepancy_items.length ? (
                      run.payload.discrepancy_items.map((item, idx) => (
                        <TableRow key={idx}>
                          <TableRowHeader>{item.book_item.reference || "—"}</TableRowHeader>
                          <TableCell>{displayDate(item.book_item.date)}</TableCell>
                          <TableCell>{amount(Number(item.book_item.debit) ? item.book_item.debit : item.book_item.credit, unit)}</TableCell>
                          <TableCell>{amount(Number(item.statement_item.credit) ? item.statement_item.credit : item.statement_item.debit, unit)}</TableCell>
                          <TableCell className="font-semibold text-danger">{amount(item.difference, unit)}</TableCell>
                        </TableRow>
                      ))
                    ) : (
                      <TableEmptyCell colSpan={5} title="اختلاف مبلغی پیدا نشد" />
                    )}
                  </TableBody>
                </Table>
              )}

              {resultTab === "matched" && (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>شماره مدرک</TableHead>
                      <TableHead>تاریخ دفاتر</TableHead>
                      <TableHead>تاریخ صورتحساب</TableHead>
                      <TableHead>مبلغ</TableHead>
                      <TableHead>نوع انطباق</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {run.payload.matched_items.length ? (
                      run.payload.matched_items.map((item, idx) => (
                        <TableRow key={idx}>
                          <TableRowHeader>{item.book_item.reference || item.statement_item.reference || "—"}</TableRowHeader>
                          <TableCell>{displayDate(item.book_item.date)}</TableCell>
                          <TableCell>{displayDate(item.statement_item.date)}</TableCell>
                          <TableCell className="font-semibold">{amount(item.matched_amount, unit)}</TableCell>
                          <TableCell className="text-xs text-muted">{item.label}</TableCell>
                        </TableRow>
                      ))
                    ) : (
                      <TableEmptyCell colSpan={5} title="قلمی منطبق نشده است" />
                    )}
                  </TableBody>
                </Table>
              )}
            </div>

            {isFinalStatus(run.status) ? (
              <StatusMessage tone="primary">
                <span className="inline-flex items-center gap-1"><LockSimpleIcon size={16} aria-hidden /> این تطبیق نهایی شده و دیگر قابل تغییر نیست.</span>
                {run.notes && <span className="block">شرح: {run.notes}</span>}
              </StatusMessage>
            ) : recon.workspace.canWrite ? (
              <Form onSubmit={(event) => void submitDecision(event)} className="rounded-xl border border-border p-4">
                <h3 className="text-sm font-medium">ثبت نتیجهٔ رسیدگی</h3>
                <div className="grid gap-3 sm:grid-cols-3">
                  <Field id="recon-decision-status" label="نتیجه" required>
                    <Select
                      id="recon-decision-status"
                      value={decisionStatus}
                      onValueChange={(value) => setDecisionStatus(value as DecisionStatus)}
                      options={[
                        { value: "reviewed", label: "بررسی‌شده" },
                        { value: "disputed", label: "دارای اختلاف معلق" },
                        { value: "completed", label: "نهایی‌کردن تطبیق" },
                      ]}
                    />
                  </Field>
                  <div className="sm:col-span-2">
                    <Field id="recon-decision-notes" label="شرح توافق یا اختلاف" required={decisionStatus === "completed" && hasDifference(run)}>
                      <Textarea id="recon-decision-notes" rows={2} value={decisionNotes} onChange={(e) => setDecisionNotes(e.target.value)} />
                    </Field>
                  </div>
                </div>
                {decisionStatus === "completed" && (
                  <StatusMessage tone="warning">پس از نهایی‌کردن، این تطبیق قفل می‌شود و قابل تغییر نیست.</StatusMessage>
                )}
                {decisionError && <FormMessage error>{decisionError}</FormMessage>}
                {recon.decideCommand.error && <FormMessage error>{recon.decideCommand.error.message}</FormMessage>}
                <div className="flex justify-end">
                  <Button type="submit" busy={recon.decideCommand.busy}>
                    <ArrowsLeftRightIcon size={18} aria-hidden />
                    ثبت نتیجه
                  </Button>
                </div>
              </Form>
            ) : null}
          </div>
        ) : null}
      </Drawer>
    </>
  );
}

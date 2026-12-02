"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRightIcon, ArrowsLeftRightIcon, PlusIcon } from "@phosphor-icons/react";
import { Button, ButtonLink } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/content-states";
import { EditableRowList } from "@/components/ui/editable-row-list";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { Select } from "@/components/ui/select";
import { WizardActions, WizardStepPanel, WizardStepper } from "@/components/ui/wizard";
import { useTreasuryDocuments } from "@/hooks/use-treasury-documents";
import { useWorkspace } from "@/hooks/workspace";
import { addExactAmounts } from "@/lib/financial-presentation";
import { moduleAllows } from "@/lib/module-access";
import { amount } from "@/lib/utils";
import { CounterpartyQuickDrawer } from "./commercial/counterparty-profile-drawer";
import { NoCompany, PageHeader, Panel } from "./page-parts";
import { createEmptyToolRow, TreasuryToolRowFields } from "./treasury-document-editor";

const steps = [
  { id: "details", label: "اطلاعات پایه سند" },
  { id: "tools", label: "اقلام دریافت و پرداخت" },
] as const;

export function SettlementCreateView() {
  const { user, company, canWrite } = useWorkspace();
  if (!company) return <NoCompany />;
  const canCreate = moduleAllows(company, "treasury", "create", canWrite);
  return (
    <>
      <PageHeader
        title="ثبت دریافت یا پرداخت"
        icon={ArrowsLeftRightIcon}
        action={
          <ButtonLink href="/settlements" variant="secondary">
            <ArrowRightIcon size={18} aria-hidden />
            فهرست دریافت و پرداخت
          </ButtonLink>
        }
      />
      {canCreate ? (
        <SettlementCreateWizard key={`${user?.id}:${company.id}`} />
      ) : (
        <EmptyState title="دسترسی ثبت دریافت یا پرداخت را ندارید." />
      )}
    </>
  );
}

function SettlementCreateWizard() {
  const router = useRouter();
  const active = useRef(false);
  const focusStep = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const [step, setStep] = useState<(typeof steps)[number]["id"]>("details");

  const view = useTreasuryDocuments({
    creationOnly: true,
    onCreated: () => {
      if (active.current) router.replace("/settlements");
    },
  });

  const {
    workspace,
    canCreateParty,
    counterparties,
    cmd,
    createClientError,
    setCreateClientError,
    partyQuickCreateOpen,
    setPartyQuickCreateOpen,
    direction,
    setDirection,
    docDate,
    setDocDate,
    partyId,
    setPartyId,
    description,
    setDescription,
    tools,
    setTools,
    cpOptions,
    taOptions,
    chequebookOptions,
    chequeOptions,
    validateCreateDetails,
    submitCreate,
  } = view;

  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);

  useEffect(() => {
    if (focusStep.current) heading.current?.focus();
    focusStep.current = false;
  }, [step]);

  function changeStep(next: typeof step) {
    cmd.clearError();
    setCreateClientError("");
    focusStep.current = true;
    setStep(next);
  }

  const isDetails = step === "details";
  const toolsTotal = tools.reduce<string | null>(
    (sum, tool) => (tool.amount.trim() ? addExactAmounts(sum, tool.amount.trim()) : sum),
    "0",
  );
  const selectedPartyLabel = cpOptions.find((option) => option.value === partyId)?.label;

  return (
    <>
      <Panel>
        <WizardStepper
          steps={steps}
          currentStep={step}
          ariaLabel="مراحل ثبت دریافت یا پرداخت"
          className="mb-6"
        />
        <Form
          aria-labelledby="settlement-wizard-step"
          fieldErrors={cmd.error?.fields}
          onSubmit={(event) => {
            event.preventDefault();
            if (isDetails) {
              if (validateCreateDetails()) changeStep("tools");
            } else {
              submitCreate();
            }
          }}
        >
          <WizardStepPanel
            stepKey={step}
            heading={isDetails ? steps[0].label : steps[1].label}
            headingId="settlement-wizard-step"
            headingRef={heading}
          >
            {isDetails ? (
              <div className="grid gap-4 sm:grid-cols-2">
                <Field id="tr-dir" label="نوع سند" required>
                  <Select
                    id="tr-dir"
                    value={direction}
                    onValueChange={(v) => setDirection(v as "receipt" | "payment")}
                    options={[
                      { value: "receipt", label: "دریافت" },
                      { value: "payment", label: "پرداخت" },
                    ]}
                  />
                </Field>
                <Field id="tr-date" label="تاریخ" required>
                  <PersianDatePicker id="tr-date" value={docDate} onChange={setDocDate} />
                </Field>
                <div className="space-y-1.5">
                  <Field id="tr-party" label="طرف حساب" required>
                    <Select
                      searchable
                      placeholder="انتخاب طرف حساب"
                      value={partyId}
                      onValueChange={setPartyId}
                      options={cpOptions}
                    />
                  </Field>
                  {canCreateParty && (
                    <Button
                      type="button"
                      variant="ghost"
                      className="h-auto px-0 py-0 text-xs text-primary hover:bg-transparent"
                      onClick={() => setPartyQuickCreateOpen(true)}
                    >
                      <PlusIcon size={14} aria-hidden />
                      ایجاد طرف حساب جدید
                    </Button>
                  )}
                </div>
                <Field id="tr-desc" label="شرح">
                  <Input
                    id="tr-desc"
                    placeholder="توضیحات سند (اختیاری)"
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                  />
                </Field>
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-control bg-canvas px-4 py-3 text-sm">
                  <div className="flex flex-wrap items-center gap-2 text-muted">
                    <span>{direction === "receipt" ? "سند دریافت" : "سند پرداخت"}</span>
                    {selectedPartyLabel && (
                      <>
                        <span aria-hidden>·</span>
                        <span className="text-foreground">{selectedPartyLabel}</span>
                      </>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-muted">جمع اقلام:</span>
                    <span className="font-medium tabular-nums text-primary">
                      {toolsTotal !== null ? `${amount(toolsTotal, workspace.unit)} ${workspace.unit === "IRR" ? "ریال" : "تومان"}` : "—"}
                    </span>
                  </div>
                </div>
                <EditableRowList
                  title="اقلام دریافت و پرداخت"
                  items={tools}
                  getKey={(tool) => tool.key}
                  className="rounded-xl border border-border p-3"
                  onAdd={() =>
                    setTools((prev) => [...prev, createEmptyToolRow("cash")])
                  }
                  canRemove={tools.length > 1}
                  onRemove={(tool) => setTools((prev) => prev.filter((r) => r.key !== tool.key))}
                  renderRow={(tool, idx) => (
                    <TreasuryToolRowFields
                      tool={tool}
                      idx={idx}
                      direction={direction}
                      taOptions={taOptions}
                      chequeOptions={chequeOptions}
                      chequebookOptions={chequebookOptions}
                      onUpdate={(patch) =>
                        setTools((prev) => prev.map((r) => (r.key === tool.key ? { ...r, ...patch } : r)))
                      }
                    />
                  )}
                />
              </>
            )}
          </WizardStepPanel>
          <FormMessage error>{createClientError || cmd.error?.message}</FormMessage>
          {!workspace.periodId && <FormMessage error>دوره مالی را انتخاب کنید.</FormMessage>}
          <WizardActions
            isFirstStep={isDetails}
            isLastStep={!isDetails}
            onPrev={() => changeStep("details")}
            nextLabel="مرحلهٔ بعد"
            submitLabel="ثبت پیش‌نویس سند خزانه"
            busy={cmd.busy}
            submitDisabled={!partyId || !workspace.periodId}
          />
        </Form>
      </Panel>
      <CounterpartyQuickDrawer
        open={partyQuickCreateOpen}
        initialMode="create"
        onOpenChange={setPartyQuickCreateOpen}
        onCreated={(created) => {
          counterparties.refresh();
          setPartyId(created.id);
        }}
      />
    </>
  );
}

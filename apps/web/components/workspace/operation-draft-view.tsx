"use client";
import { useState } from "react";
import { ReceiptIcon } from "@phosphor-icons/react";
import { WizardActions, WizardStepPanel } from "@/components/ui/wizard";
import { Button, ButtonLink } from "@/components/ui/button";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { AmountInput, Textarea } from "@/components/ui/input";
import { CursorPagination } from "@/components/ui/pagination";
import { Select } from "@/components/ui/select";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import {
  ErrorState,
  LoadingState,
} from "@/components/ui/content-states";
import {
  useOperationDrafts,
  operationAmountLabels,
} from "@/hooks/use-operation-drafts";
import { isTreasuryRoleKey } from "@/lib/account-catalogue";
import { useWorkspace } from "@/hooks/workspace";
import { PageHeader, NoCompany } from "./page-parts";
export function OperationDraftView({
  embedded = false,
  onCreated,
  initialKind,
  wizard = false,
  step = "details",
  onNextStep,
  onPrevStep,
}: {
  embedded?: boolean;
  onCreated?: () => void;
  initialKind?: string;
  wizard?: boolean;
  step?: "details" | "lines";
  onNextStep?: () => void;
  onPrevStep?: () => void;
} = {}) {
  const w = useWorkspace();
  return w.company ? (
    <Workspace
      key={`${w.user?.id}:${w.company.id}`}
      embedded={embedded}
      onCreated={onCreated}
      initialKind={initialKind}
      wizard={wizard}
      step={step}
      onNextStep={onNextStep}
      onPrevStep={onPrevStep}
    />
  ) : (
    <NoCompany />
  );
}
function Workspace({
  embedded,
  onCreated,
  initialKind,
  wizard,
  step,
  onNextStep,
  onPrevStep,
}: {
  embedded: boolean;
  onCreated?: () => void;
  initialKind?: string;
  wizard: boolean;
  step: "details" | "lines";
  onNextStep?: () => void;
  onPrevStep?: () => void;
}) {
  const c = useOperationDrafts(onCreated, initialKind);
  const [stepErrors, setStepErrors] = useState<Record<string, string>>({});
  const isDetailsStep = !wizard || step === "details";
  const isLinesStep = !wizard || step === "lines";
  return (
    <>
      {!embedded && (
        <PageHeader
          title="عملیات مالی"
          icon={ReceiptIcon}
        />
      )}
      <div>
        {c.catalogue.loading || c.accounts.loading ? (
          <LoadingState />
        ) : c.catalogue.error || c.accounts.error ? (
          <ErrorState
            message={(c.catalogue.error || c.accounts.error)!.message}
          />
        ) : (
          <div className="space-y-5">
            <Form
              onSubmit={(event) => {
                event.preventDefault();
                if (wizard && isDetailsStep) {
                  const nextErrors: Record<string, string> = {};
                  if (!c.form.date) nextErrors["op-date"] = "این مورد را وارد کنید.";
                  if (c.template?.cheque_event_required && !c.form.cheque_event_id) {
                    nextErrors["op-event"] = "این مورد را وارد کنید.";
                  }
                  setStepErrors(nextErrors);
                  if (Object.keys(nextErrors).length > 0) return;
                  onNextStep?.();
                  return;
                }
                c.save();
              }}
              fieldErrors={{ ...c.command.error?.fields, ...stepErrors }}
            >
              <WizardStepPanel stepKey={wizard ? step : "all"}>
              {isDetailsStep && (
                <>
              <div className="grid gap-4 sm:grid-cols-2">
                {!embedded && (
                  <Field id="op-kind" label="نوع عملیات" required>
                    <Select
                      id="op-kind"
                      value={c.form.kind}
                      onValueChange={c.choose}
                      searchable
                      searchPlaceholder="جستجوی نوع سند..."
                      options={(c.catalogue.data?.items || []).map((item) => ({
                        value: item.kind,
                        label: item.label,
                      }))}
                    />
                  </Field>
                )}
                <Field id="op-date" label="تاریخ" error={stepErrors["op-date"]} required>
                  <PersianDatePicker
                    id="op-date"
                    value={c.form.date}
                    onChange={(date) => {
                      setStepErrors((prev) => ({ ...prev, "op-date": "" }));
                      c.change({ date });
                    }}
                  />
                </Field>
                
                <Field id="op-party" label="طرف حساب" required={c.form.kind !== "transfer"}>
                  <Select
                    id="op-party"
                    searchable
                    placeholder="انتخاب طرف حساب"
                    value={c.form.party_id}
                    options={c.counterpartyOptions}
                    onValueChange={(value) => c.change({ party_id: value })}
                    {...ENTITY_CREATE_PROPS.counterparty}
                  />
                </Field>
              </div>
              <Field id="op-desc" label="شرح عملیات">
                <Textarea
                  id="op-desc"
                  required
                  maxLength={500}
                  value={c.form.description}
                  onChange={(event) =>
                    c.change({ description: event.target.value })
                  }
                />
              </Field>
              {c.template?.cheque_event_required && (
                <div>
                  <Field id="op-event" label="رویداد چک" error={stepErrors["op-event"]} required>
                    <Select
                      id="op-event"
                      value={c.form.cheque_event_id}
                      onValueChange={(id) => {
                        setStepErrors((prev) => ({ ...prev, "op-event": "" }));
                        c.selectEvent(id);
                      }}
                      options={(c.chequeEvents.data?.items || []).map(
                        (event) => ({
                          value: event.id,
                          label: `چک ${event.number} · ${event.date}`,
                        }),
                      )}
                    />
                  </Field>
                  {c.chequeEvents.error && (
                    <ErrorState
                      message={c.chequeEvents.error.message}
                    />
                  )}
                  <CursorPagination {...c.chequeEvents} />
                </div>
              )}
              {c.form.kind === "cheque_endorsed" && (
                <Field id="op-endorsee" label="طرف حساب دریافت‌کننده (خرج چک)" required>
                  <Select
                    id="op-endorsee"
                    searchable
                    placeholder="انتخاب طرف حساب"
                    value={c.form.endorsee_party_id}
                    options={c.counterpartyOptions}
                    onValueChange={(value) =>
                      c.change({ endorsee_party_id: value })
                    }
                    {...ENTITY_CREATE_PROPS.counterparty}
                  />
                </Field>
              )}
                </>
              )}
              {isLinesStep && (
                <>
              <OperationFields c={c} />
              <FormMessage error>{!c.workspace.periodId ? "دوره را از هدر انتخاب کنید." : c.command.error?.message}</FormMessage>
              {c.created && (
                <FormMessage>
                  پیش‌نویس ساخته شد.{" "}
                  {!embedded && (
                    <ButtonLink href="/accounting" variant="secondary">بررسی و تأیید سند</ButtonLink>
                  )}
                </FormMessage>
              )}
                </>
              )}
              {wizard ? (
                <WizardActions
                  isFirstStep={isDetailsStep}
                  isLastStep={isLinesStep}
                  onPrev={() => onPrevStep?.()}
                  submitLabel="ساخت پیش‌نویس"
                  busy={c.command.busy}
                  submitDisabled={!c.workspace.canWrite || !!c.created}
                />
              ) : (
                <Button
                  type="submit"
                  busy={c.command.busy}
                  disabled={!c.workspace.canWrite || !!c.created}
                >
                  ساخت پیش‌نویس
                </Button>
              )}
              </WizardStepPanel>
            </Form>
          </div>
        )}
      </div>
    </>
  );
}
function OperationFields({ c }: { c: ReturnType<typeof useOperationDrafts> }) {
  const hasVat = Number(c.form.amounts.vat_amount || 0) > 0;
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2">
        {c.template?.amounts.map((key) => {
          const isOptional = c.template?.optional_amounts?.includes(key) ?? false;
          return (
            <Field
              key={key}
              id={`op-amount-${key}`}
              label={`${operationAmountLabels[key] || key} (ریال)`}
              required={!isOptional}
            >
              <AmountInput
                id={`op-amount-${key}`}
                required={!isOptional}
                placeholder={isOptional ? "۰" : undefined}
                value={c.form.amounts[key] || ""}
                onValueChange={(value) =>
                  c.change({ amounts: { ...c.form.amounts, [key]: value } })
                }
              />
            </Field>
          );
        })}
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        {c.template?.roles.map((role) => {
          const isTreasury =
            isTreasuryRoleKey(role.key) ||
            role.label.includes("بانک") ||
            role.label.includes("صندوق") ||
            role.label.includes("تنخواه");
          const options = isTreasury
            ? c.treasuryAccountOptions.length > 0
              ? c.treasuryAccountOptions
              : c.accountOptions
            : role.key === "trade_receivable"
              ? c.receivableAccountOptions
              : role.key === "vat_sale_payable"
                ? c.vatSaleAccountOptions
                : role.key === "vat_purchase_receivable"
                  ? c.vatPurchaseAccountOptions
                  : c.accountOptions;
          const fieldLabel =
            c.form.kind === "receipt" && role.key === "bank_a"
              ? "بانک / صندوق مقصد"
              : role.label;
          const isRequired = role.optional ? hasVat : true;
          return (
            <Field
              key={role.key}
              id={`op-account-${role.key}`}
              label={fieldLabel}
              required={isRequired}
            >
              <Select
                id={`op-account-${role.key}`}
                value={c.form.accounts[role.key] || ""}
                searchable
                searchPlaceholder="جستجوی کد یا نام حساب..."
                placeholder={
                  isTreasury && c.treasuryAccountOptions.length === 0
                    ? "حساب بانک، صندوق یا تنخواه یافت نشد"
                    : "انتخاب حساب"
                }
                onValueChange={(value) => c.selectAccount(role.key, value)}
                options={options}
                {...(isTreasury ? ENTITY_CREATE_PROPS.treasuryAccount : ENTITY_CREATE_PROPS.account)}
              />
            </Field>
          );
        })}
      </div>
    </>
  );
}

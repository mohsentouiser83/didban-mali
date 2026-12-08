"use client";
import { useRef, useState } from "react";
import {
  CalendarBlankIcon,
  CoinsIcon,
  HashIcon,
} from "@phosphor-icons/react";
import { useJournalEntryType } from "@/hooks/use-journal-entry-type";
import { JournalTemplateDraftForm } from "./journal-template-draft-form";
import { Button, ButtonLink } from "@/components/ui/button";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import { EditableRowList } from "@/components/ui/editable-row-list";
import { Drawer } from "@/components/ui/drawer";
import { Field, FieldError, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { AmountInput, Input, Textarea } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { Select } from "@/components/ui/select";
import { ErrorState } from "@/components/ui/content-states";
import { WizardActions, WizardStepPanel, WizardStepper } from "@/components/ui/wizard";
import type { useJournalDrafts } from "@/hooks/use-accounting";
import { amount } from "@/lib/utils";

export function JournalDraftForm({
  view,
  showNavigation = true,
}: {
  view: ReturnType<typeof useJournalDrafts>;
  showNavigation?: boolean;
}) {
  const editable =
    !!view.capabilities.data?.can_prepare &&
    (!view.editing || (view.editing.state === "draft" && !view.editing.inventory_origin));
  return (
    <Drawer
      title={view.editing ? (editable ? "مشاهده و ویرایش سند" : "مشاهده سند") : "سند جدید"}
      open={view.editing !== undefined}
      onOpenChange={(open) => {
        if (!open && !view.command.busy) view.close();
      }}
      className="sm:max-w-2xl"
    >
      <JournalDraftFormBody
        view={view}
        active={view.editing !== undefined}
        showNavigation={showNavigation}
        onOperationCreated={() => {
          view.close();
          view.refresh();
        }}
      />
    </Drawer>
  );
}

const wizardSteps = [
  { id: "details", label: "اطلاعات پایه سند" },
  { id: "lines", label: "ردیف‌های سند و ذخیره" },
] as const;

export function JournalDraftFormBody({
  view,
  active = true,
  showNavigation = true,
  wizard = false,
  onOperationCreated,
}: {
  view: ReturnType<typeof useJournalDrafts>;
  active?: boolean;
  showNavigation?: boolean;
  wizard?: boolean;
  onOperationCreated?: () => void;
}) {
  const entry = useJournalEntryType(active);
  const [step, setStep] = useState<(typeof wizardSteps)[number]["id"]>("details");
  const stepHeadingRef = useRef<HTMLHeadingElement>(null);
  const editable =
    !!view.capabilities.data?.can_prepare &&
    (!view.editing || (view.editing.state === "draft" && !view.editing.inventory_origin));
  const unitLabel = "ریال";
  const isWizardMode = wizard && !view.editing && !view.replacement;
  const isDetailsStep = !isWizardMode || step === "details";
  const isLinesStep = !isWizardMode || step === "lines";

  function goToStep(next: (typeof wizardSteps)[number]["id"]) {
    view.command.clearError();
    setStep(next);
    requestAnimationFrame(() => stepHeadingRef.current?.focus());
  }

  return (
    <div className="space-y-5">
      {!view.editing &&
      !view.replacement &&
      (view.requiresAccounts || view.requiresPeriod) ? (
        <div className="space-y-4">
          {view.requiresAccounts && (
            <div className="space-y-3">
              <p>برای ساخت سند، حساب فعال تعریف کنید.</p>
              {showNavigation && view.capabilities.data?.can_manage_accounts && (
                <ButtonLink variant="secondary" href="/settings/accounts">
                  مدیریت کدینگ
                </ButtonLink>
              )}
            </div>
          )}
          {view.requiresPeriod && <p>برای ساخت سند، دوره مالی تعریف کنید.</p>}
        </div>
      ) : (
        <>
          {isWizardMode && (
            <WizardStepper
              steps={wizardSteps}
              currentStep={step}
              ariaLabel="مراحل ثبت سند حسابداری"
            />
          )}
          {!view.editing && !view.replacement && (!isWizardMode || isDetailsStep) && (
            <Field id="journal-entry-type" label="نوع سند" required>
              <Select
                id="journal-entry-type"
                value={entry.kind}
                onValueChange={(next) => {
                  entry.choose(next);
                  setStep("details");
                }}
                options={entry.options}
                searchable
                searchPlaceholder="جستجوی نوع سند..."
              />
              {showNavigation && view.capabilities.data?.can_prepare && (
                <div className="mt-1">
                  <ButtonLink variant="ghost" href="/settings/journal-templates">
                    مدیریت الگوهای سند شرکت
                  </ButtonLink>
                </div>
              )}
              {entry.catalogue.loading && (
                <FormMessage>در حال دریافت الگوهای سند…</FormMessage>
              )}
              {entry.catalogue.error && (
                <ErrorState
                  message={entry.catalogue.error.message}
                />
              )}
            </Field>
          )}
          <div key={entry.kind} className="space-y-5 motion-safe:animate-fade-in">
            {entry.selectedTemplate && !view.editing && !view.replacement ? (
              <JournalTemplateDraftForm
                key={entry.selectedTemplate.id}
                template={entry.selectedTemplate}
                wizard={isWizardMode}
                step={step}
                onNextStep={() => goToStep("lines")}
                onPrevStep={() => goToStep("details")}
                onCreated={() => {
                  onOperationCreated?.();
                }}
              />
            ) : (
              <Form
                aria-labelledby={isWizardMode ? "journal-wizard-step" : undefined}
                fieldErrors={{ ...view.command.error?.fields, ...view.errors }}
                onSubmit={(event) => {
                  event.preventDefault();
                  if (!editable) return;
                  if (isWizardMode && isDetailsStep) {
                    if (view.validateHeader()) goToStep("lines");
                    return;
                  }
                  view.save();
                }}
              >
                <WizardStepPanel
                  stepKey={isWizardMode ? step : "single"}
                  heading={isWizardMode ? (isDetailsStep ? wizardSteps[0].label : wizardSteps[1].label) : undefined}
                  headingId="journal-wizard-step"
                  headingRef={stepHeadingRef}
                  hideHeading={isLinesStep}
                >
                {view.replacement && (
                  <Field
                    id="replacement-reason"
                    label="دلیل اصلاح"
                    error={view.errors["replacement-reason"]}
                  >
                    <Textarea
                      id="replacement-reason"
                      required
                      value={view.replacement.reason}
                      onChange={(event) =>
                        view.setReplacementReason(event.target.value)
                      }
                    />
                  </Field>
                )}
                {isDetailsStep && (
                  <div className="space-y-5">
                    <div className="grid gap-4 sm:grid-cols-3">
                      <Field
                        id="draft-reference-number"
                        label="شماره عطف"
                        icon={HashIcon}
                      >
                        <Input
                          id="draft-reference-number"
                          value={view.value.reference_number || "تخصیص خودکار"}
                          readOnly
                          disabled
                          dir="ltr"
                          className="text-left tabular-nums"
                        />
                      </Field>
                      <Field
                        id="draft-document-number"
                        label="شماره سند"
                        icon={HashIcon}
                        error={view.errors["draft-document-number"]}
                        required
                      >
                        <Input
                          id="draft-document-number"
                          required
                          maxLength={64}
                          value={view.value.document_number}
                          disabled={!editable || view.command.busy}
                          dir="ltr"
                          className="text-left tabular-nums"
                          onChange={(event) =>
                            view.change("document_number", event.target.value)
                          }
                        />
                      </Field>
                      <Field
                        id="draft-date"
                        label="تاریخ سند"
                        icon={CalendarBlankIcon}
                        error={view.errors["draft-date"]}
                        required
                      >
                        <PersianDatePicker
                          id="draft-date"
                          value={view.value.date}
                          onChange={(value) => view.change("date", value)}
                          disabled={!editable || view.command.busy}
                        />
                      </Field>
                    </div>
                    <Field
                      id="draft-description"
                      label="شرح سند"
                      error={view.errors["draft-description"]}
                      required
                    >
                      <Textarea
                        id="draft-description"
                        required
                        maxLength={500}
                        value={view.value.description}
                        disabled={!editable || view.command.busy}
                        onChange={(event) =>
                          view.change("description", event.target.value)
                        }
                      />
                    </Field>
                  </div>
                )}
                {isLinesStep && (
                  <>
                <EditableRowList
                  title="ردیف‌های سند"
                  items={view.value.lines}
                  showCount={false}
                  canAdd={editable}
                  addDisabled={view.command.busy || view.value.lines.length >= 200}
                  onAdd={view.addLine}
                  canRemove={editable}
                  removeDisabled={view.value.lines.length <= 2}
                  onRemove={(_, index) => view.removeLine(index)}
                  rowDisabled={view.command.busy}
                  rowClassName="p-4"
                  headerExtra={
                    showNavigation && view.capabilities.data?.can_manage_accounts ? (
                      <ButtonLink
                        variant="ghost"
                        href="/settings/accounts"
                        className="h-8 px-2 text-xs"
                      >
                        مدیریت کدینگ
                      </ButtonLink>
                    ) : undefined
                  }
                  renderRow={(line, index) => {
                    const selectedAccount = view.accounts?.items?.find((a) => a.id === line.account_id);
                    const acceptsDimension = Boolean(selectedAccount?.accepts_dimension);
                    return (
                    <>
                      <Field
                        id={`line-${index}-account`}
                        label="حساب"
                        error={view.errors[`line-${index}-account`]}
                        required
                      >
                        <Select
                          id={`line-${index}-account`}
                          value={line.account_id}
                          disabled={!editable || view.command.busy}
                          options={[
                            ...view.accountOptions,
                            ...view.legacyAccountOptions.filter((option) => option.value === line.account_id),
                          ]}
                          searchable
                          searchPlaceholder="جستجوی کد یا نام حساب..."
                          {...ENTITY_CREATE_PROPS.account}
                          onValueChange={(id) => {
                            const nextAccount = view.accounts?.items?.find((a) => a.id === id);
                            view.line(index, {
                              account_id: id,
                              ...(!nextAccount?.accepts_dimension ? { dimension_ids: [] } : {}),
                            });
                          }}
                        />
                      </Field>
                      <div className="grid gap-4 sm:grid-cols-2">
                        <Field
                          id={`line-${index}-debit`}
                          label={`بدهکار (${unitLabel})`}
                          icon={CoinsIcon}
                          error={view.errors[`line-${index}-debit`]}
                        >
                          <AmountInput
                            id={`line-${index}-debit`}
                            value={line.debit}
                            disabled={!editable}
                            onValueChange={(debit) => view.line(index, { debit })}
                          />
                        </Field>
                        <Field
                          id={`line-${index}-credit`}
                          label={`بستانکار (${unitLabel})`}
                          icon={CoinsIcon}
                          error={view.errors[`line-${index}-credit`]}
                        >
                          <AmountInput
                            id={`line-${index}-credit`}
                            value={line.credit}
                            disabled={!editable}
                            onValueChange={(credit) =>
                              view.line(index, { credit })
                            }
                          />
                        </Field>
                      </div>
                      <div className="grid gap-4 sm:grid-cols-2">
                        <Field id={`line-${index}-detail`} label="حساب تفصیلی">
                          <Select
                            id={`line-${index}-detail`}
                            value={line.detail_account_id || "none"}
                            disabled={!editable || view.command.busy}
                            options={view.detailAccountOptions}
                            searchable
                            searchPlaceholder="جستجوی کد یا نام حساب تفصیلی..."
                            onValueChange={(id) => view.line(index, {
                              detail_account_id: id === "none" ? null : id,
                            })}
                          />
                        </Field>
                        <Field id={`line-${index}-dimension`} label="مرکز هزینه">
                          <Select
                            id={`line-${index}-dimension`}
                            value={acceptsDimension ? (line.dimension_ids?.[0] || "none") : "none"}
                            disabled={!editable || view.command.busy || !acceptsDimension}
                            options={
                              acceptsDimension
                                ? view.dimensionOptions
                                : [{ value: "none", label: "این حساب مرکزپذیر نیست" }]
                            }
                            searchable
                            searchPlaceholder="جستجوی کد یا نام مرکز هزینه، پروژه یا شعبه..."
                            onValueChange={(id) => view.line(index, {
                              dimension_ids: id === "none" ? [] : [id],
                            })}
                          />
                        </Field>
                      </div>
                    </>
                    );
                  }}
                />
                <div
                  aria-live="polite"
                  className="grid gap-4 rounded-control bg-canvas p-4 sm:grid-cols-3"
                >
                  <p className="text-sm">
                    جمع بدهکار{" "}
                    <span className="mt-1 block font-medium tabular-nums">
                      {amount(view.totals.totalDebit)} {unitLabel}
                    </span>
                  </p>
                  <p className="text-sm">
                    جمع بستانکار{" "}
                    <span className="mt-1 block font-medium tabular-nums">
                      {amount(view.totals.totalCredit)} {unitLabel}
                    </span>
                  </p>
                  <p className="text-sm">
                    اختلاف
                    <span className="mt-1 block font-medium tabular-nums">
                      {amount(view.totals.difference)} {unitLabel}
                    </span>
                  </p>
                </div>
                <FieldError>
                  {view.errors.balance || view.errors.lines}
                </FieldError>
                  </>
                )}
                <FormMessage error>{!view.value.period_id ? "دوره را از هدر انتخاب کنید." : view.command.error?.message}</FormMessage>
                {!view.editing && !view.replacement && !view.hasPostableSubsidiaries && (
                  <FormMessage error>حساب معین قابل ثبت وجود ندارد.</FormMessage>
                )}
                {editable && (
                  isWizardMode ? (
                    <WizardActions
                      isFirstStep={isDetailsStep}
                      isLastStep={!isDetailsStep}
                      onPrev={() => goToStep("details")}
                      busy={view.command.busy}
                      submitDisabled={!view.hasPostableSubsidiaries}
                    />
                  ) : (
                    <Button
                      type="submit"
                      busy={view.command.busy}
                      disabled={!view.editing && !view.replacement && !view.hasPostableSubsidiaries}
                    >
                      ذخیره پیش‌نویس
                    </Button>
                  )
                )}
                </WizardStepPanel>
              </Form>
            )}
          </div>
        </>
      )}
    </div>
  );
}

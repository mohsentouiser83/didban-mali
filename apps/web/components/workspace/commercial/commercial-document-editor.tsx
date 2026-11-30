"use client";

import { useEffect, useRef, useState } from "react";
import { Drawer } from "@/components/ui/drawer";
import { FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { WizardActions, WizardStepPanel, WizardStepper } from "@/components/ui/wizard";
import type { useCommercialDocuments } from "@/hooks/use-commercial-documents";
import { amount } from "@/lib/utils";
import { CommercialDocumentDetails } from "./commercial-document-details";
import { CommercialDocumentPayment } from "./commercial-document-payment";

const steps = [
  { id: "details", label: "اطلاعات فاکتور" },
  { id: "payment", label: "شرایط پرداخت" },
] as const;

export function CommercialDocumentEditor({ view }: { view: ReturnType<typeof useCommercialDocuments> }) {
  const { cmd, createOpen, setCreateOpen } = view;

  return (
    <Drawer
      open={createOpen}
      onOpenChange={(open) => {
        if (!open && !cmd.busy) {
          cmd.clearError();
          setCreateOpen(false);
        }
      }}
      title="ثبت فاکتور خرید چندردیفی"
      className="sm:max-w-3xl"
    >
      {createOpen && <PurchaseInvoiceWizardBody view={view} />}
    </Drawer>
  );
}

function PurchaseInvoiceWizardBody({ view }: { view: ReturnType<typeof useCommercialDocuments> }) {
  const { accounts, workspace, cmd, clientErrors, totals, handleCreateDoc, validateCreateDetails } = view;
  const [step, setStep] = useState<(typeof steps)[number]["id"]>("details");
  const headingRef = useRef<HTMLHeadingElement>(null);
  const focusStep = useRef(false);
  const details = step === "details";
  const detailsLoading = view.counterparties.loading || (totals.hasGoods && view.inventory.loading);
  const accountErrors = Object.entries(clientErrors).filter(([key]) => key.endsWith("_account_id"));

  useEffect(() => {
    if (focusStep.current) headingRef.current?.focus();
    focusStep.current = false;
  }, [step]);

  function changeStep(next: typeof step) {
    cmd.clearError();
    focusStep.current = true;
    setStep(next);
  }

  return (
      <div className="space-y-5">
        <WizardStepper
          steps={steps}
          currentStep={step}
          ariaLabel="مراحل ثبت فاکتور خرید"
        />
        <Form
          aria-labelledby="purchase-invoice-step"
          onSubmit={(event) => {
            event.preventDefault();
            if (details) {
              if (validateCreateDetails()) changeStep("payment");
            } else {
              handleCreateDoc(undefined, () => changeStep("details"));
            }
          }}
          fieldErrors={{ ...cmd.error?.fields, ...clientErrors }}
        >
          <WizardStepPanel
            stepKey={step}
            heading={details ? steps[0].label : steps[1].label}
            headingId="purchase-invoice-step"
            headingRef={headingRef}
          >
            {details ? (
              <CommercialDocumentDetails view={view} />
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-control bg-canvas px-4 py-3 text-sm">
                  <span>مبلغ قابل پرداخت فاکتور</span>
                  <span className="font-medium tabular-nums text-primary">
                    {totals.payableTotal !== null ? `${amount(totals.payableTotal.toString())} ریال` : "—"}
                  </span>
                </div>
                <CommercialDocumentPayment view={view} />
                {accountErrors.length > 0 && (
                  <ul id="cd-account-errors" tabIndex={-1} className="space-y-1">
                    {accountErrors.map(([field, message]) => (
                      <li key={field}><FormMessage error>{message}</FormMessage></li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </WizardStepPanel>
          <FormMessage error>{cmd.error?.message}</FormMessage>
          {!workspace.periodId && <FormMessage error>دوره مالی را انتخاب کنید.</FormMessage>}
          <WizardActions
            isFirstStep={details}
            isLastStep={!details}
            onPrev={() => changeStep("details")}
            submitLabel="ساخت پیش‌نویس فاکتور تجاری"
            busy={cmd.busy}
            nextDisabled={detailsLoading}
            submitDisabled={accounts.loading || Boolean(accounts.error) || !workspace.periodId}
          />
        </Form>
      </div>
  );
}

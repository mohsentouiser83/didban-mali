"use client";

import { ReceiptIcon } from "@phosphor-icons/react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ButtonLink } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/content-states";
import { FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { WizardActions, WizardStepPanel, WizardStepper } from "@/components/ui/wizard";
import { useCommercialDocuments } from "@/hooks/use-commercial-documents";
import { useWorkspace } from "@/hooks/workspace";
import { moduleAllows } from "@/lib/module-access";
import { amount } from "@/lib/utils";
import { NoCompany, PageHeader, Panel } from "../page-parts";
import { CommercialDocumentDetails } from "./commercial-document-details";
import { CommercialDocumentPayment } from "./commercial-document-payment";
import { CounterpartyProfileDrawer, CounterpartyQuickDrawer } from "./counterparty-profile-drawer";

const steps = [
  { id: "details", label: "اطلاعات فاکتور" },
  { id: "payment", label: "شرایط پرداخت" },
] as const;

export function SalesInvoiceCreateView() {
  return <CommercialInvoiceCreateView direction="sale" />;
}

export function PurchaseInvoiceCreateView() {
  return <CommercialInvoiceCreateView direction="purchase" />;
}

function CommercialInvoiceCreateView({ direction }: { direction: "sale" | "purchase" }) {
  const { user, company, canWrite } = useWorkspace();
  if (!company) return <NoCompany />;
  const isSale = direction === "sale";
  const listHref = isSale ? "/receivables" : "/payables";
  const canCreate = moduleAllows(company, "commercial", "create", canWrite);
  return (
    <>
      <PageHeader
        title={isSale ? "فاکتور فروش جدید" : "فاکتور خرید جدید"}
        icon={ReceiptIcon}
        action={
          <ButtonLink href={listHref} variant="secondary">
            {isSale ? "فهرست فاکتورهای فروش" : "فهرست فاکتورهای خرید"}
          </ButtonLink>
        }
      />
      {canCreate ? (
        <CommercialInvoiceWizard key={JSON.stringify([direction, user?.id, company.id])} direction={direction} />
      ) : (
        <EmptyState title={isSale ? "دسترسی ایجاد فاکتور فروش را ندارید." : "دسترسی ایجاد فاکتور خرید را ندارید."} />
      )}
    </>
  );
}

function CommercialInvoiceWizard({ direction }: { direction: "sale" | "purchase" }) {
  const isSale = direction === "sale";
  const listHref = isSale ? "/receivables" : "/payables";
  const view = useCommercialDocuments({ direction, creationOnly: true });
  const router = useRouter();
  const [step, setStep] = useState<(typeof steps)[number]["id"]>("details");
  const heading = useRef<HTMLHeadingElement>(null);
  const active = useRef(false);
  const focusStep = useRef(false);
  const { cmd, clientErrors, workspace, totals } = view;
  const details = step === "details";
  const detailsLoading = view.counterparties.loading || (totals.hasGoods && view.inventory.loading);
  const hiddenAccountSlots = new Set([
    "revenue_account_id",
    "cost_account_id",
    "service_revenue_account_id",
    "counterparty_account_id",
  ]);
  const accountErrors = isSale
    ? Object.entries(clientErrors).filter(([key]) => hiddenAccountSlots.has(key))
    : [];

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
    focusStep.current = true;
    setStep(next);
  }

  return (
    <>
      <Panel>
        <WizardStepper
          steps={steps}
          currentStep={step}
          ariaLabel={isSale ? "مراحل ثبت فاکتور فروش" : "مراحل ثبت فاکتور خرید"}
          className="mb-6"
        />
        <Form
          aria-labelledby="commercial-invoice-step"
          fieldErrors={{ ...cmd.error?.fields, ...clientErrors }}
          onSubmit={(event) => {
            event.preventDefault();
            if (details) {
              if (view.validateCreateDetails()) changeStep("payment");
            } else {
              view.handleCreateDoc(
                () => { if (active.current) router.replace(listHref); },
                () => changeStep("details"),
              );
            }
          }}
        >
          <WizardStepPanel
            stepKey={step}
            heading={details ? steps[0].label : steps[1].label}
            headingId="commercial-invoice-step"
            headingRef={heading}
          >
            {details ? <CommercialDocumentDetails view={view} /> : (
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
            busy={cmd.busy}
            nextDisabled={detailsLoading}
            submitDisabled={view.accounts.loading || Boolean(view.accounts.error) || !workspace.periodId}
          />
        </Form>
      </Panel>
      <CounterpartyQuickDrawer
        open={view.partyQuickCreateOpen}
        initialMode="create"
        onOpenChange={view.setPartyQuickCreateOpen}
        onCreated={(party) => {
          view.counterparties.refresh();
          view.setPartyId(party.id);
          view.clearClientError("party_id");
        }}
      />
      {view.viewingParty && (
        <CounterpartyProfileDrawer
          showNavigation={false}
          party={view.viewingParty}
          onClose={() => view.setViewingParty(null)}
        />
      )}
    </>
  );
}

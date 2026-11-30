"use client";

import { useRouter } from "next/navigation";
import { ArrowRightIcon, FilesIcon } from "@phosphor-icons/react";
import { ButtonLink } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/content-states";
import { useProformas } from "@/hooks/use-commercial";
import { useWorkspace } from "@/hooks/workspace";
import { NoCompany, PageHeader, Panel } from "../page-parts";
import { ProformaFormBody } from "./proforma-editor";

export function ProformaCreateView() {
  const { user, company } = useWorkspace();
  if (!company) return <NoCompany />;
  return <ProformaCreateWorkspace key={`${user?.id}:${company.id}`} />;
}

function ProformaCreateWorkspace() {
  const router = useRouter();
  const view = useProformas({
    creationOnly: true,
    onSaved: () => router.replace("/commercial/proformas"),
  });

  return (
    <>
      <PageHeader
        title="پیش‌فاکتور جدید"
        icon={FilesIcon}
        action={
          <ButtonLink href="/commercial/proformas" variant="secondary">
            <ArrowRightIcon size={18} aria-hidden />
            فهرست پیش‌فاکتورها
          </ButtonLink>
        }
      />
      <Panel>
        {view.capabilities.loading ? (
          <LoadingState label="در حال آماده‌سازی فرم پیش‌فاکتور" />
        ) : view.capabilities.error ? (
          <ErrorState message={view.capabilities.error.message} />
        ) : !view.canPrepare ? (
          <EmptyState title="دسترسی ایجاد پیش‌فاکتور را ندارید." />
        ) : (
          <ProformaFormBody
            busy={view.command.busy}
            error={view.command.error?.message}
            partyQuery={view.partyQuery}
            partyOptions={view.partyOptions}
            partyError={view.partyError}
            itemOptions={view.itemOptions}
            discountTemplates={view.discountTemplates}
            additionTemplates={view.additionTemplates}
            isServiceMode={view.isServiceMode}
            canManageParties={view.canManageAccounts}
            onPartyCreated={() => view.refreshParties()}
            onPartySearch={view.setPartyQuery}
            onSave={view.save}
          />
        )}
      </Panel>
    </>
  );
}

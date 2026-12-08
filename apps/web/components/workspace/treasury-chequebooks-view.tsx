"use client";

import { ReceiptIcon } from "@phosphor-icons/react";
import { ErrorState, LoadingState, StatusMessage } from "@/components/ui/content-states";
import { useTreasuryAccounts } from "@/hooks/use-treasury-account-management";
import { useWorkspace } from "@/hooks/workspace";
import { NoCompany, PageHeader } from "./page-parts";
import { TreasuryChequebooksPanel } from "./treasury-chequebooks-panel";

export function TreasuryChequebooksView() {
  const workspace = useWorkspace();
  return workspace.company ? <TreasuryChequebooksWorkspace key={workspace.company.id} /> : <NoCompany />;
}

function TreasuryChequebooksWorkspace() {
  const treasury = useTreasuryAccounts();
  const { capabilities, canView, resource } = treasury;

  return (
    <>
      <PageHeader title="دسته‌چک‌های بانکی" icon={ReceiptIcon} />
      {capabilities.loading || resource.loading ? (
        <LoadingState label="در حال دریافت دسته‌چک‌ها" variant="table" />
      ) : capabilities.error ? (
        <ErrorState message={capabilities.error.message} />
      ) : !canView ? (
        <StatusMessage>دسترسی مشاهدهٔ دسته‌چک‌ها ندارید.</StatusMessage>
      ) : resource.error ? (
        <ErrorState message={resource.error.message} />
      ) : (
        <TreasuryChequebooksPanel treasury={treasury} showTreasuryLinkWhenNoBank />
      )}
    </>
  );
}

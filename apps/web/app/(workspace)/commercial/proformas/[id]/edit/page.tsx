"use client";

import { useParams, useRouter } from "next/navigation";
import { ArrowRightIcon, FilesIcon } from "@phosphor-icons/react";
import { ButtonLink } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/content-states";
import { ProformaFormBody } from "@/components/workspace/commercial/proforma-editor";
import { NoCompany, PageHeader, Panel } from "@/components/workspace/page-parts";
import { useCommand } from "@/hooks/use-command";
import { useProformas } from "@/hooks/use-commercial";
import { useResource } from "@/hooks/use-resource";
import { useWorkspace } from "@/hooks/workspace";
import type { Proforma, ProformaForm } from "@/lib/commercial";

export default function Page() {
  const { id } = useParams<{ id: string }>();
  const { user, company } = useWorkspace();
  if (!company) return <NoCompany />;
  return <ProformaEditWorkspace key={`${user?.id}:${company.id}:${id}`} id={id} />;
}

function ProformaEditWorkspace({ id }: { id: string }) {
  const router = useRouter();
  const workspace = useWorkspace();
  const command = useCommand();
  const item = useResource<Proforma>(workspace.companyPath(`commercial/proformas/${id}`));
  const view = useProformas({
    creationOnly: true,
    onSaved: () => router.replace("/commercial/proformas"),
  });

  function saveEdit(form: ProformaForm) {
    if (!item.data) return;
    void command.run(
      workspace.companyPath(`commercial/proformas/${item.data.id}`),
      {
        method: "PATCH",
        version: item.data.version,
        body: {
          ...form,
          party_id: form.party_id.trim(),
          expiry_date: form.expiry_date || null,
          terms: form.terms.trim() || null,
          invoice_discount: form.invoice_discount || "0",
          additions: (form.additions ?? [])
            .filter((a) => a.title.trim())
            .map((a) => ({
              template_id: a.template_id || null,
              title: a.title.trim(),
              calc_type: a.calc_type,
              rate_pct: a.calc_type === "percent" ? a.rate_pct || "0" : "0",
              amount: a.calc_type === "fixed" ? a.amount || "0" : "0",
              account_id: a.account_id || null,
            })),
          lines: form.lines.map((line) => ({
            item_id: view.isServiceMode ? null : line.item_id || null,
            line_kind: view.isServiceMode ? "service" : line.item_id ? "goods" : "service",
            description: line.description.trim(),
            quantity: Number(line.quantity),
            unit_price: line.unit_price,
            discount: line.discount || "0",
          })),
        },
      },
      () => router.replace("/commercial/proformas"),
      "پیش‌فاکتور ویرایش شد.",
    );
  }

  return (
    <>
      <PageHeader
        title={item.data ? `ویرایش پیش‌فاکتور ${item.data.number}` : "ویرایش پیش‌فاکتور"}
        icon={FilesIcon}
        action={
          <ButtonLink href="/commercial/proformas" variant="secondary">
            <ArrowRightIcon size={18} aria-hidden />
            فهرست پیش‌فاکتورها
          </ButtonLink>
        }
      />
      <Panel>
        {item.loading || view.capabilities.loading ? (
          <LoadingState label="در حال دریافت اطلاعات پیش‌فاکتور" />
        ) : item.error || view.capabilities.error ? (
          <ErrorState message={(item.error ?? view.capabilities.error)?.message ?? "خطا"} />
        ) : !view.canPrepare || !item.data ? (
          <EmptyState title="پیش‌فاکتور یا دسترسی ویرایش یافت نشد." />
        ) : (
          <ProformaFormBody
            row={item.data}
            busy={command.busy}
            error={command.error?.message}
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
            onSave={saveEdit}
          />
        )}
      </Panel>
    </>
  );
}

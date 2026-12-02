"use client";

import { useParams, useRouter } from "next/navigation";
import { ArrowRightIcon, UsersIcon } from "@phosphor-icons/react";
import { ButtonLink } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/content-states";
import { CounterpartyFormBody } from "@/components/workspace/commercial/counterparty-editor";
import { NoCompany, PageHeader, Panel } from "@/components/workspace/page-parts";
import { useCommand } from "@/hooks/use-command";
import { useResource } from "@/hooks/use-resource";
import { useWorkspace } from "@/hooks/workspace";
import {
  normalizeCounterpartyPayload,
  type Counterparty,
  type CounterpartyForm,
} from "@/lib/commercial";

export default function Page() {
  const { id } = useParams<{ id: string }>();
  const { user, company } = useWorkspace();
  if (!company) return <NoCompany />;
  return <CounterpartyEditWorkspace key={`${user?.id}:${company.id}:${id}`} id={id} />;
}

function CounterpartyEditWorkspace({ id }: { id: string }) {
  const router = useRouter();
  const workspace = useWorkspace();
  const command = useCommand();
  const item = useResource<Counterparty>(
    workspace.companyPath(`commercial/counterparties/${id}`),
  );

  function save(form: CounterpartyForm) {
    if (!item.data) return;
    void command.run(
      workspace.companyPath(`commercial/counterparties/${item.data.id}`),
      {
        method: "PATCH",
        version: item.data.version,
        body: normalizeCounterpartyPayload(form, item.data),
      },
      () => router.replace("/commercial/counterparties"),
      "طرف‌حساب ویرایش شد.",
    );
  }

  return (
    <>
      <PageHeader
        title={item.data ? `ویرایش ${item.data.name}` : "ویرایش طرف‌حساب"}
        icon={UsersIcon}
        action={
          <ButtonLink href="/commercial/counterparties" variant="secondary">
            <ArrowRightIcon size={18} aria-hidden />
            فهرست طرف‌حساب‌ها
          </ButtonLink>
        }
      />
      <Panel>
        {item.loading ? (
          <LoadingState label="در حال دریافت اطلاعات طرف‌حساب" />
        ) : item.error ? (
          <ErrorState message={item.error.message} />
        ) : !item.data ? (
          <EmptyState title="طرف‌حساب یافت نشد." />
        ) : (
          <CounterpartyFormBody
            row={item.data}
            readOnly={false}
            busy={command.busy}
            error={command.error?.message}
            onSave={save}
          />
        )}
      </Panel>
    </>
  );
}

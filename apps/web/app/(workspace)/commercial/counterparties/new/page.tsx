"use client";

import { useRouter } from "next/navigation";
import { ArrowRightIcon, UsersIcon } from "@phosphor-icons/react";
import { ButtonLink } from "@/components/ui/button";
import { CounterpartyFormBody } from "@/components/workspace/commercial/counterparty-editor";
import { NoCompany, PageHeader, Panel } from "@/components/workspace/page-parts";
import { useCommand } from "@/hooks/use-command";
import { useWorkspace } from "@/hooks/workspace";
import { normalizeCounterpartyPayload, type CounterpartyForm } from "@/lib/commercial";

export default function Page() {
  const router = useRouter();
  const workspace = useWorkspace();
  const command = useCommand();
  if (!workspace.company) return <NoCompany />;

  function save(form: CounterpartyForm) {
    void command.run(
      workspace.companyPath("commercial/counterparties"),
      { body: normalizeCounterpartyPayload(form) },
      () => router.replace("/commercial/counterparties"),
      "طرف‌حساب ثبت شد.",
    );
  }

  return (
    <>
      <PageHeader
        title="طرف‌حساب جدید"
        icon={UsersIcon}
        action={
          <ButtonLink href="/commercial/counterparties" variant="secondary">
            <ArrowRightIcon size={18} aria-hidden />
            فهرست طرف‌حساب‌ها
          </ButtonLink>
        }
      />
      <Panel>
        <CounterpartyFormBody
          readOnly={false}
          busy={command.busy}
          error={command.error?.message}
          onSave={save}
        />
      </Panel>
    </>
  );
}

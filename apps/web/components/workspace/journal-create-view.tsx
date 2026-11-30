"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { ArrowRightIcon, BooksIcon } from "@phosphor-icons/react";
import { ButtonLink } from "@/components/ui/button";
import { ErrorState, LoadingState } from "@/components/ui/content-states";
import { useJournalDrafts } from "@/hooks/use-accounting";
import { useWorkspace } from "@/hooks/workspace";
import { JournalDraftFormBody } from "./journal-draft-form";
import { NoCompany, PageHeader, Panel } from "./page-parts";

export function JournalCreateView() {
  const workspace = useWorkspace();
  if (!workspace.company) return <NoCompany />;
  return <JournalCreateWorkspace key={`${workspace.user?.id}:${workspace.company.id}`} />;
}

function JournalCreateWorkspace() {
  const router = useRouter();
  const view = useJournalDrafts(false, () => {
    router.push("/accounting");
  });
  const loadNextNumbers = view.loadNextNumbers;

  useEffect(() => {
    loadNextNumbers();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <>
      <PageHeader
        title="سند حسابداری جدید"
        icon={BooksIcon}
        action={
          <ButtonLink href="/accounting" variant="secondary">
            <ArrowRightIcon size={18} aria-hidden />
            بازگشت به لیست اسناد
          </ButtonLink>
        }
      />
      <Panel>
        {view.capabilities.loading || view.accounts.loading ? (
          <LoadingState label="در حال آماده‌سازی فرم سند" />
        ) : view.capabilities.error || view.accounts.error ? (
          <ErrorState message={(view.capabilities.error || view.accounts.error)!.message} />
        ) : (
          <JournalDraftFormBody
            view={view}
            active
            showNavigation
            wizard
            onOperationCreated={() => router.push("/accounting")}
          />
        )}
      </Panel>
    </>
  );
}

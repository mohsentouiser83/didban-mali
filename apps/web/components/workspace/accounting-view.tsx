"use client";
import { TableRowAction, TableRowActions } from "@/components/ui/table-row-actions";
import { BooksIcon, PlusIcon } from "@phosphor-icons/react";
import { Checkbox } from "@/components/ui/checkbox";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/input";
import { Field } from "@/components/ui/field";
import { FormMessage } from "@/components/ui/field";
import { useJournalDetails } from "@/hooks/use-journal-details";
import { JournalDetailsDrawer } from "./journal-details-drawer";
import { usePosting } from "@/hooks/use-posting";
import { useMergeDrafts } from "@/hooks/use-merge-drafts";
import { PostingReviewDialog } from "./posting-review-dialog";
import { MergeDraftsDialog } from "./merge-drafts-dialog";
import { Badge } from "@/components/ui/badge";
import { Button, ButtonLink } from "@/components/ui/button";
import { ErrorState, LoadingState } from "@/components/ui/content-states";
import { ColumnFilteredTable, type ListColumn } from "@/components/ui/column-filtered-table";
import {
  TableCell,
  TableRow,
  TableRowHeader,
} from "@/components/ui/table";
import { useJournalDrafts } from "@/hooks/use-accounting";
import { useWorkspace } from "@/hooks/workspace";
import { amount, displayDate, persian } from "@/lib/utils";
import { JournalDraftForm } from "./journal-draft-form";
import { NoCompany, PageHeader, Panel } from "./page-parts";

const draftKind: Record<string, string> = {
  manual: "دستی",
  reversal: "برگشت",
  replacement: "جایگزین",
  purchase_goods: "خرید کالا",
  sale_goods: "فروش کالا",
  treasury_receipt: "دریافت خزانه",
  treasury_payment: "پرداخت خزانه",
};

export function AccountingView({ reviewDraftId }: { reviewDraftId?: string } = {}) {
  const workspace = useWorkspace();
  if (!workspace.company) return <NoCompany />;
  return (
    <JournalWorkspace key={`${workspace.user?.id}:${workspace.company.id}`} reviewDraftId={reviewDraftId} />
  );
}

function JournalWorkspace({ reviewDraftId }: { reviewDraftId?: string }) {
  const view = useJournalDrafts();
  const posting = usePosting(view.refresh);
  const merge = useMergeDrafts(() => {
    posting.clearSelected();
    view.refresh();
  });
  const details = useJournalDetails(view.refresh);
  const canPost = !!view.capabilities.data?.can_post && view.capabilities.data.posting_available;
  const canSelect = canPost || view.canPrepare;
  const selectedDrafts = view.rows.filter((draft) => posting.selected.includes(draft.id));

  type Row = (typeof view.rows)[number];
  const statusLabel = (draft: Row) => draft.state === "posted" ? "ثبت‌شده"
    : draft.state === "discarded" ? "کنارگذاشته‌شده" : "پیش‌نویس";
  const kindLabel = (draft: Row) =>
    draft.source_label || draftKind[draft.operation_kind || "manual"] || "سند سیستمی";
  const columns: ListColumn<Row>[] = [
    ...(canSelect ? [{ label: "انتخاب" }] : []),
    { label: "شماره عطف", value: (draft) => draft.reference_number || "—" },
    { label: "شماره سند", value: (draft) => draft.document_number || draft.reference || "—" },
    { label: "شرح سند", value: (draft) => draft.description },
    { label: "نوع سند", value: kindLabel },
    { label: "تاریخ", value: (draft) => displayDate(draft.date) },
    { label: "بدهکار (ریال)", numeric: true, value: (draft) => amount(draft.totals.totalDebit) },
    { label: "وضعیت", value: statusLabel },
    { label: "عملیات", srOnly: true },
  ];

  return (
    <>
      <PageHeader
        title="اسناد حسابداری"
        icon={BooksIcon}
        action={
          view.canPrepare ? (
            <ButtonLink href="/accounting/new">
              <PlusIcon size={18} aria-hidden />
              سند جدید
            </ButtonLink>
          ) : undefined
        }
      />

      <Panel>
        {(reviewDraftId && canPost || canSelect && posting.selected.length > 0) && (
          <div className="mb-4 flex flex-wrap gap-2">
            {reviewDraftId && canPost && (
              <Button variant="secondary" busy={posting.loading} onClick={() => void posting.review([reviewDraftId])}>
                بررسی پیش‌نویس
              </Button>
            )}
            {canPost && posting.selected.length > 0 && (
              <Button
                disabled={!posting.selected.length}
                busy={posting.loading}
                onClick={() => void posting.review(posting.selected)}
              >
                بررسی و ثبت منتخب‌ها ({persian(posting.selected.length)})
              </Button>
            )}
            {view.canPrepare && selectedDrafts.length >= 2 && (
              <Button
                variant="secondary"
                disabled={posting.loading}
                onClick={() => merge.openDialog(selectedDrafts)}
              >
                ادغام اسناد منتخب ({persian(selectedDrafts.length)})
              </Button>
            )}
          </div>
        )}

        <FormMessage error>{posting.error?.message}</FormMessage>

        {view.loading ? (
          <LoadingState label="در حال دریافت اسناد" variant="table" />
        ) : view.error ? (
          <ErrorState message={view.error.message} />
        ) : (
          <ColumnFilteredTable
            label="فهرست اسناد"
            columns={columns}
            rows={view.rows}
            emptyTitle="هنوز سندی ثبت نشده است"
            importTarget="journal_drafts"
            onImport={view.canPrepare ? view.importFromExcel : undefined}
            renderRow={(draft) => (
              <TableRow key={draft.id}>
                {canSelect && (
                  <TableCell>
                    {draft.state === "draft" && (
                      <Checkbox
                        hideLabel
                        label={`انتخاب ${draft.description}`}
                        checked={posting.selected.includes(draft.id)}
                        onCheckedChange={(checked) =>
                          posting.toggle(draft.id, checked)
                        }
                      />
                    )}
                  </TableCell>
                )}
                <TableCell><bdi>{draft.reference_number || "—"}</bdi></TableCell>
                <TableCell><bdi>{draft.document_number || draft.reference || "—"}</bdi></TableCell>
                <TableRowHeader>
                  <span className="block max-w-sm break-words font-medium text-foreground">
                    {draft.description}
                  </span>
                </TableRowHeader>
                <TableCell>{kindLabel(draft)}</TableCell>
                <TableCell className="whitespace-nowrap">
                  {displayDate(draft.date)}
                </TableCell>
                <TableCell numeric className="whitespace-nowrap">
                  {amount(draft.totals.totalDebit)}
                </TableCell>
                <TableCell>
                  <Badge
                    tone={
                      draft.state === "posted" ? "success" : "warning"
                    }
                  >
                    {statusLabel(draft)}
                  </Badge>
                </TableCell>
                <TableCell>
                  <TableRowActions label={`عملیات ${draft.description}`}>
                    <TableRowAction
                      kind={view.canPrepare && draft.state === "draft" && !draft.inventory_origin ? "edit" : "view"}
                      onClick={() => draft.state === "posted" ? details.open(draft) : view.open(draft)}
                    >
                      {view.canPrepare && draft.state === "draft" && !draft.inventory_origin ? "ویرایش" : "مشاهده"}
                    </TableRowAction>
                    {draft.state === "draft" &&
                      view.capabilities.data?.can_post &&
                      view.capabilities.data.posting_available && (
                        <TableRowAction
                          kind="approve"
                          disabled={posting.loading}
                          onClick={() => void posting.review([draft.id])}
                        >
                          ثبت نهایی
                        </TableRowAction>
                      )}
                    {view.canPrepare && draft.state === "draft" && (
                      <TableRowAction
                        kind="delete"
                        danger
                        onClick={() => view.openDiscard(draft)}
                      >
                        حذف پیش‌نویس
                      </TableRowAction>
                    )}
                  </TableRowActions>
                </TableCell>
              </TableRow>
            )}
          />
        )}
      </Panel>

      <JournalDraftForm
        key={view.editing === undefined ? "closed" : view.editing?.id ?? "new"}
        view={view}
        showNavigation={false}
      />
      <PostingReviewDialog view={posting} />
      <MergeDraftsDialog merge={merge} drafts={selectedDrafts} />
      <JournalDetailsDrawer view={details} drafts={view} />
      <ConfirmDialog
        title="حذف پیش‌نویس سند"
        open={!!view.discarding}
        onOpenChange={(open) => {
          if (!open) view.closeDiscard();
        }}
        busy={view.command.busy}
        onConfirm={view.discard}
      >
        <Field id="discard-reason" label="دلیل حذف">
          <Textarea
            id="discard-reason"
            required
            value={view.discardReason}
            onChange={(event) => view.setDiscardReason(event.target.value)}
          />
        </Field>
        <FormMessage error>{view.command.error?.message}</FormMessage>
      </ConfirmDialog>
    </>
  );
}

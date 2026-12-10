"use client";

import { useState } from "react";
import { PencilSimpleIcon, PlusIcon, PowerIcon, ReceiptIcon } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button, ButtonLink } from "@/components/ui/button";
import { ErrorState, LoadingState, StatusMessage } from "@/components/ui/content-states";
import { ConfirmDialog } from "@/components/ui/dialog";
import { FormMessage } from "@/components/ui/field";
import {
  Table,
  TableBody,
  TableCell,
  TableEmptyCell,
  TableHead,
  TableHeader,
  TableRow,
  TableRowHeader,
} from "@/components/ui/table";
import { TableRowAction, TableRowActions } from "@/components/ui/table-row-actions";
import { useTreasuryAccounts } from "@/hooks/use-treasury-account-management";
import type { TreasuryChequebookItem } from "@/lib/treasury-documents";
import { persian } from "@/lib/utils";
import { PageHeader, Panel } from "./page-parts";
import { TreasuryChequebookDrawer } from "./treasury-chequebook-drawer";

export function TreasuryChequebooksWorkspace() {
  const {
    capabilities,
    canView,
    canCreate,
    canEdit,
    resource,
    chequebooks,
    togglingChequebook,
    setTogglingChequebook,
    toggleChequebookCommand,
    confirmToggleChequebookActive,
  } = useTreasuryAccounts();

  const [chequebookDrawer, setChequebookDrawer] = useState<{
    chequebook: TreasuryChequebookItem | null;
    initialBankId: string;
  } | null>(null);

  const items = resource.data?.items ?? [];
  const chequebookItems = chequebooks.data?.items ?? [];
  const editingChequebookBank = chequebookDrawer?.chequebook?.treasury_account_id;
  const bankOptions = items
    .filter((item) => item.kind === "bank" && (
      (item.active && item.account_active !== false) || item.id === editingChequebookBank
    ))
    .map((item) => ({ value: item.id, label: item.name }));

  return (
    <>
      <PageHeader
        title="دسته‌چک‌های بانکی"
        icon={ReceiptIcon}
        action={canCreate && canView && !capabilities.loading && !capabilities.error &&
          !resource.loading && !resource.error && (
          bankOptions.length > 0 ? (
            <Button
              onClick={() => setChequebookDrawer({ chequebook: null, initialBankId: bankOptions[0].value })}
            >
              <PlusIcon size={16} aria-hidden />
              تعریف دسته‌چک
            </Button>
          ) : (
            <ButtonLink variant="secondary" href="/settings/treasury">
              تعریف حساب بانکی
            </ButtonLink>
          )
        )}
      />
      {capabilities.loading || resource.loading ? (
        <LoadingState label="در حال دریافت دسته‌چک‌ها" variant="table" />
      ) : capabilities.error ? (
        <ErrorState message={capabilities.error.message} />
      ) : !canView ? (
        <StatusMessage>دسترسی مشاهدهٔ دسته‌چک‌ها ندارید.</StatusMessage>
      ) : resource.error ? (
        <ErrorState message={resource.error.message} />
      ) : (
        <Panel>
          {chequebooks.loading ? (
            <LoadingState label="در حال دریافت دسته‌چک‌ها" variant="table" />
          ) : chequebooks.error ? (
            <ErrorState message={chequebooks.error.message} />
          ) : (
            <>
              {canCreate && bankOptions.length === 0 && (
                <p className="mb-3 text-xs text-muted">
                  برای تعریف دسته‌چک، ابتدا یک حساب بانکی فعال در بخش حساب‌های خزانه ثبت کنید.
                </p>
              )}
              <Table title="دسته‌چک‌های بانکی">
                <TableHeader>
                  <TableRow>
                    <TableHead>عنوان دسته‌چک</TableHead>
                    <TableHead>حساب بانکی</TableHead>
                    <TableHead>سری</TableHead>
                    <TableHead>بازه شماره چک</TableHead>
                    <TableHead>تعداد برگ</TableHead>
                    <TableHead>وضعیت</TableHead>
                    <TableHead>عملیات</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {chequebookItems.map((book) => (
                    <TableRow key={book.id}>
                      <TableRowHeader>{book.title}</TableRowHeader>
                      <TableCell>{book.bank_account_name || book.bank_name || "—"}</TableCell>
                      <TableCell>{book.series || "—"}</TableCell>
                      <TableCell>
                        <bdi className="tabular-nums">
                          {persian(book.start_number)} تا {persian(book.end_number)}
                        </bdi>
                      </TableCell>
                      <TableCell className="tabular-nums">{persian(book.leaf_count)} برگ</TableCell>
                      <TableCell>
                        <Badge tone={book.active ? "success" : "neutral"}>
                          {book.active ? "فعال" : "غیرفعال"}
                        </Badge>
                      </TableCell>
                      <TableCell>
                        <TableRowActions label={`عملیات ${book.title}`}>
                          {canEdit && (
                            <>
                              <TableRowAction
                                onClick={() => setChequebookDrawer({
                                  chequebook: book,
                                  initialBankId: book.treasury_account_id,
                                })}
                                icon={<PencilSimpleIcon size={15} aria-hidden />}
                              >
                                ویرایش
                              </TableRowAction>
                              <TableRowAction
                                onClick={() => { toggleChequebookCommand.clearError(); setTogglingChequebook(book); }}
                                icon={<PowerIcon size={15} aria-hidden />}
                              >
                                {book.active ? "غیرفعال‌سازی" : "فعال‌سازی"}
                              </TableRowAction>
                            </>
                          )}
                        </TableRowActions>
                      </TableCell>
                    </TableRow>
                  ))}
                  {!chequebookItems.length && (
                    <TableEmptyCell colSpan={7} title="هنوز دسته‌چکی تعریف نشده است" />
                  )}
                </TableBody>
              </Table>
            </>
          )}
        </Panel>
      )}

      {chequebookDrawer && (
        <TreasuryChequebookDrawer
          editing={chequebookDrawer.chequebook}
          initialBankId={chequebookDrawer.initialBankId}
          bankOptions={bankOptions}
          onClose={() => setChequebookDrawer(null)}
          onSaved={() => {
            setChequebookDrawer(null);
            chequebooks.refresh();
          }}
        />
      )}

      <ConfirmDialog
        title={togglingChequebook?.active ? "دسته‌چک غیرفعال شود؟" : "دسته‌چک فعال شود؟"}
        open={Boolean(togglingChequebook)}
        onOpenChange={(open) => { if (!open) setTogglingChequebook(null); }}
        busy={toggleChequebookCommand.busy}
        onConfirm={() => confirmToggleChequebookActive()}
      >
        <p>{togglingChequebook?.title}</p>
        <FormMessage error>{toggleChequebookCommand.error?.message}</FormMessage>
      </ConfirmDialog>
    </>
  );
}

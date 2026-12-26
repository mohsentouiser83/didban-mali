'use client';

import { BanknoteIcon as MoneyIcon } from '@solar-icons/react/line-duotone/banknote';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { useState } from 'react';

import { Button } from '@/components/ui/button';
import { DialogPresence } from '@/components/ui/dialog';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { creditInstrumentsApi } from '@/lib/api/credit-instruments';
import { errorMessage } from '@/lib/api/messages';
import { toPersianDigits } from '@/lib/format';

import { CheckbookCreateDialog } from './check-forms';
import { useCreditBanks } from './credit-controls';

export function CheckbooksView() {
  const { company: { company_id: id }, can } = useCompany();
  const [creating, setCreating] = useState(false);
  const books = useResource(`checkbooks:${id}`, signal => creditInstrumentsApi.checkbooks(id, signal));
  const banks = useCreditBanks();
  const bankNames = new Map(banks.data?.map(bank => [bank.id, bank.name]));
  const canCreate = can('checkbooks', 'create') && can('bank_accounts', 'view');

  return <>
    <PageHeader title="دسته‌چک‌ها" icon={<MoneyIcon size={24} />} inlineActions
      actions={canCreate && <Button icon={<PlusIcon size={18} />} onClick={() => setCreating(true)}>
        ثبت دسته‌چک
      </Button>} />
    <Panel className="grid gap-3">
      {books.loading ? <SkeletonRows /> : books.error ? (
        <ErrorState message={errorMessage(books.error)} action={<Button onClick={books.reload}>تلاش مجدد</Button>} />
      ) : (
        <>
          {Boolean(banks.error) && (
            <ErrorState message={errorMessage(banks.error)} action={<Button onClick={banks.reload}>تلاش مجدد</Button>} />
          )}
          <Table caption="دسته‌چک‌ها" stickyFirstColumn
            actions={can('treasury', 'export') && <TableDownloadLinks path={`/api/companies/${id}/exports/treasury/checkbooks`} />}
            emptyContent={<EmptyState title="دسته‌چکی ثبت نشده است" />}>
            <THead><tr><TH>شناسه دسته‌چک</TH><TH>حساب بانکی</TH><TH>برگ اول</TH><TH>برگ آخر</TH></tr></THead>
            <tbody>
              {books.data?.map(row => (
                <TR key={row.id}>
                  <TD><bdi>{row.reference}</bdi></TD>
                  <TD>{bankNames.get(row.bank_account_id) ?? '—'}</TD>
                  <TD>{toPersianDigits(String(row.first_leaf))}</TD>
                  <TD>{toPersianDigits(String(row.last_leaf))}</TD>
                </TR>
              ))}
            </tbody>
          </Table>
        </>
      )}
    </Panel>
    <DialogPresence>
      {creating && canCreate && <CheckbookCreateDialog onClose={() => setCreating(false)} onCreated={() => {
        setCreating(false);
        books.reload();
      }} />}
    </DialogPresence>
  </>;
}

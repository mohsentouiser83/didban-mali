'use client';

import { useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { errorMessage } from '@/lib/api/messages';
import { treasuryApi, type TreasuryTransfer } from '@/lib/api/treasury';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount } from '@/lib/trade-orders';

export function TransitPanel({ transfers }: { transfers: TreasuryTransfer[] }) {
  const { company: { company_id: id }, can } = useCompany();
  const [date, setDate] = useState(journalDateInput);
  const [branch, setBranch] = useState('');
  const [expanded, setExpanded] = useState(false);
  const iso = journalDateToIso(date);
  const branches = useResource(can('branches', 'view') ? `treasury-branches:${id}` : null,
    (signal) => accessApi.listBranches(id, { signal }));
  const report = useResource(iso ? `transit:${id}:${iso}:${branch}` : null,
    (signal) => treasuryApi.inTransit(id, iso!, branch, signal));
  return <Panel className="flex flex-col gap-4">
    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
      <div className="grid gap-2">
        <PanelTitle>وجوه در راه</PanelTitle>
        {report.loading ? <SkeletonRows rows={1} /> : report.error || !report.data ? <span className="text-sm text-muted">ناموجود</span> :
          <p className="text-2xl font-semibold tabular-nums text-primary">{formatOrderAmount(report.data.total_irr)}</p>}
      </div>
      <div className="grid w-full gap-3 sm:flex sm:w-auto sm:justify-end">
        <TextField id="transit-date" label="تا تاریخ (شمسی)" calendar ltr value={date} onChange={(event) => setDate(event.target.value)}
          error={!iso ? 'تاریخ معتبر وارد کنید.' : undefined} />
        {branches.data?.length ? <SelectField id="transit-branch" label="شعبه" value={branch}
          options={[{ value: '', label: 'تمام شعب مجاز' }, ...branches.data.map((row) => ({ value: row.id, label: row.name }))]}
          onChange={(event) => setBranch(event.target.value)} /> : null}
      </div>
    </div>
    {report.error ? <ErrorState message={errorMessage(report.error)} action={<Button onClick={report.reload}>تلاش مجدد</Button>} /> : null}
    {report.data && !report.loading && !report.error && (
      report.data.transfers.length ? <>
        <Button className="self-start" variant="secondary" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>{expanded ? 'بستن جزئیات' : 'مشاهدهٔ انتقال‌های در راه'}</Button>
        {expanded && <Table caption="وجوه در راه تا تاریخ انتخاب‌شده"><THead><tr><TH>مرجع</TH><TH>تاریخ خروج</TH><TH>مبدأ</TH><TH>مقصد</TH><TH>مبلغ</TH></tr></THead>
          <tbody>{report.data.transfers.map((row) => {
            const transfer = transfers.find((item) => item.id === row.id);
            return <TR key={row.id}><TD><ButtonLink variant="ghost" href={`/companies/${id}/treasury/transfers/${row.id}`}>{row.reference}</ButtonLink></TD>
              <TD>{formatDate(row.dispatch_date)}</TD><TD>{transfer?.source_name ?? '—'}</TD><TD>{transfer?.destination_name ?? '—'}</TD><TD className="whitespace-nowrap">{formatOrderAmount(row.amount_irr)}</TD></TR>;
          })}</tbody></Table>}
      </> : <p className="text-sm text-muted">تا تاریخ انتخاب‌شده، انتقالی در راه نیست.</p>
    )}
  </Panel>;
}

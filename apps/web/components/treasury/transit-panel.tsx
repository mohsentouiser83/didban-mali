'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { errorMessage } from '@/lib/api/messages';
import { treasuryApi, type TreasuryTransfer } from '@/lib/api/treasury';
import { formatDate } from '@/lib/format';
import { useReportDate } from '@/components/workspace/workspace-report-date';
import { formatOrderAmount } from '@/lib/trade-orders';

export function TransitPanel({ transfers }: { transfers: TreasuryTransfer[] }) {
  const { company: { company_id: id }, can } = useCompany();
  const [branch, setBranch] = useState('');
  const iso = useReportDate('through');
  const branches = useResource(can('branches', 'view') ? `treasury-branches:${id}` : null,
    (signal) => accessApi.listBranches(id, { signal }));
  const report = useResource(iso ? `transit:${id}:${iso}:${branch}` : null,
    (signal) => treasuryApi.inTransit(id, iso!, branch, signal));
  const branchOptions = (branches.data ?? []).map(row => ({ id: row.id, label: `${row.code} · ${row.name}` }));
  const branchLabel = (id: string | null) => id ? branchOptions.find(row => row.id === id)?.label ?? id : 'بدون شعبه';
  return <Panel className="flex flex-col gap-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="grid gap-2">
        <PanelTitle>وجوه در راه</PanelTitle>
        <p className="text-sm text-muted">تا {formatDate(iso)}</p>
        {report.loading ? <SkeletonRows rows={1} /> : report.error || !report.data ? <span className="text-sm text-muted">ناموجود</span> :
          <p className="text-2xl font-semibold tabular-nums text-primary">{formatOrderAmount(report.data.total_irr)}</p>}
      </div>
    </div>
    <Table caption="وجوه در راه" searchScope="all" serverFilters={branchOptions.length||branch?{2:{
      value: branch ? branchLabel(branch) : '', options: [...new Set([...branchOptions.map(row => row.label), ...(branch ? [branchLabel(branch)] : [])])],
      onChange: label => setBranch(branchOptions.find(row => row.label === label)?.id ?? (branch && label === branchLabel(branch) ? branch : '')),
    }}:undefined} emptyContent={report.loading ? <SkeletonRows/> : report.error ? <ErrorState message={errorMessage(report.error)} action={<Button onClick={report.reload}>تلاش مجدد</Button>}/> : <EmptyState title="تا تاریخ انتخاب‌شده، انتقالی در راه نیست."/>}>
      <THead><tr><TH>مرجع</TH><TH>تاریخ خروج</TH><TH type="options">شعبه</TH><TH>مبدأ</TH><TH>مقصد</TH><TH>مبلغ</TH></tr></THead>
      <tbody>{!report.loading && !report.error && report.data?.transfers.map(row => {
        const transfer = transfers.find(item => item.id === row.id);
        return <TR key={row.id}><TD><TableDataLink href={`/companies/${id}/treasury/transfers/${row.id}`}>{row.reference}</TableDataLink></TD>
          <TD>{formatDate(row.dispatch_date)}</TD><TD>{branchLabel(row.branch_id)}</TD><TD>{transfer?.source_name ?? '—'}</TD><TD>{transfer?.destination_name ?? '—'}</TD><TD className="whitespace-nowrap">{formatOrderAmount(row.amount_irr)}</TD></TR>;
      })}</tbody></Table>
  </Panel>;
}

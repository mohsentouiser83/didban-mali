'use client';
import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import { UnlinkIcon as LinkBreakIcon } from '@solar-icons/react/linear/unlink';
import { ChecklistIcon as ListChecksIcon } from '@solar-icons/react/linear/checklist';
import { DangerCircleIcon as WarningCircleIcon } from '@solar-icons/react/line-duotone/danger-circle';
import { useState } from 'react';
import { TransferHorizontalIcon as ArrowsLeftRightIcon } from '@solar-icons/react/linear/transfer-horizontal';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { PageHeader } from '@/components/ui/page-header';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { CompactSelect } from '@/components/ui/selection';
import { ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TH,TD,THead,TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportDate } from '@/components/workspace/workspace-report-date';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { chartApi } from '@/lib/api/chart';
import { taxApi } from '@/lib/api/tax';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { money } from './tax-shared';

const statuses={matched:'تطبیق‌شده',differences:'دارای اختلاف',no_activity:'فاقد گردش',incomplete:'پوشش ناقص'};
const controlLabels={input_vat:'مالیات خرید قابل بازیافت',output_vat:'مالیات فروش'};
export function VatReconciliationView(){
  const {company:{company_id:id},can,access}=useCompany();
  const [branch,setBranch]=useState('');
  const iso = useReportDate('through');
  const branches=useResource(can('branches','view')?`tax-branches:${id}`:null,signal=>accessApi.listBranches(id,{signal}));
  const accounts=useResource(can('chart_of_accounts','view')?`tax-chart:${id}`:null,signal=>chartApi.accounts(id,{signal}));
  const report=useResource(iso?`vat-reconciliation:${id}:${iso}:${branch}`:null,signal=>taxApi.reconcile(id,iso!,branch,signal));
  return <><PageHeader icon={<ArrowsLeftRightIcon size={24}/>} title="تطبیق ارزش افزوده با دفتر کل" actions={<CompactSelect className="w-full sm:w-56" id="vat-reconcile-branch" label="شعبه" value={branch} options={[{value:'',label:'همه شعب مجاز'},...(branches.data??[]).filter(row=>access?.branch_scope==='all'||access?.branch_ids.includes(row.id)).map(row=>({value:row.id,label:row.name}))]} onChange={event=>setBranch(event.target.value)}/>}/>

    <Panel className="grid gap-3">{report.loading?<SkeletonRows/>:report.error?<ErrorState message={errorMessage(report.error)} action={<Button onClick={report.reload}>تلاش مجدد</Button>}/>:report.data&&<><div className="flex flex-wrap items-center justify-between gap-2"><PanelTitle>حساب‌های کنترل ارزش افزوده</PanelTitle><Badge tone={report.data.status==='matched'?'success':report.data.status==='no_activity'?'neutral':'warning'}>{statuses[report.data.status]}</Badge></div><p className="text-sm text-muted">تا {formatDate(report.data.through_date)}</p>{access?.branch_scope==='selected'&&<p className="text-sm text-warning">پوشش محدود به شعب مجاز است.</p>}{report.data.status==='incomplete'&&<p className="text-sm text-warning">تعریف حساب‌های کنترل مالیات ناقص است.</p>}
    <Table stickyFirstColumn caption="مقایسه ارزش افزوده"
        statistics={{ metrics: [
          { label: 'حساب‌های کنترل', kind: 'count', icon: ListChecksIcon },
          { label: 'بدون اختلاف', kind: 'count', icon: CheckCircleIcon, group: 'matched' },
          { label: 'دارای اختلاف', kind: 'count', icon: WarningCircleIcon, group: 'different' },
          { label: 'فاقد حساب معین', kind: 'count', icon: LinkBreakIcon, group: 'unmapped' },
        ] }} className="[&_table]:min-w-[650px]"><THead><tr><TH>حساب کنترل</TH><TH>حساب‌های معین</TH><TH>مبنای فاکتور و برگشت</TH><TH>دفتر کل</TH><TH>اختلاف</TH></tr></THead><tbody>{report.data.controls.map(row=><TR key={row.role} statistics={{ groups: [row.difference_irr === '0' ? 'matched' : 'different', row.account_ids.length ? 'mapped' : 'unmapped'] }}><TD>{controlLabels[row.role]}</TD><TD>{row.account_ids.map(account=>{const found=accounts.data?.find(value=>value.id===account);return found?`${found.code} · ${found.title}`:'حساب ثبت‌شده';}).join('، ')||'—'}</TD><TD>{money(row.source_irr)}</TD><TD>{money(row.ledger_irr)}</TD><TD className={row.difference_irr!=='0'?'text-warning':''}>{money(row.difference_irr)}</TD></TR>)}</tbody></Table></>}</Panel>
  </>;
}

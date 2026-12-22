'use client';
import { NotebookIcon } from '@phosphor-icons/react/dist/csr/Notebook';
import { Button,ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState,ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TH,TD,THead,TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useResource } from '@/hooks/use-resource';
import { journalsApi,type Journal } from '@/lib/api/journals';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { JournalStatusBadge } from './journal-list-view';
import { adjustmentLabels } from './period-adjustment-fields';

export function PeriodAdjustmentsView(){
  const {company:{company_id:id},can}=useCompany(),{year:fiscalYear,loading}=useCompanyPeriod();
  const resource=useResource(loading?null:`period-adjustment-list:${id}:${fiscalYear}`,async signal=>{
    const result:Journal[]=[];
    for(let offset=0;;offset+=100){
      const rows=await journalsApi.list(id,{year:fiscalYear,limit:100,offset},signal);
      result.push(...rows.filter(row=>row.adjustment));
      if(rows.length<100)return result;
    }
  });
  const base=`/companies/${id}/journals`,rows=resource.data??[];
  const createAction=can('journals','create')?<ButtonLink variant="primary" href={`${base}/adjustments/new`}>تعدیل جدید</ButtonLink>:null;
  return <><PageHeader icon={<NotebookIcon size={24}/>} title="تعدیلات دوره مالی" actions={<>{createAction}</>}/>
    <Panel className="grid gap-3">{loading||resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/>:<Table stickyFirstColumn searchScope="all" caption="اسناد تعدیلات دوره" className="[&_table]:min-w-[700px]" emptyContent={<EmptyState icon={<NotebookIcon size={40} weight="duotone"/>} title="تعدیلی ثبت نشده است" action={createAction}/>}><THead><tr><TH>مرجع و سند</TH><TH>نوع</TH><TH>تاریخ سند</TH><TH>پوشش</TH><TH>مبلغ سند</TH><TH>وضعیت</TH></tr></THead><tbody>{rows.length ? rows.map(row=><TR key={row.id}><TD value={`${row.adjustment!.source_reference} ${row.number??row.provisional_number} ${row.description}`}><TableDataLink href={`${base}/${row.id}`}>{row.adjustment!.source_reference}</TableDataLink><p className="text-xs text-muted"><bdi>{row.number??row.provisional_number}</bdi></p></TD><TD>{adjustmentLabels[row.adjustment!.kind]}</TD><TD>{formatDate(row.document_date)}</TD><TD>{formatDate(row.adjustment!.covered_from)} – {formatDate(row.adjustment!.covered_through)}</TD><TD>{formatOrderAmount(row.total_debit_irr)}</TD><TD value={row.status==='posted'?'ثبت قطعی':'پیش‌نویس'}><JournalStatusBadge status={row.status}/></TD></TR>) : null}</tbody></Table>}</Panel></>;
}

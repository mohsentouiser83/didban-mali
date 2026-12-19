'use client';
import { useState } from 'react';
import { NotebookIcon } from '@phosphor-icons/react';
import { Button,ButtonLink } from '@/components/ui/button';
import { TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState,ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TH,TD,THead,TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useResource } from '@/hooks/use-resource';
import { journalsApi,type Journal,type JournalStatus } from '@/lib/api/journals';
import { errorMessage } from '@/lib/api/messages';
import { formatDate,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { JournalStatusBadge } from './journal-list-view';
import { adjustmentLabels } from './period-adjustment-fields';

export function PeriodAdjustmentsView(){
  const {company:{company_id:id},can}=useCompany(),{data:periods,period}=useCompanyPeriod();
  const [year,setYear]=useState<number|undefined>(undefined),[status,setStatus]=useState<JournalStatus|''>(''),[search,setSearch]=useState(''),[kind,setKind]=useState('');
  const fiscalYear=year??period?.fiscal_year;
  const resource=useResource(`period-adjustment-list:${id}:${fiscalYear}:${status}`,async signal=>{
    const result:Journal[]=[];
    for(let offset=0;;offset+=100){
      const rows=await journalsApi.list(id,{year:fiscalYear,status:status||undefined,limit:100,offset},signal);
      result.push(...rows.filter(row=>row.adjustment));
      if(rows.length<100)return result;
    }
  });
  const base=`/companies/${id}/journals`,rows=(resource.data??[]).filter(row=>row.adjustment&&(!kind||row.adjustment.kind===kind)&&(!search||`${row.number??row.provisional_number} ${row.adjustment.source_reference} ${row.description}`.toLowerCase().includes(search.trim().toLowerCase())));
  const createAction=can('journals','create')?<ButtonLink variant="primary" href={`${base}/adjustments/new`}>تعدیل جدید</ButtonLink>:null;
  return <><PageHeader icon={<NotebookIcon size={24}/>} title="تعدیلات دوره مالی" actions={<><ButtonLink href={base}>اسناد حسابداری</ButtonLink>{createAction}</>}/>
    <Panel className="grid gap-3"><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {periods?.periods.length?<SelectField id="period-adjustment-year" label="سال مالی" value={String(fiscalYear??'')} options={periods.periods.map(row=>({value:String(row.fiscal_year),label:toPersianDigits(String(row.fiscal_year))}))} onChange={event=>setYear(Number(event.target.value))}/>:null}
      <SelectField id="period-adjustment-status" label="وضعیت" value={status} options={[{value:'',label:'همه وضعیت‌ها'},{value:'draft',label:'پیش‌نویس'},{value:'posted',label:'ثبت قطعی'}]} onChange={event=>setStatus(event.target.value as typeof status)}/>
      <SelectField id="period-adjustment-kind" label="نوع" value={kind} options={[{value:'',label:'همه انواع'},...Object.entries(adjustmentLabels).map(([value,label])=>({value,label}))]} onChange={event=>setKind(event.target.value)}/>
      <TextField id="period-adjustment-filter" label="جست‌وجوی سند یا مرجع" value={search} onChange={event=>setSearch(event.target.value)}/>
    </div>{resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/>:!rows.length?<EmptyState icon={<NotebookIcon size={32}/>} title={resource.data?.length?'تعدیلی مطابق فیلتر نیست':'تعدیلی ثبت نشده است'} action={createAction}/>:<Table stickyFirstColumn caption="اسناد تعدیلات دوره" className="[&_table]:min-w-[700px]"><THead><tr><TH>مرجع و سند</TH><TH>نوع</TH><TH>تاریخ سند</TH><TH>پوشش</TH><TH>مبلغ سند</TH><TH>وضعیت</TH></tr></THead><tbody>{rows.map(row=><TR key={row.id}><TD><ButtonLink variant="ghost" href={`${base}/${row.id}`}>{row.adjustment!.source_reference}</ButtonLink><p className="text-xs text-muted"><bdi>{row.number??row.provisional_number}</bdi></p></TD><TD>{adjustmentLabels[row.adjustment!.kind]}</TD><TD>{formatDate(row.document_date)}</TD><TD>{formatDate(row.adjustment!.covered_from)} – {formatDate(row.adjustment!.covered_through)}</TD><TD>{formatOrderAmount(row.total_debit_irr)}</TD><TD><JournalStatusBadge status={row.status}/></TD></TR>)}</tbody></Table>}</Panel></>;
}

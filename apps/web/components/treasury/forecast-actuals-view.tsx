'use client';
import { ChartLineIcon } from '@phosphor-icons/react/dist/csr/ChartLine';
import { useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { liquidityApi } from '@/lib/api/liquidity';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { Coverage, liquidityModules, money } from './liquidity-shared';

export function ForecastActualsView({snapshot,cutoff}:{snapshot:string;cutoff:string}){
  const {company:{company_id:id},can}=useCompany();
  const [date,setDate]=useState(journalDateInput);
  const iso=journalDateToIso(date), permitted=liquidityModules.every(module=>can(module,'view'));
  const ready=!!iso&&(!cutoff||iso>cutoff);
  const comparison=useResource(permitted&&ready?`forecast-actuals:${id}:${snapshot}:${iso}`:null,signal=>liquidityApi.actuals(id,snapshot,iso!,signal));
  return <>
    <PageHeader icon={<ChartLineIcon size={24}/>} title="مقایسه پیش‌بینی ذخیره‌شده با عملکرد" actions={<ButtonLink href={`/companies/${id}/treasury/liquidity/forecast`}>پیش‌بینی نقدینگی</ButtonLink>}/>
    <Panel className="grid gap-3"><div className="text-sm break-all">شناسه پیش‌بینی <bdi>{snapshot}</bdi></div>{cutoff&&<p className="text-sm">تاریخ مبنا {formatDate(cutoff)}</p>}
      <TextField id="forecast-actual-date" label="تا تاریخ (شمسی)" calendar ltr value={date} onChange={event=>setDate(event.target.value)} error={!iso?'تاریخ معتبر وارد کنید.':undefined}/>
      {!ready&&iso&&<p className="text-sm text-muted">برای مشاهده عملکرد، یک روز سپری‌شده پس از تاریخ مبنا را انتخاب کنید.</p>}
    </Panel>
    {!permitted?<ErrorState message="دسترسی لازم برای مقایسه پیش‌بینی وجود ندارد."/>:comparison.loading?<SkeletonRows/>:comparison.error?<ErrorState message={errorMessage(comparison.error)} action={<Button onClick={comparison.reload}>تلاش مجدد</Button>}/>:comparison.data&&<Panel className="grid gap-3">
      <PanelTitle>عملکرد روزانه نسبت به پیش‌بینی ثابت</PanelTitle>
      <p className="text-sm text-muted">تاریخ مبنا {formatDate(comparison.data.forecast.as_of)}</p>
      <Coverage limits={comparison.data.forecast.coverage_limits}/>
      <Table stickyFirstColumn caption="پیش‌بینی و عملکرد واقعی (ریال)" className="[&_table]:min-w-[850px]"><THead><tr><TH>روز</TH><TH>خالص جریان معلوم پیش‌بینی</TH><TH>مانده پیش‌بینی</TH><TH>تغییر واقعی</TH><TH>مانده واقعی</TH><TH>انحراف مانده</TH><TH>پوشش واقعی</TH></tr></THead><tbody>{comparison.data.days.map(day=><TR key={day.day}><TD>{formatDate(day.day)}</TD><TD>{money(day.forecast_known_net_irr)}</TD><TD>{money(day.projected_closing_irr)}</TD><TD>{money(day.actual_change_irr)}</TD><TD>{money(day.actual_closing_irr)}</TD><TD>{money(day.closing_variance_irr)}</TD><TD><Coverage limits={day.actual_limits}/></TD></TR>)}</tbody></Table>
    </Panel>}
  </>;
}

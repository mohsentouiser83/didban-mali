'use client';
import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { QuestionCircleIcon as QuestionIcon } from '@solar-icons/react/line-duotone/question-circle';
import { CourseDownIcon as TrendDownIcon } from '@solar-icons/react/linear/course-down';
import { CourseUpIcon as TrendUpIcon } from '@solar-icons/react/linear/course-up';
import { DetailField } from '@/components/ui/field';
import { detailIcon } from '@/components/ui/detail';
import { GraphUpIcon as ChartLineIcon } from '@solar-icons/react/bold-duotone/graph-up';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportDate } from '@/components/workspace/workspace-report-date';
import { useResource } from '@/hooks/use-resource';
import { liquidityApi } from '@/lib/api/liquidity';
import { errorMessage } from '@/lib/api/messages';
import { tehranIsoToday } from '@/lib/journal-format';
import { formatDate } from '@/lib/format';
import { Coverage, liquidityModules, money } from './liquidity-shared';

export function ForecastActualsView({snapshot,cutoff}:{snapshot:string;cutoff:string}){
  const {company:{company_id:id},can}=useCompany();
  const iso = useReportDate('through');
  const permitted=liquidityModules.every(module=>can(module,'view'));
  const ready = Boolean(iso && iso <= tehranIsoToday() && (!cutoff ||
    (iso > cutoff && Date.parse(iso) - Date.parse(cutoff) <= 30 * 86400000)));
  const comparison=useResource(permitted&&ready?`forecast-actuals:${id}:${snapshot}:${iso}`:null,signal=>liquidityApi.actuals(id,snapshot,iso!,signal));
  return <>
    <PageHeader icon={<ChartLineIcon size={24}/>} title="مقایسه پیش‌بینی ذخیره‌شده با عملکرد"/>
    <Panel className="grid gap-3"><dl className="grid gap-3 sm:grid-cols-2">
        <DetailField label="شناسه پیش‌بینی" icon={detailIcon('reference')}><bdi className="font-mono text-xs">{snapshot}</bdi></DetailField>
        {cutoff&&<DetailField label="تاریخ مبنا" icon={detailIcon('date')}>{formatDate(cutoff)}</DetailField>}
      </dl>
      {!ready&&iso&&<p className="text-sm text-muted">برای مشاهده عملکرد، یکی از روزهای سپری‌شده در دورهٔ ۳۰ روزهٔ پیش‌بینی را انتخاب کنید.</p>}
    </Panel>
    {!permitted?<ErrorState message="دسترسی لازم برای مقایسه پیش‌بینی وجود ندارد."/>:comparison.loading?<SkeletonRows/>:comparison.error?<ErrorState message={errorMessage(comparison.error)} action={<Button onClick={comparison.reload}>تلاش مجدد</Button>}/>:comparison.data&&<Panel className="grid gap-3">
      <PanelTitle>عملکرد روزانه نسبت به پیش‌بینی ثابت</PanelTitle>
      <p className="text-sm text-muted">تاریخ مبنا {formatDate(comparison.data.forecast.as_of)}</p>
      <Coverage limits={comparison.data.forecast.coverage_limits}/>
      <Table stickyFirstColumn caption="پیش‌بینی و عملکرد واقعی (ریال)"
        statistics={{ metrics: [
          { label: 'تعداد روزها', kind: 'count', icon: CalendarBlankIcon },
          { label: 'مانده بالاتر از پیش‌بینی', kind: 'count', icon: TrendUpIcon, group: 'higher' },
          { label: 'مانده پایین‌تر از پیش‌بینی', kind: 'count', icon: TrendDownIcon, group: 'lower' },
          { label: 'انحراف نامشخص', kind: 'count', icon: QuestionIcon, group: 'unknown' },
        ] }} className="[&_table]:min-w-[850px]"><THead><tr><TH>روز</TH><TH>خالص جریان معلوم پیش‌بینی</TH><TH>مانده پیش‌بینی</TH><TH>تغییر واقعی</TH><TH>مانده واقعی</TH><TH>انحراف مانده</TH><TH>پوشش واقعی</TH></tr></THead><tbody>{comparison.data.days.map(day=><TR key={day.day} statistics={{ groups: [
          day.closing_variance_irr === null ? 'unknown' : day.closing_variance_irr === '0' ? 'equal'
            : day.closing_variance_irr.startsWith('-') ? 'lower' : 'higher',
        ] }}><TD>{formatDate(day.day)}</TD><TD>{money(day.forecast_known_net_irr)}</TD><TD>{money(day.projected_closing_irr)}</TD><TD>{money(day.actual_change_irr)}</TD><TD>{money(day.actual_closing_irr)}</TD><TD>{money(day.closing_variance_irr)}</TD><TD><Coverage limits={day.actual_limits}/></TD></TR>)}</tbody></Table>
    </Panel>}
  </>;
}

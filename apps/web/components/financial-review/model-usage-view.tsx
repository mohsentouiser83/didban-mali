'use client';

import { SparkleIcon } from '@phosphor-icons/react/dist/csr/Sparkle';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportDate } from '@/components/workspace/workspace-report-date';
import { useResource } from '@/hooks/use-resource';
import { financialReviewApi } from '@/lib/api/financial-review';
import { formatDate } from '@/lib/format';
import { errorMessage } from '@/lib/api/messages';

export function ModelUsageView(){
  const {company,access}=useCompany();

  const day = useReportDate('day');
  const data=useResource(access?.branch_scope==='all'?`model-usage:${company.company_id}:${day??'today'}`:null,signal=>financialReviewApi.modelUsage(company.company_id,day,signal));
  return <><PageHeader icon={<SparkleIcon size={24}/>} title="سهمیهٔ هوش مصنوعی" actions={access?.branch_scope==='all' ? <Button variant="secondary" busy={data.loading} onClick={data.reload}>به‌روزرسانی</Button> : undefined}/>
    {access?.branch_scope!=='all'?<Panel><ErrorState message="مشاهدهٔ مصرف مدل در سطح شرکت نیازمند دسترسی همهٔ شعب است."/></Panel>:<>

      {data.loading?<Panel><SkeletonRows/></Panel>:data.error?<Panel><ErrorState message={errorMessage(data.error)} action={<Button onClick={data.reload}>تلاش مجدد</Button>}/></Panel>:data.data&&<Panel className="space-y-3"><PanelTitle>سهمیهٔ روزانه</PanelTitle><p className="text-sm text-muted">روز UTC: {formatDate(data.data.utc_day)}</p>
      <div className="grid gap-3 sm:grid-cols-3">{[['تلاش‌های مصرف‌شده',data.data.reserved_attempts],['سقف روزانه',data.data.limit],['تلاش‌های باقی‌مانده',data.data.remaining_attempts]].map(([label,value])=><div key={label} className="rounded-control bg-canvas p-3"><p className="text-sm text-muted">{label}</p><p className="text-xl font-medium">{value===null?'بدون سقف تعریف‌شده':typeof value==='number'?value.toLocaleString('fa-IR'):value}</p></div>)}</div></Panel>}
    </>}
  </>;
}

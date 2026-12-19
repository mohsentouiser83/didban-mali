'use client';
import { UsersThreeIcon } from '@phosphor-icons/react';
import { Button, ButtonLink } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH,THead,TR } from '@/components/ui/table';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { masterApi } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';

export function PayrollView(){
  const {company:{company_id:id},can}=useCompany();
  const people=useResource(`payroll-employees:${id}`,signal=>masterApi.list(id,'employee',signal));
  const base=`/companies/${id}`;
  const manage=<ButtonLink href={`${base}/settings/master-data/employee`}>پرونده‌های پرسنلی</ButtonLink>;
  return <><PageHeader title="پرسنل و حقوق و دستمزد" icon={<UsersThreeIcon size={24}/>} actions={<>{manage}<ButtonLink href={`${base}/payroll/deductions`}>فهرست بیمه و مالیات</ButtonLink></>}/><Panel className="grid gap-3">
  {can('payroll', 'import') && <div className="flex flex-wrap gap-2">
    <WorkbookImportButton kind="employment-agreements" title="ورود قراردادهای پرسنلی" label="ورود قراردادها از اکسل" onConfirmed={people.reload} />
    <WorkbookImportButton kind="payroll-attendance" title="ورود کارکرد پرسنل" label="ورود کارکرد از اکسل" onConfirmed={people.reload} />
  </div>}
  {people.loading?<SkeletonRows/>:people.error?<ErrorState message={errorMessage(people.error)} action={<Button onClick={people.reload}>تلاش مجدد</Button>}/>:!people.data?.length?<EmptyState icon={<UsersThreeIcon size={32}/>} title="کارمندی ثبت نشده است" action={can('payroll','create')?manage:undefined}/>:<Table caption="پرسنل"><THead><tr><TH>نام و نام خانوادگی</TH><TH>کد پرسنلی</TH><TH>وضعیت</TH><TH>عملیات</TH></tr></THead><tbody>{people.data.map(row=><TR key={row.id}><TD>{row.name}</TD><TD><bdi>{row.code}</bdi></TD><TD><Badge tone={row.is_active?'success':'neutral'}>{row.is_active?'فعال':'بایگانی'}</Badge></TD><TD><ButtonLink variant="ghost" href={`${base}/payroll/${row.id}`}>مشاهده قرارداد و حقوق</ButtonLink></TD></TR>)}</tbody></Table>}
  </Panel></>;
}

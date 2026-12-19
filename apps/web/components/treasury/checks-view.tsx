'use client';

import { MoneyIcon, PlusIcon } from '@phosphor-icons/react';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { creditInstrumentsApi, type CheckStatus } from '@/lib/api/credit-instruments';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { CheckbookCreateDialog, CheckCreateDialog } from './check-forms';
import { useCreditReferences } from './credit-controls';

export const checkStatusLabels: Record<CheckStatus,string> = { registered:'ثبت اولیه', outstanding:'وصول‌نشده', presented:'واگذارشده به بانک', cleared:'تسویه بانکی', returned:'برگشتی', cancelled:'باطل‌شده' };
export function CheckStatusBadge({ status }: { status: CheckStatus }) {
  return <Badge tone={status === 'cleared' ? 'success' : status === 'presented' || status === 'outstanding' ? 'warning' : 'neutral'}>{checkStatusLabels[status]}</Badge>;
}
export function ChecksView() {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const [direction, setDirection] = useState('');
  const [from, setFrom] = useState('');
  const [through, setThrough] = useState('');
  const [page, setPage] = useState(0);
  const [creating, setCreating] = useState(false);
  const [bookCreating, setBookCreating] = useState(false);
  const [booksOpen, setBooksOpen] = useState(false);
  const refs = useCreditReferences('');
  const base = `/companies/${id}/treasury`;
  const start = from ? journalDateToIso(from) : null, end = through ? journalDateToIso(through) : null;
  const valid = (!from || start) && (!through || end) && (!start || !end || start <= end);
  const query = new URLSearchParams({ offset: String(page*50), limit: '51' });
  if (direction) query.set('direction',direction);
  if (start) query.set('due_from',start);
  if (end) query.set('due_through',end);
  const result = useResource(valid ? `checks:${id}:${query}` : null, (signal) => creditInstrumentsApi.checks(id,query,signal));
  const books = useResource(booksOpen ? `checkbooks:${id}` : null,(signal)=>creditInstrumentsApi.checkbooks(id,signal));
  return <>
    <PageHeader title="چک‌ها و دسته‌چک‌ها" icon={<MoneyIcon size={24} />} actions={<>
      <ButtonLink href={base}>خزانه‌داری</ButtonLink>{can('treasury','create') && <Button icon={<PlusIcon size={18}/>} onClick={()=>setCreating(true)}>ثبت چک</Button>}
    </>} />
    <Panel className="grid gap-4">
      {can('treasury', 'import') && <div className="flex flex-wrap gap-2">
        <WorkbookImportButton kind="opening-checks" title="ورود چک‌های افتتاحیه" label="ورود چک‌های افتتاحیه از اکسل"
          onConfirmed={result.reload} renderResult={(item) => item.effects.map((effect) => (
            <ButtonLink key={effect.id} href={`${base}/checks/${effect.id}`}>مشاهدهٔ چک</ButtonLink>
          ))} />
      </div>}
      <div className="grid gap-3 sm:grid-cols-3">
        <SelectField id="check-direction" label="نوع" value={direction} options={[{value:'',label:'همه'},{value:'receipt',label:'دریافتی'},{value:'payment',label:'پرداختی'}]} onChange={(event)=>{setDirection(event.target.value);setPage(0);}}/>
        <TextField id="check-from" label="سررسید از (شمسی)" ltr value={from} onChange={(event)=>{setFrom(event.target.value);setPage(0);}} error={from&&!start?'تاریخ معتبر وارد کنید.':undefined}/>
        <TextField id="check-through" label="سررسید تا (شمسی)" ltr value={through} onChange={(event)=>{setThrough(event.target.value);setPage(0);}} error={through&&(!end||Boolean(start&&end<start))?'تاریخ پایان معتبر وارد کنید.':undefined}/>
      </div>
      {can('treasury','export') && valid && <div className="flex flex-wrap gap-2"><ButtonLink variant="secondary" download prefetch={false} href={`/api/companies/${id}/exports/treasury/checks?${new URLSearchParams([...query].filter(([key])=>key!=='limit'&&key!=='offset'))}`}>خروجی اکسل</ButtonLink><ButtonLink variant="secondary" download prefetch={false} href={`/api/companies/${id}/exports/treasury/checks?${new URLSearchParams([...query].filter(([key])=>key!=='limit'&&key!=='offset'))}&format=pdf`}>خروجی PDF</ButtonLink></div>}
      {result.loading?<SkeletonRows/>:result.error?<ErrorState message={errorMessage(result.error)} action={<Button onClick={result.reload}>تلاش مجدد</Button>}/>:valid&&!result.data?.length?<EmptyState icon={<MoneyIcon size={32}/>} title="چکی در این فهرست ثبت نشده است"/>:result.data&&<Table stickyFirstColumn caption="چک‌ها" className="[&_table]:min-w-[700px]"><THead><tr><TH>شناسه چک</TH><TH>نوع</TH><TH>طرف حساب</TH><TH>سررسید</TH><TH>مبلغ</TH><TH>وضعیت</TH></tr></THead><tbody>
        {result.data.slice(0,50).map((row)=><TR key={row.id}><TD><ButtonLink variant="ghost" href={`${base}/checks/${row.id}`}>{row.reference}</ButtonLink></TD><TD>{row.direction==='receipt'?'دریافتی':'پرداختی'}</TD><TD>{refs.parties.data?.find(p=>p.id===row.counterparty_id)?.name??'—'}</TD><TD>{formatDate(row.due_date)}</TD><TD className="whitespace-nowrap">{formatOrderAmount(row.amount_irr)}</TD><TD><CheckStatusBadge status={row.status}/></TD></TR>)}
      </tbody></Table>}
      {(page>0||(result.data?.length??0)>50)&&<nav className="flex justify-between"><Button variant="secondary" disabled={!page} onClick={()=>setPage(page-1)}>قبلی</Button><Button variant="secondary" disabled={(result.data?.length??0)<=50} onClick={()=>setPage(page+1)}>بعدی</Button></nav>}
    </Panel>
    <Panel className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2"><PanelTitle>دسته‌چک‌ها</PanelTitle><div className="flex gap-2"><Button variant="secondary" aria-expanded={booksOpen} onClick={()=>setBooksOpen(!booksOpen)}>{booksOpen?'بستن فهرست':'مشاهدهٔ دسته‌چک‌ها'}</Button>{can('treasury','create')&&<Button variant="secondary" onClick={()=>setBookCreating(true)}>ثبت دسته‌چک</Button>}</div></div>
      {booksOpen&&can('treasury','export')&&<div className="flex flex-wrap gap-2"><ButtonLink download prefetch={false} href={`/api/companies/${id}/exports/treasury/checkbooks`}>خروجی اکسل دسته‌چک‌ها</ButtonLink><ButtonLink download prefetch={false} href={`/api/companies/${id}/exports/treasury/checkbooks?format=pdf`}>خروجی PDF</ButtonLink></div>}
      {booksOpen&&(books.loading?<SkeletonRows/>:books.error?<ErrorState message={errorMessage(books.error)} action={<Button onClick={books.reload}>تلاش مجدد</Button>}/>:!books.data?.length?<p className="text-sm text-muted">دسته‌چکی ثبت نشده است.</p>:<Table caption="دسته‌چک‌ها"><THead><tr><TH>مرجع</TH><TH>بانک</TH><TH>برگ اول</TH><TH>برگ آخر</TH></tr></THead><tbody>{books.data.map((row)=><TR key={row.id}><TD>{row.reference}</TD><TD>{refs.banks.data?.find(b=>b.id===row.bank_account_id)?.name??'—'}</TD><TD>{row.first_leaf}</TD><TD>{row.last_leaf}</TD></TR>)}</tbody></Table>)}
    </Panel>
    {creating&&<CheckCreateDialog onClose={()=>setCreating(false)} onCreated={(row)=>router.push(`${base}/checks/${row.id}`)}/>}
    {bookCreating&&<CheckbookCreateDialog onClose={()=>setBookCreating(false)} onCreated={()=>{setBookCreating(false);setBooksOpen(true);books.reload();}}/>}
  </>;
}

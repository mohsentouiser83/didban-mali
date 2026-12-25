'use client';

import { TabContent } from '@/components/ui/section-tabs';
import { ViewTabs } from '@/components/ui/selection';

import { MoneyIcon } from '@phosphor-icons/react/dist/csr/Money';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { useRouter } from 'next/navigation';
import { useId, useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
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
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { DialogPresence } from '@/components/ui/dialog';

export const checkStatusLabels: Record<CheckStatus,string> = { registered:'ثبت اولیه', outstanding:'وصول‌نشده', presented:'واگذار‌شده به بانک', cleared:'تسویه بانکی', returned:'برگشتی', cancelled:'باطل‌شده' };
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
  const panelId = useId();
  const [tab, setTab] = useState<'checks' | 'books'>(can('checks', 'view') ? 'checks' : 'books');
  const [creating, setCreating] = useState(false);
  const [bookCreating, setBookCreating] = useState(false);
  const refs = useCreditReferences('');
  const base = `/companies/${id}/treasury`;
  const start = from ? journalDateToIso(from) : null, end = through ? journalDateToIso(through) : null;
  const valid = (!from || start) && (!through || end) && (!start || !end || start <= end);
  const query = new URLSearchParams({ offset: String(page*50), limit: '51' });
  if (direction) query.set('direction',direction);
  if (start) query.set('due_from',start);
  if (end) query.set('due_through',end);
  const result = useResource(can('checks', 'view') && valid ? `checks:${id}:${query}` : null, (signal) => creditInstrumentsApi.checks(id,query,signal));
  const books = useResource(can('checkbooks', 'view') ? `checkbooks:${id}` : null,(signal)=>creditInstrumentsApi.checkbooks(id,signal));
  const tabs = [
    { value: 'checks', label: 'چک‌ها', visible: can('checks', 'view') },
    { value: 'books', label: 'دسته‌چک‌ها', visible: can('checkbooks', 'view') },
  ] as const;
  const available = tabs.filter(item => item.visible);
  const active = available.find(item => item.value === tab) ?? available[0];
  if (!active) return null;
  const isBook = active.value === 'books';
  const canCreate = isBook ? can('checkbooks', 'create') && can('bank_accounts', 'view') : can('checks', 'create');
  const action = isBook ? 'ثبت دسته‌چک' : 'ثبت چک';

  return <>
    <PageHeader title={active.label} icon={<MoneyIcon size={24} />} inlineActions
      actions={canCreate && <Button icon={<PlusIcon size={18}/>}
        onClick={() => isBook ? setBookCreating(true) : setCreating(true)}>{action}</Button>} />
    {available.length > 1 && <ViewTabs label="چک‌ها و دسته‌چک‌ها" value={active.value}
      options={available} onChange={setTab} panelIdPrefix={panelId} />}
    <TabContent value={active.value}>
      <div role={available.length > 1 ? 'tabpanel' : undefined} id={`${panelId}-panel-${active.value}`}
        aria-labelledby={available.length > 1 ? `${panelId}-tab-${active.value}` : undefined}>
      {!isBook ? (
        <TableToolbarScope><Panel className="grid gap-4">
        {can('checks','import') && <TableExchange>
        <WorkbookImportButton kind="opening-checks" title="ورود چک‌های افتتاحیه" label="ورود چک‌های افتتاحیه از اکسل"
          onConfirmed={result.reload} renderResult={(item) => item.effects.map((effect) => (
            <ButtonLink key={effect.id} href={`${base}/checks/${effect.id}`}>مشاهدهٔ چک</ButtonLink>
          ))} />
        </TableExchange>}
        {can('treasury','export') && valid && <TableExchange><TableDownloadLinks path={`/api/companies/${id}/exports/treasury/checks`} query={new URLSearchParams([...query].filter(([key])=>key!=='limit'&&key!=='offset'))}/></TableExchange>}
        <Table stickyFirstColumn caption="چک‌ها" className="[&_table]:min-w-[700px]" serverFilters={{
        1: { value: direction === 'receipt' ? 'دریافتی' : direction === 'payment' ? 'پرداختی' : '', options: ['دریافتی', 'پرداختی'], onChange: value => { setDirection(value === 'دریافتی' ? 'receipt' : value === 'پرداختی' ? 'payment' : ''); setPage(0); } },
        3: { condition: { query: from || through, through: from && through ? through : undefined, operator: from && through ? 'range' : from ? 'min' : through ? 'max' : 'equals' }, onConditionChange: filter => { setFrom(filter.operator === 'max' ? '' : filter.query); setThrough(filter.operator === 'min' ? '' : filter.operator === 'range' ? filter.through ?? '' : filter.query); setPage(0); }, validate: filter => { const first = filter.query ? journalDateToIso(filter.query) : null, last = filter.through ? journalDateToIso(filter.through) : null; return filter.query && !first || filter.through && !last || first && last && first > last ? 'بازه سررسید معتبر وارد کنید.' : undefined; } },
        }} emptyContent={result.loading?<SkeletonRows/>:result.error?<ErrorState message={errorMessage(result.error)} action={<Button onClick={result.reload}>تلاش مجدد</Button>}/>:<EmptyState icon={<MoneyIcon size={40}/>} title="چکی در این فهرست ثبت نشده است"/>}>
        <THead><tr><TH>شناسه چک</TH><TH>نوع</TH><TH>طرف حساب</TH><TH type="date">سررسید</TH><TH>مبلغ</TH><TH>وضعیت</TH></tr></THead><tbody>
        {(result.data??[]).slice(0,50).map((row)=><TR key={row.id}><TD><TableDataLink href={`${base}/checks/${row.id}`}>{row.number ? <bdi dir="ltr">{row.number}</bdi> : row.reference}</TableDataLink></TD><TD>{row.direction==='receipt'?'دریافتی':'پرداختی'}</TD><TD>{refs.parties.data?.find(p=>p.id===row.counterparty_id)?.name??'—'}</TD><TD>{formatDate(row.due_date)}</TD><TD className="whitespace-nowrap">{formatOrderAmount(row.amount_irr)}</TD><TD value={checkStatusLabels[row.status]}><CheckStatusBadge status={row.status}/></TD></TR>)}
        </tbody></Table>
        {(page>0||(result.data?.length??0)>50)&&<nav className="flex justify-between"><Button variant="secondary" disabled={!page} onClick={()=>setPage(page-1)}>قبلی</Button><Button variant="secondary" disabled={(result.data?.length??0)<=50} onClick={()=>setPage(page+1)}>بعدی</Button></nav>}
        </Panel></TableToolbarScope>
      ) : (
        <TableToolbarScope><Panel className="grid gap-3">
        {can('treasury','export')&&<TableExchange><TableDownloadLinks path={`/api/companies/${id}/exports/treasury/checkbooks`}/></TableExchange>}
        {(books.loading?<SkeletonRows/>:books.error?<ErrorState message={errorMessage(books.error)} action={<Button onClick={books.reload}>تلاش مجدد</Button>}/>:<Table caption="دسته‌چک‌ها" emptyContent={<EmptyState title="دسته‌چکی ثبت نشده است" />}><THead><tr><TH>مرجع</TH><TH>بانک</TH><TH>برگ اول</TH><TH>برگ آخر</TH></tr></THead><tbody>{books.data?.length ? books.data.map((row)=><TR key={row.id}><TD>{row.reference}</TD><TD>{refs.banks.data?.find(b=>b.id===row.bank_account_id)?.name??'—'}</TD><TD>{row.first_leaf}</TD><TD>{row.last_leaf}</TD></TR>) : null}</tbody></Table>)}
        </Panel></TableToolbarScope>
      )}
      </div>
    </TabContent>
    <DialogPresence>{creating&&<CheckCreateDialog onClose={()=>setCreating(false)} onCreated={(row)=>router.push(`${base}/checks/${row.id}`)}/>}</DialogPresence>
    <DialogPresence>{bookCreating&&<CheckbookCreateDialog onClose={()=>setBookCreating(false)} onCreated={()=>{setBookCreating(false);books.reload();}}/>}</DialogPresence>
  </>;
}

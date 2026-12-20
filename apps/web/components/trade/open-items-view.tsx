'use client';

import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { ReceiptIcon } from '@phosphor-icons/react/dist/csr/Receipt';
import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { FinanceWorkAction } from '@/components/finance-work/work-case-form';
import { AutomationAction } from '@/components/finance-work/automation-form';
import { Button, ButtonLink } from '@/components/ui/button';
import { TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { masterApi } from '@/lib/api/master-data';
import { stageTwoApi } from '@/lib/api/stage-two';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, tradeOrderPath } from '@/lib/trade-orders';
import type { OrderKind } from '@/lib/api/trade-orders';

export function OpenItemsView({ kind }: { kind: OrderKind }) {
  const { company: { company_id: id }, can } = useCompany();
  const direction = kind === 'sale' ? 'receipt' : 'payment';
  const params = useSearchParams();
  const [date, setDate] = useState(() => journalDateInput(params.get('as_of') ?? undefined));
  const [asOf, setAsOf] = useState(() => journalDateToIso(journalDateInput(params.get('as_of') ?? undefined)) ?? journalDateToIso(journalDateInput())!);
  const [party, setParty] = useState(params.get('counterparty_id') ?? '');
  const [invoiceFilter, setInvoiceFilter] = useState(params.get('invoice') ?? '');
  const [invalidDate, setInvalidDate] = useState(false);
  const query = new URLSearchParams({ as_of: asOf });
  if (party) query.set('counterparty_id', party);
  const parties = useResource(can('counterparties', 'view') ? `open-items-parties:${id}` : null, (signal) => masterApi.list(id, 'counterparty', signal));
  const partyOptions = (parties.data??[]).map(row=>({id:row.id,label:`${row.name} · ${row.code}`}));
  const result = useResource(`open-items:${id}:${direction}:${query}`, (signal) => stageTwoApi.openItems(id, direction, query, signal));
  const buckets:Record<string,string>={current:'سررسیدنشده',no_due_date:'سررسید نامشخص','1_30':'۱ تا ۳۰ روز','31_60':'۳۱ تا ۶۰ روز','61_90':'۶۱ تا ۹۰ روز',over_90:'بیش از ۹۰ روز'};
  const rows=(result.data??[]).filter((row)=>(!invoiceFilter||row.invoice_id===invoiceFilter));
  const title = kind === 'sale' ? 'مطالبات باز' : 'بدهی‌های باز';

  return <>
    <PageHeader icon={<ReceiptIcon size={24} weight="duotone" />} title={title} />
    <TableToolbarScope><Panel className="flex flex-col gap-4">
      {can('settlements', 'import') && <TableExchange>
        <WorkbookImportButton kind="opening-invoices" title="ورود ماندهٔ ریالی صورتحساب‌های افتتاحیه" label="ورود ماندهٔ ریالی افتتاحیه" onConfirmed={result.reload} />
        <WorkbookImportButton kind="opening-foreign-invoices" title="ورود ماندهٔ ارزی صورتحساب‌های افتتاحیه" label="ورود ماندهٔ ارزی افتتاحیه" onConfirmed={result.reload} />
      </TableExchange>}
      <form className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end" onSubmit={(event) => {
        event.preventDefault();
        const value = journalDateToIso(date);
        setInvalidDate(value === null);
        if (value) setAsOf(value);
      }}>
        <TextField id="open-items-as-of" label="تاریخ مبنا (شمسی)" calendar value={date} onChange={(event) => setDate(event.target.value)} error={invalidDate ? 'تاریخ معتبر وارد کنید.' : null} required />

        <Button type="submit">اعمال تاریخ</Button>
      </form>
      {can('settlements', 'export') ? <TableExchange><TableDownloadLinks path={`/api/companies/${id}/exports/settlements/${direction}/open-items`} query={query} /></TableExchange> : null}

      {invoiceFilter && <div className="flex flex-wrap items-center gap-2"><p className="text-sm text-muted">فیلتر صورتحساب مرتبط</p><Button variant="secondary" onClick={()=>setInvoiceFilter('')}>نمایش همهٔ صورتحساب‌ها</Button></div>}
      <Table stickyFirstColumn caption={title} searchScope="all" serverFilters={{ 0: { value: partyOptions.find(row=>row.id===party)?.label??'', options: partyOptions.map(row=>row.label), onChange: value=>setParty(partyOptions.find(row=>row.label===value)?.id??'') } }}
        emptyContent={result.loading ? <SkeletonRows /> : result.error ? <ErrorState message={errorMessage(result.error)} /> : <EmptyState icon={<ReceiptIcon size={40} weight="duotone" />} title="مانده‌ای برای نمایش وجود ندارد" />}>
          <THead><tr><TH type="options">طرف حساب</TH><TH>فاکتور</TH><TH>تاریخ فاکتور</TH><TH>سررسید</TH><TH>مبلغ</TH><TH>تسویه</TH><TH>اعتبار</TH><TH>ماندهٔ باز</TH><TH>روز تأخیر</TH><TH>گروه سنی</TH><TH>ماندهٔ ارزی</TH>{can('reports','create') && <TH>پیگیری</TH>}</tr></THead>
          <tbody>{rows.map((row) => <TR key={row.invoice_id}>
            <TD className="font-medium">{row.counterparty_name}</TD>
            <TD>{row.order_id ? <ButtonLink href={`${tradeOrderPath(id, kind)}/${row.order_id}/documents/invoice/${row.invoice_id}`}>{row.invoice_reference}</ButtonLink> : <bdi>{row.invoice_reference}</bdi>}</TD>
            <TD>{formatDate(row.invoice_date)}</TD><TD>{row.due_date ? formatDate(row.due_date) : 'نامشخص'}</TD>
            <TD>{formatOrderAmount(row.amount_irr)}</TD><TD>{formatOrderAmount(row.settled_irr)}</TD><TD>{formatOrderAmount(row.credited_irr)}</TD><TD>{formatOrderAmount(row.open_irr)}</TD>
            <TD>{row.days_overdue === null ? 'نامشخص' : toPersianDigits(String(row.days_overdue))}</TD><TD>{buckets[row.aging_bucket]??row.aging_bucket}</TD>
            <TD>{row.open_original_amount !== null && row.currency_code ? <bdi>{row.open_original_amount} {row.currency_code}</bdi> : '—'}</TD>
            {can('reports','create') && <TD><div className="flex flex-wrap gap-1">
              {row.open_irr !== '0' && (kind === 'sale' || (row.due_date && row.due_date <= asOf)) && <FinanceWorkAction key={asOf} source={{kind:kind==='sale'?(row.due_date&&row.due_date<=asOf?'collection_due':'collection_followup'):'payment_due',source_id:row.invoice_id,as_of:asOf}} label="ثبت پیگیری"/>}
              {row.open_irr !== '0' && <AutomationAction context={{kind:'invoice',invoice:row,direction}}/>}
            </div></TD>}
          </TR>)}</tbody>
        </Table>
    </Panel></TableToolbarScope>
  </>;
}

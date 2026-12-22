'use client';

import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { ReceiptIcon } from '@phosphor-icons/react/dist/csr/Receipt';
import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { FinanceRowActions } from '@/components/finance-work/finance-row-actions';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { TreasuryRegisterNavigation } from '@/components/treasury/treasury-register-navigation';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportDate } from '@/components/workspace/workspace-report-date';
import { useResource } from '@/hooks/use-resource';
import { masterApi } from '@/lib/api/master-data';
import { stageTwoApi } from '@/lib/api/stage-two';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount, tradeOrderPath } from '@/lib/trade-orders';
import type { OrderKind } from '@/lib/api/trade-orders';

export function OpenItemsView({ kind }: { kind: OrderKind }) {
  const { company: { company_id: id }, can } = useCompany();
  const direction = kind === 'sale' ? 'receipt' : 'payment';
  const params = useSearchParams();

  const asOf = useReportDate('as_of');
  const [party, setParty] = useState(params.get('counterparty_id') ?? '');
  const [invoiceFilter, setInvoiceFilter] = useState(params.get('invoice') ?? '');
  const query = new URLSearchParams({ as_of: asOf });
  if (party) query.set('counterparty_id', party);
  const parties = useResource(can('counterparties', 'view') ? `open-items-parties:${id}` : null, (signal) => masterApi.list(id, 'counterparty', signal));
  const partyOptions = (parties.data??[]).map(row=>({id:row.id,label:`${row.name} · ${row.code}`}));
  const result = useResource(`open-items:${id}:${direction}:${query}`, (signal) => stageTwoApi.openItems(id, direction, query, signal));
  const buckets:Record<string,string>={current:'سررسید‌نشده',no_due_date:'سررسید نامشخص','1_30':'۱ تا ۳۰ روز','31_60':'۳۱ تا ۶۰ روز','61_90':'۶۱ تا ۹۰ روز',over_90:'بیش از ۹۰ روز'};
  const rows=(result.data??[]).filter((row)=>(!invoiceFilter||row.invoice_id===invoiceFilter));
  const title = kind === 'sale' ? 'مطالبات باز' : 'بدهی‌های باز';

  return <>
    <PageHeader icon={<ReceiptIcon size={24} weight="duotone" />} title={title} />
    <TreasuryRegisterNavigation current={kind === 'sale' ? 'receivables' : 'payables'} />
    <TableToolbarScope><Panel className="flex flex-col gap-4">
      {can('settlements', 'import') && <TableExchange>
        <WorkbookImportButton kind="opening-invoices" title="ورود ماندهٔ ریالی صورت‌حساب‌های افتتاحیه" label="ورود ماندهٔ ریالی افتتاحیه" onConfirmed={result.reload} />
        <WorkbookImportButton kind="opening-foreign-invoices" title="ورود ماندهٔ ارزی صورت‌حساب‌های افتتاحیه" label="ورود ماندهٔ ارزی افتتاحیه" onConfirmed={result.reload} />
      </TableExchange>}
      {can('settlements', 'export') ? <TableExchange><TableDownloadLinks path={`/api/companies/${id}/exports/settlements/${direction}/open-items`} query={query} /></TableExchange> : null}

      <Table stickyFirstColumn caption={title} searchScope="all" actions={invoiceFilter ? <Button variant="soft" onClick={()=>setInvoiceFilter('')}>نمایش همهٔ صورت‌حساب‌ها</Button> : undefined} serverFilters={{ 0: { value: partyOptions.find(row=>row.id===party)?.label??'', options: partyOptions.map(row=>row.label), onChange: value=>setParty(partyOptions.find(row=>row.label===value)?.id??'') } }}
        emptyContent={result.loading ? <SkeletonRows /> : result.error ? <ErrorState message={errorMessage(result.error)} /> : <EmptyState icon={<ReceiptIcon size={40} weight="duotone" />} title="مانده‌ای برای نمایش وجود ندارد" />}>
          <THead><tr><TH type="options">طرف حساب</TH><TH>فاکتور</TH><TH>تاریخ فاکتور</TH><TH>سررسید</TH><TH>مبلغ</TH><TH>تسویه</TH><TH>اعتبار</TH><TH>ماندهٔ باز</TH><TH>روز تأخیر</TH><TH>گروه سنی</TH><TH>ماندهٔ ارزی</TH>{can('reports','create') && <TH className="w-px"><span className="sr-only">پیگیری</span></TH>}</tr></THead>
          <tbody>{rows.map((row) => <TR key={row.invoice_id}>
            <TD className="font-medium">{row.counterparty_name}</TD>
            <TD>{row.order_id ? <TableDataLink href={`${tradeOrderPath(id, kind)}/${row.order_id}/documents/invoice/${row.invoice_id}`}>{row.invoice_reference}</TableDataLink> : <bdi>{row.invoice_reference}</bdi>}</TD>
            <TD>{formatDate(row.invoice_date)}</TD><TD>{row.due_date ? formatDate(row.due_date) : 'نامشخص'}</TD>
            <TD>{formatOrderAmount(row.amount_irr)}</TD><TD>{formatOrderAmount(row.settled_irr)}</TD><TD>{formatOrderAmount(row.credited_irr)}</TD><TD>{formatOrderAmount(row.open_irr)}</TD>
            <TD>{row.days_overdue === null ? 'نامشخص' : toPersianDigits(String(row.days_overdue))}</TD><TD>{buckets[row.aging_bucket]??row.aging_bucket}</TD>
            <TD>{row.open_original_amount !== null && row.currency_code ? <bdi>{row.open_original_amount} {row.currency_code}</bdi> : '—'}</TD>
            {can('reports','create') && <TD className="w-px whitespace-nowrap text-end"><FinanceRowActions key={asOf} label={`عملیات ${row.invoice_reference}`}
              work={row.open_irr !== '0' && (kind === 'sale' || (row.due_date && row.due_date <= asOf))
                ? {kind:kind==='sale'?(row.due_date&&row.due_date<=asOf?'collection_due':'collection_followup'):'payment_due',source_id:row.invoice_id,as_of:asOf} : undefined}
              workLabel="ثبت پیگیری" automation={row.open_irr !== '0' ? {kind:'invoice',invoice:row,direction} : undefined} />
            </TD>}
          </TR>)}</tbody>
        </Table>
    </Panel></TableToolbarScope>
  </>;
}

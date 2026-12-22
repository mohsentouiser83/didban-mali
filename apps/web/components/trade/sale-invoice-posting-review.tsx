'use client';

import Link from 'next/link';

import { PanelTitle } from '@/components/ui/panel';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { SaleInvoicePosting, TradePostingScope } from '@/lib/api/trade-documents';
import { formatDate, toPersianDigits } from '@/lib/format';
import { saleInvoiceBillingTimingLabels, tradeDocumentPath } from '@/lib/trade-documents';
import { formatOrderAmount, formatOrderQuantity, withOrderListPage } from '@/lib/trade-orders';

import { PostingJournalEntries } from './posting-journal-entries';
import type { PostingExportActions } from './document-posting-panel';

export function SaleInvoicePostingReview({ posting, scope, listPage, exports }: {
  posting: SaleInvoicePosting;
  scope: TradePostingScope;
  listPage: number;
  exports?: PostingExportActions;
}) {
  const { can } = useCompany();
  const billingTiming = posting.billing_timing ?? 'after_delivery';
  const beforeDelivery = billingTiming === 'before_delivery';
  const canOpenDispatch = can('inventory', 'view');
  const dispatchPath = tradeDocumentPath({ ...scope, kind: 'sale', documentType: 'movement' });
  return (
    <div className="min-w-0 space-y-4">
      <dl className="grid gap-3 text-sm sm:grid-cols-2">
        <div><dt className="text-muted">نسخهٔ سند</dt><dd>{toPersianDigits(String(posting.version))}</dd></div>
        <div><dt className="text-muted">زمان صدور فاکتور</dt><dd>{saleInvoiceBillingTimingLabels[billingTiming]}</dd></div>
        <div><dt className="text-muted">مبلغ دریافتنی</dt><dd className="font-medium tabular-nums">{formatOrderAmount(posting.receivable_irr)}</dd></div>
        {posting.status === 'posted' ? (
          <div>
            <dt className="text-muted">ماندهٔ باز مطالبات</dt>
            <dd className="font-medium tabular-nums">{posting.outstanding_irr === null ? 'نامشخص' : formatOrderAmount(posting.outstanding_irr)}</dd>
          </div>
        ) : null}
        {beforeDelivery && posting.status === 'posted' ? (
          <div>
            <dt className="text-muted">ماندهٔ تعهد تحویلِ صورتحساب‌شده</dt>
            <dd className="font-medium tabular-nums">
              {posting.undelivered_irr == null ? 'نامشخص' : formatOrderAmount(posting.undelivered_irr)}
            </dd>
          </div>
        ) : null}
        <div><dt className="text-muted">مشتری</dt><dd className="wrap-anywhere">{posting.customer_name}</dd></div>
        <div><dt className="text-muted">مرجع فاکتور فروش</dt><dd className="wrap-anywhere"><bdi>{posting.invoice_reference}</bdi></dd></div>
        <div><dt className="text-muted">تاریخ سررسید</dt><dd>{posting.due_date ? formatDate(posting.due_date) : 'نامشخص'}</dd></div>
        <div><dt className="text-muted">مرجع قطعی شدن حق دریافت وجه</dt><dd className="wrap-anywhere whitespace-pre-wrap">{posting.entitlement_evidence}</dd></div>
        {beforeDelivery ? (
          <div><dt className="text-muted">مرجع تعهد تحویل</dt><dd className="wrap-anywhere whitespace-pre-wrap">{posting.delivery_obligation_evidence ?? 'نامشخص'}</dd></div>
        ) : null}
        <div><dt className="text-muted">مبنای ثبت بدون مالیات</dt><dd className="wrap-anywhere whitespace-pre-wrap">{posting.vat_basis}</dd></div>
        <div className="sm:col-span-2">
          <dt className="text-muted">اثر انگشت نسخه</dt>
          <dd className="wrap-anywhere font-mono text-xs"><bdi dir="ltr">{posting.digest}</bdi></dd>
        </div>
      </dl>
      <PanelTitle>{beforeDelivery ? 'اقلام تعهد تحویل' : 'اقلام فاکتور و تطبیق حواله‌ها'}</PanelTitle>
      <Table actions={<>{exports?.lines}{exports?.matches}</>} caption={beforeDelivery ? 'مقدار و مبلغ اقلام فاکتور پیش از تحویل' : 'مقدار و مبلغ فاکتور و انتقال از دارایی قرارداد به حساب دریافتنی'}>
        <THead><tr><TH>کالا</TH><TH>مقدار</TH><TH className="text-end">تخفیف ردیف</TH><TH className="text-end">سهم تخفیف فاکتور</TH><TH className="text-end">مبلغ خالص</TH>{beforeDelivery ? null : <TH>مقدار و مبلغ تطبیق حواله</TH>}</tr></THead>
        <tbody>
          {posting.lines.map((line) => (
            <TR key={line.invoice_line_id}>
              <TD>{line.item_name}</TD>
              <TD className="whitespace-nowrap">{formatOrderQuantity(line.quantity)} {line.unit}</TD>
              <TD>{formatOrderAmount(line.line_discount_irr??'0')}</TD><TD>{formatOrderAmount(line.invoice_discount_irr??'0')}</TD><TD className="whitespace-nowrap text-end">{formatOrderAmount(line.net_irr)}</TD>
              {beforeDelivery ? null : <TD>
                <ul>
                  {line.matches.map((match, index) => (
                    <li key={`${match.dispatch_line_id}-${index}`} className="flex flex-wrap items-center gap-x-2 whitespace-nowrap">
                      {canOpenDispatch && match.dispatch_id ? (
                        <Link className="inline-flex min-h-11 items-center gap-1 font-medium text-primary hover:underline"
                          href={`${withOrderListPage(`${dispatchPath}/${match.dispatch_id}`, listPage)}#document-line-${match.dispatch_line_id}`}>
                          حواله <bdi dir="ltr" className="font-mono text-xs">{match.dispatch_id.slice(0, 8)}</bdi>
                        </Link>
                      ) : <span className="text-muted">حوالهٔ مرتبط</span>}
                      <span>{formatOrderQuantity(match.quantity)} {line.unit} · {formatOrderAmount(match.cleared_irr)}</span>
                    </li>
                  ))}
                </ul>
              </TD>}
            </TR>
          ))}
        </tbody>
      </Table>
      <PostingJournalEntries entries={posting.entries} actions={exports?.entries} caption="بدهکار و بستانکار نسخهٔ سند حسابداری فاکتور فروش" />
    </div>
  );
}

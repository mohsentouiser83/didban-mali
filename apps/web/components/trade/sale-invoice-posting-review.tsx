'use client';
import { DetailField } from '@/components/ui/field';
import { detailIcon } from '@/components/ui/detail';

import { NavigationLink as Link } from '@/components/ui/navigation-motion';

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
        <DetailField label="نسخهٔ سند" icon={detailIcon('version')}>{toPersianDigits(String(posting.version))}</DetailField>
        <DetailField label="زمان صدور فاکتور" icon={detailIcon('date')}>{saleInvoiceBillingTimingLabels[billingTiming]}</DetailField>
        <DetailField label="مبلغ دریافتنی" icon={detailIcon('amount')}><span className="font-medium">{formatOrderAmount(posting.receivable_irr)}</span></DetailField>
        {posting.status === 'posted' ? (
          <DetailField label="ماندهٔ باز مطالبات" icon={detailIcon('balance')}><span className="font-medium">{posting.outstanding_irr === null ? 'نامشخص' : formatOrderAmount(posting.outstanding_irr)}</span></DetailField>
        ) : null}
        {beforeDelivery && posting.status === 'posted' ? (
          <DetailField label="ماندهٔ تعهد تحویلِ صورتحساب‌شده" icon={detailIcon('balance')}><span className="font-medium">
              {posting.undelivered_irr == null ? 'نامشخص' : formatOrderAmount(posting.undelivered_irr)}
            </span></DetailField>
        ) : null}
        <DetailField label="مشتری" icon={detailIcon('person')}>{posting.customer_name}</DetailField>
        <DetailField label="مرجع فاکتور فروش" icon={detailIcon('evidence')}><bdi>{posting.invoice_reference}</bdi></DetailField>
        <DetailField label="تاریخ سررسید" icon={detailIcon('date')}>{posting.due_date ? formatDate(posting.due_date) : 'نامشخص'}</DetailField>
        <DetailField label="مرجع قطعی شدن حق دریافت وجه" icon={detailIcon('evidence')}>{posting.entitlement_evidence}</DetailField>
        {beforeDelivery ? (
          <DetailField label="مرجع تعهد تحویل" icon={detailIcon('evidence')}>{posting.delivery_obligation_evidence ?? 'نامشخص'}</DetailField>
        ) : null}
        <DetailField label="مبنای ثبت بدون مالیات" icon={detailIcon('evidence')}>{posting.vat_basis}</DetailField>
        <DetailField className="sm:col-span-2" label="اثر انگشت نسخه" icon={detailIcon('fingerprint')}><span className="break-all font-mono text-xs" dir="ltr"><bdi dir="ltr">{posting.digest}</bdi></span></DetailField>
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

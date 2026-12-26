'use client';
import { DetailField } from '@/components/ui/field';
import { detailIcon } from '@/components/ui/detail';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';

import { PanelTitle } from '@/components/ui/panel';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import type { PurchaseInvoicePosting, TradePostingScope } from '@/lib/api/trade-documents';
import { formatDate, toPersianDigits } from '@/lib/format';
import { tradeDocumentPath } from '@/lib/trade-documents';
import { formatOrderAmount, formatOrderQuantity, withOrderListPage } from '@/lib/trade-orders';

import { LinkedCostJournalReviews } from './linked-cost-journal-reviews';
import { PostingJournalEntries } from './posting-journal-entries';
import type { PostingExportActions } from './document-posting-panel';

export function PurchaseInvoicePostingReview({ posting, scope, listPage, exports, services = false }: {
  posting: PurchaseInvoicePosting;
  scope: TradePostingScope;
  listPage: number;
  exports?: PostingExportActions;
  services?: boolean;
}) {
  const receiptPath = tradeDocumentPath({ ...scope, kind: 'purchase', documentType: 'movement' });
  return (
    <div className="min-w-0 space-y-4">
      <dl className="grid gap-3 text-sm sm:grid-cols-2">
        <DetailField label="نسخهٔ سند" icon={detailIcon('version')}>{toPersianDigits(String(posting.version))}</DetailField>
        <DetailField label="مبلغ قابل پرداخت" icon={detailIcon('amount')}><span className="font-medium">{formatOrderAmount(posting.payable_irr)}</span></DetailField>
        {posting.currency_code&&posting.original_amount?<><DetailField label="مبلغ ارزی" icon={detailIcon('amount')}>{formatOrderQuantity(posting.original_amount)} <bdi>{posting.currency_code}</bdi></DetailField><DetailField label="نرخ ثبت فاکتور" icon={detailIcon('amount')}>{formatOrderQuantity(posting.rate_irr??"0")} ریال · {posting.rate_source} · نسخه {posting.rate_version}</DetailField></>:null}
        {posting.vat_original_amount!=null?<DetailField label="مالیات ارزی" icon={detailIcon('amount')}>{formatOrderQuantity(posting.vat_original_amount)} <bdi>{posting.currency_code}</bdi></DetailField>:null}
        {posting.status === 'posted' ? (
          <DetailField label="ماندهٔ باز بدهی" icon={detailIcon('balance')}><span className="font-medium">{posting.outstanding_irr === null ? 'نامشخص' : formatOrderAmount(posting.outstanding_irr)} {posting.open_original_amount!=null?<span>· {formatOrderQuantity(posting.open_original_amount)} <bdi>{posting.currency_code}</bdi></span>:null}</span></DetailField>
        ) : null}
        <DetailField label="تأمین‌کننده" icon={detailIcon('person')}>{posting.supplier_name}</DetailField>
        <DetailField label="مرجع فاکتور فروشنده" icon={detailIcon('evidence')}><bdi>{posting.invoice_reference}</bdi></DetailField>
        <DetailField label="تاریخ سررسید" icon={detailIcon('date')}>{posting.due_date ? formatDate(posting.due_date) : 'نامشخص'}</DetailField>
        <DetailField label="مبنای مالیاتی" icon={detailIcon('evidence')}>{posting.vat_basis}</DetailField>
        <DetailField className="sm:col-span-2" label="اثر انگشت نسخه" icon={detailIcon('fingerprint')}><span className="break-all font-mono text-xs" dir="ltr"><bdi dir="ltr">{posting.digest}</bdi></span></DetailField>
      </dl>
      <PanelTitle>{services ? "اقلام خدمات" : "اقلام فاکتور و تطبیق رسید‌ها"}</PanelTitle>
      <Table actions={<>{exports?.lines}{exports?.matches}</>} caption={services ? "اقلام و مبلغ خدمات" : "مقدار و مبلغ فاکتور و تخصیص به رسید‌های ثبت‌شده"}>
        <THead><tr><TH>{services ? "خدمت" : "کالا"}</TH><TH>مقدار</TH><TH className="text-end">مبلغ خالص</TH>{!services && <TH>مقدار و مبلغ تطبیق رسید</TH>}</tr></THead>
        <tbody>
          {posting.lines.map((line) => (
            <TR key={line.invoice_line_id}>
              <TD>{line.item_name}{line.asset_category_id && <span className="block text-muted">دارایی ثابت</span>}</TD>
              <TD className="whitespace-nowrap">{formatOrderQuantity(line.quantity)} {line.unit}</TD>
              <TD className="whitespace-nowrap text-end">{formatOrderAmount(line.net_irr)}</TD>
              {!services && <TD>
                {line.asset_category_id ? '—' : <ul>
                  {line.matches.map((match) => (
                    <li key={match.receipt_line_id} className="flex flex-wrap items-center gap-x-2 whitespace-nowrap">
                      <Link className="inline-flex min-h-11 items-center gap-1 font-medium text-primary hover:underline"
                        href={`${withOrderListPage(`${receiptPath}/${match.receipt_id}`, listPage)}#document-line-${match.receipt_line_id}`}>
                        رسید <bdi dir="ltr" className="font-mono text-xs">{match.receipt_id.slice(0, 8)}</bdi>
                      </Link>
                      <span>{formatOrderQuantity(match.quantity)} {line.unit} · {formatOrderAmount(match.cleared_irr)}</span>
                    </li>
                  ))}
                </ul>}
              </TD>}
            </TR>
          ))}
        </tbody>
      </Table>
      <PostingJournalEntries entries={posting.entries} actions={exports?.entries} caption="بدهکار و بستانکار نسخهٔ سند حسابداری فاکتور خرید" />
      {posting.linked_cost_journals?.length ? <LinkedCostJournalReviews rows={posting.linked_cost_journals}/> : null}
    </div>
  );
}

import Link from 'next/link';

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
        <div><dt className="text-muted">نسخهٔ سند</dt><dd>{toPersianDigits(String(posting.version))}</dd></div>
        <div><dt className="text-muted">مبلغ قابل پرداخت</dt><dd className="font-medium tabular-nums">{formatOrderAmount(posting.payable_irr)}</dd></div>
        {posting.currency_code&&posting.original_amount?<><div><dt className="text-muted">مبلغ ارزی</dt><dd>{formatOrderQuantity(posting.original_amount)} <bdi>{posting.currency_code}</bdi></dd></div><div><dt className="text-muted">نرخ ثبت فاکتور</dt><dd>{formatOrderQuantity(posting.rate_irr??"0")} ریال · {posting.rate_source} · نسخه {posting.rate_version}</dd></div></>:null}
        {posting.vat_original_amount!=null?<div><dt className="text-muted">مالیات ارزی</dt><dd>{formatOrderQuantity(posting.vat_original_amount)} <bdi>{posting.currency_code}</bdi></dd></div>:null}
        {posting.status === 'posted' ? (
          <div>
            <dt className="text-muted">ماندهٔ باز بدهی</dt>
            <dd className="font-medium tabular-nums">{posting.outstanding_irr === null ? 'نامشخص' : formatOrderAmount(posting.outstanding_irr)} {posting.open_original_amount!=null?<span>· {formatOrderQuantity(posting.open_original_amount)} <bdi>{posting.currency_code}</bdi></span>:null}</dd>
          </div>
        ) : null}
        <div><dt className="text-muted">تأمین‌کننده</dt><dd className="wrap-anywhere">{posting.supplier_name}</dd></div>
        <div><dt className="text-muted">مرجع فاکتور فروشنده</dt><dd className="wrap-anywhere"><bdi>{posting.invoice_reference}</bdi></dd></div>
        <div><dt className="text-muted">تاریخ سررسید</dt><dd>{posting.due_date ? formatDate(posting.due_date) : 'نامشخص'}</dd></div>
        <div><dt className="text-muted">مبنای مالیاتی</dt><dd className="wrap-anywhere whitespace-pre-wrap">{posting.vat_basis}</dd></div>
        <div className="sm:col-span-2">
          <dt className="text-muted">اثر انگشت نسخه</dt>
          <dd className="wrap-anywhere font-mono text-xs"><bdi dir="ltr">{posting.digest}</bdi></dd>
        </div>
      </dl>
      <PanelTitle>{services ? "اقلام خدمات" : "اقلام فاکتور و تطبیق رسید‌ها"}</PanelTitle>
      <Table actions={<>{exports?.lines}{exports?.matches}</>} caption={services ? "اقلام و مبلغ خدمات" : "مقدار و مبلغ فاکتور و تخصیص به رسید‌های ثبت‌شده"}>
        <THead><tr><TH>{services ? "خدمت" : "کالا"}</TH><TH>مقدار</TH><TH className="text-end">مبلغ خالص</TH>{!services && <TH>مقدار و مبلغ تطبیق رسید</TH>}</tr></THead>
        <tbody>
          {posting.lines.map((line) => (
            <TR key={line.invoice_line_id}>
              <TD>{line.item_name}</TD>
              <TD className="whitespace-nowrap">{formatOrderQuantity(line.quantity)} {line.unit}</TD>
              <TD className="whitespace-nowrap text-end">{formatOrderAmount(line.net_irr)}</TD>
              {!services && <TD>
                <ul>
                  {line.matches.map((match) => (
                    <li key={match.receipt_line_id} className="flex flex-wrap items-center gap-x-2 whitespace-nowrap">
                      <Link className="inline-flex min-h-11 items-center gap-1 font-medium text-primary hover:underline"
                        href={`${withOrderListPage(`${receiptPath}/${match.receipt_id}`, listPage)}#document-line-${match.receipt_line_id}`}>
                        رسید <bdi dir="ltr" className="font-mono text-xs">{match.receipt_id.slice(0, 8)}</bdi>
                      </Link>
                      <span>{formatOrderQuantity(match.quantity)} {line.unit} · {formatOrderAmount(match.cleared_irr)}</span>
                    </li>
                  ))}
                </ul>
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

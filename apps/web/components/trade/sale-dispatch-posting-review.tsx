'use client';

import Link from 'next/link';

import { PanelTitle } from '@/components/ui/panel';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { SaleDispatchPosting, TradePostingScope } from '@/lib/api/trade-documents';
import { formatDate, toPersianDigits } from '@/lib/format';
import { tradeDocumentPath } from '@/lib/trade-documents';
import { formatOrderAmount, formatOrderQuantity, withOrderListPage } from '@/lib/trade-orders';

import { PostingJournalEntries } from './posting-journal-entries';
import type { PostingExportActions } from './document-posting-panel';

export function SaleDispatchPostingReview({ posting, scope, listPage, exports }: {
  posting: SaleDispatchPosting;
  scope: TradePostingScope;
  listPage: number;
  exports?: PostingExportActions;
}) {
  const { can } = useCompany();
  const posted = posting.status === 'posted';
  const invoiceMatches = can('sales', 'view') ? posting.lines.flatMap((line) => (line.invoice_matches ?? []).map((match) => ({
    ...match, dispatchLineId: line.dispatch_line_id, itemName: line.item_name, unit: line.unit,
  }))) : [];
  const invoicePath = tradeDocumentPath({ ...scope, kind: 'sale', documentType: 'invoice' });
  return (
    <div className="min-w-0 space-y-4">
      <dl className="grid gap-3 text-sm sm:grid-cols-2">
        <div><dt className="text-muted">نسخهٔ سند</dt><dd>{toPersianDigits(String(posting.version))}</dd></div>
        <div><dt className="text-muted">مشتری</dt><dd className="wrap-anywhere">{posting.customer_name}</dd></div>
        <div>
          <dt className="text-muted">{posted ? 'درآمد ثبت‌شده' : 'درآمد این نسخه'}</dt>
          <dd className="font-medium tabular-nums">{formatOrderAmount(posting.revenue_irr)}</dd>
        </div>
        <div>
          <dt className="text-muted">بهای تمام‌شدهٔ کالای فروش‌رفته</dt>
          <dd className="font-medium tabular-nums">{formatOrderAmount(posting.cost_irr)}</dd>
        </div>
        {posted ? (
          <div>
            <dt className="text-muted">ماندهٔ صورتحساب‌نشدهٔ قرارداد</dt>
            <dd className="font-medium tabular-nums">{posting.unbilled_irr === null ? 'نامشخص' : formatOrderAmount(posting.unbilled_irr)}</dd>
          </div>
        ) : null}
        {posted || invoiceMatches.length ? (
          <div>
            <dt className="text-muted">مبلغ تحویلِ صورتحساب‌شده</dt>
            <dd className="font-medium tabular-nums">{formatOrderAmount(posting.billed_irr ?? '0')}</dd>
          </div>
        ) : null}
        <div><dt className="text-muted">مرجع تحویل و انتقال کنترل</dt><dd className="wrap-anywhere whitespace-pre-wrap">{posting.control_evidence}</dd></div>
        <div><dt className="text-muted">مرجع قرارداد و شرط دریافت وجه</dt><dd className="wrap-anywhere whitespace-pre-wrap">{posting.contract_evidence}</dd></div>
        <div><dt className="text-muted">مبنای ثبت بدون مالیات</dt><dd className="wrap-anywhere whitespace-pre-wrap">{posting.vat_basis}</dd></div>
        <div className="sm:col-span-2">
          <dt className="text-muted">اثر انگشت نسخه</dt>
          <dd className="wrap-anywhere font-mono text-xs"><bdi dir="ltr">{posting.digest}</bdi></dd>
        </div>
      </dl>
      <PanelTitle>اقلام حواله و لایه‌های FIFO</PanelTitle>
      <Table actions={<>{exports?.lines}{exports?.layers}{!invoiceMatches.length && exports?.matches}</>} caption="مقدار تحویل، مبلغ فروش و بهای لایه‌های موجودی">
        <THead><tr><TH>کالا</TH><TH>مقدار تحویل</TH><TH className="text-end">درآمد</TH><TH className="text-end">بهای کل</TH><TH>لایه‌های FIFO</TH></tr></THead>
        <tbody>
          {posting.lines.map((line) => (
            <TR key={line.dispatch_line_id}>
              <TD>{line.item_name}</TD>
              <TD className="whitespace-nowrap">{formatOrderQuantity(line.quantity)} {line.unit}</TD>
              <TD className="whitespace-nowrap text-end">{formatOrderAmount(line.revenue_irr)}</TD>
              <TD className="whitespace-nowrap text-end">{formatOrderAmount(line.cost_irr)}</TD>
              <TD>
                <ul className="space-y-2">
                  {line.layers.map((layer, index) => (
                    <li key={`${layer.received_on}-${index}`} className="whitespace-nowrap">
                      <span>ورود <time dateTime={layer.received_on}>{formatDate(layer.received_on)}</time></span>
                      <span className="text-muted"> · {formatOrderQuantity(layer.quantity)} {line.unit} · {formatOrderAmount(layer.cost_irr)}</span>
                    </li>
                  ))}
                </ul>
              </TD>
            </TR>
          ))}
        </tbody>
      </Table>
      {invoiceMatches.length ? (
        <>
          <PanelTitle>فاکتور‌های ثبت‌شدهٔ پیش از تحویل</PanelTitle>
          <Table actions={exports?.matches} caption="مقدار تحویل و مبلغ ایفای تعهد هر فاکتور فروش ثبت‌شده">
            <THead><tr><TH>کالا</TH><TH>فاکتور فروش</TH><TH>مقدار تحویل</TH><TH className="text-end">مبلغ ایفای تعهد</TH></tr></THead>
            <tbody>
              {invoiceMatches.map((match) => (
                <TR key={`${match.dispatchLineId}-${match.invoice_line_id}`}>
                  <TD>{match.itemName}</TD>
                  <TD className="whitespace-nowrap">
                    <Link className="inline-flex min-h-11 items-center gap-1 font-medium text-primary hover:underline"
                      href={`${withOrderListPage(`${invoicePath}/${match.invoice_id}`, listPage)}#document-line-${match.invoice_line_id}`}>
                      فاکتور <bdi dir="ltr" className="font-mono text-xs">{match.invoice_id.slice(0, 8)}</bdi>
                    </Link>
                  </TD>
                  <TD className="whitespace-nowrap">{formatOrderQuantity(match.quantity)} {match.unit}</TD>
                  <TD className="whitespace-nowrap text-end">{formatOrderAmount(match.relieved_irr)}</TD>
                </TR>
              ))}
            </tbody>
          </Table>
        </>
      ) : null}
      {posting.margin_review?<><PanelTitle>کنترل حاشیه سود</PanelTitle><Table caption="حاشیه سود و حداقل مصوب"><THead><tr><TH>کالا</TH><TH>حاشیه سود</TH><TH>حداقل حاشیه واحد</TH><TH>وضعیت</TH></tr></THead><tbody>{posting.margin_review.lines.map((line)=><TR key={line.dispatch_line_id}><TD>{posting.lines.find((row)=>row.dispatch_line_id===line.dispatch_line_id)?.item_name??line.dispatch_line_id}</TD><TD>{formatOrderAmount(line.margin_irr)}</TD><TD>{formatOrderAmount(line.unit_margin_floor_irr)}</TD><TD>{line.below_floor?'کمتر از حداقل':'مجاز'}</TD></TR>)}</tbody></Table>{posting.margin_review.exception_reason?<p>{posting.margin_review.exception_reason}</p>:null}</>:null}
      <PostingJournalEntries entries={posting.entries} actions={exports?.entries} caption="بدهکار و بستانکار نسخهٔ سند حسابداری حواله" />
    </div>
  );
}

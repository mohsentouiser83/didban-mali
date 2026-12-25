'use client';
import { DetailField } from '@/components/ui/field';
import { detailIcon } from '@/components/ui/detail';
import { PanelTitle } from '@/components/ui/panel';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import type { ReceiptPosting } from '@/lib/api/trade-documents';
import { toPersianDigits } from '@/lib/format';
import { formatOrderAmount, formatOrderQuantity } from '@/lib/trade-orders';

import { PostingJournalEntries } from './posting-journal-entries';
import type { PostingExportActions } from './document-posting-panel';

export function ReceiptPostingReview({ posting, exports }: { posting: ReceiptPosting; exports?: PostingExportActions }) {
  const posted = posting.status === 'posted';
  return (
    <div className="min-w-0 space-y-4">
      {posting.in_transit ? <p className="text-sm font-medium">شناخت اولیهٔ کالای در راه · سوابق تحویل فیزیکی در پایین صفحه</p> : null}
      <dl className="grid gap-3 text-sm sm:grid-cols-2">
        <DetailField label="نسخهٔ سند" icon={detailIcon('version')}>{toPersianDigits(String(posting.version))}</DetailField>
        <DetailField label="جمع بهای موقت رسید" icon={detailIcon('amount')}><span className="font-medium">{formatOrderAmount(posting.total_irr)}</span></DetailField>
        <DetailField label="مرجع انتقال کنترل" icon={detailIcon('evidence')}>{posting.control_evidence}</DetailField>
        <DetailField label="مرجع بهای موقت" icon={detailIcon('evidence')}>{posting.cost_evidence}</DetailField>
        <DetailField className="sm:col-span-2" label="اثر انگشت نسخه" icon={detailIcon('fingerprint')}><span className="break-all font-mono text-xs" dir="ltr"><bdi dir="ltr">{posting.digest}</bdi></span></DetailField>
      </dl>
      <PanelTitle>{posting.in_transit ? 'بهای اقلام کالای در راه' : posted ? 'لایه‌های ورودی انبار' : 'بهای اقلام رسید'}</PanelTitle>
      <Table actions={exports?.lines} caption={posted ? 'مقدار و بهای لایه‌های ورودی انبار از این رسید' : 'مقدار و بهای کل اقلام رسید'}>
        <THead><tr><TH>کالا</TH><TH>مقدار رسید</TH><TH className="text-end">بهای کل ردیف</TH></tr></THead>
        <tbody>
          {posting.lines.map((line) => (
            <TR key={line.receipt_line_id}>
              <TD>{line.item_name}</TD>
              <TD className="whitespace-nowrap">{formatOrderQuantity(line.quantity)} {line.unit}</TD>
              <TD className="whitespace-nowrap text-end">{formatOrderAmount(line.value_irr)}</TD>
            </TR>
          ))}
        </tbody>
      </Table>
      <PostingJournalEntries entries={posting.entries} actions={exports?.entries} caption="بدهکار و بستانکار نسخهٔ سند حسابداری رسید" />
    </div>
  );
}

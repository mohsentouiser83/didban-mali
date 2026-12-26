'use client';

import { HashtagIcon as HashIcon } from '@solar-icons/react/linear/hashtag';
import { LinkMinimalisticIcon as LinkSimpleIcon } from '@solar-icons/react/linear/link-minimalistic';
import { BoxIcon as PackageIcon } from '@solar-icons/react/line-duotone/box';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { TagIcon } from '@solar-icons/react/line-duotone/tag';
import { TrashBinTrashIcon as TrashIcon } from '@solar-icons/react/linear/trash-bin-trash';

import { useResource } from '@/hooks/use-resource';
import { useCompany } from '@/components/workspace/company-access-provider';
import { inventoryOperationsApi } from '@/lib/api/inventory-operations';
import { errorMessage } from '@/lib/api/messages';
import { FormMessage } from '@/components/ui/field';
import { InvoiceLineTotal } from './invoice-entry';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import type { useTradeDocumentEditor } from '@/hooks/use-trade-document-editor';
import type { OrderLine } from '@/lib/api/trade-orders';
import { toPersianDigits } from '@/lib/format';
import { availableMatchQuantity, tradeDocumentLineLabel, tradeDocumentLimits, type MatchReference } from '@/lib/trade-documents';
import { formatOrderAmount, formatOrderQuantity } from '@/lib/trade-orders';

type Editor = ReturnType<typeof useTradeDocumentEditor>;

export function DocumentLineFields({ editor, index, orderLines, invoice, matching, references }: {
  editor: Editor;
  index: number;
  orderLines: OrderLine[];
  invoice: boolean;
  matching: boolean;
  references: MatchReference[];
}) {
  const line = editor.lines[index];
  const original = orderLines.find(({ id }) => id === line.order_line_id);
  const {company:{company_id:id},can}=useCompany();
  const lots=useResource(!invoice&&original&&can('inventory','view')?`document-lots:${id}:${original.item_id}`:null,(signal)=>inventoryOperationsApi.lots(id,original!.item_id,signal));
  const row = toPersianDigits(String(index + 1));
  const field = `lines.${index}`;
  const selectedOrderLines = new Set(editor.lines.map((value) => value.order_line_id));
  const itemOptions = orderLines.filter(({ id }) => !invoice || id === line.order_line_id || !selectedOrderLines.has(id)).map((item) => ({
    value: item.id,
    label: `${item.item_name} · ردیف ${toPersianDigits(String(item.position))} · ${formatOrderQuantity(item.quantity)} ${item.unit}`,
  }));
  const selectedMatches = new Set(line.matches.map(({ document_line_id }) => document_line_id));
  const candidates = references.filter(({ line: reference }) => reference.order_line_id === line.order_line_id);
  const available = candidates.some(({ line: reference }) => !selectedMatches.has(reference.id) && availableMatchQuantity(reference));
  const remove = editor.lines.length > 1 && <Button variant="ghost" className="self-end justify-self-end px-0 text-danger"
    aria-label={`حذف ردیف ${row}`} icon={<TrashIcon aria-hidden size={18} />}
    disabled={editor.busy} onClick={() => editor.removeLine(index)} />;
  const showLot = !invoice && Boolean(lots.data?.length);

  const fields = <>
      <div className={invoice
        ? 'grid min-w-0 items-start gap-2 sm:grid-cols-2 @min-[42rem]:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)]'
        : 'grid min-w-0 grid-cols-1 items-start gap-3 sm:grid-cols-2 @min-[36rem]:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_auto]'}>
        <SelectField id={`${editor.prefix}-${field}.order_line_id`} label={`ردیف سفارش ${row}`}
          icon={<PackageIcon size={16} />} required placeholder="انتخاب ردیف سفارش" value={line.order_line_id}
          options={itemOptions} disabled={editor.busy} error={editor.fieldErrors[`${field}.order_line_id`]}
          onChange={(event) => editor.chooseOrderLine(index, event.target.value)} />
        <TextField id={`${editor.prefix}-${field}.quantity`} label={original ? `مقدار (${original.unit})` : 'مقدار'}
          icon={<HashIcon size={16} />} required ltr inputMode="decimal" value={line.quantity} disabled={editor.busy}
          error={editor.fieldErrors[`${field}.quantity`]}
          onChange={(event) => editor.updateLine(index, (value) => ({ ...value, quantity: event.target.value }))} />
        {!invoice && !showLot && remove}
        {showLot && <div className="col-span-full grid min-w-0 grid-cols-[minmax(0,1fr)_auto] gap-3">
          <SelectField id={`${editor.prefix}-${field}.lot_id`} label="سری / بچ کالا"
          value={line.lot_id} placeholder="انتخاب" options={[{value:'',label:'بدون سری'},...(lots.data ?? []).map(lot => ({value:lot.id,label:lot.lot_code}))]}
          onChange={event => editor.updateLine(index, value => ({ ...value, lot_id: event.target.value }))}
          disabled={editor.busy} error={editor.fieldErrors[`${field}.lot_id`]} />
          {remove}
        </div>}
        {lots.error?<FormMessage>{errorMessage(lots.error)}</FormMessage>:null}
        {invoice ? (
          <AmountField id={`${editor.prefix}-${field}.unit_price_irr`} label={`قیمت واحد (${editor.currency||'ریال'})`} icon={<TagIcon size={16} />}
            required value={line.unit_price_irr} disabled={editor.busy} error={editor.fieldErrors[`${field}.unit_price_irr`]??editor.fieldErrors[`${field}.unit_price_currency`]}
            hint={original && !editor.currency ? `قیمت واحد سفارش ${formatOrderAmount(original.unit_price_irr)}` : undefined}
            onValueChange={(unit_price_irr) => editor.updateLine(index, (value) => ({ ...value, unit_price_irr }))} />
        ) : null}
        {invoice && <InvoiceLineTotal quantity={line.quantity} price={line.unit_price_irr} currency={editor.currency} />}
      </div>
      {matching && line.order_line_id && (line.matches.length > 0 || available) ? (
        <div className="flex flex-col gap-3 border-t border-border pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-medium">تطبیق پیشنهادی</h3>
            <Button variant="secondary" icon={<PlusIcon aria-hidden size={18} />}
            disabled={editor.busy || !available || line.matches.length >= tradeDocumentLimits.matchesPerLine || editor.matchCount >= tradeDocumentLimits.matchesPerDocument}
            onClick={() => editor.addMatch(index)}>افزودن تطبیق</Button>
          </div>
          {line.matches.map((match, matchIndex) => {
            const matchField = `${field}.matches.${matchIndex}`;
            const matchRow = toPersianDigits(String(matchIndex + 1));
            const matchOptions = candidates.flatMap(({ document, line: candidate }) => {
              const quantity = availableMatchQuantity(candidate);
              if (candidate.id !== match.document_line_id && (!quantity || selectedMatches.has(candidate.id))) return [];
              return [{
                value: candidate.id,
                label: `${tradeDocumentLineLabel(document, candidate)}${quantity ? ` · قابل‌تطبیق ${formatOrderQuantity(quantity)} ${candidate.unit}` : ''}`,
              }];
            });
            return (
              <div key={match.key} className="grid min-w-0 grid-cols-1 items-start gap-3 rounded-control border border-border bg-surface p-3 @min-[36rem]:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_auto]">
                <SelectField id={`${editor.prefix}-${matchField}.document_line_id`} label={`ردیف سند مرتبط ${matchRow}`} required
                  icon={<LinkSimpleIcon size={16} />} placeholder="انتخاب ردیف سند" options={matchOptions} value={match.document_line_id}
                  disabled={editor.busy} error={editor.fieldErrors[`${matchField}.document_line_id`]}
                  onChange={(event) => editor.updateMatch(index, matchIndex, 'document_line_id', event.target.value)} />
                <TextField id={`${editor.prefix}-${matchField}.quantity`} label="مقدار تطبیق" icon={<HashIcon size={16} />} required ltr
                  inputMode="decimal" value={match.quantity} disabled={editor.busy} error={editor.fieldErrors[`${matchField}.quantity`]}
                  onChange={(event) => editor.updateMatch(index, matchIndex, 'quantity', event.target.value)} />
                <Button className="justify-self-start @min-[36rem]:mt-6" variant="secondary" aria-label={`حذف تطبیق ${matchRow}`}
                  icon={<TrashIcon aria-hidden size={16} />} disabled={editor.busy} onClick={() => editor.removeMatch(index, matchIndex)}>
                  حذف
                </Button>
              </div>
            );
          })}
        </div>
      ) : null}
      {invoice && remove}
  </>;
  return <li aria-label={`ردیف ${row}`} className="space-y-2 py-2 [&_:is(button,input)]:scroll-mt-28 [&_:is(button,input)]:scroll-mb-36">
    {fields}
  </li>;
}

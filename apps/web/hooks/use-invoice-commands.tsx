import { useState } from 'react';
import { ConfirmDialog } from '@/components/ui/dialog';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { commandAmount, doubleQuantity, matchingReferences, parseCopyRequest, rowNumber } from '@/lib/assistant-commands';
import { masterApi } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { listInvoiceRegister, tradeDocumentsApi } from '@/lib/api/trade-documents';
import { tradeOrdersApi } from '@/lib/api/trade-orders';
import { formatDate, toPersianDigits } from '@/lib/format';
import { normalizeNavigationSearch } from '@/lib/settings-catalog';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';
import { useLiveForm } from './use-live-form';
import type { useInvoiceDraft } from './use-invoice-draft';
import { useResource } from './use-resource';

type Draft = ReturnType<typeof useInvoiceDraft>;
type CopyRequest = { name: string; double: boolean };

async function previousSale(id: string, request: CopyRequest, signal: AbortSignal) {
  const parties = await masterApi.options(id, 'counterparty', signal, request.name);
  const matches = matchingReferences(parties, request.name);
  if (matches.length !== 1 || parties.length > 50) return { error: 'نام یا کد دقیق یک مشتری را وارد کنید.' };
  const party = matches[0];
  for (let offset = 0; ; offset += 100) {
    const rows = await listInvoiceRegister(id, 'sale', false, 100, offset, signal);
    for (const row of rows) {
      if (row.status !== 'posted' || normalizeNavigationSearch(row.counterparty_name) !== normalizeNavigationSearch(party.name)) continue;
      const order = await tradeOrdersApi.get(id, 'sale', row.order_id, signal);
      if (order.counterparty_id !== party.id) continue;
      const invoice = await tradeDocumentsApi.get({ companyId: id, orderId: order.id, kind: 'sale', documentType: 'invoice' }, row.invoice_id, signal);
      if (invoice.status !== 'posted' || !invoice.warehouse_id || invoice.currency_code) {
        return { error: 'برای این فاکتور، اقلام و ارز را در فرم بررسی و وارد کنید.' };
      }
      const lines = invoice.lines.map(line => {
        const quantity = request.double ? doubleQuantity(line.quantity) : parseOrderDecimal(line.quantity);
        const price = parseOrderDecimal(line.unit_price_irr ?? '');
        const source = order.lines.find(item => item.id === line.order_line_id);
        return source && quantity && price !== null ? { itemId: source.item_id, price, quantity, name: line.item_name } : null;
      });
      if (!lines.length || lines.some(line => !line)) return { error: 'اقلام فاکتور قبلی به بررسی دستی نیاز دارند.' };
      return { invoice, party, branch: invoice.branch_id ?? '', warehouse: invoice.warehouse_id,
        lines: lines.filter(line => line !== null) };
    }
    if (rows.length < 100) return { error: 'فاکتور فروش ثبت‌شده‌ای برای این مشتری پیدا نشد.' };
  }
}

export function useInvoiceCommands(draft: Draft, sale: boolean, enabled: boolean, initial?: CopyRequest) {
  const { company: { company_id: id }, can } = useCompany();
  const [copy, setCopy] = useState<CopyRequest | undefined>(initial);
  const canCopy = sale && can('sales', 'view') && can('sales', 'create') && can('warehouses', 'view');
  const previous = useResource(copy && canCopy ? JSON.stringify([id, copy]) : null, signal => previousSale(id, copy!, signal));
  const source = previous.data;
  const data = draft.options.data;
  const available = !!data && !draft.options.loading && !draft.options.error && !draft.warehouses.loading && !draft.warehouses.error;
  const close = () => setCopy(undefined);
  const ready = source?.invoice && !previous.loading && !previous.error && available && canCopy;
  const eligible = ready && draft.warehouses.data?.some(row => row.id === source.warehouse && (!row.branch_id || row.branch_id === source.branch))
    && (!source.branch || data?.branches.some(row => row.id === source.branch));
  useLiveForm(enabled, draft.busy, command => {
    if (!available || !data) return;
    if (/^(?:ثبتش کن|ذخیره کن|ثبت کن|ذخیره پیش نویس)$/.test(command)) {
      return { text: 'پس از بررسی فاکتور، «ذخیرهٔ پیش‌نویس» را در فرم بزنید.' };
    }
    if (/^(?:جمع|مبلغ کل|جمع فاکتور|جمع اقلام)(?: چقدره| چقدر است| رو بگو)?$/.test(command)) {
      return { text: draft.subtotal === null ? 'برای محاسبهٔ جمع، اقلام را کامل کنید.'
        : 'جمع اقلام پیش از مالیات ' + (draft.currency ? formatOrderQuantity(draft.subtotal) + ' ' + draft.currency : formatOrderAmount(draft.subtotal)) };
    }
    const repeat = parseCopyRequest(command);
    if (repeat && !canCopy) return { text: 'برای مشاهدهٔ فاکتور قبلی به دسترسی فروش و انبار نیاز دارید.' };
    if (repeat && canCopy) {
      if (draft.currency || draft.costs.length) return { text: 'برای استفاده از فاکتور قبلی، یک فرم جدید باز کنید.' };
      setCopy(repeat);
      return { text: 'فاکتور قبلی را بررسی کنید و برای جایگزینی اقلام، تأیید کنید.' };
    }
    const select = /^(مشتری|طرف حساب|تامین کننده|تأمین کننده|کالا|انبار)(?: ردیف (\S+))?(?: رو| را)? (?:بذار |بگذار |انتخاب کن |به )?(.+?)?(?: رو انتخاب کن| انتخاب کن| تغییر بده| کن)?$/.exec(command);
    if (select && select[3]) {
      const [, field, position, name] = select;
      if (field === 'مشتری' && !sale || field.includes('کننده') && sale) return { text: 'طرف حساب را با نوع فاکتور تطبیق دهید.' };
      const rows = field === 'کالا' ? data.items : field === 'انبار' ? draft.eligible : data.parties;
      const matches = matchingReferences(rows, name);
      if (matches.length !== 1 || (field !== 'انبار' && rows.length > 50)) {
        return { text: 'نام یا کد را از فهرست فرم انتخاب کنید.', options: matches.slice(0, 5).map(row => field + ' ' + row.code) };
      }
      const choice = matches[0];
      if (field === 'کالا') {
        const line = draft.lines[position ? rowNumber(position) - 1 : 0];
        if (!line || (!position && draft.lines.length > 1)) return { text: 'شمارهٔ ردیف کالا را مشخص کنید.' };
        draft.update(line.key, { itemId: choice.id });
      } else if (field === 'انبار') draft.changeWarehouse(choice.id);
      else draft.changeParty(choice.id);
      return { text: field + ' · ' + choice.name + ' · ' + choice.code };
    }
    if (/^(?:یک )?ردیف (?:جدید|اضافه کن|جدید اضافه کن)$/.test(command)) {
      if (draft.lines.length >= 100) return { text: 'حداکثر ۱۰۰ ردیف مجاز است.' };
      draft.addLine();
      return { text: 'ردیف جدید اضافه شد.' };
    }
    const change = /^(قیمت(?: واحد)?|تعداد|مقدار)(?: ردیف (\S+))?(?: رو| را)? (?:به |بذار |بگذار )?([\d.,٬٫]+)(?: (ریال|تومان))?(?: کن| بزن| تغییر بده| بذار| بگذار)?$/.exec(command);
    if (change) {
      const [, field, position, raw, unit] = change;
      const index = position ? rowNumber(position) - 1 : 0;
      const line = draft.lines[index];
      if (!line || (!position && draft.lines.length > 1)) return { text: 'شمارهٔ ردیف را مشخص کنید.' };
      const price = field.startsWith('قیمت');
      if (unit && (!price || draft.currency)) return { text: 'واحد را با فرم تطبیق دهید.' };
      const value = parseOrderDecimal(commandAmount(raw, unit) ?? '');
      if (value === null || (!price && value === '0')) return { text: 'عدد را بررسی کنید.' };
      const old = price ? line.price : line.quantity;
      draft.update(line.key, price ? { price: value } : { quantity: value });
      const format = price && !draft.currency ? formatOrderAmount : formatOrderQuantity;
      return { text: field + ' ردیف ' + toPersianDigits(String(index + 1)) + ' · ' + (old ? format(old) : 'خالی') + ' ← ' + format(value) };
    }
  });
  return <ConfirmDialog open={!!copy && canCopy && enabled} title="اقلام فاکتور قبلی" onCancel={close} confirmLabel="جایگزینی اقلام"
    confirmDisabled={!eligible} onConfirm={() => {
      if (!eligible || !source?.invoice) return;
      draft.copyInvoice({ ...source, party: source.party.id });
      close();
    }} description={previous.loading ? <SkeletonRows /> : previous.error ? <ErrorState message={errorMessage(previous.error)} />
      : source?.invoice ? <>
        <p>{source.party.name} · {source.party.code}</p>
        <p>{formatDate(source.invoice.document_date)} · {source.invoice.number ?? source.invoice.id.slice(0, 8)} · نسخهٔ {toPersianDigits(String(source.invoice.version))}</p>
        <p>{source.invoice.warehouse_name}</p>
        {source.lines.map((line, index) => <p key={index}>{line.name} · {formatOrderQuantity(line.quantity)} × {formatOrderAmount(line.price)}</p>)}
        <p className="text-warning">{eligible ? 'مشتری، شعبه، انبار و اقلام فعلی جایگزین می‌شوند.' : 'شعبه یا انبار این فاکتور در دسترس نیست.'}</p>
      </> : source?.error} />;
}

'use client';

import { useState } from 'react';
import { assistantApi, type Intake } from '@/lib/api/assistant';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { Button, ButtonLink } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { formatJournalAmount } from '@/lib/journal-format';
import { formatDate } from '@/lib/format';
import { errorMessage } from '@/lib/api/messages';

const fields: Record<string, string> = {
  invoice_reference: 'شماره صورت‌حساب', counterparty: 'طرف حساب', invoice_date: 'تاریخ صورت‌حساب', total: 'مبلغ کل', line: 'ردیف کالا', account_hint: 'حساب پیشنهادی',
  order_id: 'سفارش', warehouse_id: 'انبار', document_date: 'تاریخ صورت‌حساب', order_line_id: 'ردیف سفارش', quantity: 'مقدار', unit_price_irr: 'بهای واحد ریال', movement_line_id: 'ردیف گردش انبار', matched_quantity: 'مقدار تطبیق',
};

const limitationLabels: Record<string, string> = {
  exact_text_candidates_require_review: 'گزینه‌های تطبیق‌یافته با متن مدرک به بازبینی نیاز دارند.',
  reported_totals_unverified: 'مبالغ استخراج‌شده هنوز تأیید نشده‌اند.',
  model_field_evidence_unavailable: 'شواهد استخراج‌شدهٔ مدل در دسترس نیست.',
  candidate_limit_reached: 'فهرست گزینه‌ها به سقف نمایش رسیده است.',
};

export function InvoiceSourceReview({ sourceId, onClose, onUpdated }: { sourceId: string; onClose: () => void; onUpdated: () => void }) {
  const { company } = useCompany();
  const id = company.company_id;
  const source = useResource(`invoice-source:${id}:${sourceId}`, (signal) => assistantApi.intake(id, sourceId, signal));
  const snapshot = source.data?.snapshot;
  const hints = useResource(source.data && source.data.status !== 'queued' ? `invoice-hints:${id}:${sourceId}:${source.data.version}` : null,
    (signal) => assistantApi.intakeHints(id, source.data!, signal));
  return <Dialog open title="بازبینی مدرک صورت‌حساب" onClose={onClose} size="lg"
    footer={<Button variant="secondary" busy={source.loading} onClick={source.reload}>تازه‌سازی</Button>}>
    <div className="space-y-3">
      <ButtonLink href={assistantApi.sourceUrl(id, sourceId)} download prefetch={false}>دریافت فایل اصلی</ButtonLink>
      {source.loading && !source.data ? <SkeletonRows rows={3} /> : source.error ? <ErrorState message={errorMessage(source.error)} /> : null}
      {source.data && <p className="text-sm text-muted">نسخهٔ مدرک {source.data.version.toLocaleString('fa-IR')}</p>}
      {source.data?.status === 'queued' && <p role="status">در انتظار پردازش مدرک</p>}
      {source.data?.status === 'model_unavailable' && <p role="status" className="text-warning">استخراج خودکار در دسترس نیست. داده‌ها را از مدرک اصلی بررسی کنید.</p>}
      {snapshot?.model_version && <p className="text-xs text-muted">نسخهٔ مدل: {snapshot.model_version}</p>}
      {snapshot?.extraction?.fields.map((field, index) => <div key={index} className="rounded-control border border-border p-3 text-sm">
        <p className="font-medium">{fields[field.field] ?? field.field} · {field.value}</p>
        <p className="text-muted">{field.evidence} · صفحهٔ {field.page.toLocaleString('fa-IR')}</p>
      </div>)}
      {hints.loading && <SkeletonRows rows={1} label="در حال تطبیق مدرک" />}
      {!!hints.error && <p role="alert" className="text-sm text-danger">{errorMessage(hints.error)}</p>}
      {hints.data && <div className="space-y-2 text-sm">
        {hints.data.counterparties.length > 0 && <p>طرف حساب احتمالی: {hints.data.counterparties.map((row) => row.name).join('، ')}</p>}
        {hints.data.accounts.length > 0 && <p>حساب احتمالی: {hints.data.accounts.map((row) => `${row.code} · ${row.name}`).join('، ')}</p>}
        {hints.data.possible_duplicates.map((row) => <p key={row.invoice_id} className="rounded-control bg-warning-soft p-2 text-warning">صورت‌حساب احتمالاً تکراری · {row.reference} · {formatDate(row.document_date)} · {formatJournalAmount(row.booked_amount_irr, 'IRR')} ریال</p>)}
        {hints.data.limitations.map((limit) => <p key={limit} className="text-warning">{limitationLabels[limit] ?? limit}</p>)}
      </div>}
      {snapshot?.extraction?.questions.map((question, index) => <p key={index} className="text-sm text-warning">{question}</p>)}
      {source.data && snapshot?.workbook?.status === 'mapping_required' && <WorkbookMapping key={source.data.version} source={source.data} onMapped={(next) => { source.setData(next); onUpdated(); }} />}
      {snapshot?.workbook?.status === 'rows_require_review' && <p className="text-sm text-warning">ردیف‌های فایل به بازبینی نیاز دارند. برای تکمیل اطلاعات از سؤال‌های صورت‌حساب استفاده کنید.</p>}
      {snapshot?.workbook?.rows?.map((row) => <div key={row.row} className="rounded-control border border-border p-3 text-sm">
        <p className="font-medium">ردیف {row.row.toLocaleString('fa-IR')}</p>
        <dl className="my-2 space-y-1">{Object.entries(row.values).map(([field, value]) => <div key={field} className="flex flex-wrap justify-between gap-2"><dt>{fields[field] ?? field}</dt><dd className="break-all">{value ?? '—'}</dd></div>)}</dl>
        {row.errors.length > 0 && <p className="text-danger">مقادیر نامعتبر یا ناقص: {row.errors.map((error) => fields[error.field ?? ''] ?? error.field ?? 'ردیف').join('، ')}</p>}
      </div>)}
    </div>
  </Dialog>;
}

function WorkbookMapping({ source, onMapped }: { source: Intake; onMapped: (next: Intake) => void }) {
  const { company } = useCompany();
  const sheets = source.snapshot.workbook?.sheets ?? [];
  const [sheet, setSheet] = useState(sheets[0]?.name ?? '');
  const [header, setHeader] = useState('1');
  const [columns, setColumns] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const headers = sheets.find((item) => item.name === sheet)?.header_rows[Number(header) - 1] ?? [];
  const names = ['order_id', 'warehouse_id', 'document_date', 'order_line_id', 'quantity', 'unit_price_irr', 'movement_line_id', 'matched_quantity'];
  async function save() {
    setBusy(true); setError('');
    try {
      onMapped(await assistantApi.mapWorkbook(company.company_id, source, { sheet, header_row: Number(header), columns: Object.fromEntries(Object.entries(columns).filter(([, value]) => value).map(([name,value]) => [name, Number(value)])) }));
    } catch (err) { setError(errorMessage(err)); }
    finally { setBusy(false); }
  }
  return <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); void save(); }}>
    <SelectField id="intake-sheet" label="برگهٔ اکسل" value={sheet} onChange={(e) => { setSheet(e.target.value); setHeader('1'); setColumns({}); }} options={sheets.map((item) => ({ value: item.name, label: item.name }))} />
    <SelectField id="intake-header" label="ردیف سربرگ" value={header} onChange={(e) => { setHeader(e.target.value); setColumns({}); }}
      options={(sheets.find((item) => item.name === sheet)?.header_rows ?? []).map((_, index) => ({ value: String(index + 1), label: (index + 1).toLocaleString('fa-IR') }))} />
    {names.map((name, index) => <SelectField key={name} id={`intake-col-${name}`} label={fields[name]} required={index < 6} placeholder="انتخاب ستون" value={columns[name] ?? ''}
      onChange={(e) => setColumns((current) => ({ ...current, [name]: e.target.value }))} options={[...(index >= 6 ? [{ value: '', label: 'بدون ستون' }] : []), ...headers.map((value, index) => ({ value: String(index + 1), label: `${(index + 1).toLocaleString('fa-IR')} · ${value}` }))]} />)}
    {error && <p role="alert" className="text-danger text-sm">{error}</p>}
    <Button type="submit" busy={busy}>ذخیرهٔ تطبیق ستون‌ها</Button>
  </form>;
}

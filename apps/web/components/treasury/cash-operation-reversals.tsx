'use client';
import { detailIcon } from '@/components/ui/detail';

import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, ConfirmDialog, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextAreaField, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { treasuryDocumentsApi, type DocumentReversal, type TreasuryDocument } from '@/lib/api/treasury-documents';
import { formatDate, toPersianDigits } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { DocumentEntries } from './document-entries';

export function CashOperationReversals({ record, onUpdated }: { record: TreasuryDocument; onUpdated: () => void }) {
  const { company: { company_id: id }, can } = useCompany();
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState<DocumentReversal | null>(null);
  const reversals = useResource(`cash-reversals:${id}:${record.id}`, (signal) => treasuryDocumentsApi.reversals(id, record.id, signal));
  const prepare = record.status === 'posted' && can('treasury_documents','create') && can('journals','create');
  const post = record.status === 'posted' && can('treasury_documents','approve') && can('journals','approve') && can('journals','post');

  return <Panel className="grid gap-3">
    <div className="flex flex-wrap justify-between items-center gap-2"><PanelTitle>برگشت عملیات</PanelTitle>
      {prepare && <Button icon={detailIcon('transfer')} variant="destructive" onClick={() => setCreating(true)}>آماده‌سازی برگشت</Button>}</div>
    {reversals.loading ? <SkeletonRows rows={2} /> : reversals.error ? <ErrorState message={errorMessage(reversals.error)} action={<Button onClick={reversals.reload}>تلاش مجدد</Button>} /> :
      !reversals.data?.length ? <p className="text-sm text-muted">برگشتی ثبت نشده است.</p> :
      reversals.data.map((row) => <div key={row.id} className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-border bg-surface p-3">
        <div><p>{formatDate(row.document_date)}</p><p className="text-sm text-muted">{row.reason}</p></div>
        <div className="flex items-center gap-2"><Badge tone={row.posted ? 'success' : 'warning'}>{row.posted ? 'ثبت قطعی' : record.status === 'reversed' ? 'پیش‌نویس بدون اثر' : 'پیش‌نویس'}</Badge>
          <Button icon={detailIcon('review')} variant="soft" onClick={() => setSelected(row)}>بررسی سند</Button></div>
      </div>)}
    <DialogPresence>{creating && <ReversalPrepare record={record} onClose={() => setCreating(false)} onSaved={(row) => { setCreating(false); setSelected(row); reversals.reload(); }} />}</DialogPresence>
    <DialogPresence>{selected && <ReversalReview record={record} reversal={selected} canPost={post} onClose={() => setSelected(null)}
      onSaved={(row) => { setSelected(row); reversals.reload(); onUpdated(); }} />}</DialogPresence>
  </Panel>;
}

function ReversalPrepare({ record, onClose, onSaved }: { record: TreasuryDocument; onClose: () => void; onSaved: (row: DocumentReversal) => void }) {
  const { company: { company_id: id } } = useCompany();
  const [date, setDate] = useState(() => journalDateInput(record.document_date));
  const [reason, setReason] = useState('');
  const key = useTradeDraftRequestKey();
  const { busy, reject, fieldErrors, formError, submit } = useFormSubmit('cash-reversal');
  const toast = useToast();
  async function save() {
    const iso = journalDateToIso(date);
    const invalidDate = !iso || iso < record.document_date;
    if (invalidDate || !reason.trim()) {
      reject({
        ...(invalidDate ? { document_date: 'تاریخ برگشت باید در تاریخ سند یا پس از آن باشد.' } : {}),
        ...(!reason.trim() ? { reason: 'علت برگشت را وارد کنید.' } : {}),
      });
      return;
    }
    const body = { document_date: iso, reason: reason.trim() };
    const result = await submit(() => treasuryDocumentsApi.prepareReversal(id, record.id, body, key(body)));
    if (result) { toast.success('پیش‌نویس برگشت آماده شد.'); onSaved(result); }
  }
  return <Dialog open title="آماده‌سازی سند برگشت" onClose={() => { if (!busy) onClose(); }} footer={<Button busy={busy} onClick={save}>آماده‌سازی پیش‌نویس</Button>}>
    <div className="grid gap-4"><TextField id="cash-reversal-document_date" label="تاریخ برگشت (شمسی)" calendar ltr required value={date} onChange={(event) => setDate(event.target.value)} error={fieldErrors.document_date} />
      <TextAreaField id="cash-reversal-reason" label="علت برگشت" required value={reason} maxLength={240} onChange={(event) => setReason(event.target.value)} error={fieldErrors.reason} />
      <FormMessage>{formError}</FormMessage></div>
  </Dialog>;
}

function ReversalReview({ record, reversal, canPost, onClose, onSaved }: {
  record: TreasuryDocument; reversal: DocumentReversal; canPost: boolean; onClose: () => void; onSaved: (row: DocumentReversal) => void;
}) {
  const { company: { company_id: id } } = useCompany();
  const [confirm, setConfirm] = useState(false);
  const { busy, formError, submit, clearErrors } = useFormSubmit('cash-reversal-review');
  const toast = useToast();
  async function post() {
    const result = await submit(() => treasuryDocumentsApi.postReversal(id, record.id, reversal));
    if (result) { setConfirm(false); toast.success('سند برگشت ثبت قطعی شد.'); onSaved(result); }
  }
  return <Dialog open placement="end" title="بررسی سند برگشت" onClose={() => { if (!busy) onClose(); }}
    footer={canPost && !reversal.posted ? <Button variant="destructive" disabled={busy} onClick={() => { clearErrors(); setConfirm(true); }}>تأیید و ثبت قطعی برگشت</Button> : undefined}>
    <div className="grid gap-4">
      <p className="text-sm">{formatDate(reversal.document_date)} · نسخهٔ {toPersianDigits(String(reversal.version))}</p><p>{reversal.reason}</p>
      <DocumentEntries entries={reversal.entries} /><ButtonLink icon={detailIcon('evidence')} variant="soft" className="justify-self-start" href={`/companies/${id}/journals/${reversal.id}`}>مشاهدهٔ سند</ButtonLink>
    </div>
    <DialogPresence>{confirm && <ConfirmDialog open destructive busy={busy} title="تأیید ثبت قطعی برگشت" confirmLabel="ثبت قطعی برگشت"
      description={<p>{record.reference} · نسخهٔ {toPersianDigits(String(reversal.version))}</p>}
      onConfirm={post} onCancel={() => { if (!busy) { setConfirm(false); clearErrors(); } }} error={formError} />}</DialogPresence>
  </Dialog>;
}

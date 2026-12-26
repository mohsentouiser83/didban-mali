'use client';
import { detailIcon } from '@/components/ui/detail';

import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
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
import { treasuryApi, type TransferReversal, type TreasuryTransfer } from '@/lib/api/treasury';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { TreasuryStageReview } from './treasury-stage-review';

export function TransferReversalPanel({ transfer, onUpdated }: {
  transfer: TreasuryTransfer;
  onUpdated: () => void;
}) {
  const { company: { company_id: id }, can } = useCompany();
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState<TransferReversal | null>(null);
  const reversals = useResource(`transfer-reversals:${id}:${transfer.id}`, (signal) => treasuryApi.reversals(id, transfer.id, signal));
  const canCreate = transfer.status === 'received' && can('treasury_transfers', 'create') && can('journals', 'create');
  const canPost = transfer.status === 'received' && can('treasury_transfers', 'approve') && can('journals', 'approve') && can('journals', 'post');

  return <Panel className="flex flex-col gap-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <PanelTitle>برگشت انتقال</PanelTitle>
      {canCreate && reversals.data && !reversals.loading && !reversals.error && <Button icon={detailIcon('transfer')} variant="destructive" onClick={() => setCreating(true)}>آماده‌سازی برگشت</Button>}
    </div>
    {reversals.loading ? <SkeletonRows rows={2} /> : reversals.error ? <ErrorState message={errorMessage(reversals.error)} action={<Button onClick={reversals.reload}>تلاش مجدد</Button>} /> :
      !reversals.data?.length ? <p className="text-sm text-muted">برگشتی ثبت نشده است.</p> :
        reversals.data.map((reversal) => <div key={reversal.id} className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-border bg-surface p-3">
          <div className="grid gap-1"><span className="font-medium">{formatDate(reversal.document_date)}</span><p className="text-sm">{reversal.reason}</p></div>
          <div className="flex flex-wrap items-center gap-2"><Badge tone={reversal.dispatch_reversal.status === 'posted' ? 'success' : 'warning'}>
            {reversal.dispatch_reversal.status === 'posted' ? 'ثبت قطعی برگشت' : transfer.status === 'reversed' ? 'پیش‌نویس بدون اثر' : 'پیش‌نویس برگشت'}
          </Badge><Button icon={detailIcon('review')} variant="soft" onClick={() => setSelected(reversal)}>بررسی اسناد</Button></div>
        </div>)}
    <DialogPresence>{creating && <ReversalPreparation transfer={transfer} onClose={() => setCreating(false)} onCreated={(reversal) => {
      setCreating(false); setSelected(reversal); reversals.reload();
    }} />}</DialogPresence>
    <DialogPresence>{selected && <ReversalReview transfer={transfer} reversal={selected} canPost={canPost}
      onClose={() => setSelected(null)} onPosted={(reversal) => {
        setSelected(reversal); reversals.reload(); onUpdated();
      }} />}</DialogPresence>
  </Panel>;
}

function ReversalPreparation({ transfer, onClose, onCreated }: {
  transfer: TreasuryTransfer;
  onClose: () => void;
  onCreated: (reversal: TransferReversal) => void;
}) {
  const { company: { company_id: id } } = useCompany();
  const [date, setDate] = useState(() => journalDateInput(transfer.receipt?.stage_date ?? transfer.transfer_date));
  const [reason, setReason] = useState('');
  const request = useTradeDraftRequestKey();
  const { busy, fieldErrors, formError, reject, submit } = useFormSubmit('transfer-reversal');
  const toast = useToast();

  async function save() {
    const iso = journalDateToIso(date);
    const invalidDate = !iso || iso < (transfer.receipt?.stage_date ?? transfer.transfer_date);
    if (invalidDate || !reason.trim() || !iso) {
      reject({ ...(invalidDate ? { document_date: 'تاریخ برگشت باید در تاریخ دریافت یا پس از آن باشد.' } : {}),
        ...(!reason.trim() ? { reason: 'علت برگشت را وارد کنید.' } : {}) });
      return;
    }
    const body = { document_date: iso, reason: reason.trim() };
    const result = await submit(() => treasuryApi.prepareReversal(id, transfer.id, body, request(body)));
    if (result) {
      toast.success('پیش‌نویس هر دو سند برگشت آماده شد.');
      onCreated(result);
    }
  }

  return <Dialog open title="آماده‌سازی برگشت انتقال" onClose={() => { if (!busy) onClose(); }}
    footer={<Button busy={busy} busyLabel="در حال آماده‌سازی" onClick={save}>آماده‌سازی دو سند برگشت</Button>}>
    <div className="grid gap-4">
      <TextField id="transfer-reversal-document_date" label="تاریخ برگشت (شمسی)" calendar required ltr value={date} onChange={(event) => setDate(event.target.value)} error={fieldErrors.document_date} />
      <TextAreaField id="transfer-reversal-reason" label="علت برگشت" required maxLength={240} value={reason} onChange={(event) => setReason(event.target.value)} error={fieldErrors.reason} />
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}

function ReversalReview({ transfer, reversal, canPost, onClose, onPosted }: {
  transfer: TreasuryTransfer;
  reversal: TransferReversal;
  canPost: boolean;
  onClose: () => void;
  onPosted: (reversal: TransferReversal) => void;
}) {
  const { company: { company_id: id } } = useCompany();
  const [confirm, setConfirm] = useState(false);
  const { busy, formError, submit, clearErrors } = useFormSubmit('transfer-reversal-approval');
  const toast = useToast();

  async function post() {
    const result = await submit(() => treasuryApi.postReversal(id, transfer.id, reversal));
    if (result) {
      setConfirm(false);
      toast.success('هر دو سند برگشت ثبت قطعی شدند.');
      onPosted(result);
    }
  }

  return <Dialog open size="lg" placement="end" title="بررسی برگشت انتقال" onClose={() => { if (!busy) onClose(); }}
    footer={canPost && reversal.dispatch_reversal.status === 'draft' ? <Button variant="destructive" onClick={() => { clearErrors(); setConfirm(true); }}>تأیید و ثبت قطعی برگشت</Button> : undefined}>
    <div className="grid gap-5">
      <p className="text-sm">{formatDate(reversal.document_date)} · {reversal.reason}</p>
      <section className="grid gap-3"><h3 className="font-medium">سند برگشت خروج وجه</h3><TreasuryStageReview companyId={id} stage={reversal.dispatch_reversal} /></section>
      <section className="grid gap-3"><h3 className="font-medium">سند برگشت دریافت وجه</h3><TreasuryStageReview companyId={id} stage={reversal.receipt_reversal} /></section>
    </div>
    <DialogPresence>{confirm && <ConfirmDialog open destructive busy={busy} onCancel={() => { if (!busy) { setConfirm(false); clearErrors(); } }} onConfirm={post}
      title="تأیید قطعی برگشت انتقال" description="هر دو سند برگشتِ خروج و دریافت با نسخه‌های بررسی‌شده ثبت قطعی می‌شوند."
      confirmLabel="ثبت قطعی برگشت" error={formError} />}</DialogPresence>
  </Dialog>;
}

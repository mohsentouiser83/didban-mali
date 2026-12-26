'use client';
import { detailIcon } from '@/components/ui/detail';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { DialogPresence, ConfirmDialog } from '@/components/ui/dialog';
import { FormMessage, TextAreaField, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { treasuryApi, type TreasuryTransfer, type TransferStage, type TreasuryStage } from '@/lib/api/treasury';
import { formatDate, toPersianDigits } from '@/lib/format';
import { journalDateInput, journalDateToIso, tehranIsoToday } from '@/lib/journal-format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { TreasuryStageReview } from './treasury-stage-review';

export function TransferStagePanel({ record, kind, onUpdated }: {
  record: TreasuryTransfer;
  kind: TransferStage;
  onUpdated: (record: TreasuryTransfer) => void;
}) {
  const { company: { company_id: id }, can } = useCompany();
  const stage = record[kind];
  const title = kind === 'dispatch' ? 'خروج وجه از مبدأ' : 'دریافت وجه در مقصد';
  const [evidence, setEvidence] = useState(stage?.evidence ?? '');
  const [date, setDate] = useState(() => journalDateInput(stage?.stage_date ?? (kind === 'dispatch' || record.transfer_date > tehranIsoToday() ? record.transfer_date : undefined)));
  const [confirm, setConfirm] = useState<TreasuryStage | null>(null);
  const { fieldErrors, formError, busy, reject, submit, clearErrors } = useFormSubmit(`transfer-${kind}`);
  const toast = useToast();
  const hasJournalView = can('journals', 'view');
  const ready = record.status !== 'reversed' && (kind === 'dispatch' || record.dispatch?.status === 'posted');
  const canPrepare = ready && stage?.status !== 'posted' && can('treasury_transfers', 'create') && can('journals', 'create') && hasJournalView;
  const canPost = ready && stage?.status === 'draft' && hasJournalView && can('treasury_transfers', 'approve') && can('journals', 'approve') && can('journals', 'post');
  const iso = kind === 'dispatch' ? record.transfer_date : journalDateToIso(date);
  const dirty = evidence.trim() !== (stage?.evidence ?? '') || iso !== stage?.stage_date;

  async function prepare() {
    if (!iso || (kind === 'receipt' && iso < record.transfer_date) || !evidence.trim()) {
      reject({ ...(!iso || iso < record.transfer_date ? { stage_date: 'تاریخ دریافت باید برابر یا پس از تاریخ خروج باشد.' } : {}),
        ...(!evidence.trim() ? { evidence: 'مدرک مرحله را وارد کنید.' } : {}) });
      return;
    }
    const result = await submit(() => treasuryApi.prepare(id, record.id, kind, {
      version: stage?.version ?? null, evidence: evidence.trim(), stage_date: iso,
    }));
    if (result) {
      toast.success('پیش‌نویس سند آماده شد.');
      onUpdated(result);
    }
  }

  async function post() {
    if (!confirm || !stage || dirty || confirm.digest !== stage.digest) return;
    const result = await submit(() => treasuryApi.post(id, record.id, confirm));
    if (result) {
      setConfirm(null);
      toast.success('سند ثبت قطعی شد.');
      onUpdated(result);
    }
  }

  return <Panel className="flex flex-col gap-4">
    <PanelTitle>{title}</PanelTitle>
    {!hasJournalView ? <p className="text-sm text-muted">برای مشاهدهٔ سند، دسترسی اسناد حسابداری لازم است.</p> :
      !ready && !stage ? <p className="text-sm text-muted">پس از ثبت قطعی خروج وجه، دریافت در مقصد قابل ثبت است.</p> :
      <>
        {canPrepare && <div className="grid gap-3">
          {kind === 'receipt' ? <TextField id={`transfer-${kind}-stage_date`} label="تاریخ دریافت (شمسی)" icon={detailIcon('date')} calendar required ltr value={date}
            onChange={(event) => setDate(event.target.value)} error={fieldErrors.stage_date} /> : <p className="text-sm text-muted">تاریخ خروج {formatDate(record.transfer_date)}</p>}
          <TextAreaField id={`transfer-${kind}-evidence`} label="مدرک انتقال" icon={detailIcon('evidence')} required maxLength={240} value={evidence}
            onChange={(event) => setEvidence(event.target.value)} error={fieldErrors.evidence} />
          <Button className="self-end" variant={stage ? 'soft' : 'primary'} icon={detailIcon('edit')} busy={busy && !confirm} disabled={Boolean(stage && !dirty) || Boolean(confirm)}
            busyLabel="در حال آماده‌سازی" onClick={prepare}>{stage ? 'به‌روزرسانی پیش‌نویس' : 'آماده‌سازی پیش‌نویس'}</Button>
        </div>}
        {stage ? <TreasuryStageReview companyId={id} stage={stage} /> : !canPrepare ? <p className="text-sm text-muted">سندی آماده نشده است.</p> : null}
        {canPost && stage && <Button icon={detailIcon('status')} className="self-end" disabled={dirty || busy} onClick={() => { clearErrors(); setConfirm(stage); }}>تأیید و ثبت قطعی</Button>}
        {canPost && dirty && stage && <p className="text-sm text-warning">برای تأیید تغییرات، ابتدا پیش‌نویس جدید را آماده کنید.</p>}
        {!confirm && <FormMessage>{formError}</FormMessage>}
      </>}
    <DialogPresence>{confirm && <ConfirmDialog open onCancel={() => { if (!busy) { setConfirm(null); clearErrors(); } }} onConfirm={post}
      title={`تأیید ثبت قطعی ${kind === 'dispatch' ? 'خروج' : 'دریافت'} وجه`} confirmLabel="ثبت قطعی" busy={busy}
      description={<><p>{formatOrderAmount(record.amount_irr)} · نسخهٔ {toPersianDigits(String(confirm.version))}</p><p>{formatDate(confirm.stage_date)} · {record.reference}</p></>}
      error={formError} />}</DialogPresence>
  </Panel>;
}

'use client';

import { useState } from 'react';
import { BankIcon } from '@phosphor-icons/react';
import { FinanceWorkAction } from '@/components/finance-work/work-case-form';
import { AmountField } from '@/components/ui/amount-field';
import { Button, ButtonLink } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextAreaField } from '@/components/ui/field';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { reconciliationApi, type BankLine, type MatchCandidate } from '@/lib/api/reconciliation';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';

type Decision = { kind: 'match'; candidate: MatchCandidate } | { kind: 'explain' } | { kind: 'reverse'; position: number };

export function BankLineReview({ record, accountName, onClose, onUpdated }: {
  record: BankLine; accountName: string; onClose: () => void; onUpdated: (record: BankLine) => void;
}) {
  const { company: { company_id: id }, can } = useCompany();
  const [decision, setDecision] = useState<Decision | null>(null);
  const open = record.status === 'unmatched' || record.status === 'partial';
  const edit = can('reconciliation', 'edit');
  const suggestions = useResource(open && can('journals', 'view') ? `bank-suggestions:${id}:${record.id}:${record.matched_irr}` : null,
    (signal) => reconciliationApi.suggestions(id, record.id, signal));

  function updated(row: BankLine) {
    setDecision(null);
    onUpdated(row);
    suggestions.reload();
  }
  return <Dialog open title="بررسی تراکنش بانکی" size="lg" placement="end" onClose={onClose}>
    <div className="flex flex-col gap-5">
      <dl className="grid gap-3 sm:grid-cols-2 rounded-panel bg-canvas p-4 text-sm">
        {[[ 'حساب', accountName ], ['تاریخ گردش', formatDate(record.value_date)], ['مبلغ', formatOrderAmount(record.amount_irr)],
          ['ماندهٔ تطبیق', formatOrderAmount(record.remaining_irr)], ['شناسه بانکی', record.external_id], ['شرح', record.description]].map(([label, value]) =>
          <div key={label} className="min-w-0"><dt className="text-muted">{label}</dt><dd className="mt-1 break-words font-medium">{value}</dd></div>)}
      </dl>
      {open && <div className="flex flex-wrap gap-2"><FinanceWorkAction source={{kind:'bank_difference',source_id:record.id,as_of:record.value_date}} label="پیگیری مغایرت"/></div>}
      {record.explanation && <section><h3 className="font-medium">توضیح ثبت‌شده</h3><p className="mt-2 text-sm">{record.explanation}</p></section>}
      {record.matches.length > 0 && <section className="flex flex-col gap-2">
        <h3 className="font-medium">تطبیق‌های ثبت‌شده</h3>
        {record.matches.map((match) => <div key={match.position} className="flex flex-wrap items-center justify-between gap-2 border-b border-border py-2">
          <div><p className="font-medium">{formatOrderAmount(match.matched_amount_irr)}</p><p className="text-xs text-muted">نسخه {toPersianDigits(String(match.journal_version))}، ردیف {toPersianDigits(String(match.journal_position))}</p>{match.note && <p className="text-sm">{match.note}</p>}</div>
          <div className="flex flex-wrap gap-2">{can('journals', 'view') && <ButtonLink href={`/companies/${id}/journals/${match.journal_id}`} variant="secondary">مشاهدهٔ سند</ButtonLink>}
            {edit && <Button variant="destructive" onClick={() => setDecision({ kind: 'reverse', position: match.position })}>لغو تطبیق</Button>}</div>
        </div>)}
      </section>}
      {record.reversed_matches.length > 0 && <section className="flex flex-col gap-2"><h3 className="font-medium">سابقهٔ تطبیق‌های لغوشده</h3>
        {record.reversed_matches.map(({ match, reason, reversed_at }) => <div key={match.position} className="rounded-control bg-canvas p-3 text-sm">
          <p>{formatOrderAmount(match.matched_amount_irr)} · ردیف {toPersianDigits(String(match.journal_position))} · {formatDate(reversed_at.slice(0, 10))}</p><p className="mt-1 text-muted">{reason}</p>
        </div>)}
      </section>}
      {open && can('journals', 'view') && <section className="flex flex-col gap-3">
        <h3 className="font-medium">اسناد پیشنهادی برای تطبیق</h3>
        {suggestions.loading ? <SkeletonRows rows={3} /> : suggestions.error ?
          <ErrorState message={errorMessage(suggestions.error)} action={<Button onClick={suggestions.reload}>تلاش مجدد</Button>} /> :
          !suggestions.data?.candidates.length ? <EmptyState icon={<BankIcon size={28} />} title="سند پیشنهادی یافت نشد" /> :
          suggestions.data.candidates.map((candidate) => <div key={`${candidate.journal_id}:${candidate.journal_position}`} className="flex flex-wrap items-center justify-between gap-3 rounded-control bg-canvas p-3 text-sm">
            <div className="grid gap-1"><span className="font-medium">سند {candidate.journal_number ?? 'بدون شماره'} · {formatDate(candidate.journal_date)}</span>
              <span>مبلغ قابل تطبیق {formatOrderAmount(candidate.journal_remaining_irr)}</span>
              <span className="text-muted">{candidate.exact_amount ? 'مبلغ برابر' : 'تطبیق جزئی'}{candidate.reference_match ? ' · شناسه مشترک' : ''}</span></div>
            <div className="flex flex-wrap gap-2"><ButtonLink variant="secondary" href={`/companies/${id}/journals/${candidate.journal_id}`}>سند</ButtonLink>
              {edit && <Button onClick={() => setDecision({ kind: 'match', candidate })}>بررسی تطبیق</Button>}</div>
          </div>)}
        {suggestions.data?.truncated && <p className="text-sm text-warning">تعداد پیشنهادها محدود شده است.</p>}
      </section>}
      {edit && record.status === 'unmatched' && <Button variant="secondary" onClick={() => setDecision({ kind: 'explain' })}>ثبت توضیح مغایرت</Button>}
    </div>
    {decision && <BankDecisionDialog decision={decision} record={record} onClose={() => setDecision(null)} onUpdated={updated} />}
  </Dialog>;
}

function BankDecisionDialog({ decision, record, onClose, onUpdated }: {
  decision: Decision; record: BankLine; onClose: () => void; onUpdated: (record: BankLine) => void;
}) {
  const { company: { company_id: id } } = useCompany();
  const [reason, setReason] = useState('');
  const [amount, setAmount] = useState(decision.kind === 'match' ? decision.candidate.suggested_amount_irr : '');
  const { busy, fieldErrors, formError, reject, submit } = useFormSubmit('bank-decision');
  const toast = useToast();
  const title = decision.kind === 'match' ? 'ثبت تطبیق' : decision.kind === 'reverse' ? 'لغو تطبیق' : 'ثبت توضیح مغایرت';

  async function save() {
    let result: BankLine | undefined;
    if (decision.kind === 'match') {
      const candidate = decision.candidate;
      if (!/^\d{1,26}$/.test(amount) || BigInt(amount) <= 0n ||
        BigInt(amount) > BigInt(candidate.suggested_amount_irr)) {
        reject({ amount_irr: 'مبلغ باید مثبت و در محدوده مبلغ قابل تطبیق باشد.' }); return;
      }
      result = await submit(() => reconciliationApi.match(id, record.id, {
        journal_id: candidate.journal_id, journal_version: candidate.journal_version, journal_position: candidate.journal_position,
        amount_irr: amount, note: reason.trim() || null,
      }));
    } else {
      if (!reason.trim()) { reject({ reason: 'علت را وارد کنید.' }); return; }
      result = await submit(() => decision.kind === 'reverse' ? reconciliationApi.reverse(id, record.id, decision.position, reason.trim())
        : reconciliationApi.explain(id, record.id, reason.trim()));
    }
    if (result) { toast.success('بررسی بانکی ثبت شد.'); onUpdated(result); }
  }
  return <Dialog open title={title} onClose={() => { if (!busy) onClose(); }} footer={<Button busy={busy} busyLabel="در حال ثبت" onClick={save}>{title}</Button>}>
    <div className="grid gap-4">
      {decision.kind === 'match' && <>
        <p className="text-sm">سند {decision.candidate.journal_number ?? 'بدون شماره'}، نسخه {toPersianDigits(String(decision.candidate.journal_version))}، ردیف {toPersianDigits(String(decision.candidate.journal_position))}</p>
        <AmountField id="bank-decision-amount_irr" label="مبلغ تطبیق (ریال)" required value={amount} onValueChange={setAmount} error={fieldErrors.amount_irr} />
      </>}
      <TextAreaField id={decision.kind === 'match' ? 'bank-decision-note' : 'bank-decision-reason'} label={decision.kind === 'match' ? 'یادداشت' : 'علت'}
        required={decision.kind !== 'match'} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} error={fieldErrors.reason ?? fieldErrors.note} />
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}

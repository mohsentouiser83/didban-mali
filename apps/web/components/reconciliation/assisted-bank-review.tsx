'use client';

import { useState } from 'react';
import { StarsIcon as SparkleIcon } from '@solar-icons/react/bold-duotone/stars';
import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { Button, ButtonLink } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage } from '@/components/ui/field';
import { SkeletonRows, EmptyState, ErrorState } from '@/components/ui/states';
import { Table, THead, TH, TR, TD } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { accessApi } from '@/lib/api/access';
import { chartApi } from '@/lib/api/chart';
import { reconciliationApi, type AssistedBankAnalysis, type BankLine, type MatchCandidate } from '@/lib/api/reconciliation';
import type { Journal } from '@/lib/api/journals';
import { paymentChannelHref } from '@/lib/settings-catalog';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';

const causes = {
  possible_channel_payout: 'واریز احتمالی تسویهٔ کانال دریافت',
  existing_ledger_candidate: 'گردش احتمالی متناظر در دفتر کل',
  possible_bank_fee: 'کارمزد احتمالی بانکی',
};
const payoutStatuses: Record<string, string> = { unmatched: 'تطبیق‌نیافته', partial: 'تطبیق جزئی', matched: 'تطبیق کامل', allocation_difference: 'اختلاف تخصیص' };

export function AssistedBankReview({ record, accountName, onMatch }: { record: BankLine; accountName: string; onMatch: (candidate: MatchCandidate, note?: string) => void }) {
  const { company, can } = useCompany();
  const id = company.company_id;
  const analysis = useResource(`assisted-bank:${id}:${record.id}:${record.status}:${record.matched_irr}`, signal => reconciliationApi.analyze(id, record.id, signal));
  const result = analysis.data;
  const fallback=useResource(analysis.error?`manual-bank-suggestions:${id}:${record.id}:${record.matched_irr}`:null,signal=>reconciliationApi.suggestions(id,record.id,signal));
  const [review, setReview] = useState<AssistedBankAnalysis>();
  const [draft, setDraft] = useState<Journal>();
  const form = useFormSubmit('assisted-bank');
  const toast = useToast();

  async function prepare() {
    if (!review?.proposal_digest) return;
    const saved = await form.submit(() => reconciliationApi.prepareAssisted(id, record.id, review.proposal_digest!));
    if (saved) {
      setDraft(saved);
      setReview(undefined);
      toast.success('پیش‌نویس پیشنهادی ساخته شد.');
    }
  }

  return <section className="space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="flex items-center gap-2 font-medium"><SparkleIcon size={20} className="text-primary" aria-hidden/>تحلیل مغایرت</h3><Button variant="secondary" busy={analysis.loading} onClick={analysis.reload}>بازخوانی تحلیل</Button></div>
    {analysis.loading ? <SkeletonRows rows={3}/> : analysis.error ? <ErrorState message={errorMessage(analysis.error)} action={<Button onClick={analysis.reload}>تلاش مجدد</Button>}/> : result && <>
      <div className="space-y-2 rounded-control border border-border p-3 text-sm">
        <Badge tone={result.likely_cause ? 'warning' : 'neutral'}>{result.likely_cause ? causes[result.likely_cause] : 'علت قابل احراز نیست'}</Badge>
        <p>ماندهٔ تطبیق‌نیافته: {formatOrderAmount(result.remaining_irr)}</p>
        {result.evidence.map((line, index) => <p key={index}>{line}</p>)}
        {!result.likely_cause && <p className="text-muted">شواهد موجود برای پیشنهاد اصلاح کافی نیست. گردش‌ها و مدرک اصلی را بررسی کنید.</p>}
        {result.likely_cause === 'possible_bank_fee' && !result.proposal && <p className="text-warning">حساب‌های لازم یا مجوز تهیهٔ پیش‌نویس در دسترس نیست.</p>}
        <p className="text-xs text-muted">نسخهٔ سیاست <bdi>{result.policy_version}</bdi></p>
      </div>
      {result.channel_evidence.map(({ channel_id, payout, date_distance_days }) => <div key={payout.payout_id} className="space-y-2 rounded-control border border-border p-3 text-sm">
        <div className="flex flex-wrap justify-between gap-2"><strong>{payout.reference}</strong><Badge>{payoutStatuses[payout.status] ?? payout.status}</Badge></div>
        <p className="text-xs text-muted">{formatDate(payout.payout_date)} · فاصلهٔ تاریخ {toPersianDigits(String(date_distance_days))} روز</p>
        <dl className="grid gap-2 sm:grid-cols-2">{[['ناخالص',payout.gross_irr],['کارمزد',payout.fee_irr],['واریز خالص',payout.net_irr],['رسید‌های تخصیص‌یافته',payout.allocated_receipts_irr],['ماندهٔ تطبیق',payout.unmatched_irr]].map(([label, amount]) => <div key={label}><dt className="text-muted">{label}</dt><dd>{formatOrderAmount(amount)}</dd></div>)}</dl>
        <div className="flex flex-wrap gap-2">
          {can('treasury','view') && <ButtonLink href={`/companies/${id}/treasury/operations/${payout.payout_id}`}>مدرک واریز</ButtonLink>}
          {can('payment_channels','view') && <ButtonLink href={paymentChannelHref(id, channel_id)}>تسویه‌های کانال</ButtonLink>}
          {can('journals','view') && <ButtonLink href={`/companies/${id}/journals/${payout.journal_id}`}>سند واریز</ButtonLink>}
        </div>
      </div>)}
      <CandidateList companyId={id} suggestions={result.candidates} matchInput={result.match_input} editable={can('reconciliation','edit')} onMatch={onMatch}/>
      {result.proposal && result.proposal_digest && <div className="space-y-3 rounded-control border border-border p-3">
        <h4 className="font-medium">پیش‌نویس پیشنهادی کارمزد</h4><ProposalLines proposal={result.proposal} accountName={accountName}/>
        {draft ? <><Badge tone="success">پیش‌نویس ایجاد شد</Badge><ButtonLink href={`/companies/${id}/journals/${draft.id}`}>بازبینی سند ایجاد‌شده</ButtonLink></> : can('reconciliation','edit')&&can('journals','create')?<Button onClick={() => setReview(result)}>بازبینی و تهیهٔ پیش‌نویس</Button>:null}
      </div>}
    </>}
    {!!analysis.error&&<>{fallback.loading?<SkeletonRows rows={2}/>:fallback.error?<ErrorState message={errorMessage(fallback.error)} action={<Button onClick={fallback.reload}>تلاش مجدد</Button>}/>:fallback.data&&<CandidateList companyId={id} suggestions={fallback.data} editable={can('reconciliation','edit')} onMatch={onMatch}/>}</>}
    <DialogPresence>{review?.proposal && <Dialog open title="بازبینی پیش‌نویس پیشنهادی" description="مدرک بانکی و مبالغ سند را بررسی کنید." onClose={() => { if (!form.busy) { setReview(undefined); form.clearErrors(); } }} footer={<Button busy={form.busy} onClick={() => void prepare()}>تأیید و تهیهٔ پیش‌نویس</Button>}>
      <div className="space-y-3"><ProposalLines proposal={review.proposal} accountName={accountName}/><p className="text-sm">{review.proposal.description}</p><p className="text-xs text-muted wrap-anywhere"><bdi>{review.proposal_digest}</bdi></p><FormMessage>{form.formError ?? form.fieldErrors.digest}</FormMessage>
        {form.formError && <Button variant="secondary" onClick={() => { setReview(undefined); form.clearErrors(); analysis.reload(); }}>بازخوانی پیشنهاد</Button>}
      </div>
    </Dialog>}</DialogPresence>
  </section>;
}

function CandidateList({companyId,suggestions,matchInput,editable,onMatch}:{companyId:string;suggestions:AssistedBankAnalysis['candidates'];matchInput?:AssistedBankAnalysis['match_input'];editable:boolean;onMatch:(candidate:MatchCandidate,note?:string)=>void}){
  return <div className="space-y-3">
      <h4 className="font-medium">اسناد پیشنهادی برای تطبیق</h4>
      {!suggestions.candidates.length ? <EmptyState icon={<BankIcon size={40}/>} title="سند پیشنهادی یافت نشد"/> : suggestions.candidates.map((candidate) => {
        const suggested = matchInput && matchInput.journal_id === candidate.journal_id && matchInput.journal_position === candidate.journal_position;
        return <div key={`${candidate.journal_id}:${candidate.journal_position}`} className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-border bg-surface p-3 text-sm">
          <div className="space-y-1"><p className="font-medium">سند {candidate.journal_number ?? 'بدون شماره'} · {formatDate(candidate.journal_date)}</p>
            <p>مبلغ قابل تطبیق {formatOrderAmount(candidate.journal_remaining_irr)}</p><p className="text-muted">{candidate.exact_amount ? 'مبلغ برابر' : 'تطبیق جزئی'}{candidate.reference_match ? ' · شناسه مشترک' : ''}{candidate.date_distance_days !== undefined ? ` · ${toPersianDigits(String(candidate.date_distance_days))} روز فاصله` : ''}</p>
          </div><div className="flex flex-wrap gap-2"><ButtonLink href={`/companies/${companyId}/journals/${candidate.journal_id}?version=${candidate.journal_version}`}>سند</ButtonLink>
            {editable && <Button onClick={() => onMatch(candidate, suggested ? matchInput?.note ?? undefined : undefined)}>{suggested ? 'بررسی تطبیق واریز پیشنهادی' : 'بررسی تطبیق'}</Button>}</div>
        </div>;
      })}
      {suggestions.truncated && <FormMessage tone="warning">تعداد پیشنهاد‌ها محدود شده است.</FormMessage>}
    </div>;
}

function ProposalLines({ proposal, accountName: bankName }: { proposal: NonNullable<AssistedBankAnalysis['proposal']>; accountName: string }) {
  const { company, can } = useCompany();
  const chart = useResource(can('chart_of_accounts','view') ? `assisted-chart:${company.company_id}` : null, signal => chartApi.accounts(company.company_id, { signal }));
  const branches=useResource(proposal.branch_id&&can('branches','view')?`assisted-branches:${company.company_id}`:null,signal=>accessApi.listBranches(company.company_id,{signal}));
  const accountName = (id: string) => { const row = chart.data?.find(account => account.id === id); return row ? `${row.code} · ${row.title}` : id; };
  return <div className="space-y-2 text-sm">
    {proposal.document_date && <p>تاریخ سند: {formatDate(proposal.document_date)}</p>}
    <p>شعبه: {proposal.branch_id?branches.data?.find(row=>row.id===proposal.branch_id)?.name??proposal.branch_id:'بدون تخصیص'}</p>
    {chart.loading ? <SkeletonRows rows={2}/> : <Table caption="ردیف‌های پیشنهادی"><THead><tr><TH>حساب</TH><TH>بدهکار</TH><TH>بستانکار</TH></tr></THead><tbody>{proposal.lines.map((line, index) => <TR key={index}><TD className="min-w-32 break-all">{accountName(line.account_id)}{line.detail1_id&&<p className="text-xs text-muted">{bankName}</p>}</TD><TD>{line.side === 'debit' ? formatOrderAmount(line.amount) : '—'}</TD><TD>{line.side === 'credit' ? formatOrderAmount(line.amount) : '—'}</TD></TR>)}</tbody></Table>}
    {!!chart.error && <FormMessage tone="warning">{errorMessage(chart.error)}</FormMessage>}
  </div>;
}

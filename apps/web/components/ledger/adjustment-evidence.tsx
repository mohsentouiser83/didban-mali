'use client';
import { ButtonLink } from '@/components/ui/button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { adjustmentLabels } from '@/lib/period-adjustment-labels';
import type { PeriodAdjustment } from '@/lib/api/journals';
import { formatDate,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';

export function AdjustmentEvidence({evidence}:{evidence:PeriodAdjustment}){
  const {company:{company_id:id}}=useCompany();
  return <div className="grid gap-3"><h3 className="font-medium">مبنای تعدیل</h3><dl className="grid gap-3 text-sm sm:grid-cols-2">
    {([['نوع',adjustmentLabels[evidence.kind]],['مرجع',evidence.source_reference],['پوشش',`${formatDate(evidence.covered_from)} تا ${formatDate(evidence.covered_through)}`],['مبنای محاسبه',evidence.basis],['علت',evidence.reason]]).map(([label,value])=><div key={label} className="grid gap-1"><dt className="text-muted">{label}</dt><dd className="wrap-anywhere">{value}</dd></div>)}
    {evidence.source_journal_id&&<div><dt className="text-muted">سند مرتبط</dt><dd><ButtonLink variant="ghost" href={`/companies/${id}/journals/${evidence.source_journal_id}`}>مشاهده نسخه {toPersianDigits(String(evidence.source_version))}</ButtonLink></dd></div>}
    {evidence.source_position!=null&&<div><dt className="text-muted">ردیف مبنا</dt><dd>{toPersianDigits(String(evidence.source_position))}</dd></div>}
    {evidence.source_amount_irr!=null&&<div><dt className="text-muted">مبلغ پیش‌پرداخت مبنا</dt><dd>{formatOrderAmount(evidence.source_amount_irr)}</dd></div>}
    {evidence.recognized_irr!=null&&<div><dt className="text-muted">مبلغ شناسایی این سند</dt><dd>{formatOrderAmount(evidence.recognized_irr)}</dd></div>}
    </dl></div>;
}

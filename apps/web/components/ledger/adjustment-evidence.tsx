'use client';
import { DetailField } from '@/components/ui/field';
import { detailIcon } from '@/components/ui/detail';
import { ButtonLink } from '@/components/ui/button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { adjustmentLabels } from '@/lib/period-adjustment-labels';
import type { PeriodAdjustment } from '@/lib/api/journals';
import { formatDate,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';

export function AdjustmentEvidence({evidence}:{evidence:PeriodAdjustment}){
  const {company:{company_id:id}}=useCompany();
  return <div className="grid gap-3"><h3 className="font-medium">مبنای تعدیل</h3><dl className="grid gap-3 text-sm sm:grid-cols-2">
    <DetailField label="نوع" icon={detailIcon('type')}>{adjustmentLabels[evidence.kind]}</DetailField>
    <DetailField label="مرجع" icon={detailIcon('reference')}>{evidence.source_reference}</DetailField>
    <DetailField label="پوشش" icon={detailIcon('period')}>{formatDate(evidence.covered_from)} تا {formatDate(evidence.covered_through)}</DetailField>
    <DetailField label="مبنای محاسبه" icon={detailIcon('evidence')}>{evidence.basis}</DetailField>
    <DetailField label="علت" icon={detailIcon('note')}>{evidence.reason}</DetailField>
    {evidence.source_journal_id&&<DetailField label="سند مرتبط" icon={detailIcon('link')}><ButtonLink variant="ghost" href={`/companies/${id}/journals/${evidence.source_journal_id}`}>مشاهده نسخه {toPersianDigits(String(evidence.source_version))}</ButtonLink></DetailField>}
    {evidence.source_position!=null&&<DetailField label="ردیف مبنا" icon={detailIcon('settingsList')}>{toPersianDigits(String(evidence.source_position))}</DetailField>}
    {evidence.source_amount_irr!=null&&<DetailField label="مبلغ پیش‌پرداخت مبنا" icon={detailIcon('amount')}>{formatOrderAmount(evidence.source_amount_irr)}</DetailField>}
    {evidence.recognized_irr!=null&&<DetailField label="مبلغ شناسایی این سند" icon={detailIcon('amount')}>{formatOrderAmount(evidence.recognized_irr)}</DetailField>}
    </dl></div>;
}

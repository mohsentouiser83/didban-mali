'use client';
import { Button,ButtonLink } from '@/components/ui/button';
import { FormMessage,TextField,TextAreaField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { ErrorState } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { AdjustmentEditor } from '@/hooks/use-period-adjustment';
import type { FieldErrors } from '@/hooks/use-form-submit';
import type { PeriodAdjustmentKind,PeriodAdjustment } from '@/lib/api/journals';
import { errorMessage } from '@/lib/api/messages';
import { formatDate,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';

export const adjustmentLabels:Record<PeriodAdjustmentKind,string>={expense_accrual:'هزینه تحقق‌یافته پرداخت‌نشده',income_accrual:'درآمد تحقق‌یافته دریافت‌نشده',provision:'ذخیره',period_adjustment:'تعدیل دوره',prepayment_recognition:'شناسایی هزینه پیش‌پرداخت'};

export function PeriodAdjustmentFields({editor,errors,editing}:{editor:AdjustmentEditor;errors:FieldErrors;editing:boolean}){
  const {company:{company_id:id}}=useCompany();
  return <Panel className="grid gap-3 sm:grid-cols-2"><PanelTitle>مبنای تعدیل و مستندات</PanelTitle><div className="hidden sm:block"/>
    <SelectField id="journal-adjustment_kind" label="نوع تعدیل" value={editor.kind} disabled={editing} options={Object.entries(adjustmentLabels).map(([value,label])=>({value,label}))} onChange={event=>{editor.setKind(event.target.value as PeriodAdjustmentKind);editor.setPosition('');}}/>
    <TextField id="journal-source_reference" label="مرجع مدرک" required maxLength={120} value={editor.reference} readOnly={editing} onChange={event=>editor.setReference(event.target.value)} error={errors.source_reference}/>
    <TextField id="journal-covered_from" label="شروع پوشش (شمسی)" calendar required ltr value={editor.from} onChange={event=>editor.setFrom(event.target.value)} error={errors.covered_from}/>
    <TextField id="journal-covered_through" label="پایان پوشش (شمسی)" calendar required ltr value={editor.through} onChange={event=>editor.setThrough(event.target.value)} error={errors.covered_through}/>
    <TextAreaField id="journal-basis" label="مبنای محاسبه و برآورد" required maxLength={500} value={editor.basis} onChange={event=>editor.setBasis(event.target.value)} error={errors.basis}/>
    <TextAreaField id="journal-reason" label="علت تعدیل" required maxLength={500} value={editor.reason} onChange={event=>editor.setReason(event.target.value)} error={errors.reason}/>
    <div className="sm:col-span-2 grid gap-2"><div className="flex items-end gap-2"><div className="flex-1"><TextField id="adjustment-journal-search" label="جست‌وجوی سند مبنا" value={editor.search} maxLength={120} onChange={event=>editor.setSearch(event.target.value)}/></div><Button variant="secondary" onClick={editor.searchSources}>جست‌وجو</Button></div>
      {editor.sources.error?<ErrorState message={errorMessage(editor.sources.error)} action={<Button onClick={editor.sources.reload}>تلاش مجدد</Button>}/>:<SelectField id="journal-source_journal_id" label="سند قطعی مبنا در همین شعبه" required={editor.kind==='prepayment_recognition'} value={editor.source} options={[{value:'',label:'بدون سند مرتبط'},...editor.sourceOptions.map(row=>({value:row.id,label:`${row.number??row.provisional_number} · ${formatDate(row.document_date)} · ${row.description}`}))]} onChange={event=>editor.chooseSource(event.target.value)} error={errors.source_journal_id??errors.source_version}/>}
      {editor.selected.error?<FormMessage>{errorMessage(editor.selected.error)}</FormMessage>:editor.selected.data&&<div className="flex flex-wrap gap-2 items-center"><span className="text-sm text-muted">نسخه {toPersianDigits(String(editor.selected.data.version))}</span><ButtonLink variant="ghost" href={`/companies/${id}/journals/${editor.selected.data.id}`}>مشاهده سند مبنا</ButtonLink></div>}
      {editor.kind==='prepayment_recognition'&&<><SelectField id="journal-source_position" label="آرتیکل بدهکار پیش‌پرداخت" required placeholder="انتخاب آرتیکل" value={editor.position} options={editor.debitLines.map(row=>({value:String(row.position),label:`${row.account_code} · ${row.account_title} · ${formatOrderAmount(row.amount_irr)}`}))} onChange={event=>editor.setPosition(event.target.value)} error={errors.source_position}/><p className="text-sm text-muted">آرتیکل بستانکار تعدیل باید حساب و تخصیص‌های آرتیکل پیش‌پرداخت را حفظ کند.</p></>}
    </div>
  </Panel>;
}

export function AdjustmentEvidence({evidence}:{evidence:PeriodAdjustment}){
  const {company:{company_id:id}}=useCompany();
  return <div className="grid gap-3"><h3 className="font-medium">مبنای تعدیل</h3><dl className="grid gap-3 text-sm sm:grid-cols-2">
    {([['نوع',adjustmentLabels[evidence.kind]],['مرجع',evidence.source_reference],['پوشش',`${formatDate(evidence.covered_from)} تا ${formatDate(evidence.covered_through)}`],['مبنای محاسبه',evidence.basis],['علت',evidence.reason]]).map(([label,value])=><div key={label} className="grid gap-1"><dt className="text-muted">{label}</dt><dd className="wrap-anywhere">{value}</dd></div>)}
    {evidence.source_journal_id&&<div><dt className="text-muted">سند مرتبط</dt><dd><ButtonLink variant="ghost" href={`/companies/${id}/journals/${evidence.source_journal_id}`}>مشاهده نسخه {toPersianDigits(String(evidence.source_version))}</ButtonLink></dd></div>}
    {evidence.source_position!=null&&<div><dt className="text-muted">آرتیکل مبنا</dt><dd>{toPersianDigits(String(evidence.source_position))}</dd></div>}
    {evidence.source_amount_irr!=null&&<div><dt className="text-muted">مبلغ پیش‌پرداخت مبنا</dt><dd>{formatOrderAmount(evidence.source_amount_irr)}</dd></div>}
    {evidence.recognized_irr!=null&&<div><dt className="text-muted">مبلغ شناسایی این سند</dt><dd>{formatOrderAmount(evidence.recognized_irr)}</dd></div>}
    </dl></div>;
}

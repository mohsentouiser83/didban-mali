'use client';

import { Button } from '@/components/ui/button';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { TextField } from '@/components/ui/field';
import { AmountField } from '@/components/ui/amount-field';
import { ReferenceField } from './reference-field';
import { SelectField } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { CostBasis } from '@/lib/api/purchase-operations';
import type { FieldErrors } from '@/hooks/use-form-submit';
import type { InvoiceCostDraft } from '@/lib/trade-documents';

const costBasis: Record<CostBasis, { label: string; hint: string }> = {
  value: { label: 'ارزش', hint: 'سهم هر کالا متناسب با بهای ثبت‌شدهٔ آن در رسید انبار است.' },
  quantity: { label: 'مقدار', hint: 'سهم هر کالا متناسب با مقدار آن در واحد پایهٔ انبار است.' },
  weight: { label: 'وزن', hint: 'سهم هر کالا متناسب با وزن کل آن است. وزن واحد پایه باید در مشخصات کالا ثبت شده باشد.' },
};
const basisOptions = Object.entries(costBasis).map(([value, { label }]) => ({ value, label }));

export function InvoiceCostFields({rows,onChange,supplierId,documentDate,prefix,errors,disabled}:{
  rows:InvoiceCostDraft[];onChange:(rows:InvoiceCostDraft[])=>void;documentDate:string;
  supplierId:string;prefix:string;errors:FieldErrors;disabled?:boolean;
}){
  const {can}=useCompany();
  function update(key:string,value:Partial<InvoiceCostDraft>){onChange(rows.map(row=>row.key===key?{...row,...value}:row));}
  return <Panel className="space-y-3">
    <PanelTitle actions={<Button type="button" variant="secondary" disabled={disabled||rows.length>=20} onClick={()=>onChange([...rows,{key:crypto.randomUUID(),date:documentDate,basis:'value',amount:'',reference:''}])}>افزودن هزینه حمل و خرید</Button>}>هزینه‌های حمل و خرید</PanelTitle>
    {rows.map((row,index)=>{
      const field=`costs.${index}`,fieldId=`${prefix}-${field}`;
      return <div key={row.key} className="grid gap-2 border-t border-border py-2 sm:grid-cols-2 lg:grid-cols-3">
        <AmountField id={`${fieldId}.amount_irr`} label="مبلغ هزینه (ریال)" required value={row.amount} onValueChange={value=>update(row.key,{amount:value})} error={errors[`${field}.amount_irr`]} disabled={disabled}/>
        <TextField id={`${fieldId}.reference`} label="مرجع هزینه" hint="شماره بارنامه، شماره فاکتور حمل یا شناسه مدرک هزینه." maxLength={120} required value={row.reference} onChange={event=>update(row.key,{reference:event.target.value})} error={errors[`${field}.reference`]} disabled={disabled}/>
        <TextField id={`${fieldId}.cost_date`} label="تاریخ هزینه" calendar required value={row.date} onChange={event=>update(row.key,{date:event.target.value})} error={errors[`${field}.cost_date`]} disabled={disabled}/>
        <ReferenceField id={`${fieldId}.counterparty_id`} label="طرف حساب هزینه" value={row.party??supplierId} kind="counterparty" placeholder="بدون طرف حساب" onChange={event=>update(row.key,{party:event.target.value})} error={errors[`${field}.counterparty_id`]} disabled={disabled||!can('counterparties','view')}/>
        <SelectField id={`${fieldId}.basis`} label="مبنای تخصیص" required value={row.basis} options={basisOptions} hint={costBasis[row.basis].hint} onChange={event=>update(row.key,{basis:event.target.value as CostBasis})} error={errors[`${field}.basis`]} disabled={disabled}/>
        <Button type="button" variant="ghost" className="self-end justify-self-start" disabled={disabled} onClick={()=>onChange(rows.filter(entry=>entry.key!==row.key))}>حذف هزینه</Button>
      </div>;
    })}
  </Panel>;
}

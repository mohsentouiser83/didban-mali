'use client';

import { Button } from '@/components/ui/button';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { TextField } from '@/components/ui/field';
import { AmountField } from '@/components/ui/amount-field';
import { SelectField } from '@/components/ui/selection';
import { useResource } from '@/hooks/use-resource';
import { useCompany } from '@/components/workspace/company-access-provider';
import { masterApi } from '@/lib/api/master-data';
import type { CostBasis } from '@/lib/api/purchase-operations';
import type { FieldErrors } from '@/hooks/use-form-submit';
import type { InvoiceCostDraft } from '@/lib/trade-documents';

export function InvoiceCostFields({rows,onChange,documentDate,prefix,errors,disabled}:{
  rows:InvoiceCostDraft[];onChange:(rows:InvoiceCostDraft[])=>void;documentDate:string;
  prefix:string;errors:FieldErrors;disabled?:boolean;
}){
  const {company:{company_id:id},can}=useCompany();
  const parties=useResource(can('counterparties','view')?`invoice-cost-parties:${id}`:null,signal=>masterApi.list(id,'counterparty',signal));
  function update(key:string,value:Partial<InvoiceCostDraft>){onChange(rows.map(row=>row.key===key?{...row,...value}:row));}
  return <Panel className="space-y-3">
    <PanelTitle>هزینه‌های حمل و خرید</PanelTitle>
    {rows.map((row,index)=>{
      const field=`costs.${index}`,fieldId=`${prefix}-${field}`;
      return <div key={row.key} className="grid gap-3 rounded-control border border-border p-3 sm:grid-cols-2">
        <AmountField id={`${fieldId}.amount_irr`} label="مبلغ هزینه (ریال)" required value={row.amount} onValueChange={value=>update(row.key,{amount:value})} error={errors[`${field}.amount_irr`]} disabled={disabled}/>
        <TextField id={`${fieldId}.reference`} label="مرجع هزینه" required value={row.reference} onChange={event=>update(row.key,{reference:event.target.value})} error={errors[`${field}.reference`]} disabled={disabled}/>
        <TextField id={`${fieldId}.cost_date`} label="تاریخ هزینه" calendar required value={row.date} onChange={event=>update(row.key,{date:event.target.value})} error={errors[`${field}.cost_date`]} disabled={disabled}/>
        <SelectField id={`${fieldId}.counterparty_id`} label="طرف حساب هزینه" value={row.party} options={[{value:'',label:'بدون طرف حساب'},...(parties.data??[]).filter(party=>party.is_active).map(party=>({value:party.id,label:party.name}))]} onChange={event=>update(row.key,{party:event.target.value})} error={errors[`${field}.counterparty_id`]} disabled={disabled||parties.loading}/>
        <SelectField id={`${fieldId}.basis`} label="مبنای تخصیص" value={row.basis} options={[{value:'value',label:'ارزش'},{value:'quantity',label:'مقدار'},{value:'weight',label:'وزن'}]} onChange={event=>update(row.key,{basis:event.target.value as CostBasis})} error={errors[`${field}.basis`]} disabled={disabled}/>
        <Button type="button" variant="ghost" disabled={disabled} onClick={()=>onChange(rows.filter(entry=>entry.key!==row.key))}>حذف هزینه</Button>
      </div>;
    })}
    <Button type="button" variant="secondary" disabled={disabled||rows.length>=20} onClick={()=>onChange([...rows,{key:crypto.randomUUID(),date:documentDate,party:'',basis:'value',amount:'',reference:''}])}>افزودن هزینه حمل و خرید</Button>
  </Panel>;
}

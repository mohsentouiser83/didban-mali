'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { masterApi, type ItemBarcode } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import type { QuantitySource } from '@/lib/api/trade-orders';
import { convertTradeQuantity, formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';

export function OrderQuantitySourceFields({fieldId,itemId,source,disabled,onItem,onApply,errors}:{
  fieldId:string; itemId:string; source:QuantitySource|null; disabled:boolean;
  onItem:(id:string)=>void; onApply:(id:string,quantity:string,source:QuantitySource)=>void; errors:FieldErrors;
}){
  const {company:{company_id:id}}=useCompany();
  const [expanded,setExpanded]=useState(false);
  const [barcode,setBarcode]=useState('');
  const [scanned,setScanned]=useState<(ItemBarcode&{item_id:string})|null>(null);
  const [unit,setUnit]=useState('');
  const [quantity,setQuantity]=useState('1');
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit(fieldId);
  const profile=useResource(expanded&&itemId?`order-quantity-profile:${id}:${itemId}`:null,(signal)=>masterApi.inventoryProfile(id,itemId,signal));
  const units=useResource(expanded&&itemId?`order-quantity-units:${id}:${itemId}`:null,(signal)=>masterApi.itemUnits(id,itemId,signal));
  const registeredUnit=units.data?.find((row)=>row.unit===unit);
  const baseQuantity=profile.data?convertTradeQuantity(quantity,unit?registeredUnit?.base_quantity??'':'1',profile.data.quantity_scale):null;
  const matchingBarcode=scanned?.item_id===itemId&&(scanned.unit??'')===unit?scanned.barcode:null;
  const field=fieldId.replace('trade-order-','');
  async function lookup(){
    if(!barcode.trim())return reject({barcode:'بارکد را وارد کنید.'});
    const record=await submit(async()=>{
      const result=await masterApi.lookupBarcode(id,barcode.trim());
      const options=await masterApi.options(id,'item',undefined,'',0,result.item_id);
      return options.length ? result : null;
    });
    if(record===undefined)return;
    if(!record)return reject({barcode:'کالای قابل انتخاب برای این بارکد یافت نشد.'});
    onItem(record.item_id);setScanned(record);setUnit(record.unit??'');setQuantity('1');
  }
  function apply(){
    const entered=parseOrderDecimal(quantity);
    if(!baseQuantity||!entered)return reject({quantity:'مقدار با دقت واحد پایه قابل تبدیل نیست.'});
    onApply(itemId,baseQuantity,{unit:unit||null,quantity:entered,barcode:matchingBarcode});
  }
  return <div className="space-y-2">
    <div className="flex flex-wrap items-center gap-2"><Button variant="ghost" disabled={disabled} onClick={()=>setExpanded(!expanded)}>{expanded?'بستن ورود با واحد دیگر':'بارکد یا واحد دیگر'}</Button>
      {source?<span className="text-sm text-muted">{formatOrderQuantity(source.quantity)} {source.unit??'واحد پایه'} {source.barcode?<bdi>{source.barcode}</bdi>:null}</span>:null}</div>
    {expanded?<div className="grid gap-3 rounded-control border border-border bg-surface p-3 sm:grid-cols-2">
      <TextField id={`${fieldId}-barcode`} label="بارکد کالا" ltr value={barcode} onChange={(e)=>setBarcode(e.target.value)} error={fieldErrors.barcode??errors[`${field}.barcode`]} disabled={disabled||busy} onKeyDown={(e)=>{if(e.key==='Enter'){e.preventDefault();void lookup();}}}/>
      <Button className="self-end" variant="secondary" busy={busy} disabled={disabled} onClick={()=>void lookup()}>یافتن کالا</Button>
      {itemId?<>
        <SelectField id={`${fieldId}-unit`} label="واحد ثبت" value={unit} options={[{value:'',label:profile.data?.base_unit??'واحد پایه'},...(units.data??[]).map((row)=>({value:row.unit,label:row.unit}))]} onChange={(e)=>{setUnit(e.target.value);setScanned(null);}} error={errors[`${field}.unit`]} disabled={disabled||units.loading}/>
        <TextField id={`${fieldId}-quantity`} label="مقدار در واحد ثبت" ltr inputMode="decimal" value={quantity} onChange={(e)=>setQuantity(e.target.value)} error={fieldErrors.quantity??errors[`${field}.quantity`]} disabled={disabled}/>
        {baseQuantity?<Button variant="secondary" disabled={disabled} onClick={apply}>اعمال مقدار پایه {formatOrderQuantity(baseQuantity)} {profile.data?.base_unit}</Button>:null}
      </>:null}
      {profile.error||units.error?<FormMessage>{errorMessage(profile.error??units.error)}</FormMessage>:null}
      <FormMessage>{formError}</FormMessage>
    </div>:null}
  </div>;
}

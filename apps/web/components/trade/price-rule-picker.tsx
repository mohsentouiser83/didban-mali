'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { FormMessage } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { commercialApi, type PriceRule } from '@/lib/api/commercial';
import { errorMessage } from '@/lib/api/messages';
import { journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, parseOrderDecimal } from '@/lib/trade-orders';

export function PriceRulePicker({itemId,defaultGroup,fieldId,date,quantity,branch,channel,contract,selected,onSelect}:{itemId:string;defaultGroup:string;fieldId:string;date:string;quantity:string;branch:string;channel:string;contract:string;selected:string|null;onSelect:(rule:PriceRule)=>void}) {
  const {company:{company_id:id},can}=useCompany();
  const [chosenGroup,setGroup]=useState<string|null>(null);
  const rules=useResource(can('sales','view')?`order-price-groups:${id}:${itemId}`:null,(signal)=>commercialApi.prices(id,itemId,signal));
  const iso=journalDateToIso(date),qty=parseOrderDecimal(quantity);
  const groups=[...new Set((rules.data??[]).filter((rule)=>(!rule.contract_id||rule.contract_id===contract)&&(!rule.branch_id||rule.branch_id===branch)&&(!rule.sales_channel_id||rule.sales_channel_id===channel)).map((rule)=>rule.price_group))];
  const group=chosenGroup??(groups.includes(defaultGroup)?defaultGroup:'');
  const price=useResource(group&&iso&&qty&&qty!=='0'?`order-price:${id}:${itemId}:${group}:${iso}:${qty}:${branch}:${channel}:${contract}`:null,(signal)=>commercialApi.effectivePrice(id,itemId,group,iso!,qty!,signal,branch,channel,contract));
  if(!groups.length&&!rules.error)return null;
  return <div className="flex flex-wrap items-end gap-2">
    {rules.error?<FormMessage>{errorMessage(rules.error)}</FormMessage>:<SelectField id={fieldId} label="گروه قیمت" value={group} options={[{value:'',label:'انتخاب گروه'},...groups.map((value)=>({value,label:value}))]} onChange={(e)=>setGroup(e.target.value)}/>}
    {price.loading?<SkeletonRows rows={1}/>:price.error?<FormMessage>{errorMessage(price.error)}</FormMessage>:price.data?<Button variant="secondary" disabled={selected===price.data.id} onClick={()=>onSelect(price.data!)}>{selected===price.data.id?'قیمت اعمال شد':`اعمال ${formatOrderAmount(price.data.unit_price_irr)}`}</Button>:group&&iso&&qty?<p className="text-sm text-muted">قیمت مؤثر یافت نشد.</p>:null}
  </div>;
}

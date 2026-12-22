'use client';
import { TableToolbarScope } from '@/components/ui/table-tools';
import { useState } from 'react';
import { PencilSimpleIcon } from '@phosphor-icons/react/dist/csr/PencilSimple';
import { RowActions } from '@/components/ui/row-actions';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import type { MasterRecord } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { replenishmentApi, type Policy } from '@/lib/api/replenishment';
import { formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';

export function ReplenishmentPolicyPanel({ items, warehouses, itemId, onChanged }: { items: MasterRecord[]; warehouses: MasterRecord[]; itemId?:string; onChanged: () => void }) {
  const { company: { company_id:id }, can } = useCompany();
  const result = useResource(`policies:${id}:${itemId??''}`, async signal=>{
    const rows:Policy[]=[];
    for(let offset=0;;offset+=200){
      const page=await replenishmentApi.policies(id,signal,itemId,offset);
      rows.push(...page);
      if(page.length<200)return rows;
    }
  });
  const [editing,setEditing] = useState<Policy | 'new' | null>(null);
  return <TableToolbarScope><Panel className="flex flex-col gap-3" aria-label="سیاست‌های تأمین">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <PanelTitle>سیاست‌های تأمین</PanelTitle>
      <div className="flex flex-wrap gap-2">
        {can('inventory','edit') && <Button variant="secondary" onClick={()=>setEditing('new')}>سیاست جدید</Button>}
      </div>
    </div>
    {result.loading ? <SkeletonRows /> : result.error ? <ErrorState message={errorMessage(result.error)} /> : (result.data??[]).some(row=>!itemId||row.item_id===itemId) ?
      <Table stickyFirstColumn searchScope="all" caption="حداقل و حداکثر موجودی"><THead><tr><TH>کالا</TH><TH>انبار</TH><TH>حداقل</TH><TH>حداکثر</TH><TH>زمان تأمین (روز)</TH><TH>وضعیت</TH>{can('inventory','edit') ? <TH className="w-px"><span className="sr-only">عملیات</span></TH>:null}</tr></THead><tbody>{(result.data??[]).filter(row=>!itemId||row.item_id===itemId).map((policy)=><TR key={policy.id}><TD>{items.find((x)=>x.id===policy.item_id)?.name ?? policy.item_id}</TD><TD>{warehouses.find((x)=>x.id===policy.warehouse_id)?.name ?? policy.warehouse_id}</TD><TD>{formatOrderQuantity(policy.minimum_quantity)}</TD><TD>{formatOrderQuantity(policy.maximum_quantity)}</TD><TD>{policy.lead_time_days}</TD><TD>{policy.enabled?'فعال':'غیرفعال'}</TD>{can('inventory','edit')?<TD className="text-end w-px whitespace-nowrap"><RowActions label={`عملیات ${items.find(item => item.id === policy.item_id)?.name ?? policy.item_id}، ${warehouses.find(warehouse => warehouse.id === policy.warehouse_id)?.name ?? policy.warehouse_id}`} actions={[{id: 'edit', label: 'ویرایش', icon: <PencilSimpleIcon size={16} />, onSelect: () => setEditing(policy)}]} /></TD>:null}</TR>)}</tbody></Table> : <p className="text-sm text-muted">سیاست تأمینی تعریف نشده است.</p>}
    <DialogPresence>{editing ? <PolicyEditor policy={editing === 'new' ? null : editing} itemId={itemId} items={items} warehouses={warehouses} onClose={()=>setEditing(null)} onSaved={()=>{setEditing(null);result.reload();onChanged();}} /> : null}</DialogPresence>
  </Panel></TableToolbarScope>;
}

function PolicyEditor({policy,itemId,items,warehouses,onClose,onSaved}:{policy:Policy|null;itemId?:string;items:MasterRecord[];warehouses:MasterRecord[];onClose:()=>void;onSaved:()=>void}) {
  const {company:{company_id:id}}=useCompany();
  const [item,setItem]=useState(policy?.item_id ?? itemId ?? '');
  const [warehouse,setWarehouse]=useState(policy?.warehouse_id ?? '');
  const [minimum,setMinimum]=useState(policy?.minimum_quantity ?? '');
  const [maximum,setMaximum]=useState(policy?.maximum_quantity ?? '');
  const [days,setDays]=useState(String(policy?.lead_time_days ?? 0));
  const [enabled,setEnabled]=useState(policy?.enabled ?? true);
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('policy');
  async function save(){
    const min=parseOrderDecimal(minimum),max=parseOrderDecimal(maximum),lead=parseOrderDecimal(days);
    if(!item || !warehouse || min===null || max===null || lead===null || lead.includes('.') || !Number.isSafeInteger(Number(lead))) return reject({ ...(!item?{item_id:'کالا را انتخاب کنید.'}:{}),...(!warehouse?{warehouse_id:'انبار را انتخاب کنید.'}:{}),...(min===null?{minimum_quantity:'مقدار معتبر وارد کنید.'}:{}),...(max===null?{maximum_quantity:'مقدار معتبر وارد کنید.'}:{}),...(lead===null||lead.includes('.')||!Number.isSafeInteger(Number(lead))?{lead_time_days:'تعداد روز معتبر وارد کنید.'}:{}) });
    const result=await submit(()=>replenishmentApi.save(id,{item_id:item,warehouse_id:warehouse,branch_id:warehouses.find((x)=>x.id===warehouse)?.branch_id ?? null,minimum_quantity:min,maximum_quantity:max,lead_time_days:Number(lead),enabled,version:policy?.version ?? null}));
    if(result)onSaved();
  }
  return <Dialog open title="سیاست تأمین" placement="end" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={()=>void save()}>ذخیره</Button>}>
    <div className="flex flex-col gap-3">
      <SelectField id="policy-item_id" label="کالا" required value={item} disabled={!!policy||!!itemId} placeholder="انتخاب" options={items.filter((x)=>x.is_active).map((x)=>({value:x.id,label:x.name}))} onChange={(e)=>setItem(e.target.value)} error={fieldErrors.item_id}/>
      <SelectField id="policy-warehouse_id" label="انبار" required value={warehouse} disabled={!!policy} placeholder="انتخاب" options={warehouses.filter((x)=>x.is_active).map((x)=>({value:x.id,label:x.name}))} onChange={(e)=>setWarehouse(e.target.value)} error={fieldErrors.warehouse_id}/>
      <TextField id="policy-minimum_quantity" label="حداقل موجودی" required value={minimum} onChange={(e)=>setMinimum(e.target.value)} error={fieldErrors.minimum_quantity}/>
      <TextField id="policy-maximum_quantity" label="حداکثر موجودی" required value={maximum} onChange={(e)=>setMaximum(e.target.value)} error={fieldErrors.maximum_quantity}/>
      <TextField id="policy-lead_time_days" label="زمان تأمین (روز)" required value={days} onChange={(e)=>setDays(e.target.value)} error={fieldErrors.lead_time_days}/>
      <SelectField id="policy-enabled" label="وضعیت" value={String(enabled)} options={[{value:'true',label:'فعال'},{value:'false',label:'غیرفعال'}]} onChange={(e)=>setEnabled(e.target.value==='true')}/>
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}

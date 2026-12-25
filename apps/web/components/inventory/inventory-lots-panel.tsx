'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { inventoryOperationsApi } from '@/lib/api/inventory-operations';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateToIso } from '@/lib/journal-format';

export function InventoryLotsPanel({item}:{item:string}) {
  const {company:{company_id:id},can}=useCompany();
  const lots=useResource(`registered-lots:${id}:${item}`,(signal)=>inventoryOperationsApi.lots(id,item,signal));
  const [adding,setAdding]=useState(false);
  const [code,setCode]=useState('');
  const [expiry,setExpiry]=useState('');
  const {busy,fieldErrors,formError,submit,reject,clearErrors}=useFormSubmit('lot');
  async function save(){
    const expires_on=expiry?journalDateToIso(expiry):null;
    if(!code.trim()||(expiry&&!expires_on))return reject({lot_code:'کد سری و تاریخ معتبر وارد کنید.'});
    const result=await submit(()=>inventoryOperationsApi.createLot(id,{item_id:item,lot_code:code.trim(),expires_on}));
    if(result){setAdding(false);lots.reload();}
  }
  return <Panel className="space-y-3" aria-label="سری و بچ کالا"><div className="flex justify-between gap-2"><PanelTitle>سری و بچ کالا</PanelTitle>{can('stock_lots','create')?<Button variant="secondary" onClick={()=>{setCode('');setExpiry('');clearErrors();setAdding(true);}}>ثبت سری</Button>:null}</div>
    {lots.loading?<SkeletonRows/>:lots.error?<ErrorState message={errorMessage(lots.error)}/>:<Table caption="سری‌های ثبت‌شده" emptyContent={<EmptyState title="سری ثبت نشده است." />}><THead><tr><TH>کد سری یا بچ</TH><TH>تاریخ انقضا</TH></tr></THead><tbody>{lots.data?.length ? lots.data.map((lot)=><TR key={lot.id}><TD>{lot.lot_code}</TD><TD>{lot.expires_on?formatDate(lot.expires_on):'نامشخص'}</TD></TR>) : null}</tbody></Table>}
    <DialogPresence>{adding?<Dialog open title="ثبت سری یا بچ کالا" onClose={()=>{if(!busy)setAdding(false);}} footer={<Button busy={busy} onClick={()=>void save()}>ثبت</Button>}><div className="space-y-3"><TextField label="کد سری" id="lot-lot_code" required value={code} onChange={(e)=>setCode(e.target.value)} error={fieldErrors.lot_code}/><TextField label="انقضا (شمسی)" calendar id="lot-expires_on" ltr value={expiry} onChange={(e)=>setExpiry(e.target.value)} error={fieldErrors.expires_on}/><FormMessage>{formError}</FormMessage></div></Dialog>:null}</DialogPresence>
  </Panel>;
}

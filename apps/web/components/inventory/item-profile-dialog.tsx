'use client';

import { TabContent } from '@/components/ui/section-tabs';
import { useState } from 'react';
import { InventoryLotsPanel } from './inventory-lots-panel';
import { ItemUnitField } from './item-unit-field';
import { ReplenishmentPolicyPanel } from './replenishment-policy-panel';
import { VatRulesView } from '@/components/tax/vat-rules-view';
import { PriceRulesPanel } from '@/components/trade/price-management';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { SelectField, ViewTabs } from '@/components/ui/selection';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { FormMessage, TextField } from '@/components/ui/field';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { masterApi, type MasterRecord } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';
import { toPersianDigits } from '@/lib/format';

export function ItemProfileDialog({record,unitChoices,onClose}:{record:MasterRecord;unitChoices:string[];onClose:()=>void}){
  return <Dialog open placement="end" title={`پرونده کالا · ${record.name}`} onClose={onClose}>
    <ItemProfilePanel record={record} unitChoices={unitChoices} />
  </Dialog>;
}

type ItemTab = 'inventory' | 'pricing' | 'replenishment' | 'vat';

export function ItemProfilePanel({record,unitChoices}:{record:MasterRecord;unitChoices:string[]}){
  const {company:{company_id:id},can}=useCompany();
  const inventoryAllowed=!record.is_service&&can('inventory','view');
  const priceAllowed=!record.is_service&&can('sales','view')&&can('items','view');
  const options: {value:ItemTab;label:string}[]=[];
  if(inventoryAllowed)options.push({value:'inventory',label:'مشخصات انبارداری'});
  if(inventoryAllowed&&can('warehouses','view'))options.push({value:'replenishment',label:'سیاست تأمین'});
  if(priceAllowed)options.push({value:'pricing',label:'قیمت‌گذاری'});
  if(can('tax','view')&&can('items','view'))options.push({value:'vat',label:'ارزش افزوده'});
  const [selected,setSelected]=useState<ItemTab>(options[0]?.value??'vat');
  const view=options.find(option=>option.value===selected)?.value??options[0]?.value;
  const warehouses=useResource(view==='replenishment'?`profile-warehouses:${id}`:null,signal=>masterApi.list(id,'warehouse',signal));
  const profile=useResource(inventoryAllowed?`item-profile:${id}:${record.id}`:null,(signal)=>masterApi.inventoryProfile(id,record.id,signal));
  const [weight,setWeight]=useState('');
  const [unit,setUnit]=useState(''),[baseQuantity,setBaseQuantity]=useState(''),[barcode,setBarcode]=useState(''),[barcodeUnit,setBarcodeUnit]=useState('');
  const units=useResource(inventoryAllowed?`item-units:${id}:${record.id}`:null,(signal)=>masterApi.itemUnits(id,record.id,signal));
  const barcodes=useResource(inventoryAllowed?`item-barcodes:${id}:${record.id}`:null,(signal)=>masterApi.itemBarcodes(id,record.id,signal));
  const {busy,formError,fieldErrors,submit,reject}=useFormSubmit('item-profile');
  async function save(){const value=parseOrderDecimal(weight);if(!value||value==='0'||!profile.data)return reject({weight_per_base_unit:'وزن مثبت وارد کنید.'});const result=await submit(()=>masterApi.setInventoryWeight(id,record.id,profile.data!.version,value));if(result){profile.setData(result);setWeight('');}}
  async function saveUnit(){const quantity=parseOrderDecimal(baseQuantity);if(!unit.trim()||!quantity||quantity==='0')return reject({base_quantity:'واحد جایگزین و مقدار پایه را وارد کنید.'});const result=await submit(()=>masterApi.registerUnit(id,record.id,{unit:unit.trim(),base_quantity:quantity}));if(result){units.reload();setUnit('');setBaseQuantity('');}}
  async function saveBarcode(){if(!barcode.trim())return reject({barcode:'بارکد معتبر وارد کنید.'});const result=await submit(()=>masterApi.registerBarcode(id,record.id,{barcode:barcode.trim(),unit:barcodeUnit||null}));if(result){barcodes.reload();setBarcode('');}}
  return <div className="space-y-4">
    {options.length>1&&<ViewTabs label="بخش پرونده کالا" value={view??'inventory'} options={options} disabled={busy} onChange={setSelected}/>}
    <TabContent value={view??''} className="space-y-4">{view==='replenishment'&&(warehouses.loading?<SkeletonRows/>:warehouses.error?<ErrorState message={errorMessage(warehouses.error)}/>:<ReplenishmentPolicyPanel items={[record]} warehouses={warehouses.data??[]} itemId={record.id} onChanged={()=>{}}/>)}
    {view==='inventory' && can('stock_lots','view') && profile.data?.tracks_lots && <InventoryLotsPanel item={record.id}/>}
    {view==='pricing'&&<PriceRulesPanel item={record}/>}
    {view==='vat'&&<VatRulesView item={record}/>}
    {view==='inventory'&&<div className="space-y-3">{profile.loading?<SkeletonRows/>:profile.error?<ErrorState message={errorMessage(profile.error)}/>:profile.data?<><dl className="grid grid-cols-2 gap-3 text-sm"><div><dt>واحد پایه</dt><dd>{profile.data.base_unit}</dd></div><div><dt>رقم اعشار مقدار</dt><dd>{toPersianDigits(String(profile.data.quantity_scale))}</dd></div><div><dt>ردیابی بچ</dt><dd>{profile.data.tracks_lots?'فعال':'غیرفعال'}</dd></div><div><dt>ردیابی سریال</dt><dd>{profile.data.tracks_serials?'فعال':'غیرفعال'}</dd></div><div><dt>وزن واحد پایه</dt><dd>{profile.data.weight_per_base_unit?formatOrderQuantity(profile.data.weight_per_base_unit):'نامشخص'}</dd></div></dl>{can('inventory','edit')?<><TextField id="item-profile-weight_per_base_unit" label="وزن هر واحد پایه" value={weight} onChange={(e)=>setWeight(e.target.value)} error={fieldErrors.weight_per_base_unit}/><Button busy={busy} onClick={()=>void save()}>ثبت وزن</Button></>:null}</>:null}<section className="space-y-3"><h3 className="font-medium">تبدیل واحد‌ها</h3>{units.loading?<SkeletonRows/>:units.error?<ErrorState message={errorMessage(units.error)}/>:<Table caption="واحد‌های جایگزین" emptyContent={<EmptyState title="واحد جایگزینی ثبت نشده است." />}><THead><tr><TH>واحد</TH><TH>تعداد واحد پایه</TH></tr></THead><tbody>{units.data?.length ? units.data.map((row)=><TR key={row.unit}><TD>{row.unit}</TD><TD>{formatOrderQuantity(row.base_quantity)}</TD></TR>) : null}</tbody></Table>}{can('inventory','edit')?<><ItemUnitField id="item-profile-unit" label="واحد جایگزین" value={unit} units={unitChoices.filter(value=>value!==record.unit&&!units.data?.some(row=>row.unit===value))} onChange={setUnit} error={fieldErrors.unit} disabled={busy}/><TextField id="item-profile-base_quantity" label="مقدار واحد پایه در هر واحد جایگزین" value={baseQuantity} onChange={(e)=>setBaseQuantity(e.target.value)} error={fieldErrors.base_quantity}/><Button busy={busy} onClick={()=>void saveUnit()}>ثبت تبدیل</Button></>:null}</section><section className="space-y-3"><h3 className="font-medium">بارکد‌ها</h3>{barcodes.loading?<SkeletonRows/>:barcodes.error?<ErrorState message={errorMessage(barcodes.error)}/>:<Table caption="بارکد‌های ثبت‌شده" emptyContent={<EmptyState title="بارکدی ثبت نشده است." />}><THead><tr><TH>بارکد</TH><TH>واحد</TH></tr></THead><tbody>{barcodes.data?.length ? barcodes.data.map((row)=><TR key={row.barcode}><TD><bdi dir="ltr">{row.barcode}</bdi></TD><TD>{row.unit??record.unit}</TD></TR>) : null}</tbody></Table>}{can('inventory','edit')?<><TextField id="item-profile-barcode" label="بارکد" ltr value={barcode} onChange={(e)=>setBarcode(e.target.value)} error={fieldErrors.barcode}/><SelectField id="item-profile-barcode-unit" label="واحد بارکد" value={barcodeUnit} options={[{value:'',label:record.unit??'واحد پایه'},...(units.data??[]).map((row)=>({value:row.unit,label:row.unit}))]} onChange={(e)=>setBarcodeUnit(e.target.value)}/><Button busy={busy} onClick={()=>void saveBarcode()}>ثبت بارکد</Button></>:null}</section><FormMessage>{formError}</FormMessage></div>}
    </TabContent></div>;
}

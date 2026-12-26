'use client';

import { useState } from 'react';
import { ArchiveDownIcon as BoxArrowDownIcon } from '@solar-icons/react/line-duotone/archive-down';
import { PageHeader } from '@/components/ui/page-header';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { Dialog, DialogPresence } from '@/components/ui/dialog';
import { useCompany } from '@/components/workspace/company-access-provider';
import { adjustmentAmount, adjustmentDate, adjustmentId, adjustmentLabels, adjustmentStatus, adjustmentType, useInventoryAdjustments, type Adjustment, type AdjustmentType } from '@/hooks/use-inventory-adjustments';
import { formatDate } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { ValuationEditor, ValuationReview } from './valuations-panel';
import { CostEditor, CostReview } from './purchase-costs-panel';
import { LinkedCostEditor, LinkedCostReview } from './linked-purchase-cost-panel';

type CreateType=Exclude<AdjustmentType,'linked_cost'>|'increase'|'decrease';
const statusLabels:Record<string,string>={posted:'ثبت قطعی',draft:'پیش‌نویس',unprepared:'آماده‌نشده'};

export function InventoryAdjustmentsView(){
  const {can}=useCompany();
  const { records, items, warehouses, valuationAllowed, costAllowed, linkedAllowed, params, scoped, valid, warehouse, description } = useInventoryAdjustments();
  const requested = params.get('type') ?? '';
  const choices = Object.entries(adjustmentLabels)
    .filter(([key]) => key === 'purchase_cost' ? costAllowed : key === 'linked_cost' ? linkedAllowed : valuationAllowed)
    .map(([value, label]) => ({ value, label }));
  const [type,setType] = useState(choices.some(option => option.value === requested) ? requested : '');
  const [choosing,setChoosing]=useState(false);
  const [adding,setAdding]=useState<CreateType|''>('');
  const [selected,setSelected]=useState<Adjustment|null>(null);
  const createOptions:{value:CreateType;label:string}[]=[];
  if(can('inventory','create')){
    if(valuationAllowed && can('stock_allowances','create') && can('items','view')&&can('warehouses','view')&&(!scoped||warehouse?.is_active))createOptions.push({value:'write_down',label:adjustmentLabels.write_down},{value:'reversal',label:adjustmentLabels.reversal});
    if(costAllowed && can('purchase_costs','create'))createOptions.push({value:'purchase_cost',label:adjustmentLabels.purchase_cost});
    if(linkedAllowed&&can('linked_purchase_costs','create')&&can('purchasing','create')&&can('journals','create'))createOptions.push({value:'increase',label:'افزایش بهای بین شعب'},{value:'decrease',label:'کاهش بهای بین شعب'});
  }
  const rows=(records.data??[]).filter(row=>!type||adjustmentType(row)===type);
  function saved(row:Adjustment){setAdding('');setSelected(row);records.reload();}
  function reference(row:Adjustment){
    if(row.kind==='valuation')return items.data?.find(item=>item.id===row.record.item_id)?.name??row.record.item_id;
    return row.kind==='purchase'?row.record.reference:row.records[0].reference;
  }
  if (!choices.length) return <EmptyState title="دسترسی ندارید"/>;
  if (scoped && warehouses.loading) return <SkeletonRows/>;
  if (scoped && warehouses.error) return <ErrorState message={errorMessage(warehouses.error)}
    action={<Button onClick={warehouses.reload}>تلاش مجدد</Button>}/>;
  if (!valid) return <EmptyState title="انبار در دسترس نیست."/>;
  return <>
    <PageHeader icon={<BoxArrowDownIcon size={24}/>} title="تعدیلات انبار" description={description}
      actions={createOptions.length ? <Button onClick={() => setChoosing(true)}>ثبت تعدیل</Button> : null} />
    <Panel className="space-y-4">
      <Table caption="سوابق تعدیلات انبار" searchScope="all"
        serverFilters={{ 0: {
        value: choices.find(option => option.value === type)?.label ?? '',
        options: choices.map(option => option.label),
        onChange: label => setType(choices.find(option => option.label === label)?.value ?? ''),
      } }} emptyContent={records.loading?<SkeletonRows/>:records.error?<ErrorState message={errorMessage(records.error)} action={<Button onClick={records.reload}>تلاش مجدد</Button>}/>:<EmptyState title={type ? "تعدیلی مطابق فیلتر یافت نشد." : "تعدیلی ثبت نشده است."}/>}>
        <THead><tr><TH>نوع سند</TH><TH>مرجع / کالا</TH><TH>تاریخ</TH><TH>مبلغ (ریال)</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead>
        <tbody>{!records.loading&&!records.error&&rows.map(row=><TR key={`${row.kind}:${adjustmentId(row)}`} detail={() => setSelected(row)}><TD value={adjustmentLabels[adjustmentType(row)]}><Badge tone="primary">{adjustmentLabels[adjustmentType(row)]}</Badge></TD><TD>{reference(row)}</TD><TD>{formatDate(adjustmentDate(row))}</TD><TD>{formatOrderAmount(adjustmentAmount(row))}</TD><TD><Badge tone={adjustmentStatus(row)==='posted'?'success':'neutral'}>{statusLabels[adjustmentStatus(row)]??adjustmentStatus(row)}</Badge></TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${adjustmentId(row)}`} actions={[{ id: 'review', label: "بازبینی", onSelect: ()=>setSelected(row) }]}/></TD></TR>)}</tbody>
      </Table>
    </Panel>
    <Dialog open={choosing} title="نوع تعدیل" onClose={()=>setChoosing(false)}>
      <div className="grid gap-2">{createOptions.map(option=><Button variant="secondary" key={option.value} onClick={()=>{setChoosing(false);setAdding(option.value);}}>{option.label}</Button>)}</div>
    </Dialog>
    <DialogPresence>{adding==='write_down'||adding==='reversal'?<ValuationEditor kind={adding} items={items.data??[]} warehouses={warehouses.data??[]} fixedWarehouse={warehouse} onClose={()=>setAdding('')} onSaved={record=>saved({kind:'valuation',record})}/>:adding==='purchase_cost'?<CostEditor onClose={()=>setAdding('')} onSaved={record=>saved({kind:'purchase',record})}/>:adding==='increase'||adding==='decrease'?<LinkedCostEditor direction={adding} onClose={()=>setAdding('')} onSaved={records=>saved({kind:'linked',records})}/>:null}</DialogPresence>
    <DialogPresence>{selected?.kind==='valuation'?<ValuationReview key={selected.record.id} record={selected.record} onClose={()=>setSelected(null)} onUpdated={records.reload}/>:selected?.kind==='purchase'?<CostReview key={selected.record.id} record={selected.record} onClose={()=>setSelected(null)} onUpdated={record=>saved({kind:'purchase',record})}/>:selected?.kind==='linked'?<LinkedCostReview key={selected.records[0].plan_digest} rows={selected.records} onClose={()=>setSelected(null)} onUpdated={records=>saved({kind:'linked',records})}/>:null}</DialogPresence>
  </>;
}

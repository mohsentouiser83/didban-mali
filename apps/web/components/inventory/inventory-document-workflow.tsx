'use client';

import { useState } from 'react';
import { OpeningInventoryImport } from './opening-inventory-import';
import { Button, ButtonLink } from '@/components/ui/button';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { masterApi, warehouseLabel } from '@/lib/api/master-data';
import { stageTwoApi, type StockBalance } from '@/lib/api/stage-two';
import { errorMessage } from '@/lib/api/messages';
import type { InventoryDocumentType } from '@/lib/inventory-documents';
import { formatOrderQuantity } from '@/lib/trade-orders';
import { BranchTransfersPanel } from './branch-transfers-panel';
import { ConsignmentsPanel } from './consignments-panel';
import { PromotionalIssuesPanel } from './promotional-issues-panel';
import { StockMovementForm, type Action } from './stock-movement-form';
import { TradeMovementWorkflow } from './trade-movement-workflow';

const movementActions: Partial<Record<InventoryDocumentType, Action>> = {
  transfer_dispatch:'transfer', location_dispatch:'transfer',
  transfer_receipt:'receive', location_receipt:'receive', quarantine:'quarantine', release:'release',
};

export function InventoryDocumentWorkflow({type,onChanged,busy,onBusy}: {
  type: InventoryDocumentType;
  onChanged: () => void;
  busy: boolean;
  onBusy: (busy: boolean) => void;
}) {
  const {company: {company_id:id}, can} = useCompany();
  const base = `/companies/${id}`;
  if (type === 'branch_dispatch' || type === 'branch_receipt' || type === 'branch_loss') return <BranchTransfersPanel intendedStage={type === 'branch_dispatch' ? 'dispatch' : type === 'branch_receipt' ? 'receipt' : 'loss'}/>;
  if (type === 'consignment_receipt' || type === 'consignment_return') return <ConsignmentsPanel intendedDirection={type === 'consignment_receipt' ? 'in' : 'out'}/>;
  if (type === 'promotion') return <PromotionalIssuesPanel/>;
  const action = movementActions[type];
  if (action) return <MovementPicker action={action} type={type} onChanged={onChanged} busy={busy} onBusy={onBusy} />;
  if (type === 'purchase_receipt' || type === 'sales_issue') {
    return <TradeMovementWorkflow kind={type === 'purchase_receipt' ? 'purchase' : 'sale'} busy={busy} onBusy={onBusy} />;
  }
  if (type === 'purchase_return' || type === 'purchase_arrival') return can('purchasing','view') ? <ButtonLink href={`${base}/purchases`}>انتخاب سند خرید</ButtonLink> : <p>دسترسی مشاهده خرید لازم است.</p>;
  if (type === 'sales_return') return can('sales','view') ? <ButtonLink href={`${base}/sales`}>انتخاب سند فروش</ButtonLink> : <p>دسترسی مشاهده فروش لازم است.</p>;
  if (type === 'stocktake_surplus' || type === 'stocktake_shortage') return <ButtonLink href={`${base}/inventory/operations/counts`}>انتخاب شمارش انبار</ButtonLink>;
  if (type === 'opening') return <OpeningInventoryImport onConfirmed={onChanged} showLabel/>;
  return null;
}

function MovementPicker({ action, type, onChanged, busy, onBusy }: {
  action: Action;
  type: InventoryDocumentType;
  onChanged: () => void;
  busy: boolean;
  onBusy: (busy: boolean) => void;
}) {
  const {company:{company_id:id},can}=useCompany();
  const [item,setItem]=useState('');
  const [position,setPosition]=useState('');

  const allowed = can('items','view') && can('warehouses','view') && can('inventory',action === 'transfer' || action === 'receive' ? 'create' : 'edit');
  const items=useResource(allowed ? `movement-items:${id}` : null,signal=>masterApi.stockItems(id, signal));
  const warehouses=useResource(allowed ? `movement-warehouses:${id}` : null,signal=>masterApi.list(id,'warehouse',signal));
  const state=action==='receive'?'in_transit':action==='release'?'quarantined':'available';
  const rows=useResource(allowed&&item?`movement-positions:${id}:${item}:${state}`:null,signal=>stageTwoApi.balances(id,new URLSearchParams({item_id:item,stock_state:state,limit:'500'}),signal));
  const positions=(rows.data??[]).filter(row=>row.ownership==='owned'&&Number(row.quantity)>0);
  const key=(row:StockBalance)=>`${row.warehouse_id}:${row.branch_id}:${row.lot_id}`;
  const selected = positions.find(row => key(row) === position);
  const warehouse=warehouses.data??[];
  const error=items.error||warehouses.error||rows.error;
  if(!allowed) return <p>دسترسی ثبت این گردش لازم است.</p>;
  if(error) return <ErrorState message={errorMessage(error)} action={<Button onClick={()=>{items.reload();warehouses.reload();rows.reload();}}>تلاش مجدد</Button>}/>;
  return <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2">
    {items.loading||warehouses.loading?<SkeletonRows/>:<SelectField id="stock-document-item" label="کالا" disabled={busy} value={item} placeholder="انتخاب کالا" options={(items.data??[]).filter(row=>row.is_active).map(row=>({value:row.id,label:row.name}))} onChange={event=>{setItem(event.target.value);setPosition('');}}/>}
    {item && <SelectField id="stock-document-position" label="موجودی انبار" value={position} placeholder={rows.loading?'در حال دریافت':'انتخاب موجودی'} disabled={busy || rows.loading} options={positions.map(row=>({value:key(row),label:`${warehouseLabel(warehouse,row.warehouse_id)} · ${formatOrderQuantity(row.quantity)}${row.lot_id ? ` · ${row.lot_id.slice(0,8)}` : ''}`}))} onChange={event=>setPosition(event.target.value)}/>}
    {item && !rows.loading && !positions.length && <p className="col-span-full text-sm text-muted">موجودی قابل انتخاب برای این گردش یافت نشد.</p>}
    {selected && <div className="col-span-full">
      <StockMovementForm key={item + ':' + position} row={selected} action={action} warehouses={warehouse}
        locationOnly={action==='transfer'||action==='receive' ? type==='location_dispatch'||type==='location_receipt' : undefined}
        onBusy={onBusy} onSaved={() => {setPosition(''); rows.reload(); onChanged();}} />
    </div>}
  </div>;
}

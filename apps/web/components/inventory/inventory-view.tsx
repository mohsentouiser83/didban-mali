'use client';

import { TabContent } from '@/components/ui/section-tabs';

import { ViewTabs } from '@/components/ui/selection';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { ArchiveBoxIcon } from '@phosphor-icons/react/dist/csr/BoxArrowDown';
import { useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { useToast } from '@/components/ui/toast';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { replenishmentApi } from '@/lib/api/replenishment';
import { FormMessage } from '@/components/ui/field';
import { InventoryLotsPanel } from './inventory-lots-panel';
import { RowActions } from '@/components/ui/row-actions';
import { StockMovementDialog, movementLabels, type Action } from './stock-movement-dialog';
import { ReplenishmentTransferPanel } from './replenishment-transfer-panel';
import { ItemProfileDialog } from './item-profile-dialog';
import type { MasterRecord } from '@/lib/api/master-data';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { masterApi, warehouseLabel } from '@/lib/api/master-data';
import { stageTwoApi, type StockBalance } from '@/lib/api/stage-two';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity } from '@/lib/trade-orders';
import { Dialog, DialogPresence } from '@/components/ui/dialog';
import {InventoryDocumentsView} from './inventory-documents-view';

const stateLabels = { available: 'در انبار', in_transit: 'در راه', quarantined: 'قرنطینه' };
const limit = 50;
const watchAlertLabels = { idle: 'راکد بیش از ۹۰ روز', expired: 'منقضی', expiring: 'نزدیک انقضا', unknown: 'انقضای نامشخص' } as const;
type View = 'balances' | 'warehouse-totals' | 'cardex' | 'planning' | 'watch' | 'receipts';

export function InventoryView({initialView}: {initialView?: View}) {
  const { company: { company_id: id }, can } = useCompany();
  const [movement,setMovement]=useState<{row:StockBalance;action:Action}|null>(null);
  const urlParams = useSearchParams();
  const router = useRouter();
  const [watchAlert,setWatchAlert]=useState('');
  const [profile,setProfile]=useState<MasterRecord|null>(null);
  const [lotItem,setLotItem]=useState<string|null>(null);
  const requested = urlParams.get('view');
  const [view, setView] = useState<View>(initialView ?? (requested === 'cardex' || requested === 'planning' || requested === 'watch' || requested === 'warehouse-totals' || requested === 'receipts' ? requested : 'balances'));
  const [item, setItem] = useState(urlParams.get('item_id') ?? '');
  const [warehouse, setWarehouse] = useState(urlParams.get('warehouse_id') ?? '');
  const [page, setPage] = useState(0);
  function changeView(next:View, selectedItem=item, selectedWarehouse=warehouse){
    const query=new URLSearchParams({view:next});
    if(selectedItem)query.set('item_id',selectedItem);
    if(selectedWarehouse)query.set('warehouse_id',selectedWarehouse);
    setView(next);setItem(selectedItem);setWarehouse(selectedWarehouse);setPage(0);
    router.replace(`/companies/${id}/inventory?${query}`,{scroll:false});
  }
  const request = useTradeDraftRequestKey();
  const toast = useToast();
  const {busy,formError,submit} = useFormSubmit('replenishment');
  const items = useResource(can('items', 'view') ? `inventory-items:${id}` : null, (signal) => masterApi.stockItems(id, signal));
  const warehouses = useResource(can('warehouses', 'view') ? `inventory-warehouses:${id}` : null, (signal) => masterApi.list(id, 'warehouse', signal));
  const filter = new URLSearchParams();
  if (item) filter.set('item_id', item);
  if (warehouse) filter.set('warehouse_id', warehouse);
  if (view === 'cardex') {
    for (const key of ['start_date','end_date','branch_id','lot_id','stock_state']) {
      const value = urlParams.get(key);
      if (value) filter.set(key,value);
    }
  }
  const params = new URLSearchParams(filter);
  params.set('limit', String(limit + 1));
  params.set('offset', String(page * limit));
  const today = view==='planning' && urlParams.get('order_date') ? journalDateToIso(journalDateInput(urlParams.get('order_date')!)) ?? journalDateToIso(journalDateInput())! : journalDateToIso(journalDateInput())!;
  const balanceView=view==='balances'||view==='warehouse-totals';
  const balances = useResource(balanceView ? `inventory-balances:${view}:${id}:${params}` : null, (signal) => view==='warehouse-totals'?stageTwoApi.warehouseTotals(id,params,signal):stageTwoApi.balances(id, params, signal));
  const cardex = useResource(view === 'cardex' ? `inventory-cardex:${id}:${filter}` : null, (signal) => stageTwoApi.cardex(id, filter, signal));
  const planningQuery = new URLSearchParams(params);
  planningQuery.delete('item_id');
  planningQuery.set('order_date', today);
  const planning = useResource(view === 'planning' ? `inventory-planning:${id}:${planningQuery}` : null, (signal) => stageTwoApi.replenishment(id, planningQuery, signal));
  const watchQuery = new URLSearchParams(params);
  watchQuery.set('as_of', today);
  watchQuery.set('idle_days', '90');
  watchQuery.set('expiry_days', '30');
  if(watchAlert)watchQuery.set('alert',watchAlert);
  const watch = useResource(view === 'watch' ? `inventory-watch:${id}:${watchQuery}` : null, (signal) => stageTwoApi.watch(id, watchQuery, signal));
  const exportQuery = view === 'watch' ? new URLSearchParams(watchQuery) : new URLSearchParams(filter);
  exportQuery.delete('limit');
  exportQuery.delete('offset');
  const exportKind = view === 'watch' ? 'stock-watch' : view === 'balances' || view === 'cardex' ? view : null;
  const active = balanceView ? balances : view === 'cardex' ? cardex : view === 'planning' ? planning : watch;
  const count = view === 'planning' ? planning.data?.rows.length ?? 0 : balanceView ? balances.data?.length ?? 0 : view === 'watch' ? watch.data?.length ?? 0 : cardex.data?.length ?? 0;
  const name = (key: string) => items.data?.find((entry) => entry.id === key)?.name ?? key;
  const store = (key: string) => warehouseLabel(warehouses.data??[],key);
  const itemOptions = (items.data ?? []).map(row => ({ id: row.id, label: `${row.name} · ${row.code}` }));
  const warehouseOptions = (warehouses.data ?? []).filter(row => view !== 'warehouse-totals' || !row.parent_warehouse_id)
    .map(row => ({ id: row.id, label: `${store(row.id)} · ${row.code}` }));
  const itemFilter = {
    value: itemOptions.find(row => row.id === item)?.label ?? '',
    options: itemOptions.map(row => row.label),
    onChange: (value: string) => { setItem(itemOptions.find(row => row.label === value)?.id ?? ''); setPage(0); },
  };
  const warehouseFilter = {
    value: warehouseOptions.find(row => row.id === warehouse)?.label ?? '',
    options: warehouseOptions.map(row => row.label),
    onChange: (value: string) => { setWarehouse(warehouseOptions.find(row => row.label === value)?.id ?? ''); setPage(0); },
  };
  const qty = formatOrderQuantity;
  const emptyContent = active.loading ? <SkeletonRows /> : active.error ? <ErrorState message={errorMessage(active.error)} action={<Button onClick={active.reload}>تلاش مجدد</Button>} /> : <EmptyState icon={<ArchiveBoxIcon size={40} weight="duotone" />} title="داده‌ای برای نمایش وجود ندارد" />;

  return <>
    <PageHeader icon={<ArchiveBoxIcon size={24} weight="duotone" />} title="موجودی انبار" />
    <ViewTabs label="نمای انبار" value={view} options={[
      {value:'balances',label:'موجودی به تفکیک محل'},
      {value:'warehouse-totals',label:'جمع موجودی انبار اصلی'},
      {value:'watch',label:'هشدارهای موجودی'},
      {value:'planning',label:'پیشنهاد تأمین'},
      {value:'cardex',label:'کاردکس کالا'},
      {value:'receipts',label:'سوابق رسید'},
    ]} onChange={value=>changeView(value,item,value==='cardex'||value==='receipts'?warehouse:'')}/>
    <TabContent value={view} className="space-y-4">{view==='receipts'?<InventoryDocumentsView direction="in" embedded/>:<TableToolbarScope><Panel className="flex flex-col gap-4"><TableExchange>{balanceView&&can('inventory', 'import') ?
      <WorkbookImportButton kind="opening-inventory" title="ورود موجودی افتتاحیه" onConfirmed={balances.reload}
        renderResult={(value) => value.effects.map((effect) => <ButtonLink key={effect.id} href={`/companies/${id}/journals/${effect.id}`}>مشاهدهٔ پیش‌نویس</ButtonLink>)} /> : null}</TableExchange>
      {view==='planning'&&can('inventory','import')&&<TableExchange><WorkbookImportButton kind="replenishment-policies" title="ورود سیاست‌های تأمین" label="ورود سیاست‌های تأمین از اکسل" onConfirmed={planning.reload}/></TableExchange>}
      {exportKind && can('reports','export') && !active.loading && !active.error && <TableExchange><TableDownloadLinks path={`/api/companies/${id}/exports/inventory/${exportKind}`} query={exportQuery}/></TableExchange>}
      {balanceView ? <Table stickyFirstColumn serverFilters={{ 0: itemFilter, 1: warehouseFilter }} caption={view==='warehouse-totals'?'جمع موجودی انبار اصلی و محل‌ها':'ماندهٔ موجودی به تفکیک محل'} emptyContent={emptyContent}><THead><tr><TH>کالا</TH><TH>انبار</TH><TH>وضعیت</TH><TH>مالکیت</TH><TH>موجودی</TH><TH>رزرو</TH><TH>قابل فروش</TH><TH>ارزش</TH>{view==='balances'?<TH className="w-px"><span className="sr-only">عملیات</span></TH>:null}</tr></THead><tbody>{(!active.loading && !active.error ? balances.data : undefined)?.slice(0, limit).map((row, i) => <TR key={`${row.item_id}:${row.warehouse_id}:${row.lot_id}:${i}`}><TD>{name(row.item_id)}</TD><TD>{store(row.warehouse_id)}</TD><TD>{stateLabels[row.stock_state]}</TD><TD>{row.ownership === 'owned' ? 'ملکی' : 'امانی'}</TD><TD>{qty(row.quantity)}</TD><TD>{qty(row.reserved_quantity)}</TD><TD>{qty(row.sellable_quantity)}</TD><TD>{formatOrderAmount(row.value_irr)}</TD>{view==='balances'?<TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${name(row.item_id)}`} actions={[
          {id:'cardex',label:'کاردکس کالا',onSelect:()=>changeView('cardex',row.item_id,row.warehouse_id)},
          {id:'lots',label:'سری و بچ کالا',onSelect:()=>setLotItem(row.item_id)},
          ...(items.data?.some(item=>item.id===row.item_id)?[{id:'profile',label:'مشخصات و سیاست تأمین',onSelect:()=>setProfile(items.data!.find(item=>item.id===row.item_id)!)}]:[]),
          ...(row.ownership==='owned'&&Number(row.quantity)>0?(row.stock_state==='in_transit'?(['receive'] as Action[]):row.stock_state==='quarantined'?(['release'] as Action[]):(['transfer','quarantine'] as Action[])).filter(action=>can('inventory',action==='transfer'||action==='receive'?'create':'edit')).map(action=>({id:action,label:movementLabels[action],onSelect:()=>setMovement({row,action})})):[]),
        ]}/></TD>:null}</TR>)}</tbody></Table> :
        view === 'cardex' ? <Table stickyFirstColumn serverFilters={{ 0: itemFilter, 2: warehouseFilter }} caption="کاردکس کالا" emptyContent={emptyContent}><THead><tr><TH>کالا</TH><TH>تاریخ</TH><TH>انبار</TH><TH>جهت</TH><TH>مقدار</TH><TH>ارزش</TH><TH>مانده مقدار</TH><TH>مانده ارزش</TH><TH className="w-px"><span className="sr-only">سند</span></TH></tr></THead><tbody>{(!active.loading && !active.error ? cardex.data : undefined)?.map((row) => <TR key={row.entry_id}><TD>{name(row.item_id)}</TD><TD>{formatDate(row.document_date)}</TD><TD>{store(row.warehouse_id)}</TD><TD>{row.direction === 'adjustment' ? 'تعدیل ارزش' : row.direction === 'in' ? 'ورود' : row.direction === 'out' ? 'خروج' : row.direction}</TD><TD>{qty(row.quantity)}</TD><TD>{formatOrderAmount(row.value_irr)}</TD><TD>{qty(row.quantity_balance)}</TD><TD>{formatOrderAmount(row.value_balance_irr)}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${name(row.item_id)} ${formatDate(row.document_date)}`} actions={[...(row.journal_id ? [{ id: 'journal', label: "سند", href: `/companies/${id}/journals/${row.journal_id}` }] : [])]}/></TD></TR>)}</tbody></Table> :
        view === 'planning' ? <Table stickyFirstColumn serverFilters={{ 1: warehouseFilter }} caption="پیشنهاد تأمین" emptyContent={emptyContent}><THead><tr><TH>کالا</TH><TH>انبار</TH><TH>موجودی</TH><TH>قابل فروش</TH><TH>در راه</TH><TH>خرید برنامه‌ریزی‌شده</TH><TH>مقدار پیشنهادی</TH><TH>پس از دریافت در راه</TH><TH>تاریخ دریافت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{(!active.loading && !active.error ? planning.data : undefined)?.rows.slice(0,limit).map((row) => <TR key={row.policy.id}><TD>{name(row.policy.item_id)}</TD><TD>{store(row.policy.warehouse_id)}</TD><TD>{qty(row.on_hand_quantity)}</TD><TD>{qty(row.sellable_quantity)}</TD><TD>{qty(row.in_transit_quantity)}</TD><TD>{qty(row.scheduled_purchase_quantity)}</TD><TD>{row.proposed_quantity === null ? 'نامشخص' : qty(row.proposed_quantity)}</TD><TD>{row.proposed_quantity_after_transfers===null?'نامشخص':qty(row.proposed_quantity_after_transfers)}</TD><TD>{formatDate(row.planned_receipt_date)}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${name(row.policy.item_id)}، ${store(row.policy.warehouse_id)}`} actions={[...(can('purchasing','create') && row.proposed_quantity !== null && Number(row.proposed_quantity)>0 ? [{ id: 'create-request', label: "ثبت درخواست خرید", onSelect: async()=>{const body={policy_id:row.policy.id,order_date:today,basis:'current_stock' as const,review_digest:row.review_digest};const created=await submit(()=>replenishmentApi.submit(id,body,request(body)));if(created)toast.success('درخواست خرید ثبت شد.');}, disabled: busy }] : []), ...(can('purchasing','create')&&row.proposed_quantity_after_transfers!==null&&Number(row.proposed_quantity_after_transfers)>0&&row.proposed_quantity_after_transfers!==row.proposed_quantity ? [{ id: 'create-conditional-request', label: "درخواست پس از دریافت در راه", onSelect: async()=>{const body={policy_id:row.policy.id,order_date:today,basis:'after_transfers' as const,review_digest:row.review_digest};const created=await submit(()=>replenishmentApi.submit(id,body,request(body)));if(created)toast.success('درخواست مشروط ثبت شد.');}, disabled: busy }] : [])]}/></TD></TR>)}</tbody></Table> :
        <Table stickyFirstColumn serverFilters={{ 0: itemFilter, 1: warehouseFilter, 5: {
          value: Object.entries(watchAlertLabels).find(([key]) => key === watchAlert)?.[1] ?? '',
          options: Object.values(watchAlertLabels),
          onChange: label => { setWatchAlert(Object.entries(watchAlertLabels).find(([, value]) => value === label)?.[0] ?? ''); setPage(0); },
        } }} caption="پایش موجودی" emptyContent={emptyContent}><THead><tr><TH>کالا</TH><TH>انبار</TH><TH>مقدار</TH><TH>انقضا</TH><TH>آخرین فروش</TH><TH>وضعیت پایش</TH></tr></THead><tbody>{(!active.loading && !active.error ? watch.data : undefined)?.slice(0,limit).map((row,i) => <TR key={`${row.item_id}:${row.lot_id}:${i}`}><TD>{name(row.item_id)}</TD><TD>{store(row.warehouse_id)}</TD><TD>{qty(row.quantity)}</TD><TD>{row.expires_on ? formatDate(row.expires_on) : 'نامشخص'}</TD><TD>{row.last_sale_on ? formatDate(row.last_sale_on) : '—'}</TD><TD>{[row.idle ? watchAlertLabels.idle : '', watchAlertLabels[row.expiry_status as keyof typeof watchAlertLabels]].filter(Boolean).join('، ') || 'عادی'}</TD></TR>)}</tbody></Table>}
      <FormMessage>{formError}</FormMessage>
      {view !== 'cardex' && (page > 0 || count > limit) ? <nav className="flex justify-between"><Button variant="secondary" disabled={!page} onClick={() => setPage(page-1)}>قبلی</Button><Button variant="secondary" disabled={count <= limit} onClick={() => setPage(page+1)}>بعدی</Button></nav> : null}
    </Panel></TableToolbarScope>}
    {view==='planning'?<ReplenishmentTransferPanel items={items.data??[]} warehouses={warehouses.data??[]} date={today} onChanged={planning.reload}/>:null}
    </TabContent>
    <Dialog open={!!lotItem} title={lotItem?`سری و بچ · ${name(lotItem)}`:'سری و بچ'} placement="end" onClose={()=>setLotItem(null)}>{lotItem?<InventoryLotsPanel key={lotItem} item={lotItem}/>:null}</Dialog>
    <DialogPresence>{movement?<StockMovementDialog row={movement.row} action={movement.action} warehouses={warehouses.data??[]} itemName={name(movement.row.item_id)} onClose={()=>setMovement(null)} onSaved={()=>{setMovement(null);balances.reload();}}/>:null}</DialogPresence>
    {profile?<ItemProfileDialog record={profile} onClose={()=>{setProfile(null);planning.reload();}}/>:null}
  </>;
}

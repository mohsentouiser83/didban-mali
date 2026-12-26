'use client';

import { useState } from 'react';
import { DetailFields } from '@/components/ui/detail';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { chartApi } from '@/lib/api/chart';
import { inventoryOperationsApi, type BranchTransferStage } from '@/lib/api/inventory-operations';
import { masterApi, warehouseLabel, type MasterRecord } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal, scaledTradeDecimal } from '@/lib/trade-orders';
import { InventoryPagination } from './inventory-pagination';

const stageLabel={dispatch:'ارسال',receipt:'دریافت',loss:'کسری مسیر'};
export function BranchTransfersPanel({intendedStage}:{intendedStage:BranchTransferStage['stage']}){
  const {company:{company_id:id},can}=useCompany();
  const [page,setPage]=useState(0);
  const [adding,setAdding]=useState(false);
  const [selected,setSelected]=useState<BranchTransferStage|null>(null);
  const records=useResource(can('journals','view')?`branch-transfers:${id}:${page}`:null,(signal)=>inventoryOperationsApi.branchTransfers(id,page*25,signal));
  const warehouses=useResource(can('warehouses','view')?`branch-transfer-warehouses:${id}`:null,(signal)=>masterApi.list(id,'warehouse',signal));
  const items=useResource(can('items','view')?`branch-transfer-items:${id}`:null,(signal)=>masterApi.stockItems(id, signal));
  const related=useResource(selected?.stage==='dispatch'?`branch-transfer-stages:${id}:${selected.transfer_id}`:null,(signal)=>inventoryOperationsApi.branchTransferStages(id,selected!.transfer_id,signal));
  const update=(record:BranchTransferStage)=>{setAdding(false);setSelected(record);records.reload();related.reload();};
  return <Panel className="space-y-3"><div className="flex flex-wrap justify-between gap-2"><PanelTitle>انتقال موجودی بین شعب</PanelTitle>{intendedStage==='dispatch'&&can('inventory','create')&&can('journals','create')&&can('warehouses','view')&&can('items','view')&&can('chart_of_accounts','view')?<Button onClick={()=>setAdding(true)}>ثبت ارسال</Button>:null}</div>
    {!can('journals','view')?<p className="text-sm text-muted">مشاهدهٔ سند حسابداری برای بررسی انتقال بین شعب لازم است.</p>:records.loading?<SkeletonRows/>:records.error?<ErrorState message={errorMessage(records.error)}/>:<Table caption="سوابق ارسال و دریافت بین شعب" emptyContent={<EmptyState title="انتقالی ثبت نشده است." />}><THead><tr><TH>مرجع</TH><TH>مرحله</TH><TH>مبدأ</TH><TH>مقصد</TH><TH>مقدار</TH><TH>ارزش</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{records.data?.length ? records.data.slice(0,25).map((row)=><TR key={row.journal.id} detail={() => setSelected(row)}><TD>{row.reference}</TD><TD>{stageLabel[row.stage]}</TD><TD>{warehouseLabel(warehouses.data??[],row.source_warehouse_id)}</TD><TD>{warehouseLabel(warehouses.data??[],row.destination_warehouse_id)}</TD><TD>{formatOrderQuantity(row.quantity)}</TD><TD>{formatOrderAmount(row.value_irr)}</TD><TD><Badge tone={row.journal.status==='posted'?'success':'neutral'}>{row.journal.status==='posted'?'ثبت قطعی':'پیش‌نویس'}</Badge></TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${row.reference}`} actions={[{ id: 'review', label: "بازبینی", onSelect: ()=>setSelected(row) }]}/></TD></TR>) : null}</tbody></Table>}
    <InventoryPagination page={page} count={records.data?.length??0} onPage={setPage}/>
    <DialogPresence>{adding?<DispatchEditor warehouses={warehouses.data??[]} items={items.data??[]} onClose={()=>setAdding(false)} onSaved={update}/>:null}</DialogPresence>
    <DialogPresence>{selected?<StageReview intendedStage={intendedStage} key={selected.journal.id} record={selected} related={related.data??[]} relatedLoading={related.loading} relatedError={related.error} onClose={()=>setSelected(null)} onUpdated={update}/>:null}</DialogPresence>
  </Panel>;
}
function DispatchEditor({warehouses,items,onClose,onSaved}:{warehouses:MasterRecord[];items:MasterRecord[];onClose:()=>void;onSaved:(record:BranchTransferStage)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [source,setSource]=useState(''),[destination,setDestination]=useState(''),[item,setItem]=useState(''),[lot,setLot]=useState('');
  const [date,setDate]=useState(journalDateInput),[quantity,setQuantity]=useState(''),[reference,setReference]=useState(''),[account,setAccount]=useState('');
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('branch-dispatch');
  const requestKey=useTradeDraftRequestKey();
  const accounts=useResource(`branch-transfer-accounts:${id}`,(signal)=>chartApi.accounts(id,{signal}));
  const roles=useResource(`branch-transfer-roles:${id}`,(signal)=>chartApi.roles(id,{signal}));
  const lots=useResource(item?`branch-transfer-lots:${id}:${item}`:null,(signal)=>inventoryOperationsApi.lots(id,item,signal));
  const sourceBranch=warehouses.find((row)=>row.id===source)?.branch_id;
  const options=warehouses.filter((row)=>row.is_active&&row.branch_id);
  async function save(){
    const iso=journalDateToIso(date),qty=parseOrderDecimal(quantity);
    if(!source||!destination||!item||!iso||!qty||qty==='0'||!account||!reference.trim())return reject({reference:'اطلاعات ارسال و حساب واسط را کامل کنید.'});
    const body={source_warehouse_id:source,destination_warehouse_id:destination,item_id:item,lot_id:lot||null,document_date:iso,quantity:qty,clearing_account_id:account,reference:reference.trim()};
    const result=await submit(()=>inventoryOperationsApi.prepareBranchDispatch(id,{...body,transfer_id:requestKey(body)}));if(result)onSaved(result);
  }
  return <Dialog open placement="end" title="ثبت ارسال بین شعب" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={()=>void save()}>آماده‌سازی سند ارسال</Button>}><div className="space-y-3">
    <SelectField id="branch-dispatch-source_warehouse_id" label="انبار مبدأ" required placeholder="انتخاب" value={source} options={options.map((row)=>({value:row.id,label:warehouseLabel(warehouses,row.id)}))} onChange={(e)=>{setSource(e.target.value);setDestination('');}} error={fieldErrors.source_warehouse_id}/>
    <SelectField id="branch-dispatch-destination_warehouse_id" label="انبار مقصد (شعبهٔ دیگر)" required placeholder="انتخاب" value={destination} options={options.filter((row)=>row.branch_id!==sourceBranch).map((row)=>({value:row.id,label:warehouseLabel(warehouses,row.id)}))} onChange={(e)=>setDestination(e.target.value)} error={fieldErrors.destination_warehouse_id}/>
    <SelectField id="branch-dispatch-item_id" label="کالا" required placeholder="انتخاب" value={item} options={items.filter((row)=>row.is_active).map((row)=>({value:row.id,label:row.name}))} onChange={(e)=>{setItem(e.target.value);setLot('');}} error={fieldErrors.item_id}/>
    {lots.data?.length?<SelectField id="branch-dispatch-lot_id" label="سری / بچ" value={lot} options={[{value:'',label:'بدون سری'},...lots.data.map((row)=>({value:row.id,label:row.lot_code}))]} onChange={(e)=>setLot(e.target.value)} error={fieldErrors.lot_id}/>:null}
    <TextField id="branch-dispatch-quantity" label="مقدار ارسال" required ltr value={quantity} onChange={(e)=>setQuantity(e.target.value)} error={fieldErrors.quantity}/>
    <TextField id="branch-dispatch-document_date" label="تاریخ ارسال (شمسی)" calendar required ltr value={date} onChange={(e)=>setDate(e.target.value)} error={fieldErrors.document_date}/>
    <TextField id="branch-dispatch-reference" label="مرجع ارسال" required value={reference} onChange={(e)=>setReference(e.target.value)} error={fieldErrors.reference}/>
    <SelectField id="branch-dispatch-clearing_account_id" label="حساب واسط اختصاصی انتقال داخلی" required placeholder="انتخاب" value={account} options={(accounts.data??[]).filter((row)=>row.is_active&&row.level==='subsidiary'&&row.normal_balance==='debit'&&row.code.startsWith('1')&&!row.detail1?.required&&!row.detail2?.required&&!roles.data?.some((role)=>role.account_id===row.id)).map((row)=>({value:row.id,label:`${row.code} · ${row.title}`}))} onChange={(e)=>setAccount(e.target.value)} error={fieldErrors.clearing_account_id}/>
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}
function StageReview({intendedStage,record,related,relatedLoading,relatedError,onUpdated,onClose}:{intendedStage:BranchTransferStage['stage'];record:BranchTransferStage;related:BranchTransferStage[];relatedLoading:boolean;relatedError:unknown;onUpdated:(record:BranchTransferStage)=>void;onClose:()=>void}){
  const {company:{company_id:id},can}=useCompany();
  const [date,setDate]=useState(journalDateInput);
  const [quantity,setQuantity]=useState(record.quantity);
  const [expense,setExpense]=useState(''),[reason,setReason]=useState('');
  const completed=related.filter((row)=>row.stage!=='dispatch'&&row.journal.status==='posted');
  const balance=scaledTradeDecimal(record.quantity)-completed.reduce((sum,row)=>sum+scaledTradeDecimal(row.quantity),0n);
  const remaining=balance>0n?`${balance.toString().padStart(7,'0').slice(0,-6)}.${balance.toString().padStart(7,'0').slice(-6)}`:'0';
  const accounts=useResource(can('chart_of_accounts','view')?`branch-loss-accounts:${id}`:null,(signal)=>chartApi.accounts(id,{signal}));
  const {busy,fieldErrors,formError,submit,reject}=useFormSubmit('branch-receipt');
  async function receive(){const iso=journalDateToIso(date),qty=parseOrderDecimal(quantity);if(!iso)return reject({document_date:'تاریخ دریافت را بررسی کنید.'});if(!qty||qty==='0')return reject({quantity:'مقدار دریافت را وارد کنید.'});const result=await submit(()=>inventoryOperationsApi.prepareBranchReceipt(id,record.journal.id,iso,qty));if(result)onUpdated(result);}
  async function loss(){const iso=journalDateToIso(date);if(!iso||!reason.trim()||!expense)return reject({reason:'تاریخ، دلیل و حساب هزینه را وارد کنید.'});const result=await submit(()=>inventoryOperationsApi.prepareBranchLoss(id,record.journal.id,{document_date:iso,reason:reason.trim(),expense_account_id:expense}));if(result)onUpdated(result);}
  return <Dialog open title={`${stageLabel[record.stage]} · ${record.reference}`} placement="end" onClose={()=>{if(!busy)onClose();}}><div className="space-y-4">
    <DetailFields fields={[
      ['تاریخ سند', formatDate(record.journal.document_date), 'date'],
      ['مقدار', formatOrderQuantity(record.quantity), 'group'],
      ['ارزش', formatOrderAmount(record.value_irr), 'amount'],
    ]} />
    {record.reason?<p>{record.reason}</p>:null}
    <JournalPostingReview journal={record.journal}/>
    {record.journal.status==='draft'&&can('inventory','approve')&&can('journals','approve')&&can('journals','post')?<Button busy={busy} onClick={async()=>{const posted=await submit(()=>inventoryOperationsApi.postBranchTransfer(id,record));if(posted)onUpdated(posted);}}>تأیید نسخه و ثبت قطعی {stageLabel[record.stage]}</Button>:null}
    {record.stage==='dispatch'&&relatedLoading?<SkeletonRows/>:null}
    {record.stage==='dispatch'&&relatedError?<ErrorState message={errorMessage(relatedError)}/>:null}
    {intendedStage!=='dispatch'&&record.stage==='dispatch'&&!relatedLoading&&!relatedError&&record.journal.status==='posted'&&balance>0n&&can('inventory','create')&&can('journals','create')?<>
      <p>مانده در مسیر {formatOrderQuantity(remaining)}</p>
      <TextField id="branch-receipt-document_date" label="تاریخ دریافت یا کسری (شمسی)" calendar required ltr value={date} onChange={(e)=>setDate(e.target.value)} error={fieldErrors.document_date}/>
      {intendedStage==='receipt'&&!completed.some((row)=>row.stage==='receipt')?<><TextField id="branch-receipt-quantity" label="مقدار واقعی دریافت" required ltr value={quantity} onChange={(e)=>setQuantity(e.target.value)} error={fieldErrors.quantity}/><Button busy={busy} onClick={()=>void receive()}>آماده‌سازی سند دریافت</Button></>:null}
      {intendedStage==='loss'&&can('chart_of_accounts','view')?<section className="space-y-3 rounded-control border border-border p-3"><h3 className="font-medium">کسری تأیید‌شدهٔ باقی‌مانده در مسیر</h3>
        <SelectField id="branch-receipt-expense_account_id" label="حساب هزینه کسری" required placeholder="انتخاب" value={expense} options={(accounts.data??[]).filter((row)=>row.is_active&&row.level==='subsidiary'&&/^[78]/.test(row.code)&&['debit','either'].includes(row.normal_balance??'')&&!row.detail1?.required&&!row.detail2?.required).map((row)=>({value:row.id,label:`${row.code} · ${row.title}`}))} onChange={(e)=>setExpense(e.target.value)} error={fieldErrors.expense_account_id}/>
        <TextField id="branch-receipt-reason" label="دلیل و مدرک کسری" required value={reason} onChange={(e)=>setReason(e.target.value)} error={fieldErrors.reason}/><Button variant="secondary" busy={busy} onClick={()=>void loss()}>آماده‌سازی سند کسری مسیر</Button></section>:null}
    </>:null}
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}

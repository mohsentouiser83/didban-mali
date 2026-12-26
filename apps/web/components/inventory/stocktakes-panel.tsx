'use client';

import { ClipboardTextIcon } from '@solar-icons/react/line-duotone/clipboard-text';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { VerifiedCheckIcon as SealCheckIcon } from '@solar-icons/react/line-duotone/verified-check';
import { BoxMinimalisticIcon as WarehouseIcon } from '@solar-icons/react/line-duotone/box-minimalistic';
import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel } from '@/components/ui/panel';
import { DocumentEntryFields, DocumentEntryLines } from '@/components/ui/document-entry';
import { DetailFields } from '@/components/ui/detail';
import { PageHeader } from '@/components/ui/page-header';
import { ArchiveDownIcon as ArchiveBoxIcon } from '@solar-icons/react/bold-duotone/archive-down';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { useTradeDraftRequestKey } from '@/hooks/use-trade-orders';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import { journalsApi } from '@/lib/api/journals';
import { ApiRequestError } from '@/lib/api/client';
import { chartApi } from '@/lib/api/chart';
import { inventoryOperationsApi } from '@/lib/api/inventory-operations';
import { inventoryReviewApi, type Count, type CountLineInput, type ShortagePosting } from '@/lib/api/inventory-review';
import { masterApi, warehouseLabel, type MasterRecord } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';
import { InventoryPagination } from './inventory-pagination';

const status:Record<string,string>={draft:'پیش‌نویس',confirmed:'تأیید شمارش',adjusted:'تعدیل‌شده',legacy_posted:'ثبت قدیمی',legacy_draft:'پیش‌نویس قدیمی'};
const newLine=():CountLineInput=>({item_id:'',lot_id:null,stock_state:'available',counted_quantity:'',reason:null});
export function InventoryRecordsView(){
  const {company:{company_id:id},can}=useCompany();
  const [page,setPage]=useState(0);
  const [adding,setAdding]=useState(false);
  const [selected,setSelected]=useState<Count|null>(null);
  const counts=useResource(`stocktakes:${id}:${page}`,(signal)=>inventoryReviewApi.counts(id,page*25,signal));
  const items=useResource(can('items','view')?`stocktake-items:${id}`:null,(signal)=>masterApi.stockItems(id, signal));
  const warehouses=useResource(can('warehouses','view')?`stocktake-warehouses:${id}`:null,(signal)=>masterApi.list(id,'warehouse',signal));
  return <>
    <PageHeader icon={<ArchiveBoxIcon size={24}/>} title="انبارگردانی" actions={can('inventory','create')&&can('items','view')&&can('warehouses','view')?<Button onClick={()=>setAdding(true)}>ثبت شمارش</Button>:null}/>
    <Panel className="space-y-3">
    {counts.loading?<SkeletonRows/>:counts.error?<ErrorState message={errorMessage(counts.error)}/>:<Table caption="سوابق انبارگردانی"
        statistics={{ page: true, metrics: [
          { label: 'تعداد انبارگردانی‌ها', kind: 'count', icon: ClipboardTextIcon },
          { label: 'پیش‌نویس', kind: 'count', icon: PencilSimpleIcon, group: 'draft' },
          { label: 'تأیید شمارش', kind: 'count', icon: SealCheckIcon, group: 'confirmed' },
          { label: 'انبارهای متمایز', kind: 'distinct', icon: WarehouseIcon, by: 'warehouse' },
        ] }} emptyContent={<EmptyState title="شمارشی ثبت نشده است." />}><THead><tr><TH>مرجع</TH><TH>انبار</TH><TH>تاریخ</TH><TH>وضعیت</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead><tbody>{counts.data?.length ? counts.data.slice(0,25).map((count)=><TR key={count.id} detail={() => setSelected(count)} statistics={{ groups: [count.status], ids: { warehouse: count.warehouse_id } }}><TD>{count.reference}{count.number && <> · <bdi dir="ltr">{count.number}</bdi></>}</TD><TD>{warehouseLabel(warehouses.data??[],count.warehouse_id)}</TD><TD>{formatDate(count.count_date)}</TD><TD>{status[count.status]??count.status}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${count.reference}`} actions={[{ id: 'review', label: "بازبینی", onSelect: ()=>setSelected(count) }]}/></TD></TR>) : null}</tbody></Table>}
    <InventoryPagination page={page} count={counts.data?.length??0} onPage={setPage}/>
    </Panel>
    <DialogPresence>{adding?<CountEditor items={items.data??[]} warehouses={warehouses.data??[]} onClose={()=>setAdding(false)} onSaved={(row)=>{setAdding(false);setSelected(row);counts.reload();}}/>:null}</DialogPresence>
    <DialogPresence>{selected?<CountReview key={selected.id} count={selected} items={items.data??[]} onClose={()=>setSelected(null)} onUpdated={(row)=>{setSelected(row);counts.reload();}}/>:null}</DialogPresence>
  </>;
}
function CountEditor({items,warehouses,onClose,onSaved}:{items:MasterRecord[];warehouses:MasterRecord[];onClose:()=>void;onSaved:(row:Count)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [warehouse,setWarehouse]=useState('');
  const [date,setDate]=useState(journalDateInput);
  const [reference,setReference]=useState('');
  const [lines,setLines]=useState<CountLineInput[]>([newLine()]);
  const request=useTradeDraftRequestKey();
  const {busy,formError,fieldErrors,submit,reject}=useFormSubmit('count');
  async function save(){
    const count_date=journalDateToIso(date);const selected=warehouses.find((w)=>w.id===warehouse);
    if(!selected||!count_date||!reference.trim()||lines.some((line)=>!line.item_id||parseOrderDecimal(line.counted_quantity)===null))return reject({reference:'انبار، تاریخ، مرجع و ردیف‌های شمارش را بررسی کنید.'});
    const body={warehouse_id:warehouse,branch_id:selected.branch_id,count_date,reference:reference.trim(),lines:lines.map((line)=>({...line,counted_quantity:parseOrderDecimal(line.counted_quantity)!}))};
    const result=await submit(()=>inventoryReviewApi.createCount(id,body,request(body)));
    if(result)onSaved(result);
  }
  return <Dialog open placement="end" title="ثبت شمارش" onClose={()=>{if(!busy)onClose();}} footer={<Button busy={busy} onClick={()=>void save()}>ثبت پیش‌نویس</Button>}><div className="space-y-3">
    <Panel className="@container">
      <DocumentEntryFields>
        <SelectField id="count-warehouse_id" label="انبار" required value={warehouse} placeholder="انتخاب"
          options={warehouses.filter(row => row.is_active).map(row => ({ value: row.id, label: warehouseLabel(warehouses,row.id) }))}
          onChange={event => setWarehouse(event.target.value)} error={fieldErrors.warehouse_id} />
        <TextField id="count-count_date" label="تاریخ شمارش (شمسی)" calendar ltr required value={date}
          onChange={event => setDate(event.target.value)} error={fieldErrors.count_date} />
        <TextField id="count-reference" label="مرجع شمارش" required value={reference}
          onChange={event => setReference(event.target.value)} error={fieldErrors.reference} />
      </DocumentEntryFields>
    </Panel>
    <DocumentEntryLines id="count-lines" title={`اقلام شمارش (${toPersianDigits(String(lines.length))})`}
      add={{ label: 'افزودن ردیف', disabled: busy, onClick: () => setLines(current => [...current, newLine()]) }}>
      {lines.map((line, index) => <CountLineEditor key={index} index={index} line={line} items={items}
        update={next => setLines(current => current.map((row, i) => i === index ? next : row))}
        remove={lines.length > 1 ? () => setLines(current => current.filter((_, i) => i !== index)) : undefined} />)}
    </DocumentEntryLines>
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}
function CountLineEditor({line,index,items,update,remove}:{line:CountLineInput;index:number;items:MasterRecord[];update:(line:CountLineInput)=>void;remove?:()=>void}){
  const {company:{company_id:id}}=useCompany();
  const lots=useResource(line.item_id?`count-lots:${id}:${line.item_id}`:null,(signal)=>inventoryOperationsApi.lots(id,line.item_id,signal));
  return <li className="grid min-w-0 grid-cols-1 gap-3 py-3 sm:grid-cols-2">
    <SelectField id={`count-item-${index}`} label="کالا" required value={line.item_id} placeholder="انتخاب" options={items.filter((row)=>row.is_active).map((row)=>({value:row.id,label:row.name}))} onChange={(e)=>update({...line,item_id:e.target.value,lot_id:null})}/>
    {lots.data?.length?<SelectField id={`count-lot-${index}`} label="سری / بچ" value={line.lot_id??''} options={[{value:'',label:'بدون سری'},...lots.data.map((lot)=>({value:lot.id,label:lot.lot_code}))]} onChange={(e)=>update({...line,lot_id:e.target.value||null})}/>:null}
    <SelectField id={`count-state-${index}`} label="وضعیت" value={line.stock_state} options={[{value:'available',label:'در انبار'},{value:'quarantined',label:'قرنطینه'}]} onChange={(e)=>update({...line,stock_state:e.target.value as CountLineInput['stock_state']})}/>
    <TextField id={`count-qty-${index}`} label="مقدار شمارش‌شده" required value={line.counted_quantity} onChange={(e)=>update({...line,counted_quantity:e.target.value})}/>
    <TextField id={`count-reason-${index}`} label="علت اختلاف" value={line.reason??''} onChange={(e)=>update({...line,reason:e.target.value||null})}/>
    {remove?<Button variant="secondary" onClick={remove}>حذف ردیف</Button>:null}
  </li>;
}
function CountReview({count,items,onClose,onUpdated}:{count:Count;items:MasterRecord[];onClose:()=>void;onUpdated:(row:Count)=>void}){
  const {company:{company_id:id},can}=useCompany();
  const [account,setAccount]=useState('');
  const [incomeAccount,setIncomeAccount]=useState('');
  const [surplusValues,setSurplusValues]=useState<Record<number,{value_irr:string;evidence:string}>>({});
  const [draft,setDraft]=useState<ShortagePosting|null>(null);
  const variance=useResource(`count-variance:${id}:${count.id}:${count.version}`,(signal)=>inventoryReviewApi.variance(id,count.id,signal));
  const accounts=useResource(can('chart_of_accounts','view')?`count-expenses:${id}`:null,(signal)=>chartApi.accounts(id,{signal}));
  const roles=useResource(can('chart_of_accounts','view')?`count-income-roles:${id}`:null,(signal)=>chartApi.roles(id,{signal}));
  const previous=useResource(`count-posting:${id}:${count.id}` ,async(signal)=>{try{return await inventoryReviewApi.shortage(id,count.id,signal);}catch(error){if(error instanceof ApiRequestError&&error.status===404)return null;throw error;}});
  const {busy,formError,fieldErrors,submit,reject}=useFormSubmit('count-review');
  const posting=draft??previous.data;
  const shortages=count.lines.some((row)=>Number(row.difference_quantity)<0);
  const surplusLines=count.lines.filter((row)=>Number(row.difference_quantity)>0);
  const surplus=surplusLines.length>0;
  const selectableAccounts=(accounts.data??[]).filter((row)=>row.is_active&&row.level==='subsidiary'&&!row.detail1?.required&&!row.detail2?.required);
  async function prepareAdjustment(){
    if(shortages&&!account)return reject({expense_account_id:'حساب هزینه را انتخاب کنید.'});
    if(surplus&&!incomeAccount)return reject({income_account_id:'حساب درآمد مازاد را انتخاب کنید.'});
    const values=surplusLines.map((line)=>({position:line.position,value_irr:surplusValues[line.position]?.value_irr??'',evidence:surplusValues[line.position]?.evidence.trim()??''}));
    if(values.some((row)=>!/^\d+$/.test(row.value_irr)||BigInt(row.value_irr)<=0n||!row.evidence))return reject({surpluses:'برای هر مازاد، بهای مستند و مدرک آن را وارد کنید.'});
    const result=await submit(()=>inventoryReviewApi.prepareShortage(id,count,shortages?account:null,null,surplus?incomeAccount:null,values));
    if(result)setDraft(result);
  }
  const journal=useResource(posting?`count-journal:${id}:${posting.journal_id}:${posting.version}:${posting.status}`:null,(signal)=>journalsApi.get(id,posting!.journal_id,signal));
  return <Dialog open placement="end" title={count.reference} onClose={()=>{if(!busy)onClose();}}><div className="space-y-4">
    <DetailFields fields={[
      ['تاریخ شمارش', formatDate(count.count_date), 'date'],
      ['وضعیت', status[count.status] ?? count.status, 'status'],
      ['نسخه', toPersianDigits(String(count.version)), 'version'],
    ]} />
    <Table caption="شمارش و اختلاف"><THead><tr><TH>کالا</TH><TH>سیستم</TH><TH>شمارش</TH><TH>اختلاف</TH><TH>ارزش اختلاف</TH></tr></THead><tbody>{count.lines.map((line)=><TR key={line.position}><TD>{items.find((item)=>item.id===line.item_id)?.name??line.item_id}</TD><TD>{formatOrderQuantity(line.expected_quantity)}</TD><TD>{formatOrderQuantity(line.counted_quantity)}</TD><TD>{formatOrderQuantity(line.difference_quantity)}</TD><TD>{variance.data?.find((row)=>row.position===line.position)?.value_irr!==null&&variance.data?.find((row)=>row.position===line.position)?.value_irr!==undefined?formatOrderAmount(variance.data.find((row)=>row.position===line.position)!.value_irr!):'نامشخص'}</TD></TR>)}</tbody></Table>
    {variance.error?<FormMessage>{errorMessage(variance.error)}</FormMessage>:null}
    {count.status==='draft'&&!shortages&&!surplus&&can('inventory','approve')?<Button busy={busy} onClick={async()=>{const result=await submit(()=>inventoryReviewApi.confirm(id,count));if(result)onUpdated(result);}}>تأیید نسخه شمارش</Button>:null}
    {count.status==='draft'&&(shortages||surplus)&&can('inventory','create')&&!posting&&!previous.loading?<>
      {shortages?<SelectField id="count-review-expense_account_id" label="حساب هزینه کسری" required value={account} placeholder="انتخاب" options={selectableAccounts.filter((row)=>/^[78]/.test(row.code)&&['debit','either'].includes(row.normal_balance??'')).map((row)=>({value:row.id,label:`${row.code} · ${row.title}`}))} onChange={(e)=>setAccount(e.target.value)} error={fieldErrors.expense_account_id}/>:null}
      {surplus?<><SelectField id="count-review-income_account_id" label="حساب درآمد مازاد انبارگردانی" required value={incomeAccount} placeholder="انتخاب حساب اختصاصی" options={selectableAccounts.filter((row)=>row.code.startsWith('603')&&row.normal_balance==='credit'&&!roles.data?.some((role)=>role.account_id===row.id)).map((row)=>({value:row.id,label:`${row.code} · ${row.title}`}))} onChange={(e)=>setIncomeAccount(e.target.value)} error={fieldErrors.income_account_id}/>
        <p className="text-sm text-muted">مازاد واقعی باید با بررسی منشأ و بهای مستند تأیید شود. اختلاف ناشی از سند اشتباه یا ثبت‌نشده در گردش اصلاح آن سند بررسی می‌شود.</p>
        {surplusLines.map((line)=><section key={line.position} className="space-y-2 rounded-control border border-border p-3"><h3 className="font-medium">{items.find((item)=>item.id===line.item_id)?.name??line.item_id} · {formatOrderQuantity(line.difference_quantity)}</h3>
          <AmountField id={`count-review-surplus-${line.position}`} label="بهای کل مستند مازاد (ریال)" required value={surplusValues[line.position]?.value_irr??''} onValueChange={(value_irr)=>setSurplusValues((current)=>({...current,[line.position]:{evidence:current[line.position]?.evidence??'',value_irr}}))} error={fieldErrors.surpluses}/>
          <TextField id={`count-review-evidence-${line.position}`} label="مرجع مدرک بها و بررسی منشأ" required value={surplusValues[line.position]?.evidence??''} onChange={(e)=>setSurplusValues((current)=>({...current,[line.position]:{value_irr:current[line.position]?.value_irr??'',evidence:e.target.value}}))}/>
        </section>)}
      </>:null}
      <Button busy={busy} onClick={()=>void prepareAdjustment()}>آماده‌سازی سند {surplus?'تعدیل':'کسری'}</Button>
    </>:null}
    {posting?<>
      {posting.shortages.length?<><p>ارزش کسری {formatOrderAmount(posting.value_irr)}</p><Table caption="کسری‌های سند"><THead><tr><TH>مقدار</TH><TH>ارزش</TH><TH>علت</TH></tr></THead><tbody>{posting.shortages.map((line)=><TR key={line.position}><TD>{formatOrderQuantity(line.quantity)}</TD><TD>{formatOrderAmount(line.value_irr)}</TD><TD>{line.reason??'—'}</TD></TR>)}</tbody></Table></>:null}
      {posting.surpluses?.length?<><p>ارزش مازاد {formatOrderAmount(posting.surplus_value_irr)}</p><Table caption="مازاد‌های سند"><THead><tr><TH>مقدار</TH><TH>ارزش</TH><TH>مدرک بها و منشأ</TH></tr></THead><tbody>{posting.surpluses.map((line)=><TR key={line.position}><TD>{formatOrderQuantity(line.quantity)}</TD><TD>{formatOrderAmount(line.value_irr)}</TD><TD>{line.evidence}</TD></TR>)}</tbody></Table></>:null}
      <ButtonLink href={`/companies/${id}/journals/${posting.journal_id}`}>مشاهدهٔ سند</ButtonLink>{journal.data?<JournalPostingReview journal={journal.data}/>:null}
      {posting.status==='draft'&&journal.data&&can('inventory','approve')&&can('journals','approve')&&can('journals','post')?<Button busy={busy} onClick={async()=>{const result=await submit(()=>inventoryReviewApi.postShortage(id,count,posting));if(result){setDraft(result);onUpdated({...count,status:'adjusted',version:count.version+1});}}}>تأیید نسخه و ثبت قطعی {surplus?'تعدیل':'کسری'}</Button>:null}
    </>:null}
    {previous.error?<FormMessage>{errorMessage(previous.error)}</FormMessage>:null}
    <FormMessage>{formError}</FormMessage>
  </div></Dialog>;
}

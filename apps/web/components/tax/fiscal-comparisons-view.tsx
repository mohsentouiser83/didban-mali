'use client';
import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import { CoinsIcon } from '@solar-icons/react/line-duotone/coins';
import { DocumentTextIcon as FileTextIcon } from '@solar-icons/react/line-duotone/document-text';
import { UnlinkIcon as LinkBreakIcon } from '@solar-icons/react/linear/unlink';
import { MapPointIcon as MapPinIcon } from '@solar-icons/react/line-duotone/map-point';
import { BillListIcon as ReceiptIcon } from '@solar-icons/react/line-duotone/bill-list';
import { DangerCircleIcon as WarningCircleIcon } from '@solar-icons/react/line-duotone/danger-circle';
import { DetailFields, DetailActions, detailIcon } from '@/components/ui/detail';

import { SectionTabs, TabContent } from '@/components/ui/section-tabs';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useState } from 'react';
import { ChoiceField } from '@/components/ui/choice-field';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { Button,ButtonLink } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { TextField,FormMessage } from '@/components/ui/field';
import { SelectField, ViewTabs } from '@/components/ui/selection';
import { PageHeader } from '@/components/ui/page-header';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { EmptyState,ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TH,TD,THead,TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useResource } from '@/hooks/use-resource';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { accessApi } from '@/lib/api/access';
import { taxApi,type FiscalComparison,type ComparisonStatus,type UnmatchedInvoice } from '@/lib/api/tax';
import type { OrderKind } from '@/lib/api/trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { formatDate,toPersianDigits } from '@/lib/format';
import { journalDateInput,latinDigits } from '@/lib/journal-format';
import { tradeOrderPath } from '@/lib/trade-orders';
import { comparisonLabels,directionLabels,fiscalFields,money,observationLabels,subjectLabels } from './tax-shared';
import { FiscalObservationDialog } from './fiscal-observation-dialog';

function fiscalBadge(status:ComparisonStatus){return <Badge tone={status==='matched_available_fields'?'success':status==='differences'?'warning':'neutral'}>{comparisonLabels[status]}</Badge>;}
function invoicePath(id:string,direction:OrderKind,invoice:UnmatchedInvoice){return `${tradeOrderPath(id,direction)}/${invoice.order_id}/documents/invoice/${invoice.invoice_id}`;}
function Pagination({page,setPage,more}:{page:number;setPage:(page:number)=>void;more:boolean}){return <div className="flex items-center gap-2"><Button variant="secondary" disabled={page===0} onClick={()=>setPage(page-1)}>قبلی</Button><span className="text-sm text-muted">صفحه {toPersianDigits(String(page+1))}</span><Button variant="secondary" disabled={!more} onClick={()=>setPage(page+1)}>بعدی</Button></div>;}

export function FiscalComparisonsView(){
  const {year}=useCompanyPeriod();
  return <FiscalComparisons key={year ?? "unselected"}/>;
}

function FiscalComparisons(){
  const {company:{company_id:id},can,access}=useCompany(),router=useRouter(),{year:activeYear}=useCompanyPeriod();
  const options=Object.entries(directionLabels).filter(([value])=>can(value==='purchase'?'purchasing':'sales','view')).map(([value,label])=>({value,label}));
  const [direction,setDirection]=useState<OrderKind>((options[0]?.value??'sale') as OrderKind),[status,setStatus]=useState<ComparisonStatus|''>(''),[query,setQuery]=useState(''),[page,setPage]=useState(0),[unmatchedPage,setUnmatchedPage]=useState(0),[creating,setCreating]=useState(false),[branch,setBranch]=useState('');
  const year=String(activeYear??latinDigits(journalDateInput()).split('/')[0]),validYear=/^\d{1,4}$/.test(latinDigits(year))&&Number(latinDigits(year))>0;
  const permitted=can('journals','view')&&options.length>0,base=`/companies/${id}/reconciliation/fiscal-comparisons`;
  const branches=useResource(can('branches','view')?`tax-branches:${id}`:null,signal=>accessApi.listBranches(id,{signal}));
  const comparisons=useResource(permitted?`fiscal-comparisons:${id}:${direction}:${status}:${query}:${page}`:null,signal=>taxApi.comparisons(id,direction,status,query,page*50,signal));
  const invoices=useResource(permitted&&validYear?`fiscal-unmatched:${id}:${direction}:${year}:${branch}:${unmatchedPage}`:null,signal=>taxApi.unmatched(id,direction,Number(latinDigits(year)),branch,unmatchedPage*50,signal));
  return <><PageHeader icon={<FileTextIcon size={24}/>} title="تطبیق صورت‌حساب‌های سامانه مؤدیان" actions={<>{permitted&&can('tax', 'create')&&<><Button onClick={()=>setCreating(true)}>ثبت مشاهده</Button></>}</>}/>
    <Panel className="grid gap-3"><p className="rounded-control bg-warning-soft text-warning p-3 text-sm">وضعیت‌های این بخش از گزارش‌ها و شواهد دریافتی ثبت می‌شوند. اتصال ارسال و استعلام مستقیم سامانه مؤدیان در دسترس نیست.</p>
    {!permitted?<ErrorState message="برای تطبیق مالیاتی، مشاهده اسناد حسابداری و خرید یا فروش لازم است."/>:<div className="grid gap-3 sm:grid-cols-3">
    <ViewTabs className="sm:col-span-full" label="جهت معامله" value={direction} options={options} onChange={value=>{setDirection(value as OrderKind);setPage(0);setUnmatchedPage(0);}}/>
    </div>}</Panel>
    {permitted&&<TabContent value={direction}><SectionTabs label="نتایج تطبیق مالیاتی" sections={[
      {value:"observations",label:"مشاهدات و مقایسه",content:<TableToolbarScope><Panel className="grid gap-3"><PanelTitle>مشاهدات و نتایج مقایسه</PanelTitle><TableExchange>{permitted&&can('tax', 'create')&&<WorkbookImportButton kind="fiscal-invoice-observations" title="ورود گزارش صورت‌حساب‌های مالیاتی" label="ورود گزارش اکسل" onConfirmed={()=>{comparisons.reload();invoices.reload();}} renderResult={item=>item.effects.map(effect=><ButtonLink key={effect.id} href={`${base}/${effect.id}`}>مشاهده نتیجه مقایسه</ButtonLink>)}/>}</TableExchange><Table stickyFirstColumn caption="صورت‌حساب‌های مالیاتی مشاهده‌شده"
        statistics={{ page: true, loading: comparisons.loading, error: comparisons.error, metrics: [
          { label: 'تعداد مشاهدات', kind: 'count', icon: FileTextIcon },
          { label: 'مطابق اقلام قابل مقایسه', kind: 'count', icon: CheckCircleIcon, group: 'matched_available_fields' },
          { label: 'دارای اختلاف', kind: 'count', icon: WarningCircleIcon, group: 'differences' },
          { label: 'بدون فاکتور مرتبط', kind: 'count', icon: LinkBreakIcon, group: 'unlinked' },
        ] }} className="[&_table]:min-w-[740px]" serverFilters={{
        0: { condition: { query, operator: 'equals' }, exact: true, onConditionChange: filter => { setQuery(filter.query.trim().toUpperCase()); setPage(0); }, validate: filter => filter.query && !/^[A-Z0-9]{22}$/.test(filter.query.trim().toUpperCase()) ? 'شناسه ۲۲ کاراکتری وارد کنید.' : undefined },
        4: { value: status ? comparisonLabels[status] : '', options: Object.values(comparisonLabels), onChange: value => { setStatus((Object.entries(comparisonLabels).find(([, label]) => label === value)?.[0] ?? '') as ComparisonStatus | ''); setPage(0); } },
        }} emptyContent={comparisons.loading?<SkeletonRows/>:comparisons.error?<ErrorState message={errorMessage(comparisons.error)} action={<Button onClick={comparisons.reload}>تلاش مجدد</Button>}/>:<EmptyState icon={<FileTextIcon size={40}/>} title="مشاهده‌ای مطابق محدوده ثبت نشده است"/>}>
        <THead><tr><TH>شماره مالیاتی</TH><TH>موضوع و تاریخ</TH><TH>ناخالص مشاهده‌شده</TH><TH>وضعیت مشاهده</TH><TH type="options">نتیجه مقایسه</TH></tr></THead><tbody>{(comparisons.data??[]).map(row=><TR key={row.id} statistics={{ groups: [row.snapshot.comparison_status] }} detail={`${base}/${row.id}`}><TD><TableDataLink href={`${base}/${row.id}`}><bdi>{row.fiscal_id}</bdi></TableDataLink><p className="text-xs text-muted">نسخه {toPersianDigits(String(row.version))}</p></TD><TD>{subjectLabels[row.subject]}<p className="text-xs text-muted">{formatDate(row.observed.document_date)}</p></TD><TD>{money(row.observed.gross_irr)}</TD><TD><Badge>{observationLabels[row.observed.observed_status]}</Badge></TD><TD value={comparisonLabels[row.snapshot.comparison_status]}>{fiscalBadge(row.snapshot.comparison_status)}</TD></TR>)}</tbody></Table>{(page>0||comparisons.data?.length===50)&&<Pagination page={page} setPage={setPage} more={comparisons.data?.length===50}/>}</Panel></TableToolbarScope>},
      {value:"unmatched",label:"فاکتورهای فاقد تطبیق",content:<Panel className="grid gap-3"><PanelTitle>فاکتور‌های داخلی بدون مشاهده مالیاتی مرتبط</PanelTitle>
        <Table stickyFirstColumn caption="فاکتور‌های داخلی فاقد تطبیق"
        statistics={{ page: true, loading: invoices.loading, error: invoices.error, metrics: [
          { label: 'فاکتورهای فاقد تطبیق', kind: 'count', icon: ReceiptIcon },
          { label: 'شعب دارای مغایرت', kind: 'distinct', icon: BuildingsIcon, by: 'branch', group: 'assigned' },
          { label: 'فاکتورهای بدون شعبه', kind: 'count', icon: MapPinIcon, group: 'unassigned' },
          { label: 'جمع ناخالص دفتر', kind: 'sum', icon: CoinsIcon },
        ] }} className="[&_table]:min-w-[570px]" serverFilters={{
        1: { value: branches.data?.find(row => row.id === branch)?.name ?? '', options: (branches.data ?? []).filter(row => access?.branch_scope === 'all' || access?.branch_ids.includes(row.id)).map(row => row.name), onChange: value => { setBranch(branches.data?.find(row => row.name === value)?.id ?? ''); setUnmatchedPage(0); } },
        }} emptyContent={invoices.loading?<SkeletonRows/>:invoices.error?<ErrorState message={errorMessage(invoices.error)} action={<Button onClick={invoices.reload}>تلاش مجدد</Button>}/>:<EmptyState title="فاکتور داخلی بدون ارتباط در این محدوده یافت نشد." />}>
        <THead><tr><TH>فاکتور</TH><TH>شعبه</TH><TH>تاریخ</TH><TH>ناخالص دفتر</TH><TH>نسخه سند</TH></tr></THead>
        <tbody>{(!invoices.loading && !invoices.error ? invoices.data ?? [] : []).map(row=><TR key={row.invoice_id} statistics={{ groups: [row.branch_id ? 'assigned' : 'unassigned'], ids: { branch: row.branch_id }, amountIrr: row.recorded_gross_irr }} detail={invoicePath(id, direction, row)}><TD><TableDataLink href={invoicePath(id,direction,row)}>{row.invoice_reference}</TableDataLink></TD><TD>{row.branch_id ? branches.data?.find(branch => branch.id === row.branch_id)?.name ?? '—' : 'بدون شعبه'}</TD><TD>{formatDate(row.document_date)}</TD><TD>{money(row.recorded_gross_irr)}</TD><TD><TableDataLink href={`/companies/${id}/journals/${row.journal_id}`}>نسخه {toPersianDigits(String(row.journal_version))}</TableDataLink></TD></TR>)}</tbody>
        </Table>{(unmatchedPage>0||invoices.data?.length===50)&&<Pagination page={unmatchedPage} setPage={setUnmatchedPage} more={invoices.data?.length===50}/>}</Panel>}
    ]}/></TabContent>}
    <DialogPresence>{creating&&<FiscalObservationDialog direction={direction} onClose={()=>setCreating(false)} onSaved={row=>router.push(`${base}/${row.id}`)}/>}</DialogPresence>
  </>;
}

const displayField=(field:string,value:string|null|undefined)=>value==null?'نامشخص':field==='document_date'?formatDate(value):field.endsWith('_irr')?money(value):value;
export function FiscalComparisonDetails({comparisonId}:{comparisonId:string}){
  const {company:{company_id:id},can}=useCompany(),router=useRouter(),base=`/companies/${id}/reconciliation/fiscal-comparisons`;
  const resource=useResource(`fiscal-comparison:${id}:${comparisonId}`,signal=>taxApi.comparison(id,comparisonId,signal));
  const row=resource.data,[linking,setLinking]=useState(false);
  return <><PageHeader icon={<FileTextIcon size={24}/>} title="جزئیات مشاهده صورت‌حساب مالیاتی"/>
    {resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/>:row&&<>
      <Panel className="grid gap-3"><div className="flex flex-wrap gap-2 items-center"><bdi className="break-all font-medium">{row.fiscal_id}</bdi><Badge>{subjectLabels[row.subject]}</Badge><Badge>{observationLabels[row.observed.observed_status]}</Badge>{fiscalBadge(row.snapshot.comparison_status)}</div>
      <DetailFields fields={[
        ['جهت', directionLabels[row.direction], 'transfer'],
        ['نسخه مشاهده', toPersianDigits(String(row.version)), 'version'],
        ['نسخه گزارش', row.observed.report_version, 'version'],
        ['مرجع نتیجه', row.observed.status_reference??'—', 'reference'],
        ['شماره مرجع', row.reference_fiscal_id??'—', 'reference'],
        ['علت', row.observed.reason??'—', 'note'],
        ['ردیف گزارش', toPersianDigits(String(row.source_row)), 'settingsList'],
        ['اثر انگشت گزارش', row.source_sha256, 'fingerprint']
      ]} />
      {row.snapshot.reference_found===false&&<p className="text-sm text-warning">صورت‌حساب مرجع در شواهد ثبت‌شده یافت نشد.</p>}
      <DetailActions>{row.supersedes_id&&<ButtonLink variant="soft" icon={detailIcon('link')} href={`${base}/${row.supersedes_id}`}>مشاهده نسخه قبلی</ButtonLink>}{row.invoice_id&&row.snapshot.order_id&&<ButtonLink variant="soft" icon={detailIcon('link')} href={`${tradeOrderPath(id,row.direction)}/${row.snapshot.order_id}/documents/invoice/${row.invoice_id}`}>فاکتور داخلی</ButtonLink>}{row.journal_id&&<ButtonLink variant="soft" icon={detailIcon('link')} href={`/companies/${id}/journals/${row.journal_id}`}>سند مرتبط · نسخه {toPersianDigits(String(row.journal_version))}</ButtonLink>}{!row.invoice_id&&row.subject==='original'&&row.version===1&&can('tax','approve')&&<Button icon={detailIcon('link')} onClick={()=>setLinking(true)}>ارتباط با فاکتور داخلی</Button>}</DetailActions></Panel>
      <Panel className="grid gap-3"><PanelTitle>مقایسه اقلام مشاهده با فاکتور داخلی</PanelTitle><Table stickyFirstColumn caption="مقایسه اقلام مالیاتی" className="[&_table]:min-w-[580px]"><THead><tr><TH>فیلد</TH><TH>مشاهده‌شده</TH><TH>فاکتور داخلی</TH><TH>وضعیت</TH></tr></THead><tbody>{Object.entries(fiscalFields).filter(([key])=>key!=='local_invoice'&&key!=='additional_fiscal_identity').map(([key,label])=><TR key={key}><TD>{label}</TD><TD>{displayField(key,row.observed[key as keyof typeof row.observed] as string|null)}</TD><TD>{displayField(key,row.snapshot.local?.[key])}</TD><TD>{row.snapshot.differences.includes(key)?<Badge tone="warning">اختلاف</Badge>:row.snapshot.coverage_gaps.includes(key)||row.snapshot.local?.[key]==null?<Badge>پوشش ناقص</Badge>:<Badge tone="success">مطابق</Badge>}</TD></TR>)}</tbody></Table>
      {row.snapshot.differences.includes('additional_fiscal_identity')&&<p className="text-sm text-warning">شناسه مالیاتی اضافی برای همین فاکتور داخلی ثبت شده است.</p>}
      {row.snapshot.coverage_gaps.length>0&&<p className="text-sm text-warning">پوشش ناقص: {row.snapshot.coverage_gaps.map(field=>fiscalFields[field]??field).join('، ')}</p>}
      </Panel><DialogPresence>{linking&&<LinkInvoiceDialog comparison={row} onClose={()=>setLinking(false)} onSaved={result=>router.push(`${base}/${result.id}`)}/>}</DialogPresence></>}
  </>;
}

function LinkInvoiceDialog({comparison,onClose,onSaved}:{comparison:FiscalComparison;onClose:()=>void;onSaved:(row:FiscalComparison)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [year,setYear]=useState(()=>latinDigits(journalDateInput(comparison.observed.document_date)).split('/')[0]);
  const [page,setPage]=useState(0),[selected,setSelected]=useState<UnmatchedInvoice|null>(null);
  const [mode,setMode]=useState<'unmatched'|'linked'>('unmatched'),[reference,setReference]=useState(''),[query,setQuery]=useState('');
  const form=useFormSubmit('fiscal-link');
  const validYear=/^\d{1,4}$/.test(latinDigits(year))&&Number(latinDigits(year))>0;
  const invoices=useResource(mode==='unmatched'&&validYear?`fiscal-link-invoices:${id}:${comparison.direction}:${year}:${comparison.branch_id}:${page}`:null,signal=>taxApi.unmatched(id,comparison.direction,Number(latinDigits(year)),comparison.branch_id??'',page*50,signal));
  const previous=useResource(mode==='linked'&&query?`fiscal-link-existing:${id}:${comparison.direction}:${query}`:null,signal=>taxApi.comparisons(id,comparison.direction,'',query,0,signal));
  const eligible=(invoices.data??[]).filter(row=>row.branch_id===comparison.branch_id);
  const prior=previous.data?.find(row=>row.branch_id===comparison.branch_id&&row.subject==='original'&&row.invoice_id&&row.snapshot.order_id&&row.snapshot.journal_digest&&row.journal_version);
  const linked=prior?.invoice_id&&prior.snapshot.order_id&&prior.snapshot.journal_digest&&prior.journal_version?{order_id:prior.snapshot.order_id,invoice_id:prior.invoice_id,journal_version:prior.journal_version,journal_digest:prior.snapshot.journal_digest}:null;
  async function link(){const invoice=mode==='linked'?linked:selected;if(!invoice)return;const result=await form.submit(()=>taxApi.link(id,comparison.id,{order_id:invoice.order_id,invoice_id:invoice.invoice_id,journal_version:invoice.journal_version,journal_digest:invoice.journal_digest}));if(result)onSaved(result);}
  return <Dialog open title="ارتباط مشاهده با فاکتور قطعی" size="lg" onClose={()=>{if(!form.busy)onClose();}} footer={<Button busy={form.busy} disabled={mode==='linked'?!linked||previous.loading||reference!==query:!selected} onClick={link}>تأیید ارتباط نسخه فاکتور</Button>}><div className="grid gap-3">
    <ChoiceField label="منبع انتخاب فاکتور" value={mode} options={[{value:"unmatched",label:"فاکتور بدون مشاهده مرتبط"},{value:"linked",label:"فاکتور دارای شناسه مالیاتی قبلی"}]} onChange={value=>{setMode(value);setSelected(null);setQuery("");form.clearErrors();}}/>
    {mode==='unmatched'?<><TextField id="fiscal-link-year" label="سال مالی فاکتور داخلی" ltr value={year} onChange={event=>{setYear(event.target.value);setSelected(null);setPage(0);}} error={!validYear?'سال معتبر وارد کنید.':undefined}/>
    {invoices.loading?<SkeletonRows/>:invoices.error?<ErrorState message={errorMessage(invoices.error)} action={<Button onClick={invoices.reload}>تلاش مجدد</Button>}/>:<SelectField id="fiscal-link-invoice" label="فاکتور ثبت قطعی در همین شعبه" required placeholder={eligible.length?'انتخاب فاکتور':'فاکتور قابل انتخاب یافت نشد'} value={selected?.invoice_id??''} options={eligible.map(row=>({value:row.invoice_id,label:`${row.invoice_reference} · ${formatDate(row.document_date)} · ${money(row.recorded_gross_irr)}`}))} onChange={event=>setSelected(eligible.find(row=>row.invoice_id===event.target.value)??null)}/>}
    {(page>0||invoices.data?.length===50)&&<Pagination page={page} setPage={value=>{setPage(value);setSelected(null);}} more={invoices.data?.length===50}/>}
    {selected&&<p className="text-sm text-muted">نسخه {toPersianDigits(String(selected.journal_version))} · {money(selected.recorded_gross_irr)}</p>}</>:<><p className="text-sm text-warning">شناسه دیگری برای همین فاکتور داخلی به عنوان اختلاف شناسه مالیاتی ثبت خواهد شد.</p><div className="flex gap-2 items-end"><div className="flex-1 min-w-0"><TextField id="fiscal-link-reference" label="شماره مالیاتی قبلی" required ltr maxLength={22} value={reference} onChange={event=>setReference(event.target.value.toUpperCase())} error={form.fieldErrors.reference}/></div><Button variant="secondary" onClick={()=>{if(!/^[A-Z0-9]{22}$/.test(reference)||reference===comparison.fiscal_id){form.reject({reference:'شماره معتبر و متفاوت وارد کنید.'});return;}form.clearErrors();setQuery(reference);}}>جست‌وجو</Button></div>{previous.loading?<SkeletonRows/>:previous.error?<ErrorState message={errorMessage(previous.error)} action={<Button onClick={previous.reload}>تلاش مجدد</Button>}/>:query===reference&&query&&(prior&&linked?<Panel className="grid gap-2"><p>{prior.snapshot.invoice_reference??'فاکتور داخلی'} · نسخه {toPersianDigits(String(linked.journal_version))}</p><p className="text-sm text-muted">{money(prior.snapshot.local?.gross_irr??null)}</p><ButtonLink variant="soft" icon={detailIcon('link')} href={`${tradeOrderPath(id,comparison.direction)}/${linked.order_id}/documents/invoice/${linked.invoice_id}`}>مشاهده فاکتور</ButtonLink></Panel>:<p className="text-sm text-muted">فاکتور مرتبط در همین شعبه یافت نشد.</p>)}</>}
    <FormMessage>{form.formError}</FormMessage>
  </div></Dialog>;
}

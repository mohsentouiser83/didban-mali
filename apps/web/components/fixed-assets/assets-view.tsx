'use client';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { BuildingsIcon } from '@phosphor-icons/react';
import { Button,ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { EmptyState,ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TD,TH,THead,TR } from '@/components/ui/table';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useToast } from '@/components/ui/toast';
import { fixedAssetsApi } from '@/lib/api/fixed-assets';
import { chartApi } from '@/lib/api/chart';
import { errorMessage } from '@/lib/api/messages';
import { formatDate,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { journalDateInput,journalDateToIso } from '@/lib/journal-format';
import { CategoryDialog,AssetRegisterDialog } from './asset-register-forms';
import { basisLabels } from './asset-shared';

export function FixedAssetsView(){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const assets=useResource(`fixed-assets:${id}`,signal=>fixedAssetsApi.list(id,signal));
  const categories=useResource(`asset-categories:${id}`,signal=>fixedAssetsApi.categories(id,signal));
  const [creating,setCreating]=useState(false),[search,setSearch]=useState(''),[category,setCategory]=useState('');
  const base=`/companies/${id}/fixed-assets`;
  const rows=(assets.data??[]).filter(row=>(!category||row.category_id===category)&&(!search||`${row.name} ${row.code} ${row.serial_number??''}`.toLowerCase().includes(search.trim().toLowerCase())));
  const createAction=can('fixed_assets','create')&&can('journals','view')&&categories.data?.length?<Button onClick={()=>setCreating(true)}>ثبت دارایی</Button>:null;
  return <><PageHeader icon={<BuildingsIcon size={24}/>} title="دارایی‌های ثابت" actions={<><ButtonLink href={`${base}/categories`}>گروه‌های دارایی</ButtonLink>{can('reports','view')&&<ButtonLink href={`${base}/reconciliation`}>تطبیق با دفتر کل</ButtonLink>}{can('fixed_assets','import')&&<WorkbookImportButton kind="opening-assets" title="ورود دارایی‌های افتتاحیه" label="ورود افتتاحیه از اکسل" onConfirmed={assets.reload}/>} {createAction}</>}/>
    <Panel className="grid gap-3"><div className="grid gap-3 sm:grid-cols-2"><TextField id="asset-search" label="جست‌وجوی دارایی" value={search} onChange={event=>setSearch(event.target.value)}/><SelectField id="asset-category-filter" label="گروه دارایی" value={category} options={[{value:'',label:'همه گروه‌ها'},...(categories.data??[]).map(row=>({value:row.id,label:row.name}))]} onChange={event=>setCategory(event.target.value)}/></div>
    {!!categories.error&&<ErrorState message={errorMessage(categories.error)} action={<Button onClick={categories.reload}>تلاش مجدد</Button>}/>}
    {assets.loading?<SkeletonRows/>:assets.error?<ErrorState message={errorMessage(assets.error)} action={<Button onClick={assets.reload}>تلاش مجدد</Button>}/>:!rows.length?<EmptyState icon={<BuildingsIcon size={32}/>} title={assets.data?.length?'دارایی مطابق فیلتر نیست':'دارایی ثابتی ثبت نشده است'} action={assets.data?.length?<Button variant="secondary" onClick={()=>{setSearch('');setCategory('');}}>پاک کردن فیلتر</Button>:createAction??<ButtonLink href={`${base}/categories`}>مشاهده گروه‌های دارایی</ButtonLink>}/>:<Table stickyFirstColumn caption="دفتر دارایی‌های ثابت" className="[&_table]:min-w-[700px]"><THead><tr><TH>نام و کد دارایی</TH><TH>گروه</TH><TH>مبنای شناسایی</TH><TH>تاریخ تحصیل</TH><TH>بهای ثبت‌شده</TH><TH>شماره سریال</TH></tr></THead><tbody>{rows.map(row=><TR key={row.id}><TD><ButtonLink variant="ghost" href={`${base}/${row.id}`}>{row.name}</ButtonLink><p className="text-xs text-muted"><bdi>{row.code}</bdi></p></TD><TD>{categories.data?.find(cat=>cat.id===row.category_id)?.name??'—'}</TD><TD>{basisLabels[row.basis]}</TD><TD>{formatDate(row.acquired_on)}</TD><TD>{formatOrderAmount(row.cost_irr)}</TD><TD><bdi>{row.serial_number??'—'}</bdi></TD></TR>)}</tbody></Table>}
    </Panel>{creating&&categories.data&&assets.data&&<AssetRegisterDialog categories={categories.data} assets={assets.data} onClose={()=>setCreating(false)} onSaved={row=>router.push(`${base}/${row.id}`)}/>}</>;
}

export function CategoriesView(){
  const {company:{company_id:id},can}=useCompany(),toast=useToast();
  const [creating,setCreating]=useState(false);
  const categories=useResource(`asset-categories:${id}`,signal=>fixedAssetsApi.categories(id,signal));
  const accounts=useResource(can('chart_of_accounts','view')?`asset-chart:${id}`:null,signal=>chartApi.accounts(id,{signal}));
  const display=(account:string|null)=>account?accounts.data?.find(row=>row.id===account)?.title??'—':'—';
  const create=can('fixed_assets','create')&&can('chart_of_accounts','view')?<Button onClick={()=>setCreating(true)}>ثبت گروه</Button>:null;
  return <><PageHeader icon={<BuildingsIcon size={24}/>} title="گروه‌های دارایی ثابت" actions={<><ButtonLink href={`/companies/${id}/fixed-assets`}>دارایی‌ها</ButtonLink>{create}</>}/><Panel>
    {categories.loading?<SkeletonRows/>:categories.error?<ErrorState message={errorMessage(categories.error)} action={<Button onClick={categories.reload}>تلاش مجدد</Button>}/>:!categories.data?.length?<EmptyState icon={<BuildingsIcon size={32}/>} title="گروهی تعریف نشده است" action={create}/>:<Table caption="گروه‌های دارایی" className="[&_table]:min-w-[650px]"><THead><tr><TH>کد و نام</TH><TH>بهای دارایی</TH><TH>استهلاک انباشته</TH><TH>هزینه استهلاک</TH></tr></THead><tbody>{categories.data.map(row=><TR key={row.id}><TD>{row.name} <bdi>{row.code}</bdi></TD><TD>{display(row.cost_account_id)}</TD><TD>{display(row.accumulated_account_id)}</TD><TD>{display(row.expense_account_id)}</TD></TR>)}</tbody></Table>}
  </Panel>{creating&&<CategoryDialog onClose={()=>setCreating(false)} onSaved={()=>{setCreating(false);categories.reload();toast.success('گروه دارایی ثبت شد.');}}/>}</>;
}

const controls={cost:'بهای دارایی',accumulated_depreciation:'استهلاک انباشته',impairment:'کاهش ارزش'};
export function AssetReconciliationView(){
  const {company:{company_id:id}}=useCompany();
  const [date,setDate]=useState(journalDateInput),iso=journalDateToIso(date);
  const report=useResource(iso?`asset-reconciliation:${id}:${iso}`:null,signal=>fixedAssetsApi.reconcile(id,iso!,signal));
  return <><PageHeader icon={<BuildingsIcon size={24}/>} title="تطبیق دفتر دارایی با دفتر کل" actions={<ButtonLink href={`/companies/${id}/fixed-assets`}>دارایی‌ها</ButtonLink>}/><Panel><TextField id="asset-reconcile-date" label="تا تاریخ (شمسی)" ltr value={date} onChange={event=>setDate(event.target.value)} error={!iso?'تاریخ معتبر وارد کنید.':undefined}/></Panel><Panel className="grid gap-3">
    {report.loading?<SkeletonRows/>:report.error?<ErrorState message={errorMessage(report.error)} action={<Button onClick={report.reload}>تلاش مجدد</Button>}/>:report.data&&<>
    <div className="flex flex-wrap justify-between gap-2"><p className="text-sm text-muted">از {formatDate(report.data.fiscal_start_date)} تا {formatDate(report.data.through_date)}</p><p className={report.data.differences?'text-warning':'text-success'}>{toPersianDigits(String(report.data.differences))} حساب دارای اختلاف</p></div>
    {report.data.coverage_limits.map(limit=><p key={limit} className="rounded-control bg-warning-soft p-3 text-warning text-sm">{limit==='branch_scope'?'پوشش محدود به شعب مجاز':limit==='confidential_scope'?'پوشش محدود به دسترسی اطلاعات محرمانه':limit}</p>)}
    {!report.data.accounts.length?<EmptyState icon={<BuildingsIcon size={32}/>} title="حسابی برای تطبیق یافت نشد"/>:<Table stickyFirstColumn caption="مقایسه مانده‌ها" className="[&_table]:min-w-[650px]"><THead><tr><TH>حساب</TH><TH>نوع</TH><TH>دفتر دارایی</TH><TH>دفتر کل</TH><TH>اختلاف</TH></tr></THead><tbody>{report.data.accounts.map(row=><TR key={`${row.account_id}:${row.control}`}><TD><bdi>{row.account_code}</bdi> · {row.account_title}</TD><TD>{controls[row.control]}</TD><TD>{formatOrderAmount(row.register_irr)}</TD><TD>{formatOrderAmount(row.ledger_irr)}</TD><TD className={row.difference_irr!=='0'?'text-warning':''}>{formatOrderAmount(row.difference_irr)}</TD></TR>)}</tbody></Table>}</>}
  </Panel></>;
}

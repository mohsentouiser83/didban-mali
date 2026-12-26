'use client';
import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import { CoinsIcon } from '@solar-icons/react/line-duotone/coins';
import { FlagIcon } from '@solar-icons/react/line-duotone/flag';
import { ListUnorderedIcon as ListBulletsIcon } from '@solar-icons/react/linear/list-unordered';
import { WidgetIcon as SquaresFourIcon } from '@solar-icons/react/bold-duotone/widget';
import { DangerCircleIcon as WarningCircleIcon } from '@solar-icons/react/line-duotone/danger-circle';
import { useState } from 'react';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { Button,ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState,ErrorState,SkeletonRows } from '@/components/ui/states';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { Table,TD,TH,THead,TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportDate } from '@/components/workspace/workspace-report-date';
import { useResource } from '@/hooks/use-resource';
import { useToast } from '@/components/ui/toast';
import { fixedAssetsApi } from '@/lib/api/fixed-assets';
import { chartApi } from '@/lib/api/chart';
import { errorMessage } from '@/lib/api/messages';
import { formatDate,toPersianDigits } from '@/lib/format';
import { findSettingsEntry, settingsHref } from '@/lib/settings-catalog';
import { formatOrderAmount } from '@/lib/trade-orders';
import { CategoryDialog,AssetRegisterDialog } from './asset-register-forms';
import { basisLabels, depreciationLabels } from './asset-shared';
import { DialogPresence } from '@/components/ui/dialog';

function canCreateCategory(can: ReturnType<typeof useCompany>['can']) {
  return can('asset_categories', 'view') && can('asset_categories', 'create') && can('chart_of_accounts', 'view');
}

export function FixedAssetsView(){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const assets=useResource(`fixed-assets:${id}`,signal=>fixedAssetsApi.list(id,signal));
  const categories=useResource(can('asset_categories','view') ? `asset-categories:${id}` : null,signal=>fixedAssetsApi.categories(id,signal));
  const [creating,setCreating]=useState<"acquired"|"opening"|null>(null);
  const base=`/companies/${id}/fixed-assets`;
  const rows=assets.data??[];
  const showCategoryLink = !categories.loading && !categories.error && categories.data?.length === 0 && canCreateCategory(can);
  const createAction=can('asset_register','create')&&can('journals','view')&&categories.data?.length?<div className="flex flex-wrap gap-2"><Button onClick={()=>setCreating("acquired")}>ثبت دارایی جدید</Button><Button onClick={()=>setCreating("opening")}>ثبت دارایی افتتاحیه</Button></div>:null;
  return <><PageHeader icon={<BuildingsIcon size={24}/>} title="دارایی‌های ثابت" actions={<> {createAction}</>}/>
    <TableToolbarScope><Panel className="grid gap-3"><TableExchange>{can('fixed_assets', 'create')&&<WorkbookImportButton kind="opening-assets" title="ورود دارایی‌های افتتاحیه" label="ورود افتتاحیه از اکسل" onConfirmed={assets.reload}/>}</TableExchange>
    {!!categories.error&&<ErrorState message={errorMessage(categories.error)} action={<Button onClick={categories.reload}>تلاش مجدد</Button>}/>}
    {assets.loading?<SkeletonRows/>:assets.error?<ErrorState message={errorMessage(assets.error)} action={<Button onClick={assets.reload}>تلاش مجدد</Button>}/>:<Table stickyFirstColumn searchScope="all" caption="دفتر دارایی‌های ثابت"
        statistics={{ metrics: [
          { label: 'تعداد دارایی‌ها', kind: 'count', icon: BuildingsIcon },
          { label: 'گروه‌های دارایی', kind: 'distinct', icon: SquaresFourIcon, by: 'category' },
          { label: 'دارایی‌های افتتاحیه', kind: 'count', icon: FlagIcon, group: 'opening' },
          { label: 'جمع بهای ثبت‌شده', kind: 'sum', icon: CoinsIcon },
        ] }} className="[&_table]:min-w-[700px]" emptyContent={<EmptyState icon={<BuildingsIcon size={40}/>} title="دارایی ثابتی ثبت نشده است" action={showCategoryLink && (
      <ButtonLink href={settingsHref(id, findSettingsEntry('asset-categories'))}>تعریف گروه دارایی</ButtonLink>
    )}/>}><THead><tr><TH>نام و کد دارایی</TH><TH>گروه</TH><TH>مبنای شناسایی</TH><TH>تاریخ تحصیل</TH><TH>بهای ثبت‌شده</TH><TH>شماره سریال</TH></tr></THead><tbody>{rows.length ? rows.map(row=><TR key={row.id} detail={`${base}/${row.id}`} statistics={{ groups: [row.basis], ids: { category: row.category_id }, amountIrr: row.cost_irr }}><TD><TableDataLink href={`${base}/${row.id}`}>{row.name}</TableDataLink><p className="text-xs text-muted"><bdi>{row.code}</bdi></p></TD><TD>{categories.data?.find(cat=>cat.id===row.category_id)?.name??'—'}</TD><TD>{basisLabels[row.basis]}</TD><TD>{formatDate(row.acquired_on)}</TD><TD>{formatOrderAmount(row.cost_irr)}</TD><TD><bdi>{row.serial_number??'—'}</bdi></TD></TR>) : null}</tbody></Table>}
    </Panel></TableToolbarScope><DialogPresence>{creating&&categories.data&&assets.data&&<AssetRegisterDialog basis={creating} categories={categories.data} assets={assets.data} onClose={()=>setCreating(null)} onSaved={row=>router.push(`${base}/${row.id}`)}/>}</DialogPresence></>;
}

export function CategoriesView(){
  const {company:{company_id:id},can}=useCompany(),toast=useToast();
  const [creating,setCreating]=useState(false);
  const categories=useResource(`asset-categories:${id}`,signal=>fixedAssetsApi.categories(id,signal));
  const accounts=useResource(can('chart_of_accounts','view')?`asset-chart:${id}`:null,signal=>chartApi.accounts(id,{signal}));
  const display=(account:string|null)=>account?accounts.data?.find(row=>row.id===account)?.title??'—':'—';
  const create=canCreateCategory(can)?<Button onClick={()=>setCreating(true)}>ثبت گروه</Button>:null;
  return <><PageHeader icon={<BuildingsIcon size={24}/>} title="گروه‌های دارایی ثابت" actions={<>{create}</>}/><Panel>
    {categories.loading?<SkeletonRows/>:categories.error?<ErrorState message={errorMessage(categories.error)} action={<Button onClick={categories.reload}>تلاش مجدد</Button>}/>:<Table caption="گروه‌های دارایی" className="[&_table]:min-w-[900px]" emptyContent={<EmptyState icon={<BuildingsIcon size={40}/>} title="گروهی تعریف نشده است"/>}><THead><tr><TH>کد و نام</TH><TH>عمر مفید (روز)</TH><TH>روش محاسبه استهلاک</TH><TH>بهای دارایی</TH><TH>استهلاک انباشته</TH><TH>هزینه استهلاک</TH></tr></THead><tbody>{categories.data?.length ? categories.data.map(row=><TR key={row.id}><TD>{row.name} <bdi>{row.code}</bdi></TD><TD>{row.life_days ? toPersianDigits(String(row.life_days)) : '—'}</TD>
      <TD>{row.depreciation_method ? depreciationLabels[row.depreciation_method] : '—'}</TD>
      <TD>{display(row.cost_account_id)}</TD><TD>{display(row.accumulated_account_id)}</TD><TD>{display(row.expense_account_id)}</TD></TR>) : null}</tbody></Table>}
  </Panel><DialogPresence>{creating&&<CategoryDialog onClose={()=>setCreating(false)} onSaved={()=>{setCreating(false);categories.reload();toast.success('گروه دارایی ثبت شد.');}}/>}</DialogPresence></>;
}

const controls={cost:'بهای دارایی',accumulated_depreciation:'استهلاک انباشته',impairment:'کاهش ارزش'};
export function AssetReconciliationView(){
  const {company:{company_id:id}}=useCompany();
  const iso = useReportDate('through');
  const report=useResource(iso?`asset-reconciliation:${id}:${iso}`:null,signal=>fixedAssetsApi.reconcile(id,iso!,signal));
  return <><PageHeader icon={<BuildingsIcon size={24}/>} title="تطبیق دفتر دارایی با دفتر کل"/><Panel className="grid gap-3">
    {report.loading?<SkeletonRows/>:report.error?<ErrorState message={errorMessage(report.error)} action={<Button onClick={report.reload}>تلاش مجدد</Button>}/>:report.data&&<>
    <div className="flex flex-wrap justify-between gap-2"><p className="text-sm text-muted">از {formatDate(report.data.fiscal_start_date)} تا {formatDate(report.data.through_date)}</p><p className={report.data.differences?'text-warning':'text-success'}>{toPersianDigits(String(report.data.differences))} حساب دارای اختلاف</p></div>
    {report.data.coverage_limits.map(limit=><p key={limit} className="rounded-control bg-warning-soft p-3 text-warning text-sm">{limit==='branch_scope'?'پوشش محدود به شعب مجاز':limit==='confidential_scope'?'پوشش محدود به دسترسی اطلاعات محرمانه':limit}</p>)}
    {<Table stickyFirstColumn caption="مقایسه مانده‌ها"
        statistics={{ metrics: [
          { label: 'تعداد ردیف‌ها', kind: 'count', icon: ListBulletsIcon },
          { label: 'بدون اختلاف', kind: 'count', icon: CheckCircleIcon, group: 'matched' },
          { label: 'دارای اختلاف', kind: 'count', icon: WarningCircleIcon, group: 'different' },
          { label: 'حساب‌های دارای اختلاف', kind: 'distinct', icon: BankIcon, by: 'account', group: 'different' },
        ] }} className="[&_table]:min-w-[650px]" emptyContent={<EmptyState icon={<BuildingsIcon size={40}/>} title="حسابی برای تطبیق یافت نشد"/>}><THead><tr><TH>حساب</TH><TH>نوع</TH><TH>دفتر دارایی</TH><TH>دفتر کل</TH><TH>اختلاف</TH></tr></THead><tbody>{report.data.accounts.length ? report.data.accounts.map(row=><TR key={`${row.account_id}:${row.control}`} statistics={{ groups: [row.difference_irr === '0' ? 'matched' : 'different'], ids: { account: row.account_id } }}><TD><bdi>{row.account_code}</bdi> · {row.account_title}</TD><TD>{controls[row.control]}</TD><TD>{formatOrderAmount(row.register_irr)}</TD><TD>{formatOrderAmount(row.ledger_irr)}</TD><TD className={row.difference_irr!=='0'?'text-warning':''}>{formatOrderAmount(row.difference_irr)}</TD></TR>) : null}</tbody></Table>}</>}
  </Panel></>;
}

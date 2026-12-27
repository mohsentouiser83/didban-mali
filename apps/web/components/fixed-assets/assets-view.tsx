'use client';
import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { CoinsIcon } from '@solar-icons/react/line-duotone/coins';
import { FlagIcon } from '@solar-icons/react/line-duotone/flag';
import { WidgetIcon as SquaresFourIcon } from '@solar-icons/react/bold-duotone/widget';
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
import { useResource } from '@/hooks/use-resource';
import { useToast } from '@/components/ui/toast';
import { fixedAssetsApi, type AssetScope } from '@/lib/api/fixed-assets';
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

const titles: Record<AssetScope, string> = {
  all: 'دارایی‌های ثابت',
  opening: 'استقرار دارایی',
  depreciation: 'محاسبه استهلاک',
};

export function FixedAssetsView({ scope = 'all' }: { scope?: AssetScope }) {
  const { company: { company_id: id }, can } = useCompany();
  const router = useRouter();
  const base = `/companies/${id}/fixed-assets`;
  const assets = useResource(`fixed-assets:${id}:${scope}`, signal => fixedAssetsApi.list(id, signal, scope));
  const categories = useResource(can('asset_categories', 'view') ? `asset-categories:${id}` : null,
    signal => fixedAssetsApi.categories(id, signal));
  const [creating, setCreating] = useState(false);
  const opening = scope === 'opening';
  const depreciation = scope === 'depreciation';
  const canCreate = !depreciation && can('asset_register', 'create') && can('journals', 'view');
  const needsCategory = canCreate && categories.data?.length === 0 && canCreateCategory(can);
  const action = needsCategory
    ? <ButtonLink href={settingsHref(id, findSettingsEntry('asset-categories'))}>تعریف گروه دارایی</ButtonLink>
    : canCreate && Boolean(categories.data?.length) && <Button disabled={!assets.data} onClick={() => setCreating(true)}>
        {opening ? 'ثبت دارایی افتتاحیه' : 'ثبت دارایی جدید'}
      </Button>;
  const emptyTitle = depreciation ? 'دارایی قابل استهلاکی در بهره‌برداری نیست.'
    : opening ? 'دارایی افتتاحیه‌ای ثبت نشده است.' : 'دارایی ثابتی ثبت نشده است.';
  const rows = assets.data ?? [];
  return <>
    <PageHeader icon={<BuildingsIcon size={24} />} title={titles[scope]} actions={action} />
    <TableToolbarScope>
      <Panel className="grid gap-3">
        {opening && can('fixed_assets', 'create') && <TableExchange>
          <WorkbookImportButton kind="opening-assets" title="ورود دارایی‌های افتتاحیه"
            label="ورود افتتاحیه از اکسل" onConfirmed={assets.reload} />
        </TableExchange>}
        {!!categories.error && <ErrorState message={errorMessage(categories.error)}
          action={<Button onClick={categories.reload}>تلاش مجدد</Button>} />}
        {assets.loading ? <SkeletonRows /> : assets.error ? <ErrorState message={errorMessage(assets.error)}
          action={<Button onClick={assets.reload}>تلاش مجدد</Button>} /> : <Table stickyFirstColumn searchScope="all"
          caption={titles[scope]} className="[&_table]:min-w-[700px]"
          statistics={scope === 'all' ? { metrics: [
            { label: 'تعداد دارایی‌ها', kind: 'count', icon: BuildingsIcon },
            { label: 'گروه‌های دارایی', kind: 'distinct', icon: SquaresFourIcon, by: 'category' },
            { label: 'دارایی‌های افتتاحیه', kind: 'count', icon: FlagIcon, group: 'opening' },
            { label: 'جمع بهای ثبت‌شده', kind: 'sum', icon: CoinsIcon },
          ] } : undefined}
          emptyContent={<EmptyState icon={<BuildingsIcon size={40} />} title={emptyTitle} />}>
          <THead><tr>
            <TH>نام و کد دارایی</TH><TH>گروه</TH>
            {scope === 'all' && <TH>مبنای شناسایی</TH>}
            <TH>تاریخ تحصیل</TH><TH>بهای ثبت‌شده</TH>
            {opening && <TH>استهلاک افتتاحیه</TH>}
            <TH>شماره سریال</TH>
          </tr></THead>
          <tbody>{rows.map(row => {
            const href = `${base}/${row.id}${depreciation ? '?tab=depreciation' : ''}`;
            return <TR key={row.id} detail={href}
              statistics={{ groups: [row.basis], ids: { category: row.category_id }, amountIrr: row.cost_irr }}>
              <TD><TableDataLink href={href}>{row.name}</TableDataLink>
                <p className="text-xs text-muted"><bdi>{row.code}</bdi></p>
              </TD>
              <TD>{categories.data?.find(cat => cat.id === row.category_id)?.name ?? '—'}</TD>
              {scope === 'all' && <TD>{basisLabels[row.basis]}</TD>}
              <TD>{formatDate(row.acquired_on)}</TD><TD>{formatOrderAmount(row.cost_irr)}</TD>
              {opening && <TD>{formatOrderAmount(row.opening_accumulated_irr)}</TD>}
              <TD><bdi>{row.serial_number ?? '—'}</bdi></TD>
            </TR>;
          })}</tbody>
        </Table>}
      </Panel>
    </TableToolbarScope>
    <DialogPresence>
      {creating && categories.data && assets.data && <AssetRegisterDialog basis={opening ? 'opening' : 'acquired'}
        categories={categories.data} assets={assets.data} onClose={() => setCreating(false)}
        onSaved={row => router.push(`${base}/${row.id}`)} />}
    </DialogPresence>
  </>;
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

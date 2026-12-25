'use client';

import { SectionTabs } from '@/components/ui/section-tabs';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { BuildingsIcon } from '@phosphor-icons/react/dist/csr/Buildings';
import { Badge } from '@/components/ui/badge';
import { Button,ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TD,TH,THead,TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { useToast } from '@/components/ui/toast';
import { isApiError } from '@/lib/api/client';
import { fixedAssetsApi,type AssetPosition } from '@/lib/api/fixed-assets';
import { errorMessage } from '@/lib/api/messages';
import { formatDate,toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import { AssetPosting,basisLabels,methodLabels } from './asset-shared';
import { CommissionDialog,CustodyDialog,RetirementDialog,ImpairmentDialog } from './asset-activity-forms';
import { DepreciationPanel } from './depreciation-panel';
import { DialogPresence } from '@/components/ui/dialog';

export function AssetDetailsView({assetId}:{assetId:string}){
  const {company:{company_id:id},can}=useCompany(),toast=useToast();
  const position=useResource(`asset-position:${id}:${assetId}`,signal=>fixedAssetsApi.position(id,assetId,signal));
  const categories=useResource(`asset-categories:${id}`,signal=>fixedAssetsApi.categories(id,signal));
  const custody=useResource(`asset-custody:${id}:${assetId}`,signal=>fixedAssetsApi.custody(id,assetId,signal));
  const [commissioning,setCommissioning]=useState(false),[moving,setMoving]=useState(false);
  const record=position.data,asset=record?.asset,base=`/companies/${id}/fixed-assets`;
  return <><PageHeader icon={<BuildingsIcon size={24}/>} title={asset?.name??'دارایی ثابت'}/>
    {position.loading?<SkeletonRows/>:position.error?<ErrorState message={errorMessage(position.error)} action={<Button onClick={position.reload}>تلاش مجدد</Button>}/>:record&&asset&&<>
    <Panel className="grid gap-4"><div className="flex flex-wrap items-center justify-between gap-2"><div className="flex items-center gap-2"><bdi>{asset.code}</bdi><Badge tone={record.retired_on?'neutral':record.commissioning?'success':'warning'}>{record.retired_on?'خارج‌شده':record.commissioning?'در بهره‌برداری':'در انتظار بهره‌برداری'}</Badge></div>{!record.commissioning&&!record.retired_on&&can('asset_register','edit')&&<Button onClick={()=>setCommissioning(true)}>ثبت بهره‌برداری</Button>}</div>
    <dl className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{[['بهای ثبت‌شده',asset.cost_irr],['استهلاک انباشته',record.accumulated_irr],['کاهش ارزش انباشته',record.impairment_irr],['ارزش دفتری',record.carrying_irr]].map(([label,value])=><div key={label} className="rounded-control bg-canvas p-3"><dt className="text-sm text-muted">{label}</dt><dd className="mt-1 font-medium text-lg tabular-nums">{formatOrderAmount(value)}</dd></div>)}</dl>
    <dl className="grid gap-3 text-sm sm:grid-cols-3">{[['گروه دارایی',categories.data?.find(row=>row.id===asset.category_id)?.name??'—'],['شماره سریال',asset.serial_number??'—'],['مبنای شناسایی',basisLabels[asset.basis]],['تاریخ تحصیل',formatDate(asset.acquired_on)],['تاریخ ثبت مالی',formatDate(asset.recognized_on)],['استهلاک افتتاحیه',formatOrderAmount(asset.opening_accumulated_irr)],['محل استقرار',record.custody.location],['مسئول نگهداری',record.custody.custodian??'—'],['مدرک',asset.evidence]].map(([label,value])=><div className="grid gap-1" key={label}><dt className="text-muted">{label}</dt><dd>{value}</dd></div>)}</dl>
    <div className="flex flex-wrap gap-2"><ButtonLink variant="secondary" href={`/companies/${id}/journals/${asset.source_journal_id}`}>سند مبنا · نسخه {toPersianDigits(String(asset.source_version))}</ButtonLink>{asset.parent_asset_id&&<ButtonLink href={`${base}/${asset.parent_asset_id}`}>دارایی اصلی</ButtonLink>}</div>
    {record.commissioning&&<div className="border-t border-border pt-3 grid gap-2"><PanelTitle>مشخصات بهره‌برداری</PanelTitle><dl className="grid gap-3 text-sm sm:grid-cols-4">{[['تاریخ شروع',formatDate(record.commissioning.in_service_on)],['روش',methodLabels[record.commissioning.method]],['عمر مفید',record.commissioning.life_days!==null?`${toPersianDigits(String(record.commissioning.life_days))} روز`:'—'],['ارزش اسقاط',formatOrderAmount(record.commissioning.residual_irr)],...(record.commissioning.expected_units ? [['کل تولید مورد انتظار',toPersianDigits(record.commissioning.expected_units)]] : []),['مدرک',record.commissioning.evidence]].map(([label,value])=><div key={label} className="grid gap-1"><dt className="text-muted">{label}</dt><dd>{value}</dd></div>)}</dl></div>}
    </Panel>
    <SectionTabs label="عملیات دارایی" sections={[
      { value: "custody", label: "انتقال و تحویل", content: <>
        <Panel className="grid gap-3"><div className="flex flex-wrap justify-between gap-2"><PanelTitle>سوابق محل استقرار و تحویل</PanelTitle>{!record.retired_on&&can('asset_custody','edit')&&<Button variant="secondary" onClick={()=>setMoving(true)}>ثبت انتقال</Button>}</div>{custody.loading?<SkeletonRows/>:custody.error?<ErrorState message={errorMessage(custody.error)} action={<Button onClick={custody.reload}>تلاش مجدد</Button>}/>:<Table stickyFirstColumn caption="سوابق انتقال دارایی" className="[&_table]:min-w-[590px]" emptyContent={<EmptyState title="سابقه انتقال ثبت نشده است." />}><THead><tr><TH>تاریخ</TH><TH>محل استقرار</TH><TH>مسئول نگهداری</TH><TH>مدرک</TH><TH>نسخه</TH></tr></THead><tbody>{custody.data?.length ? custody.data.map(row=><TR key={row.version}><TD>{formatDate(row.moved_on)}</TD><TD>{row.location}</TD><TD>{row.custodian??'—'}</TD><TD>{row.evidence??'—'}</TD><TD>{toPersianDigits(String(row.version))}</TD></TR>) : null}</tbody></Table>}</Panel>
      </> },
      ...(can('asset_depreciation','view') ? [{
        value: "depreciation", label: "استهلاک",
        content: <DepreciationPanel position={record} onChanged={position.reload}/>,
      }] : []),
      { value: "impairment", label: "کاهش ارزش", content: <>
        <ImpairmentPanel position={record}/>
      </> },
      { value: "retirement", label: "فروش و خروج", content: <>
        <RetirementPanel position={record} onChanged={position.reload}/>
      </> }
    ]}/>
    <DialogPresence>{commissioning&&<CommissionDialog category={categories.data?.find(row=>row.id===asset.category_id)} position={record} onClose={()=>setCommissioning(false)} onSaved={()=>{setCommissioning(false);position.reload();toast.success('بهره‌برداری ثبت شد.');}}/>}</DialogPresence>
    <DialogPresence>{moving&&<CustodyDialog position={record} onClose={()=>setMoving(false)} onSaved={()=>{setMoving(false);position.reload();custody.reload();toast.success('محل استقرار ثبت شد.');}}/>}</DialogPresence>
    </>}
  </>;
}

function ImpairmentPanel({position}:{position:AssetPosition}){
  const {company:{company_id:id},can}=useCompany(),router=useRouter();
  const assetId=position.asset.id,base=`/companies/${id}/fixed-assets/${assetId}/impairments`;
  const history=useResource(`asset-impairments:${id}:${assetId}`,signal=>fixedAssetsApi.impairments(id,assetId,signal));
  const [creating,setCreating]=useState(false);
  return <Panel className="grid gap-3"><div className="flex flex-wrap justify-between gap-2"><PanelTitle>کاهش ارزش و برگشت آن</PanelTitle>{!position.retired_on&&can('asset_impairment','create')&&can('journals','create')&&can('chart_of_accounts','view')&&<Button variant="secondary" onClick={()=>setCreating(true)}>ارزیابی کاهش ارزش</Button>}</div>
    {history.loading?<SkeletonRows/>:history.error?<ErrorState message={errorMessage(history.error)} action={<Button onClick={history.reload}>تلاش مجدد</Button>}/>:<Table caption="ارزیابی‌های ثبت قطعی" className="[&_table]:min-w-[650px]" emptyContent={<EmptyState title="ارزیابی ثبت قطعی وجود ندارد." />}><THead><tr><TH>تاریخ</TH><TH>مبلغ بازیافتنی</TH><TH>ارزش دفتری قبل</TH><TH>ارزش دفتری پس از ارزیابی</TH><TH>تغییر</TH><TH className="w-px"><span className="sr-only">سند</span></TH></tr></THead><tbody>{history.data?.length ? history.data.map(row=><TR key={row.journal.id} detail={`${base}/${row.journal.id}`}><TD>{formatDate(row.effective_on)}</TD><TD>{formatOrderAmount(row.recoverable_irr)}</TD><TD>{formatOrderAmount(row.carrying_before_irr)}</TD><TD>{formatOrderAmount(row.carrying_irr)}</TD><TD>{formatOrderAmount(row.change_irr)}</TD><TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ارزیابی ${formatDate(row.effective_on)}`} actions={[{ id: 'view', label: "مشاهده", href: `${base}/${row.journal.id}` }]}/></TD></TR>) : null}</tbody></Table>}
    <DialogPresence>{creating&&<ImpairmentDialog position={position} onClose={()=>setCreating(false)} onSaved={row=>router.push(`${base}/${row.journal.id}`)}/>}</DialogPresence></Panel>;
}
function RetirementPanel({position,onChanged}:{position:AssetPosition;onChanged:()=>void}){
  const {company:{company_id:id},can}=useCompany(),toast=useToast(),[creating,setCreating]=useState<"sale"|"disposal"|null>(null);
  const assetId=position.asset.id;
  const resource=useResource(`asset-retirement:${id}:${assetId}`,async signal=>{try{return await fixedAssetsApi.retirement(id,assetId,signal);}catch(error){if(isApiError(error)&&error.status===404)return null;throw error;}});
  const row=resource.data;
  return <Panel className="grid gap-3"><div className="flex flex-wrap justify-between gap-2"><PanelTitle>فروش و خروج دارایی</PanelTitle>{!position.retired_on&&!resource.loading&&!resource.error&&can('asset_retirement','create')&&(!row||can('asset_retirement','edit'))&&<div className="flex flex-wrap gap-2"><Button variant="secondary" onClick={()=>setCreating("sale")}>{row?"بازآماده‌سازی فروش":"ثبت فروش دارایی"}</Button><Button variant="secondary" onClick={()=>setCreating("disposal")}>{row?"بازآماده‌سازی خروج بدون دریافت":"ثبت خروج بدون دریافت"}</Button></div>}</div>
    {resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/>:row?<><Badge tone={row.journal.status==='posted'?'success':'warning'}>{row.journal.status==='posted'?'ثبت قطعی':'پیش‌نویس'}</Badge><dl className="grid gap-3 sm:grid-cols-3">{[['تاریخ خروج',formatDate(row.retired_on)],['وجه دریافتی',formatOrderAmount(row.proceeds_irr)],['سود فروش',formatOrderAmount(row.gain_irr)],['زیان خروج',formatOrderAmount(row.loss_irr)],['علت',row.reason],['مدرک',row.evidence]].map(([label,value])=><div key={label} className="grid gap-1"><dt className="text-sm text-muted">{label}</dt><dd>{value}</dd></div>)}</dl><JournalPostingReview journal={row.journal}/><div><AssetPosting permission="asset_retirement" journal={row.journal} requiresTreasury={row.proceeds_irr!=='0'} onPost={()=>fixedAssetsApi.postRetirement(id,assetId,row.journal)} onSaved={()=>{resource.reload();onChanged();toast.success('خروج دارایی ثبت قطعی شد.');}}/></div></>:<p className="text-sm text-muted">خروجی ثبت نشده است.</p>}
    <DialogPresence>{creating&&<RetirementDialog mode={creating} position={position} previous={row??undefined} onClose={()=>setCreating(null)} onSaved={()=>{setCreating(null);resource.reload();toast.success('پیش‌نویس خروج دارایی آماده شد.');}}/>}</DialogPresence>
  </Panel>;
}
export function ImpairmentDetailsView({assetId,journalId}:{assetId:string;journalId:string}){
  const {company:{company_id:id}}=useCompany(),toast=useToast();
  const resource=useResource(`asset-impairment:${id}:${assetId}:${journalId}`,signal=>fixedAssetsApi.impairment(id,assetId,journalId,signal));
  const row=resource.data;
  return <><PageHeader icon={<BuildingsIcon size={24}/>} title="ارزیابی کاهش ارزش دارایی" actions={<ButtonLink href={`/companies/${id}/fixed-assets/${assetId}`}>بازگشت به دارایی</ButtonLink>}/><Panel className="grid gap-3">{resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/>:row&&<>
    <Badge tone={row.journal.status==='posted'?'success':'warning'}>{row.journal.status==='posted'?'ثبت قطعی':'پیش‌نویس'}</Badge><p className="text-sm text-muted">{formatDate(row.effective_on)}</p><dl className="grid gap-3 sm:grid-cols-3">{[['مبلغ بازیافتنی',row.recoverable_irr],['ارزش دفتری قبل',row.carrying_before_irr],['ارزش دفتری بعد',row.carrying_irr],['تغییر کاهش ارزش',row.change_irr],['کاهش ارزش انباشته',row.impairment_irr],['استهلاک تا تاریخ ارزیابی',row.current_depreciation_irr]].map(([label,value])=><div className="rounded-control bg-canvas p-3" key={label}><dt className="text-sm text-muted">{label}</dt><dd>{formatOrderAmount(value)}</dd></div>)}</dl><p>{row.reason}</p><p>{row.evidence}</p><JournalPostingReview journal={row.journal}/><div><AssetPosting permission="asset_impairment" journal={row.journal} onPost={()=>fixedAssetsApi.postImpairment(id,assetId,row.journal)} onSaved={()=>{resource.reload();toast.success('ارزیابی ثبت قطعی شد.');}}/></div></>}</Panel></>;
}

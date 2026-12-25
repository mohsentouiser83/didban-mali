'use client';
import { detailIcon } from '@/components/ui/detail';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { DialogPresence, ConfirmDialog } from '@/components/ui/dialog';
import { FormMessage } from '@/components/ui/field';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useCompany } from '@/components/workspace/company-access-provider';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import type { DepreciationMethod } from '@/lib/api/fixed-assets';
import type { Journal } from '@/lib/api/journals';
import type { ChartAccount } from '@/lib/api/chart';
import { toPersianDigits } from '@/lib/format';

export const basisLabels={acquired:'تحصیل طی دوره',opening:'مانده افتتاحیه'};
export const depreciationLabels: Record<DepreciationMethod,string> = {
  straight_line:'خط مستقیم',
  declining_balance:'مانده نزولی',
  double_declining:'مانده نزولی مضاعف',
  sum_of_years:'مانده سنوات',
  units_of_production:'میزان تولید',
};
export const methodLabels={...depreciationLabels,nondepreciable:'استهلاک‌ناپذیر'};
export const depreciationFormulas: Record<DepreciationMethod,string> = {
  straight_line:'(بهای تمام‌شده − ارزش اسقاط) ÷ عمر مفید',
  declining_balance:'(بهای تمام‌شده − استهلاک انباشته) ÷ عمر مفید به سال',
  double_declining:'(بهای تمام‌شده − استهلاک انباشته) × ۲ ÷ عمر مفید به سال',
  sum_of_years:'(بهای تمام‌شده − ارزش اسقاط) × سنوات باقی‌مانده ÷ جمع سنوات',
  units_of_production:'(بهای تمام‌شده − ارزش اسقاط) × تولید دوره ÷ کل تولید مورد انتظار',
};
export const validLife = (days:string) => /^\d+$/.test(days) && Number(days)>0 && Number(days)<=365250;
export const validRial=(value:string)=>/^\d{1,24}$/.test(value);
export const accountOptions=(accounts:ChartAccount[],side:'debit'|'credit',groups:string[],detailFree=false)=>accounts.filter(row=>row.is_active&&row.level==='subsidiary'&&row.normal_balance===side&&groups.includes(row.code[0])&&(!detailFree||(!row.detail1&&!row.detail2))).map(row=>({value:row.id,label:`${row.code} · ${row.title}`}));
export function AssetPosting({journal,onPost,onSaved,requiresTreasury=false,permission='asset_depreciation'}:{permission?:'asset_depreciation'|'asset_retirement'|'asset_impairment';journal:Journal;onPost:()=>Promise<unknown>;onSaved:()=>void;requiresTreasury?:boolean}){
  const {can}=useCompany(),[open,setOpen]=useState(false),form=useFormSubmit('asset-post');
  if(journal.status!=='draft'||!can(permission,'approve')||!can('journals','approve')||!can('journals','post')||(requiresTreasury&&!can('treasury','approve')))return null;
  async function post(){const result=await form.submit(onPost);if(result){setOpen(false);onSaved();}}
  return <><Button icon={detailIcon('status')} onClick={()=>setOpen(true)}>تأیید و ثبت قطعی</Button><DialogPresence>{open&&<ConfirmDialog open title="تأیید نسخه سند دارایی ثابت" description={<><p>نسخه {toPersianDigits(String(journal.version))}</p><JournalPostingReview journal={journal}/><FormMessage>{form.formError}</FormMessage></>} confirmLabel="ثبت قطعی" busy={form.busy} onCancel={()=>setOpen(false)} onConfirm={post}/>}</DialogPresence></>;
}

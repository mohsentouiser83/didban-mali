'use client';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { DialogPresence, ConfirmDialog } from '@/components/ui/dialog';
import { FormMessage } from '@/components/ui/field';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useCompany } from '@/components/workspace/company-access-provider';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import type { Journal } from '@/lib/api/journals';
import type { ChartAccount } from '@/lib/api/chart';
import { toPersianDigits } from '@/lib/format';

export const basisLabels={acquired:'تحصیل طی دوره',opening:'مانده افتتاحیه'};
export const methodLabels={straight_line:'خط مستقیم',nondepreciable:'استهلاک‌ناپذیر'};
export const validRial=(value:string)=>/^\d{1,24}$/.test(value);
export const accountOptions=(accounts:ChartAccount[],side:'debit'|'credit',groups:string[],detailFree=false)=>accounts.filter(row=>row.is_active&&row.level==='subsidiary'&&row.normal_balance===side&&groups.includes(row.code[0])&&(!detailFree||(!row.detail1&&!row.detail2))).map(row=>({value:row.id,label:`${row.code} · ${row.title}`}));
export function AssetPosting({journal,onPost,onSaved,requiresTreasury=false}:{journal:Journal;onPost:()=>Promise<unknown>;onSaved:()=>void;requiresTreasury?:boolean}){
  const {can}=useCompany(),[open,setOpen]=useState(false),form=useFormSubmit('asset-post');
  if(journal.status!=='draft'||!can('fixed_assets','approve')||!can('journals','approve')||!can('journals','post')||(requiresTreasury&&!can('treasury','approve')))return null;
  async function post(){const result=await form.submit(onPost);if(result){setOpen(false);onSaved();}}
  return <><Button onClick={()=>setOpen(true)}>تأیید و ثبت قطعی</Button><DialogPresence>{open&&<ConfirmDialog open title="تأیید نسخه سند دارایی ثابت" description={<><p>نسخه {toPersianDigits(String(journal.version))}</p><JournalPostingReview journal={journal}/><FormMessage>{form.formError}</FormMessage></>} confirmLabel="ثبت قطعی" busy={form.busy} onCancel={()=>setOpen(false)} onConfirm={post}/>}</DialogPresence></>;
}

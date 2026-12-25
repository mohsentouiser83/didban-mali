'use client';
import { DetailFields, detailIcon } from '@/components/ui/detail';
import { ButtonLink } from '@/components/ui/button';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { Journal } from '@/lib/api/journals';
import { toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
export function JournalPostingReview({journal}:{journal:Journal}){
  const {company:{company_id:id}}=useCompany();
  return <div className="space-y-3"><DetailFields fields={[
          ['نسخهٔ سند', toPersianDigits(String(journal.version)), 'version'],
          ['جمع بدهکار', formatOrderAmount(journal.total_debit_irr), 'destination'],
          ['جمع بستانکار', formatOrderAmount(journal.total_credit_irr), 'source'],
        ]} /><Table caption="ردیف‌های سند"><THead><tr><TH>حساب</TH><TH>طرف</TH><TH>مبلغ</TH></tr></THead><tbody>{journal.lines.map((line,index)=><TR key={index}><TD>{line.account_code} · {line.account_title}</TD><TD>{line.side==='debit'?'بدهکار':'بستانکار'}</TD><TD>{formatOrderAmount(line.amount_irr)}</TD></TR>)}</tbody></Table><ButtonLink icon={detailIcon('evidence')} variant="soft" href={`/companies/${id}/journals/${journal.id}`}>مشاهدهٔ سند</ButtonLink></div>;
}

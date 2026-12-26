'use client';
import { DetailFields } from '@/components/ui/detail';
import { WalletMoneyIcon as WalletIcon } from '@solar-icons/react/bold-duotone/wallet-money';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { ErrorState,SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { remittanceApi } from '@/lib/api/payroll';
import { journalsApi } from '@/lib/api/journals';
import { errorMessage } from '@/lib/api/messages';
import { formatOrderAmount } from '@/lib/trade-orders';
import { formatDate,toPersianDigits } from '@/lib/format';
import { JournalPostingReview } from '@/components/trade/journal-posting-review';
import { PayrollPosting } from './payroll-shared';

export function RemittanceView({journalId}:{journalId:string}){
  const {company:{company_id:id},can}=useCompany();
  const resource=useResource(`payroll-remittance:${id}:${journalId}`,signal=>remittanceApi.get(id,journalId,signal));
  const row=resource.data;
  const canPost=can('payroll','approve')&&can('payroll','post')&&can('treasury','approve')&&can('journals','approve')&&can('journals','post');
  return <><PageHeader icon={<WalletIcon size={24}/>} title={row?.kind==='insurance'?'پرداخت بدهی بیمه':'پرداخت مالیات حقوق'}/>
    <Panel className="grid gap-3">{resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/>:row&&<><Badge tone={row.journal.status==='posted'?'success':'warning'}>{row.journal.status==='posted'?'ثبت قطعی':'پیش‌نویس'}</Badge>
      <DetailFields fields={[
        ['مرجع', row.reference, 'reference'],
        ['دوره', toPersianDigits(`${row.year}/${row.month}`), 'period'],
        ['مبلغ', formatOrderAmount(row.amount_irr), 'amount'],
        ['تاریخ', formatDate(row.journal.document_date), 'date'],
        ['مدرک', row.evidence, 'evidence']
      ]} />
      <JournalPostingReview journal={row.journal}/>{row.journal.status==='draft'&&canPost&&<div><PayrollPosting journal={row.journal} onPost={()=>journalsApi.post(id,row.journal)} onSaved={resource.reload}/></div>}</>}</Panel>
  </>;
}

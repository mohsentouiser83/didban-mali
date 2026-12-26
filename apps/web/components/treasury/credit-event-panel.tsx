'use client';

import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { treasuryDocumentsApi } from '@/lib/api/treasury-documents';
import { formatDate } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { documentStatusLabels, treasuryDocumentLabels } from './cash-operation-types';

export function useCreditEvents(scope: string) {
  const { company: { company_id: id }, can } = useCompany();
  return useResource(can('treasury_documents', 'view') ? `credit-events:${id}:${scope}` : null, (signal)=>treasuryDocumentsApi.forScope(id,scope,signal));
}

export function CreditEventPanel({ scope }: { scope: string }) {
  const result = useCreditEvents(scope);
  return <CreditEventHistory result={result} />;
}

export function CreditEventHistory({ result }: { result: ReturnType<typeof useCreditEvents> }) {
  const { company: { company_id: id } } = useCompany();
  return <Panel className="grid gap-3">
    <PanelTitle>سابقهٔ عملیات و اسناد</PanelTitle>
    {result.loading?<SkeletonRows/>:result.error?<ErrorState message={errorMessage(result.error)} action={<Button onClick={result.reload}>تلاش مجدد</Button>}/>:<Table caption="سابقهٔ عملیات" className="[&_table]:min-w-[550px]" emptyContent={<EmptyState title="عملیاتی ثبت نشده است." />}><THead><tr><TH>مرجع و نوع</TH><TH>تاریخ</TH><TH>مبلغ</TH><TH>وضعیت</TH></tr></THead><tbody>{result.data?.length ? result.data.map((row)=><TR key={row.id} detail={`/companies/${id}/treasury/operations/${row.id}`}>
      <TD><TableDataLink href={`/companies/${id}/treasury/operations/${row.id}`}>{row.reference}</TableDataLink><p className="text-xs text-muted">{treasuryDocumentLabels[row.kind]}</p></TD>
      <TD>{formatDate(row.document_date)}</TD><TD>{formatOrderAmount(row.payload.amount_irr)}</TD><TD><Badge tone={row.status==='posted'?'success':row.status==='draft'?'warning':'neutral'}>{documentStatusLabels[row.status]}</Badge></TD>
    </TR>) : null}</tbody></Table>}
  </Panel>;
}

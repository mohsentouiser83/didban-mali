'use client';
import { detailIcon } from '@/components/ui/detail';

import { useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence } from '@/components/ui/dialog';
import { Badge } from '@/components/ui/badge';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, THead, TH, TR, TD } from '@/components/ui/table';
import { TableDataButton } from '@/components/ui/table-data-link';
import { useResource } from '@/hooks/use-resource';
import { formatOrderAmount } from '@/lib/trade-orders';
import { errorMessage } from '@/lib/api/messages';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { useCompany } from '@/components/workspace/company-access-provider';
import { CostEditor, CostReview } from '@/components/inventory/purchase-costs-panel';
import { purchaseOperationsApi, type PurchaseCost } from '@/lib/api/purchase-operations';
import type { TradeDocument, TradePostingScope } from '@/lib/api/trade-documents';

export function DocumentPurchaseCost({ scope, document }: { scope: TradePostingScope; document: TradeDocument }) {
  const { can } = useCompany();
  const [creating, setCreating] = useState(false);
  const [page,setPage]=useState(0);
  const [review, setReview] = useState<PurchaseCost | null>(null);
  const allowed=Boolean(document.warehouse_id)&&can('journals','view')&&can('inventory','view')&&can('purchasing','view');
  const records=useResource(allowed?`purchase-cost-context:${scope.companyId}:${document.id}:${page}`:null,signal=>purchaseOperationsApi.listCosts(scope.companyId,page*25,signal,document.id));
  if (!allowed) return null;
  const receiptLines = document.document_type === 'movement' ? (document.status==='posted' ? Object.fromEntries(document.lines.map(line => [line.id, line.item_name])) : {}) :
    Object.fromEntries(document.lines.flatMap(line => line.matches.map(match => [match.document_line_id, line.item_name])));
  return <Panel className="space-y-3" aria-label="هزینه‌های خرید و حمل">
    <PanelTitle actions={<div className="flex flex-wrap gap-2">
      {document.status!=='withdrawn'&&can('inventory', 'create') && !creating && <Button icon={detailIcon('add')} variant="soft" onClick={() => setCreating(true)}>افزودن هزینه حمل و خرید</Button>}
      <ButtonLink href={`/companies/${scope.companyId}/inventory/adjustments?type=purchase_cost`}>سوابق تخصیص هزینه‌ها</ButtonLink>
    </div>}>هزینه‌های خرید و حمل</PanelTitle>
    {creating && <CostEditor inline sourceDocument={document.id} initialBranch={document.branch_id} onClose={() => setCreating(false)} onSaved={cost => { setCreating(false); setReview(cost); records.reload(); }}/>}
    <Table caption="هزینه‌های مرتبط با این سند" emptyContent={records.loading?<SkeletonRows/>:records.error?<ErrorState message={errorMessage(records.error)} action={<Button onClick={records.reload}>تلاش مجدد</Button>}/>:<EmptyState title="هزینه‌ای برای این سند ثبت نشده است."/>}>
      <THead><tr><TH>مرجع هزینه</TH><TH>مبلغ</TH><TH>وضعیت</TH></tr></THead><tbody>{(!records.loading&&!records.error?records.data:undefined)?.slice(0,25).map(row=><TR key={row.id} detail={() => setReview(row)}><TD><TableDataButton onClick={()=>setReview(row)}>{row.reference}</TableDataButton></TD><TD>{formatOrderAmount(row.amount_irr)}</TD><TD><Badge tone={row.status==='posted'?'success':'neutral'}>{row.status==='posted'?'ثبت قطعی':row.status==='draft'?'پیش‌نویس':'آماده‌نشده'}</Badge></TD></TR>)}</tbody>
    </Table>
    {(page>0||(records.data?.length??0)>25)&&<nav className="flex justify-between"><Button variant="secondary" disabled={page===0||records.loading} onClick={()=>setPage(value=>value-1)}>قبلی</Button><Button variant="secondary" disabled={records.loading||(records.data?.length??0)<=25} onClick={()=>setPage(value=>value+1)}>بعدی</Button></nav>}

    <DialogPresence>{review && <CostReview record={review} initialOrder={scope.orderId} initialLines={receiptLines} onClose={() => setReview(null)} onUpdated={row=>{setReview(row);records.reload();}}/>}</DialogPresence>
  </Panel>;
}

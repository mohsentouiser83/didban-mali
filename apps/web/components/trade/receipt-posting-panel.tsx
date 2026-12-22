'use client';

import { useCompany } from '@/components/workspace/company-access-provider';
import { useReceiptPosting } from '@/hooks/use-receipt-posting';
import { receiptPostingApi, type TradeDocument, type TradePostingScope } from '@/lib/api/trade-documents';

import { DocumentPostingPanel } from './document-posting-panel';
import { ReceiptPostingReview } from './receipt-posting-review';
import { PurchaseTransitArrivalsPanel } from './purchase-transit-arrivals-panel';
import { ReceiptPreparationForm } from './receipt-preparation-form';

type Props = { scope: TradePostingScope; receipt: TradeDocument; onPosted: () => void };

export function ReceiptPostingPanel(props: Props) {
  const { can, company } = useCompany();
  if (company.profile !== 'commercial' || !can('journals', 'view')) return null;
  return <ReceiptPostingContent {...props} />;
}

function ReceiptPostingContent({ scope, receipt, onPosted }: Props) {
  const { can } = useCompany();
  const resource = useReceiptPosting(scope, receipt.id);
  const canPrepare = can('inventory', 'create') && can('journals', 'create') && (!resource.data || can('journals', 'edit'));
  const canPost = can('inventory', 'approve') && can('journals', 'approve') && can('journals', 'post');

  return (
    <>
    <DocumentPostingPanel companyId={scope.companyId} orderId={scope.orderId} kind="purchase" document={receipt} resource={resource} label="رسید"
      amount={(posting) => posting.total_irr} canPrepare={canPrepare} canPost={canPost} onPosted={onPosted}
      submitApproval={(approval) => receiptPostingApi.post(scope, receipt.id, approval)}
      renderPreparation={(form) => <ReceiptPreparationForm scope={scope} receipt={receipt} {...form} />}
      renderReview={(posting, exports) => <ReceiptPostingReview posting={posting} exports={exports} />} />
    {resource.data?.status === "posted" && resource.data.in_transit && can("inventory", "view") ? <PurchaseTransitArrivalsPanel scope={scope} posting={resource.data}/> : null}
    </>
  );
}

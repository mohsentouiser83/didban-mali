'use client';

import { useCompany } from '@/components/workspace/company-access-provider';
import { useSaleDispatchPosting } from '@/hooks/use-sale-dispatch-posting';
import { saleDispatchPostingApi, type TradeDocument, type TradePostingScope } from '@/lib/api/trade-documents';

import { DocumentPostingPanel } from './document-posting-panel';
import { SaleDispatchPostingReview } from './sale-dispatch-posting-review';
import { SaleDispatchPreparationForm } from './sale-dispatch-preparation-form';

type Props = { scope: TradePostingScope; dispatch: TradeDocument; listPage: number; onPosted: () => void };

export function SaleDispatchPostingPanel(props: Props) {
  const { can, company } = useCompany();
  if (company.profile !== 'commercial' || !can('journals', 'view') || !can('inventory', 'view') || !can('sales', 'view')) return null;
  return <SaleDispatchPostingContent {...props} />;
}

function SaleDispatchPostingContent({ scope, dispatch, listPage, onPosted }: Props) {
  const { can } = useCompany();
  const resource = useSaleDispatchPosting(scope, dispatch.id);
  const canPrepare = can('inventory', 'create') && can('sales', 'create') && can('journals', 'create') && (!resource.data || can('journals', 'edit'));
  const canPost = can('inventory', 'approve') && can('sales', 'approve') && can('journals', 'approve') && can('journals', 'post');

  return (
    <DocumentPostingPanel companyId={scope.companyId} orderId={scope.orderId} kind="sale" document={dispatch} resource={resource} label="حوالهٔ فروش"
      amount={(posting) => posting.revenue_irr} canPrepare={canPrepare} canPost={canPost} onPosted={onPosted}
      submitApproval={(approval) => saleDispatchPostingApi.post(scope, dispatch.id, approval)}
      renderPreparation={(form) => <SaleDispatchPreparationForm scope={scope} dispatchId={dispatch.id} listPage={listPage} {...form} />}
      renderReview={(posting, exports) => <SaleDispatchPostingReview posting={posting} exports={exports} scope={scope} listPage={listPage} />} />
  );
}

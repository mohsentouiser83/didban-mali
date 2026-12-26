'use client';

import { useCompany } from '@/components/workspace/company-access-provider';
import { usePurchaseInvoicePosting } from '@/hooks/use-purchase-invoice-posting';
import { purchaseInvoicePostingApi, type TradeDocument, type TradePostingScope } from '@/lib/api/trade-documents';

import { DocumentPostingPanel } from './document-posting-panel';
import { PurchaseInvoicePostingReview } from './purchase-invoice-posting-review';
import { PurchaseInvoicePreparationForm } from './purchase-invoice-preparation-form';

type Props = { scope: TradePostingScope; invoice: TradeDocument; listPage: number; onPosted: () => void };

export function PurchaseInvoicePostingPanel(props: Props) {
  const { can, company } = useCompany();
  if (company.profile !== 'commercial' || !can('journals', 'view') || (props.invoice.warehouse_id && !can('inventory', 'view'))) return null;
  return <PurchaseInvoicePostingContent {...props} />;
}

function PurchaseInvoicePostingContent({ scope, invoice, listPage, onPosted }: Props) {
  const { can } = useCompany();
  const resource = usePurchaseInvoicePosting(scope, invoice.id);
  const assetAccess = !invoice.lines.some(line => line.asset_category_id)
    || (can('asset_categories', 'view') && can('chart_of_accounts', 'view'));
  const canPrepare = assetAccess && can('purchasing', 'create') && can('journals', 'create') && (!resource.data || can('journals', 'edit'));
  const canPost = assetAccess && can('purchasing', 'approve') && can('journals', 'approve') && can('journals', 'post');

  return (
    <DocumentPostingPanel companyId={scope.companyId} orderId={scope.orderId} kind="purchase" document={invoice} resource={resource} label="فاکتور خرید"
      amount={(posting) => posting.payable_irr} canPrepare={canPrepare} canPost={canPost} onPosted={onPosted}
      submitApproval={(approval) => purchaseInvoicePostingApi.post(scope, invoice.id, approval)}
      renderPreparation={(form) => <PurchaseInvoicePreparationForm scope={scope} invoiceId={invoice.id} invoice={invoice} listPage={listPage} {...form} />}
      renderReview={(posting, exports) => <PurchaseInvoicePostingReview posting={posting} exports={exports} scope={scope} listPage={listPage} />} />
  );
}

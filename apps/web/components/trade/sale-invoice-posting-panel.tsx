'use client';

import { useCompany } from '@/components/workspace/company-access-provider';
import { useSaleInvoicePosting } from '@/hooks/use-sale-invoice-posting';
import { saleInvoicePostingApi, type TradeDocument, type TradePostingScope } from '@/lib/api/trade-documents';

import { DocumentPostingPanel } from './document-posting-panel';
import { SaleInvoicePostingReview } from './sale-invoice-posting-review';
import { SaleInvoicePreparationForm } from './sale-invoice-preparation-form';

type Props = { scope: TradePostingScope; invoice: TradeDocument; listPage: number; onPosted: () => void };

export function SaleInvoicePostingPanel(props: Props) {
  const { can, company } = useCompany();
  if (company.profile !== 'commercial' || !can('sales', 'view') || !can('inventory', 'view') || !can('journals', 'view')) return null;
  return <SaleInvoicePostingContent {...props} />;
}

function SaleInvoicePostingContent({ scope, invoice, listPage, onPosted }: Props) {
  const { can } = useCompany();
  const resource = useSaleInvoicePosting(scope, invoice.id);
  const canPrepare = can('sales', 'create') && can('journals', 'create') && (!resource.data || can('journals', 'edit'));
  const requiresDiscountApproval=Boolean(resource.data?.discount_evidence);
  const canPost = (!requiresDiscountApproval||can('sales','approve_discount')) && can('sales', 'approve') && can('journals', 'approve') && can('journals', 'post');

  return (
    <DocumentPostingPanel companyId={scope.companyId} orderId={scope.orderId} kind="sale" document={invoice} resource={resource} label="فاکتور فروش"
      amount={(posting) => posting.receivable_irr} canPrepare={canPrepare} canPost={canPost} onPosted={onPosted}
      submitApproval={(approval) => saleInvoicePostingApi.post(scope, invoice.id, approval)}
      renderPreparation={(form) => <SaleInvoicePreparationForm scope={scope} invoiceId={invoice.id} invoice={invoice} listPage={listPage} {...form} />}
      renderReview={(posting, exports) => <SaleInvoicePostingReview posting={posting} exports={exports} scope={scope} listPage={listPage} />} />
  );
}

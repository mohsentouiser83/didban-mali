import { useCompany } from '@/components/workspace/company-access-provider';
import { masterApi } from '@/lib/api/master-data';
import { treasuryDocumentsApi } from '@/lib/api/treasury-documents';
import { useResource } from './use-resource';

export function useCashCounts() {
  const { company: { company_id: id }, can } = useCompany();
  const allowed = can('treasury_documents', 'view') && can('cashboxes', 'view');
  const list = useResource(allowed ? `cash-counts:${id}` : null, async signal => {
    const [documents, boxes] = await Promise.all([
      treasuryDocumentsApi.cashCounts(id, signal),
      masterApi.list(id, 'cash_box', signal),
    ]);
    const names = new Map(boxes.map(row => [row.id, row.name]));
    return documents.map(row => ({ ...row, scopeName: names.get(row.scope_id) }));
  });
  return { allowed, list };
}

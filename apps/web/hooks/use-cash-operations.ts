import { useCompany } from '@/components/workspace/company-access-provider';
import { masterApi } from '@/lib/api/master-data';
import { treasuryDocumentsApi, type CashOperationKind } from '@/lib/api/treasury-documents';
import { cashOperationKinds, operationScope } from '@/lib/treasury-navigation';
import { useResource } from './use-resource';

export function useCashOperations(scope?: CashOperationKind) {
  const { company: { company_id: id }, can } = useCompany();
  const kinds = cashOperationKinds(can, scope);
  const list = useResource(kinds.length ? `cash-operations:${id}:${kinds}` : null, async signal => {
    const scopes = [...new Set(kinds.map(operationScope))];
    const [documents, accounts] = await Promise.all([
      Promise.all(kinds.map(kind => treasuryDocumentsApi.list(id, kind, signal))),
      Promise.all(scopes.map(kind => masterApi.list(id, kind, signal))),
    ]);
    const names = new Map(accounts.flat().map(row => [`${row.kind}:${row.id}`, row.name]));
    return documents.flatMap((rows, index) => {
      const kind = kinds[index];
      return rows.map(row => ({
        ...row,
        kind,
        scopeName: names.get(`${operationScope(kind)}:${row.scope_id}`),
      }));
    }).sort((a, b) => b.document_date.localeCompare(a.document_date) || a.id.localeCompare(b.id));
  });
  return { kinds, list };
}

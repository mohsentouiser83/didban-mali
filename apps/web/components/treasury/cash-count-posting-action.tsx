import type { RowBatch } from '@/components/ui/table-selection';
import { ApiRequestError } from '@/lib/api/client';
import { treasuryDocumentsApi, type TreasuryDocument } from '@/lib/api/treasury-documents';
import { formatDate, toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { DocumentEntries } from './document-entries';

export function cashCountPostingAction(companyId: string, row: TreasuryDocument): RowBatch | undefined {
  const { journal_version: version, journal_digest: digest } = row;
  if (row.status !== 'draft' || version === null || !digest) return;
  const label = `${row.reference} · نسخهٔ ${toPersianDigits(String(version))}`;
  return {
    label,
    version,
    digest,
    actions: [{
      id: 'approve',
      placement: 'both',
      label: 'ثبت قطعی سند',
      description: 'اختلاف شمارش و ردیف‌های هر سند را بررسی کنید. هر سند جداگانه ثبت می‌شود.',
      async review(signal) {
        const current = await treasuryDocumentsApi.get(companyId, row.id, signal);
        if (current.status !== 'draft' || current.journal_version !== version || current.journal_digest !== digest) {
          throw new ApiRequestError(409, 'conflict', 'journal version changed', 'version');
        }
        return <div className="grid min-w-0 gap-3">
          <p>{label} · {formatDate(current.document_date)}</p>
          <p>اختلاف شمارش {current.payload.difference_irr == null ? 'ناموجود' : formatOrderAmount(current.payload.difference_irr)}</p>
          <p className="whitespace-pre-wrap wrap-anywhere">{current.evidence}</p>
          <DocumentEntries entries={current.entries} />
        </div>;
      },
      run: () => treasuryDocumentsApi.post(companyId, row.id, { version, digest }),
    }],
  };
}

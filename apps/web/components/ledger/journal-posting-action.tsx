import type { RowBatch } from '@/components/ui/table-selection';
import { closeApi } from '@/lib/api/fiscal-close';
import { postDraft, reviewDraft } from '@/lib/api/journal-posting';
import type { JournalSummary } from '@/lib/api/journals';
import { toPersianDigits } from '@/lib/format';
import { JournalApprovalReview } from './journal-approval-review';

export function journalPostingAction(companyId: string, row: JournalSummary): RowBatch {
  return {
    label: `${row.provisional_number} · نسخهٔ ${toPersianDigits(String(row.version))}`,
    version: row.version,
    digest: row.digest,
    actions: [{
      id: 'approve',
      placement: 'both',
      label: 'ثبت قطعی سند',
      description: 'نسخه و ردیف‌های هر سند را بررسی کنید. هر سند جداگانه ثبت می‌شود.',
      async review(signal) {
        const journal = await reviewDraft(companyId, row, signal);
        const closeEvidence = journal.kind === 'closing'
          ? await closeApi.evidence(companyId, journal.fiscal_year, journal.id, signal)
          : undefined;
        return <JournalApprovalReview approval={journal} closeEvidence={closeEvidence} />;
      },
      run: () => postDraft(companyId, row),
    }],
  };
}

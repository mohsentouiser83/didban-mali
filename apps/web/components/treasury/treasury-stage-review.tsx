import { Badge } from '@/components/ui/badge';
import { ButtonLink } from '@/components/ui/button';
import { DocumentEntries } from './document-entries';
import type { TreasuryStage } from '@/lib/api/treasury';
import { formatDate, toPersianDigits } from '@/lib/format';

export function TreasuryStageReview({ stage, companyId }: { stage: TreasuryStage; companyId: string }) {
  return <div className="grid gap-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <p className="text-sm">{formatDate(stage.stage_date)} · نسخهٔ {toPersianDigits(String(stage.version))}</p>
      <Badge tone={stage.status === 'posted' ? 'success' : 'warning'}>{stage.status === 'posted' ? 'ثبت قطعی' : 'پیش‌نویس'}</Badge>
    </div>
    <p className="text-sm"><span className="text-muted">مدرک: </span>{stage.evidence}</p>
    <DocumentEntries entries={stage.entries} />
    <ButtonLink className="self-start" href={`/companies/${companyId}/journals/${stage.journal_id}`} variant="secondary">{stage.journal_number ? `سند ${stage.journal_number}` : 'مشاهدهٔ سند'}</ButtonLink>
  </div>;
}

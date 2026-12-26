import { Badge } from '@/components/ui/badge';
import type { TradeDocumentStatus } from '@/lib/api/trade-documents';

export const documentStatusLabels: Record<TradeDocumentStatus, string> = {
  draft: 'پیش‌نویس', posted: 'ثبت قطعی', withdrawn: 'ابطال‌شده',
};

export function DocumentStatusBadge({ status }: { status: TradeDocumentStatus }) {
  return <Badge tone={status === 'posted' ? 'success' : 'neutral'}>{documentStatusLabels[status]}</Badge>;
}

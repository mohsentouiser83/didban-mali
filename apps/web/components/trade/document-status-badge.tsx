import { Badge } from '@/components/ui/badge';
import type { TradeDocumentStatus } from '@/lib/api/trade-documents';

export function DocumentStatusBadge({ status }: { status: TradeDocumentStatus }) {
  if(status==='withdrawn')return <Badge tone="neutral">ابطال‌شده</Badge>;
  return status === 'posted' ? <Badge tone="success">ثبت قطعی</Badge> : <Badge tone="neutral">پیش‌نویس</Badge>;
}

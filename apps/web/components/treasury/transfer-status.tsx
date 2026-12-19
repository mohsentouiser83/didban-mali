import { Badge, type BadgeTone } from '@/components/ui/badge';
import type { TransferStatus } from '@/lib/api/treasury';

export const transferLabels: Record<TransferStatus, string> = {
  unprepared: 'ثبت اولیه',
  dispatch_draft: 'پیش‌نویس خروج',
  in_transit: 'در راه',
  receipt_draft: 'پیش‌نویس دریافت',
  received: 'دریافت قطعی',
  reversed: 'برگشت‌خورده',
};

const tones: Record<TransferStatus, BadgeTone> = {
  unprepared: 'neutral',
  dispatch_draft: 'warning',
  in_transit: 'primary',
  receipt_draft: 'warning',
  received: 'success',
  reversed: 'neutral',
};

export function TransferBadge({ status }: { status: TransferStatus }) {
  return <Badge tone={tones[status]}>{transferLabels[status]}</Badge>;
}

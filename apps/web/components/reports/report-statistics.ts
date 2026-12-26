import { ChartBarIcon } from '@phosphor-icons/react/dist/csr/ChartBar';
import { PulseIcon } from '@phosphor-icons/react/dist/csr/Pulse';
import { SquaresFourIcon } from '@phosphor-icons/react/dist/csr/SquaresFour';
import { StackIcon } from '@phosphor-icons/react/dist/csr/Stack';
import type { ListStatistics } from '@/components/ui/list-statistics';

export const reportStatistics: ListStatistics = {
  metrics: [
    { label: 'تعداد موارد', kind: 'count', icon: StackIcon },
    { label: 'گزارش‌ها', kind: 'count', icon: ChartBarIcon, group: 'report' },
    { label: 'داشبوردها', kind: 'count', icon: SquaresFourIcon, group: 'dashboard' },
    { label: 'گزارش‌های زنده', kind: 'count', icon: PulseIcon, group: 'live' },
  ],
};

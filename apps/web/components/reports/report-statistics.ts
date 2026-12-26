import { Chart2Icon as ChartBarIcon } from '@solar-icons/react/bold-duotone/chart-2';
import { PulseIcon } from '@solar-icons/react/line-duotone/pulse';
import { WidgetIcon as SquaresFourIcon } from '@solar-icons/react/bold-duotone/widget';
import { LayersIcon as StackIcon } from '@solar-icons/react/line-duotone/layers';
import type { ListStatistics } from '@/components/ui/list-statistics';

export const reportStatistics: ListStatistics = {
  metrics: [
    { label: 'تعداد موارد', kind: 'count', icon: StackIcon },
    { label: 'گزارش‌ها', kind: 'count', icon: ChartBarIcon, group: 'report' },
    { label: 'داشبوردها', kind: 'count', icon: SquaresFourIcon, group: 'dashboard' },
    { label: 'گزارش‌های زنده', kind: 'count', icon: PulseIcon, group: 'live' },
  ],
};

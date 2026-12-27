import type { RowBatch } from '@/components/ui/table-selection';

export function activityBatch(record: { version: number; is_active: boolean }, label: string,
  actionLabel: string, run: () => Promise<unknown>, depth = 0): RowBatch {
  return {
    version: record.version,
    label,
    actions: [{
      id: record.is_active ? 'archive' : 'activate',
      label: actionLabel,
      description: record.is_active
        ? 'سوابق حفظ می‌شوند و این موارد برای ثبت‌های جدید در دسترس نخواهند بود.'
        : 'این موارد دوباره برای ثبت‌های جدید در دسترس خواهند بود.',
      destructive: record.is_active,
      // Parents must be activated before children and archived after them.
      priority: record.is_active ? -depth : depth,
      run,
    }],
  };
}

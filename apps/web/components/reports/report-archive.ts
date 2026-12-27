import type { RowBatch } from '@/components/ui/table-selection';
import { studioApi, type StudioSummary } from '@/lib/api/report-studio';

export function archiveReport(companyId: string, row: StudioSummary) {
  return studioApi.archive(companyId, row.id, row.version);
}

export function reportArchiveBatch(companyId: string, row: StudioSummary): RowBatch | undefined {
  if (!row.can_delete) return;
  return {
    label: row.title, version: row.version,
    actions: [{
      id: 'delete', label: 'حذف گزارش',
      description: 'گزارش‌ها از فهرست حذف می‌شوند. سوابق و نسخه‌های ثبت‌شده حفظ می‌شوند.',
      destructive: true, run: () => archiveReport(companyId, row),
    }],
  };
}

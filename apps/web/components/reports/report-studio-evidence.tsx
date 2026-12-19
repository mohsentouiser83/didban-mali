import { useState } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { studioApi, type StudioSaved } from '@/lib/api/report-studio';
import { toPersianDigits } from '@/lib/format';

import { dimensionLabel } from './report-studio-pivot';
import { ReportTable } from './standard-report-panel';

export type StudioEvidenceSelection = { widget: number; group?: string; pivot?: string };
const PAGE_SIZE = 50;

export function StudioEvidenceDialog({ saved, selection, onClose }: { saved: StudioSaved; selection: StudioEvidenceSelection; onClose: () => void }) {
  const { company, can } = useCompany();
  const id = company.company_id;
  const [page, setPage] = useState(0);
  const resource = useResource(`studio-evidence:${id}:${saved.id}:${saved.version}:${JSON.stringify(selection)}:${page}`, (signal) => studioApi.evidence(id, saved, selection.widget, page * PAGE_SIZE, PAGE_SIZE + 1, signal, selection.group, selection.pivot));
  const widget = saved.definition.widgets[selection.widget];
  return <Dialog open title={`شواهد ${widget.title}`} size="lg" onClose={onClose}>
    <div className="space-y-3">
      <p className="text-sm text-muted">نسخهٔ {toPersianDigits(String(saved.version))}{selection.group ? ` · ${dimensionLabel(selection.group, widget.group_by)}` : ''}{selection.pivot ? ` · ${dimensionLabel(selection.pivot, widget.pivot_by)}` : ''}</p>
      {resource.loading ? <SkeletonRows /> : resource.error ? <ErrorState message={errorMessage(resource.error)} action={<Button variant="secondary" onClick={resource.reload}>تلاش مجدد</Button>} /> : resource.data?.length ? <>
        <ReportTable report={{ ...saved.report, title: widget.title, columns: saved.report.widget_sources?.[selection.widget]?.columns ?? saved.report.columns, sections: [{ label: 'ردیف‌های منبع', rows: resource.data.slice(0, PAGE_SIZE) }] }} journalPath={can('journals', 'view') ? `/companies/${id}/journals` : undefined} />
        <div className="flex items-center justify-between gap-2">
          <Button variant="secondary" disabled={page === 0} onClick={() => setPage((value) => value - 1)}>قبلی</Button>
          <span className="text-sm text-muted">صفحهٔ {toPersianDigits(String(page + 1))}</span>
          <Button variant="secondary" disabled={resource.data.length <= PAGE_SIZE} onClick={() => setPage((value) => value + 1)}>بعدی</Button>
        </div>
      </> : <p className="text-sm text-muted">ردیف منبعی ثبت نشده است.</p>}
    </div>
  </Dialog>;
}

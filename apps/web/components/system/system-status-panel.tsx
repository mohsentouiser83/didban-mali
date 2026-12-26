import { DatabaseIcon } from '@solar-icons/react/line-duotone/database';
import { PlugIcon as PlugsIcon } from '@solar-icons/react/line-duotone/plug';
import { DangerCircleIcon as WarningCircleIcon } from '@solar-icons/react/line-duotone/danger-circle';

import { Badge } from '@/components/ui/badge';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { toPersianDigits } from '@/lib/format';
import type { SystemStatus } from '@/lib/system-status';

const copy: Record<SystemStatus['kind'], { label: string; tone: 'success' | 'warning' | 'danger'; detail: string }> = {
  ready: { label: 'آماده', tone: 'success', detail: 'سرویس و پایگاه داده آمادهٔ کارند.' },
  schema_incompatible: {
    label: 'نیازمند ارتقا',
    tone: 'warning',
    detail: 'نسخهٔ پایگاه داده با برنامه سازگار نیست. سرویس ارتقای پایگاه داده را اجرا کنید.',
  },
  database_unavailable: { label: 'در دسترس نیست', tone: 'danger', detail: 'اتصال به پایگاه داده برقرار نشد.' },
  api_unreachable: { label: 'در دسترس نیست', tone: 'danger', detail: 'سرویس برنامه پاسخ نداد.' },
};

export function SystemStatusPanel({ status }: { status: SystemStatus }) {
  const view = copy[status.kind];
  const schema = status.kind === 'ready' || status.kind === 'schema_incompatible' ? status.schemaVersion : null;
  return (
    <Panel aria-labelledby="system-status-title" className="motion-safe:animate-content-reveal">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PanelTitle id="system-status-title" icon={<PlugsIcon aria-hidden size={20} className="text-primary" />}>
          سرویس برنامه
        </PanelTitle>
        <Badge tone={view.tone} icon={view.tone === 'success' ? undefined : <WarningCircleIcon aria-hidden size={14} />}>
          {view.label}
        </Badge>
      </div>
      <p className="mt-3 text-sm text-muted" role={view.tone === 'success' ? undefined : 'alert'}>
        {view.detail}
      </p>
      <dl className="mt-5 grid min-h-16 grid-cols-1 gap-1 rounded-control border border-border bg-surface px-4 py-3">
        <dt className="flex items-center gap-2 text-xs text-muted">
          <DatabaseIcon aria-hidden size={16} className="text-primary" />
          نسخهٔ پایگاه داده
        </dt>
        <dd className="text-sm font-medium tabular-nums">{schema ? toPersianDigits(schema) : 'ناموجود'}</dd>
      </dl>
    </Panel>
  );
}

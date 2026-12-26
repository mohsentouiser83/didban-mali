'use client';

import { TabContent } from '@/components/ui/section-tabs';

import { ViewTabs } from '@/components/ui/selection';
import { useState } from 'react';

import { Button, ButtonLink } from '@/components/ui/button';
import { FormMessage } from '@/components/ui/field';
import { Panel } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { HomeDashboard } from '@/components/companies/home-dashboard';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { studioApi } from '@/lib/api/report-studio';

import { StudioResult } from './report-studio-result';

export function DefaultDashboard() {
  const { company, can, loading, error, reload } = useCompany();
  const id = company.company_id;
  const permitted = can('reports', 'view') && can('report_studio', 'view');
  const [selected, setSelected] = useState<string>();
  const catalog = useResource(permitted ? `home-dashboard-list:${id}` : null, (signal) => studioApi.list(id, signal));
  const defaults = catalog.data?.filter((item) => item.access_default && item.presentation === 'dashboard') ?? [];
  const active = defaults.find((item) => item.id === selected) ?? defaults[0];
  const report = useResource(active ? `home-dashboard:${id}:${active.id}:${active.version}:${active.mode}` : null,
    (signal) => active!.mode === 'live' ? studioApi.current(id, active!.id, signal) : studioApi.read(id, active!.id, active!.version, signal));
  if (loading || catalog.loading) return <Panel className="grid gap-4"><SkeletonRows rows={4} label="در حال دریافت داشبورد پیش‌فرض" /><SkeletonRows rows={3} /></Panel>;
  if (error) return <Panel><ErrorState message={errorMessage(error)} action={<Button onClick={reload}>تلاش مجدد</Button>} /></Panel>;
  if (catalog.error) return <Panel><ErrorState message={errorMessage(catalog.error)} action={<Button variant="secondary" onClick={catalog.reload}>تلاش مجدد</Button>} /></Panel>;
  if (!active) return <HomeDashboard />;
  return <div className="space-y-3" aria-label="داشبورد پیش‌فرض دسترسی">
    <Panel className="flex flex-wrap items-end justify-between gap-3">
      {defaults.length > 1 ? <ViewTabs label="داشبورد پیش‌فرض" value={active.id} options={defaults.map(item=>({value:item.id,label:item.title}))} onChange={setSelected}/> : <p className="text-sm font-medium">داشبورد پیش‌فرض دسترسی</p>}
      <div className="flex flex-wrap gap-2">{active.mode === 'live' ? <Button variant="secondary" busy={report.loading} onClick={report.reload}>به‌روزرسانی</Button> : null}<ButtonLink href={`/companies/${id}/reports/studio?report=${encodeURIComponent(active.id)}&version=${active.version}`}>مشاهدهٔ نسخه و شواهد</ButtonLink></div>
    </Panel>
    <TabContent value={active.id} className="space-y-3">{active.mode === 'live' ? <FormMessage tone="warning">نمایش زنده بر اساس داده‌های جاری</FormMessage> : null}
    {report.loading ? <Panel><SkeletonRows /></Panel> : report.error ? <Panel><ErrorState message={errorMessage(report.error)} action={<Button variant="secondary" onClick={report.reload}>تلاش مجدد</Button>} /></Panel> : report.data && (report.data.version !== active.version || !report.data.approved_by) ? <Panel><FormMessage tone="warning">نسخهٔ داشبورد پیش‌فرض تغییر کرده است.</FormMessage><Button variant="secondary" onClick={catalog.reload}>به‌روزرسانی فهرست</Button></Panel> : report.data ? <StudioResult report={report.data.report} definition={report.data.definition} capture={{ id: report.data.id, version: report.data.version, live: active.mode === 'live' }} /> : null}</TabContent>
  </div>;
}

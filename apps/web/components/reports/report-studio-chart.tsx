import { ChartBarIcon } from '@phosphor-icons/react/dist/csr/ChartBar';
import { useCallback, useState } from 'react';

import { Button } from '@/components/ui/button';
import { ChartSurface } from '@/components/ui/chart-surface';
import { FormMessage } from '@/components/ui/field';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { RowActions } from '@/components/ui/row-actions';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { studioApi, type StudioChartPoint, type StudioDataset, type StudioDefinition } from '@/lib/api/report-studio';
import type { StandardReport } from '@/lib/api/standard-reports';
import { buildStudioChart } from '@/lib/charts/studio-chart-options';
import type { ChartDatum, ChartTheme } from '@/lib/charts/studio-chart-model';
import { formatDate } from '@/lib/format';
import { formatJournalAmount, unitLabel } from '@/lib/journal-format';
import { provinceLabel } from '@/lib/report-widget-catalog';

import type { StudioEvidenceSelection } from './report-studio-evidence';
import { dimensionLabel } from './report-studio-pivot';

export type StudioChartCapture = { id: string; version: number; live?: boolean };
const limitationLabels: Record<string, string> = {
  geographic_source_unavailable: 'استان برای داده‌های این منبع مشخص نیست.', configured_branch_regions: 'موقعیت بر اساس استان انتخاب‌شدهٔ شعبه است.',
  timeline_requires_ungrouped_intervals: 'نمودار زمانی به بازه‌های بدون گروه‌بندی نیاز دارد.', additional_measures_required: 'ستون‌های عددی بیشتری برای این نمودار انتخاب کنید.',
  two_distinct_dimensions_required: 'دو بُعد متفاوت برای گروه‌بندی و محور دوم انتخاب کنید.', date_dimension_required: 'برای این نمودار بُعد تاریخ را انتخاب کنید.',
  no_source_rows: 'ردیفی در بخش منبع ثبت نشده است.', no_filtered_rows: 'ردیفی با فیلتر‌های انتخابی وجود ندارد.', interval_source_unavailable: 'تاریخ ابتدا و انتهای رویداد‌ها در منبع وجود ندارد.',
  date_values_unavailable: 'تاریخ قابل استفاده در این بخش وجود ندارد.', measure_values_unavailable: 'مقادیر عددی انتخاب‌شده در این بخش وجود ندارد.', missing_chart_values: 'بخشی از مقادیر یا داده‌های لازم برای نمودار موجود نیست.',
};

function matchesReport(dataset: StudioDataset, report: StandardReport, index: number) {
  const version = report.widget_sources?.[index]?.source_version;
  if (version && version !== dataset.source_version) return false;
  if (dataset.status === 'empty' || dataset.status === 'incompatible') return true;
  const rows = report.sections[index]?.rows ?? [];
  return dataset.points.length === rows.length && dataset.points.every((point, rowIndex) => {
    const row = rows[rowIndex];
    return point.label === row.label && dataset.measures.every(({ key }) => (point.values_irr[key] ?? null) === row[key]);
  });
}

export function StudioChart({ companyId, definition, report, index, capture, onEvidence }: {
  companyId: string; definition: StudioDefinition; report: StandardReport; index: number; capture?: StudioChartCapture; onEvidence?: (selection: StudioEvidenceSelection) => void;
}) {
  const widget = definition.widgets[index];
  const [details, setDetails] = useState(false);
  const resource = useResource(`studio-chart:${companyId}:${capture?.id ?? 'preview'}:${capture?.version ?? ''}:${capture?.live ?? false}:${report.source_version}:${index}`,
    async (signal) => {
      const dataset = capture
        ? await (capture.live ? studioApi.liveDataset(companyId, capture.id, index, signal) : studioApi.savedDataset(companyId, capture.id, capture.version, index, signal))
        : await studioApi.previewDataset(companyId, definition, index, signal);
      return { dataset, widget };
    });
  const dataset = resource.data?.dataset;
  const matches = dataset && dataset.chart === widget.chart && dataset.title === widget.title.trim() && JSON.stringify(dataset.measures.map(({ key }) => key)) === JSON.stringify(widget.columns) && matchesReport(dataset, report, index);
  // Keep the chart model stable while ResizeObserver handles changes to the canvas size.
  const model = useCallback((theme: ChartTheme) => resource.data ? buildStudioChart(resource.data.dataset, resource.data.widget, theme) : {}, [resource.data]);

  function evidence(point?: StudioChartPoint) {
    if (!onEvidence) return;
    onEvidence({ widget: index, ...(point && widget.group_by ? { group: point.label } : {}), ...(point?.series != null && widget.pivot_by ? { pivot: point.series } : {}) });
  }
  function selectPoint(item: ChartDatum) {
    evidence(item.pointIndex === undefined ? undefined : dataset?.points[item.pointIndex]);
  }
  if (resource.loading) return <SkeletonRows rows={4} label="در حال دریافت دادهٔ نمودار" />;
  if (resource.error) return <ErrorState message={errorMessage(resource.error)} action={<Button variant="secondary" onClick={resource.reload}>تلاش مجدد</Button>} />;
  if (!dataset) return null;
  if (!matches) return <FormMessage tone="warning">دادهٔ منبع تغییر کرده است. گزارش را به‌روزرسانی کنید.</FormMessage>;
  const limitations = dataset.limitations.filter((code) => limitationLabels[code]);
  return <div className="space-y-3">
    {limitations.map((code) => <FormMessage key={code} tone="warning">{limitationLabels[code]}</FormMessage>)}
    {dataset.status === 'empty' || dataset.status === 'incompatible' ? <EmptyState icon={<ChartBarIcon size={40} />} title={dataset.status === 'empty' ? 'دادهٔ قابل نمایش وجود ندارد' : 'تنظیمات نمودار با منبع سازگار نیست'} /> : widget.chart === 'metric' ? (
      <div className="grid gap-2 sm:grid-cols-2">{dataset.points.map((point, pointIndex) => <div key={pointIndex} className="min-w-0 rounded-panel bg-canvas p-3">
        <p className="wrap-anywhere text-sm text-muted">{dimensionLabel(point.label, widget.group_by)}</p>
        {dataset.measures.map(({ key, label }) => <div key={key} className="mt-1"><p className="text-xs text-muted">{label}</p><p className="text-2xl font-semibold tabular-nums wrap-anywhere">{point.values_irr[key] == null ? 'ناموجود' : formatJournalAmount(point.values_irr[key]!, dataset.basis.display_unit)} <span className="text-xs font-normal">{unitLabel[dataset.basis.display_unit]}</span></p></div>)}
        {onEvidence ? <Button variant="ghost" onClick={() => evidence(point)}>شواهد</Button> : null}
      </div>)}</div>
    ) : <ChartSurface key={`${dataset.source_version}:${widget.chart}`} title={`${widget.title}، ${unitLabel[dataset.basis.display_unit]}`} createModel={model} map={widget.chart === 'map'} tall={(widget.placement?.row_span ?? 1) > 1 || widget.chart === 'small-multiples' || widget.chart === 'timeline' || widget.chart === 'map'} onPoint={onEvidence ? selectPoint : undefined} />}
    {widget.chart === 'map' ? <p className="text-xs text-muted" dir="ltr">© <a href="https://www.openstreetmap.org/copyright" className="underline" target="_blank" rel="noreferrer">OpenStreetMap contributors</a> · <a href="https://www.geoboundaries.org/" className="underline" target="_blank" rel="noreferrer">geoBoundaries</a> (2017, <a href="/maps/iran-provinces.LICENSE.txt" className="underline">ODbL</a>)</p> : null}
    {dataset.points.length ? <>
      <Button variant="secondary" aria-expanded={details} onClick={() => setDetails((value) => !value)}>{details ? 'بستن داده‌های نمودار' : 'داده‌های دقیق نمودار'}</Button>
      {details ? <Table stickyFirstColumn caption={`داده‌های دقیق ${widget.title}`}><THead><tr><TH>شرح</TH>{widget.pivot_by ? <TH>محور دوم</TH> : null}<TH>تاریخ</TH>{widget.chart === 'map' ? <TH>استان</TH> : null}{dataset.measures.map(({ key, label }) => <TH key={key}>{label} ({unitLabel[dataset.basis.display_unit]})</TH>)}{onEvidence ? <TH className="w-px"><span className="sr-only">شواهد</span></TH> : null}</tr></THead><tbody>
        {dataset.points.map((point, index) => <TR key={index}><TD>{dimensionLabel(point.label, widget.group_by)}</TD>{widget.pivot_by ? <TD>{dimensionLabel(point.series, widget.pivot_by)}</TD> : null}<TD className="whitespace-nowrap">{point.document_date ? formatDate(point.document_date) : '—'}{point.interval_end_date ? ` تا ${formatDate(point.interval_end_date)}` : ''}</TD>{widget.chart === 'map' ? <TD>{point.geographic_region ? provinceLabel(point.geographic_region) : 'نامشخص'}</TD> : null}{dataset.measures.map(({ key }) => <TD key={key} className="whitespace-nowrap text-end">{point.values_irr[key] == null ? '—' : formatJournalAmount(point.values_irr[key]!, dataset.basis.display_unit)}</TD>)}{onEvidence ? <TD className="w-px whitespace-nowrap text-end"><RowActions label={`عملیات ${String(index + 1)}`} actions={[{ id: 'view', label: "مشاهده", onSelect: () => evidence(point) }]}/></TD> : null}</TR>)}
      </tbody></Table> : null}
    </> : null}
  </div>;
}

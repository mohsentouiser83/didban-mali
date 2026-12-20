import { ChartBarIcon } from '@phosphor-icons/react/dist/csr/ChartBar';

import { Button } from '@/components/ui/button';
import { FormMessage } from '@/components/ui/field';
import { Panel } from '@/components/ui/panel';
import { EmptyState } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { amountKeys, type StudioDefinition } from '@/lib/api/report-studio';
import type { StandardReport } from '@/lib/api/standard-reports';
import { formatDate, formatDateTime } from '@/lib/format';
import { gridColumns, widgetGridStyle } from '@/lib/report-widget-layout';
import { unitLabel } from '@/lib/journal-format';

import { StudioChart, type StudioChartCapture } from './report-studio-chart';
import type { StudioEvidenceSelection } from './report-studio-evidence';
import { StudioPivot, dimensionLabel } from './report-studio-pivot';
import { ReportTable } from './standard-report-panel';

export function StudioResult({ report, definition, capture, onEvidence }: { report: StandardReport; definition: StudioDefinition; capture?: StudioChartCapture; onEvidence?: (selection: StudioEvidenceSelection) => void }) {
  const { company, can } = useCompany();
  const journalPath = can('journals', 'view') ? `/companies/${company.company_id}/journals` : undefined;
  const columns = gridColumns(definition.widgets);
  return (
    <Panel className="min-w-0 space-y-4" aria-label="نتیجهٔ گزارش سفارشی">
      <div className="space-y-1">
        <h2 className="text-xl font-medium wrap-anywhere">{report.title}</h2>
        <p className="text-sm text-muted">{formatDate(report.basis.start_date)} تا {formatDate(report.basis.end_date)} · {unitLabel[report.basis.display_unit]}</p>
        <p className="text-xs text-muted">زمان تهیه {formatDateTime(report.basis.calculated_at)} · تولید‌شدهٔ سامانه</p>
      </div>
      {report.coverage.map(({ code, description }) => <FormMessage key={code} tone="warning">{description}</FormMessage>)}
      {definition.widgets.length ? (
        <div className="grid min-w-0 grid-cols-1 lg:[grid-template-columns:repeat(var(--studio-columns),minmax(0,1fr))]" style={{ '--studio-columns': columns } as React.CSSProperties}>{report.sections.map((section, index) => {
          const widget = definition.widgets[index];
          const columns = report.widget_sources?.[index]?.columns ?? report.columns;
          const indices = amountKeys.flatMap((key, index) => widget?.columns.includes(key) || widget?.formula?.output === key ? [index] : []);
          const placement = widgetGridStyle(widget, gridColumns(definition.widgets));
          return <section key={index} aria-label={section.label} className="min-w-0 p-1 lg:[grid-column:var(--widget-column)] lg:[grid-row:var(--widget-row)]" style={{ '--widget-column': placement.gridColumn, '--widget-row': placement.gridRow ?? 'auto' } as React.CSSProperties}>
            <div className={`h-full min-w-0 rounded-panel bg-canvas p-3 space-y-2 ${widget.placement?.row_span === 3 ? 'lg:min-h-[640px]' : widget.placement?.row_span === 2 ? 'lg:min-h-[480px]' : ''}`}>
            <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-base font-medium">{section.label}</h3>{onEvidence ? <Button variant="secondary" onClick={() => onEvidence({ widget: index })}>شواهد بخش</Button> : null}</div>
            {widget.chart !== 'table' ? <StudioChart companyId={company.company_id} definition={definition} report={report} index={index} capture={capture} onEvidence={onEvidence} /> : widget?.pivot_by && section.rows.length ? <StudioPivot section={section} columns={columns} amountIndices={indices} unit={report.basis.display_unit} groupBy={widget.group_by} pivotBy={widget.pivot_by} onEvidence={onEvidence ? (group, pivot) => onEvidence({ widget: index, group, pivot }) : undefined} /> : <ReportTable report={{ ...report, title: section.label, columns, sections: [{ ...section, rows: section.rows.map((row) => ({ ...row, label: dimensionLabel(row.label, widget?.group_by ?? null) })) }] }} journalPath={journalPath} amountIndices={indices} />}
          </div></section>;
        })}</div>
      ) : report.sections.some((section) => section.rows.length) ? <ReportTable report={report} journalPath={journalPath} /> : <EmptyState icon={<ChartBarIcon size={40} weight="duotone" />} title="داده‌ای برای این تنظیمات وجود ندارد" />}
      <dl className="space-y-1 text-xs text-muted">
        <div><dt>نسخهٔ سیاست</dt><dd><bdi>{report.policy_version}</bdi></dd></div>
        <div><dt>نسخهٔ منبع</dt><dd className="wrap-anywhere"><bdi>{report.source_version}</bdi></dd></div>
      </dl>
    </Panel>
  );
}

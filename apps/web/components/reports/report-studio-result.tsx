'use client';
import { detailIcon } from '@/components/ui/detail';
import { Button } from '@/components/ui/button';
import { FormMessage } from '@/components/ui/field';
import { Panel } from '@/components/ui/panel';
import { useCompany } from '@/components/workspace/company-access-provider';
import { amountKeys, type StudioDefinition } from '@/lib/api/report-studio';
import type { StandardReport } from '@/lib/api/standard-reports';
import { formatDate } from '@/lib/format';
import { gridColumns, widgetGridStyle } from '@/lib/report-widget-layout';
import { unitLabel } from '@/lib/journal-format';

import { StudioChart, type StudioChartCapture } from './report-studio-chart';
import type { StudioEvidenceSelection } from './report-studio-evidence';
import { StudioPivot, dimensionLabel } from './report-studio-pivot';
import { ReportTable } from './standard-report-panel';

type StudioOutput = {
  actions?: React.ReactNode; report: StandardReport; definition: StudioDefinition; capture?: StudioChartCapture;
  onEvidence?: (selection: StudioEvidenceSelection) => void;
};

export function StudioCoverage({ report }: { report: StandardReport }) {
  return report.coverage.filter(({ code }) => code !== 'check_status_at_calculation')
    .map(({ code, description }) => <FormMessage key={code} tone="warning">{description}</FormMessage>);
}

export function StudioBasis({ report }: { report: StandardReport }) {
  return <div className="space-y-2">
    <p className="text-sm text-muted">{formatDate(report.basis.start_date)} تا {formatDate(report.basis.end_date)} · {unitLabel[report.basis.display_unit]}</p>
    <StudioCoverage report={report} />
  </div>;
}

export function StudioSectionContent({ report, definition, index, actions, capture, onEvidence }: StudioOutput & { index: number }) {
  const { company, can } = useCompany();
  const journalPath = can('journals', 'view') ? `/companies/${company.company_id}/journals` : undefined;
  const widget = definition.widgets[index];
  const section = report.sections[index];
  const columns = report.widget_sources?.[index]?.columns ?? report.columns;
  const indices = amountKeys.flatMap((key, position) => widget.columns.includes(key) || widget.formula?.output === key ? [position] : []);
  if (widget.chart !== 'table') return <StudioChart companyId={company.company_id} definition={definition} report={report} index={index} capture={capture} onEvidence={onEvidence} />;
  if (widget.pivot_by && section.rows.length) return <StudioPivot actions={actions} section={section} columns={columns} amountIndices={indices}
    unit={report.basis.display_unit} groupBy={widget.group_by} pivotBy={widget.pivot_by}
    onEvidence={onEvidence ? (group, pivot) => onEvidence({ widget: index, group, pivot }) : undefined} />;
  const rows = section.rows.map(row => ({ ...row, label: dimensionLabel(row.label, widget.group_by) }));
  return <ReportTable actions={actions} report={{ ...report, title: section.label, columns, sections: [{ ...section, rows }] }}
    journalPath={journalPath} amountIndices={indices} />;
}

export function StudioResult({ report, definition, capture, onEvidence, actions, showTitle = true }: StudioOutput & { showTitle?: boolean }) {
  const { company, can } = useCompany();
  const journalPath = can('journals', 'view') ? `/companies/${company.company_id}/journals` : undefined;
  const columnsCount = gridColumns(definition.widgets);
  return (
    <Panel className="min-w-0 space-y-4" aria-label="نتیجهٔ گزارش سفارشی">
      {showTitle && <h2 className="text-xl font-medium wrap-anywhere">{report.title}</h2>}
      <StudioBasis report={report} />
      {definition.widgets.length ? (
        <div className="grid min-w-0 grid-cols-1 lg:[grid-template-columns:repeat(var(--studio-columns),minmax(0,1fr))]" style={{ '--studio-columns': columnsCount } as React.CSSProperties}>{report.sections.map((section, index) => {
          const widget = definition.widgets[index];
          const placement = widgetGridStyle(widget, columnsCount);
          return <section key={index} aria-label={section.label} className="min-w-0 p-1 lg:[grid-column:var(--widget-column)] lg:[grid-row:var(--widget-row)]" style={{ '--widget-column': placement.gridColumn, '--widget-row': placement.gridRow ?? 'auto' } as React.CSSProperties}>
            <div className={`h-full min-w-0 rounded-panel border border-border bg-surface p-3 space-y-2 motion-surface ${widget.placement?.row_span === 3 ? 'lg:min-h-[640px]' : widget.placement?.row_span === 2 ? 'lg:min-h-[480px]' : ''}`}>
            <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-base font-medium">{section.label}</h3>{onEvidence ? <Button icon={detailIcon('evidence')} variant="soft" onClick={() => onEvidence({ widget: index })}>شواهد بخش</Button> : null}</div>
            <StudioSectionContent report={report} definition={definition} capture={capture} onEvidence={onEvidence} actions={actions} index={index} />
          </div></section>;
        })}</div>
      ) : <ReportTable report={report} journalPath={journalPath} actions={actions} />}
    </Panel>
  );
}

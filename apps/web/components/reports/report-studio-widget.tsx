import { Button } from '@/components/ui/button';
import { TextField } from '@/components/ui/field';
import { CheckboxField, SelectField } from '@/components/ui/selection';
import { ErrorState } from '@/components/ui/states';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { amountKeys, studioPeriodQuery, type StudioAmount, type StudioDefinition, type StudioDimension, type StudioFormula, type StudioWidget } from '@/lib/api/report-studio';
import { chartLabel, chartMeasures, exactMeasureCharts, singleMeasureCharts, pairedCharts, provinceOptions, timeCharts, widgetOptions, type WidgetChart } from '@/lib/report-widget-catalog';
import { standardReportsApi } from '@/lib/api/standard-reports';

const amountLabels: Record<StudioAmount, string> = { opening_irr: 'ابتدای بازه', change_irr: 'تغییر در بازه', closing_irr: 'پایان بازه' };
const dimensions: Record<StudioDimension, string> = { label: 'شرح', reference: 'مرجع', document_date: 'تاریخ', status: 'وضعیت', branch_id: 'شعبه', account_id: 'حساب' };
const dimensionOptions = Object.entries(dimensions).map(([value, label]) => ({ value, label }));
const amountOptions = Object.entries(amountLabels).map(([value, label]) => ({ value, label }));

export function StudioWidgetFields({ companyId, definition, widget, index, titleError, sources, branches, onChange, onRemove, onMove }: {
  companyId: string; definition: StudioDefinition; widget: StudioWidget; index: number;
  titleError?: string; sources: { value: string; label: string }[]; branches: { value: string; label: string }[];
  onChange: (widget: StudioWidget) => void; onRemove: () => void; onMove: (direction: -1 | 1) => void;
}) {
  const query = studioPeriodQuery(definition.period);
  const source = widget.source || definition.source;
  const catalog = useResource(query ? `studio-source:${companyId}:${source}:${query}` : null,
    (signal) => standardReportsApi.read(companyId, source, query!, signal));
  const sections = catalog.data?.sections ?? [];
  const labels = catalog.data?.columns ?? Object.values(amountLabels);
  const prefix = `studio-widget-${index}`;
  const patch = (change: Partial<StudioWidget>) => onChange({ ...widget, ...change });
  const formula = widget.formula;
  const exactCount = singleMeasureCharts.has(widget.chart) ? 1 : exactMeasureCharts[widget.chart];
  const selectedMeasures = amountKeys.map((value, index) => ({ value, label: labels[index] }));
  const statusOptions = [...new Set(sections[widget.section]?.rows.flatMap((row) => row.status ? [row.status] : []) ?? [])];
  const selectedBranches = definition.period.branch_id ? branches.filter((branch) => branch.value === definition.period.branch_id) : branches;

  function selectChart(chart: WidgetChart) {
    const count = singleMeasureCharts.has(chart) ? 1 : exactMeasureCharts[chart];
    const available = sections[widget.section]?.rows ?? [];
    const preferred = widget.columns.length === 1 ? widget.columns[0] : widget.columns.find((key) => available.some((row) => row[key] != null)) ?? widget.columns[0];
    const columns = count === 1 && preferred ? [preferred] : count ? widget.columns.slice(0, count) : [...widget.columns];
    const minimum = count ?? chartMeasures[chart] ?? (chart === 'radar' ? 3 : 1);
    for (const key of amountKeys) if (columns.length < minimum && !columns.includes(key)) columns.push(key);
    const group = chart === 'map' ? 'branch_id' : chart === 'timeline' ? null : timeCharts.has(chart) && !widget.group_by ? 'document_date' : pairedCharts.has(chart) && !widget.group_by ? 'label' : widget.group_by;
    const pivot = chart === 'map' || chart === 'timeline' ? null : pairedCharts.has(chart) && (!widget.pivot_by || widget.pivot_by === group) ? (group === 'label' ? 'reference' : 'label') : widget.pivot_by;
    patch({ chart, title: widget.title === chartLabel(widget.chart) ? chartLabel(chart) : widget.title, columns, group_by: group, pivot_by: pivot, branch_regions: chart === 'map' ? widget.branch_regions : {} });
  }

  function selectMeasure(index: number, value: StudioAmount) {
    const columns = [...widget.columns];
    const previous = columns[index];
    const existing = columns.indexOf(value);
    columns[index] = value;
    if (existing >= 0 && existing !== index) columns[existing] = previous;
    patch({ columns });
  }
  function patchFormula(change: Partial<StudioFormula>) {
    if (formula) {
      const next = { ...formula, ...change };
      patch({ formula: next, columns: widget.columns.includes(next.output) || exactCount ? widget.columns : [...widget.columns, next.output] });
    }
  }

  return (
    <section className="grid gap-3 rounded-panel bg-canvas p-3" aria-label={`تنظیمات ${widget.title}`}>
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" disabled={index === 0} onClick={() => onMove(-1)}>بالا</Button>
        <Button variant="secondary" disabled={index === definition.widgets.length - 1} onClick={() => onMove(1)}>پایین</Button>
        <Button variant="destructive" onClick={onRemove}>حذف بخش</Button>
      </div>
      <SelectField id={`${prefix}-chart`} label="نوع ویجت" value={widget.chart} options={widget.chart === 'grouped-bar' ? [...widgetOptions, { value: 'grouped-bar', label: chartLabel('grouped-bar') }] : widgetOptions} onChange={(event) => selectChart(event.target.value as WidgetChart)} />
      <TextField id={`${prefix}-title`} label="عنوان بخش" error={titleError} value={widget.title} required maxLength={120} onChange={(event) => patch({ title: event.target.value })} />
      <SelectField id={`${prefix}-source`} label="منبع بخش" value={widget.source ?? ''}
        options={[{ value: '', label: 'منبع اصلی گزارش' }, ...sources]} onChange={(event) => patch({ source: event.target.value || null, section: 0, status: null })} />
      {catalog.error ? <ErrorState message={errorMessage(catalog.error)} action={<Button variant="secondary" onClick={catalog.reload}>تلاش مجدد</Button>} /> : null}
      <SelectField id={`${prefix}-section`} label="دادهٔ بخش" value={String(widget.section)} disabled={!sections.length || catalog.loading}
        options={sections.map((section, sectionIndex) => ({ value: String(sectionIndex), label: section.label }))}
        onChange={(event) => patch({ section: Number(event.target.value), status: null })} />
      {exactCount ? <fieldset className="grid gap-2"><legend className="text-sm font-medium">مقادیر نمودار</legend>{Array.from({ length: exactCount }, (_, index) => <SelectField key={index} id={`${prefix}-measure-${index}`} label={exactCount === 1 ? 'مقدار' : index === 0 ? 'مقدار اول' : index === 1 ? 'مقدار دوم' : 'مقدار سوم'} value={widget.columns[index] ?? amountKeys[index]} options={selectedMeasures} onChange={(event) => selectMeasure(index, event.target.value as StudioAmount)} />)}</fieldset> : <fieldset className="grid gap-1"><legend className="text-sm font-medium">ستون‌ها</legend>
        {amountKeys.map((key, amountIndex) => <CheckboxField key={key} id={`${prefix}-${key}`} label={labels[amountIndex]} checked={widget.columns.includes(key)}
          disabled={widget.columns.length <= (chartMeasures[widget.chart] ?? (widget.chart === 'radar' ? 3 : 1)) && widget.columns.includes(key)} onChange={(event) => patch({ columns: event.target.checked ? [...widget.columns, key] : widget.columns.filter((column) => column !== key) })} />)}
      </fieldset>}
      {widget.chart !== 'map' && widget.chart !== 'timeline' ? <SelectField id={`${prefix}-group`} label="گروه‌بندی" value={widget.group_by ?? ''}
        options={[{ value: '', label: 'بدون گروه‌بندی' }, ...dimensionOptions]}
        onChange={(event) => patch({ group_by: event.target.value as StudioDimension || null, pivot_by: null })} /> : null}
      {widget.group_by && widget.chart !== 'map' && widget.chart !== 'timeline' ? <SelectField id={`${prefix}-pivot`} label="محور دوم (Pivot)" value={widget.pivot_by ?? ''}
        options={[{ value: '', label: 'بدون محور دوم' }, ...dimensionOptions.filter((option) => option.value !== widget.group_by)]}
        onChange={(event) => patch({ pivot_by: event.target.value as StudioDimension || null })} /> : null}
      {statusOptions.length || widget.status ? <SelectField id={`${prefix}-status`} label="وضعیت" value={widget.status ?? ''}
        options={[{ value: '', label: 'همهٔ وضعیت‌ها' }, ...[...new Set([...statusOptions, ...(widget.status ? [widget.status] : [])])].map((value) => ({ value, label: value }))]}
        onChange={(event) => patch({ status: event.target.value || null })} /> : null}
      {selectedBranches.length > 1 ? <fieldset className="grid gap-1"><legend className="text-sm font-medium">محدود کردن به شعبه‌ها</legend>
        <CheckboxField id={`${prefix}-all-branches`} label="همهٔ شعبه‌های مجاز" checked={!widget.branch_ids.length} onChange={() => patch({ branch_ids: [] })} />
        {selectedBranches.map((branch) => <CheckboxField key={branch.value} id={`${prefix}-branch-${branch.value}`} label={branch.label} checked={widget.branch_ids.includes(branch.value)}
          onChange={(event) => patch({ branch_ids: event.target.checked ? [...widget.branch_ids, branch.value] : widget.branch_ids.filter((id) => id !== branch.value) })} />)}
      </fieldset> : null}
      {widget.chart === 'map' ? <div className="space-y-2"><p className="text-sm font-medium">استان شعبه‌ها</p>{selectedBranches.map((branch) => <SelectField key={branch.value} id={`${prefix}-region-${branch.value}`} label={branch.label} value={widget.branch_regions?.[branch.value] ?? ''}
        options={[{ value: '', label: 'نامشخص' }, ...provinceOptions]} onChange={(event) => { const regions = { ...widget.branch_regions }; if (event.target.value) regions[branch.value] = event.target.value; else delete regions[branch.value]; patch({ branch_regions: regions }); }} />)}</div> : null}
      <CheckboxField id={`${prefix}-formula`} label="فرمول محاسباتی" checked={Boolean(formula)} onChange={(event) => patch({ formula: event.target.checked ? { left: 'opening_irr', right: 'change_irr', operation: 'add', output: 'closing_irr' } : null, columns: event.target.checked && !exactCount && !widget.columns.includes('closing_irr') ? [...widget.columns, 'closing_irr'] : widget.columns })} />
      {formula ? <div className="grid gap-2 sm:grid-cols-2">
        <SelectField id={`${prefix}-left`} label="مقدار اول" value={formula.left} options={amountOptions} onChange={(event) => patchFormula({ left: event.target.value as StudioAmount })} />
        <SelectField id={`${prefix}-operation`} label="عملگر" value={formula.operation} options={[{ value: 'add', label: 'جمع' }, { value: 'subtract', label: 'تفریق' }]} onChange={(event) => patchFormula({ operation: event.target.value as StudioFormula['operation'] })} />
        <SelectField id={`${prefix}-right`} label="مقدار دوم" value={formula.right} options={amountOptions} onChange={(event) => patchFormula({ right: event.target.value as StudioAmount })} />
        <SelectField id={`${prefix}-output`} label="ستون نتیجه" value={formula.output} options={amountOptions} onChange={(event) => patchFormula({ output: event.target.value as StudioAmount })} />
      </div> : null}
    </section>
  );
}

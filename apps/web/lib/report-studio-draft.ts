import { amountKeys, type StudioDefinition, type StudioWidget } from '@/lib/api/report-studio';
import { toPersianDigits } from '@/lib/format';

export function newSection(number: number): StudioWidget {
  return {
    title: `بخش گزارش ${toPersianDigits(String(number))}`, source: null, chart: 'table', section: 0,
    columns: [...amountKeys], branch_ids: [], status: null, group_by: null, pivot_by: null, formula: null,
  };
}

export function editableReport(initial: StudioDefinition): StudioDefinition {
  if (!initial.source && !initial.widgets.length) return { ...initial, widgets: [newSection(1)] };
  // Older definitions inherited their source. Resolve it once, before a section can move.
  return {
    ...initial,
    widgets: initial.widgets.map(widget => ({ ...widget, source: widget.source ?? initial.source })),
  };
}

export function sectionReport(definition: StudioDefinition, widget: StudioWidget): StudioDefinition {
  return {
    ...definition, title: widget.title, source: widget.source!,
    widgets: [{ ...widget, placement: null }],
  };
}

export function reportDefinition(definition: StudioDefinition): StudioDefinition {
  // The API uses the first source for the report basis. Each section carries its own source.
  return { ...definition, source: definition.widgets[0]?.source ?? definition.source };
}

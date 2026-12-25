import { useCallback, useEffect, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { errorMessage } from '@/lib/api/messages';
import { studioApi, studioPeriodQuery, type StudioDefinition, type StudioSaved } from '@/lib/api/report-studio';
import { editableReport, newSection, nextWidgetId, reportDefinition, sectionPreview, type DraftWidget, type ReportDraft } from '@/lib/report-studio-draft';
import { packWidgets } from '@/lib/report-widget-layout';
import { toPersianDigits } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';

import { StudioLayout } from './report-studio-layout';
import { StudioBasis, StudioResult, StudioSectionContent, StudioVersions } from './report-studio-result';
import { StudioWidgetFields } from './report-studio-widget';

type PreviewInput = ReturnType<typeof sectionPreview>;

function SectionPreview({ companyId, input, editorId, onReady }: {
  companyId: string; input: PreviewInput; editorId: number;
  onReady: (editorId: number, key: string | null) => void;
}) {
  const { key, definition } = input;
  const [settledKey, setSettledKey] = useState<string | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => setSettledKey(key), 300);
    return () => clearTimeout(timer);
  }, [key]);
  const preview = useResource(key === settledKey ? key : null, signal => studioApi.preview(companyId, definition, signal));
  const ready = Boolean(preview.data && !preview.loading && !preview.error);
  useEffect(() => {
    if (!ready) return;
    onReady(editorId, key);
    return () => onReady(editorId, null);
  }, [editorId, key, onReady, ready]);

  if (preview.error) return <ErrorState message={errorMessage(preview.error)}
    action={<Button variant="secondary" onClick={preview.reload}>تلاش دوباره</Button>} />;
  if (!preview.data || preview.loading) return <SkeletonRows rows={3} />;
  if (!definition.widgets.length) return <StudioResult report={preview.data} definition={definition} />;
  return <div className="space-y-3">
    <StudioBasis report={preview.data} />
    <StudioSectionContent report={preview.data} definition={definition} index={0} />
    <StudioVersions report={preview.data} />
  </div>;
}

export function StudioEditor({ initial, saved, sources, branches, onSaved, onCancel }: {
  initial: StudioDefinition; saved?: StudioSaved; sources: { value: string; label: string }[]; branches: { value: string; label: string }[];
  onSaved: (saved: StudioSaved) => void; onCancel: () => void;
}) {
  const { company } = useCompany();
  const { data: periods } = useCompanyPeriod();
  const id = company.company_id;
  const [definition, setDefinition] = useState(() => editableReport(initial));
  const [requestKey] = useState(() => crypto.randomUUID());
  const [from, setFrom] = useState(initial.period.start_date ? journalDateInput(initial.period.start_date) : '');
  const [to, setTo] = useState(initial.period.end_date ? journalDateInput(initial.period.end_date) : '');
  const [previousLayout, setPreviousLayout] = useState<{ widgets: DraftWidget[]; active: number }>();
  const [activeWidget, setActiveWidget] = useState(0);
  const form = useFormSubmit('studio');
  const customRange = !definition.period.fiscal_year;
  const current = { ...definition, period: customRange ? { ...definition.period, start_date: journalDateToIso(from) || null, end_date: journalDateToIso(to) || null } : definition.period };
  const effective = reportDefinition(current);
  const validWidget = (widget: StudioDefinition['widgets'][number]) =>
    widget.title.trim() && sources.some(source => source.value === widget.source);
  const { start_date: start, end_date: end } = effective.period;
  const validPeriod = !customRange || Boolean(start && end && start <= end);
  const [reviewed, setReviewed] = useState(() => new Map<number, string>());
  const onReady = useCallback((editorId: number, key: string | null) => {
    setReviewed(previous => {
      const next = new Map(previous);
      if (key) next.set(editorId, key);
      else next.delete(editorId);
      return next;
    });
  }, []);
  const ready = Boolean(effective.title.trim() && studioPeriodQuery(effective.period) && validPeriod);
  const inputs = effective.widgets.map(widget => ready && validWidget(widget)
    ? sectionPreview(id, effective, widget) : null);
  const legacy = ready && !effective.widgets.length && effective.source ? sectionPreview(id, effective) : null;
  const canSave = legacy ? reviewed.get(0) === legacy.key : inputs.length > 0 && inputs.every((input, index) =>
    input && reviewed.get(definition.widgets[index].editorId) === input.key);
  const [draft, setDraft] = useState<{ index: number; widget: DraftWidget }>();
  const sectionForm = useFormSubmit('studio-widget');

  function openSection(index: number) {
    sectionForm.clearErrors();
    setDraft({ index, widget: definition.widgets[index] ?? newSection(index + 1, nextWidgetId(definition.widgets)) });
  }
  function applySection() {
    if (!draft) return;
    const { index, widget } = draft;
    if (!widget.title.trim()) {
      sectionForm.reject({ title: 'عنوان بخش را وارد کنید.' });
      return;
    }
    if (!sources.some(item => item.value === widget.source)) {
      sectionForm.reject({ source: 'منبع داده را انتخاب کنید.' });
      return;
    }
    const widgets = [...definition.widgets];
    widgets[index] = widget;
    // Editing a section keeps the other sections' placements and identities intact.
    const needsPlacement = index === definition.widgets.length && definition.widgets.some(item => item.placement);
    patch({ source: '', widgets: needsPlacement ? packWidgets(widgets) : widgets });
    setActiveWidget(index);
    setDraft(undefined);
  }
  const patch = (change: Partial<ReportDraft>) => {
    if (form.fieldErrors.title && change.title?.trim()) form.clearErrors();
    if (change.widgets) setPreviousLayout(undefined);
    setDefinition((current) => ({ ...current, ...change }));
  };
  function applyLayout(widgets: DraftWidget[], active: number) {
    setPreviousLayout({ widgets: definition.widgets, active: activeWidget });
    setDefinition((current) => ({ ...current, widgets }));
    setActiveWidget(active);
  }
  function undoLayout() {
    if (!previousLayout) return;
    setDefinition((current) => ({ ...current, widgets: previousLayout.widgets }));
    setActiveWidget(previousLayout.active);
    setPreviousLayout(undefined);
  }

  function removeWidget(index: number) {
    const remaining = definition.widgets.filter((_, position) => position !== index);
    const active = activeWidget === index ? Math.max(0, index - 1) : activeWidget - Number(index < activeWidget);
    applyLayout(remaining.some(item => item.placement) ? packWidgets(remaining) : remaining, active);
    requestAnimationFrame(() => document.getElementById('studio-add-section')?.focus());
  }
  function setPeriod(year: string) {
    form.clearErrors();
    patch({ period: { fiscal_year: year ? Number(year) : null, branch_id: definition.period.branch_id } });
  }
  function setBranch(branch: string) {
    patch({ period: { ...definition.period, branch_id: branch || null }, widgets: definition.widgets.map((item) => ({ ...item, branch_ids: branch ? item.branch_ids.filter((id) => id === branch) : item.branch_ids, branch_regions: branch ? Object.fromEntries(Object.entries(item.branch_regions ?? {}).filter(([id]) => id === branch)) : item.branch_regions })) });
  }
  function validatePeriod() {
    if (customRange && !start) { form.reject({ from: 'تاریخ شروع معتبر وارد کنید.' }); return false; }
    if (!validPeriod) { form.reject({ to: 'تاریخ پایان معتبر وارد کنید.' }); return false; }
    return true;
  }
  function validate() {
    if (!definition.title.trim()) { form.reject({ title: 'عنوان گزارش را وارد کنید.' }); return false; }
    if (!validatePeriod()) return false;
    if (!definition.widgets.length && !definition.source) {
      openSection(0);
      return false;
    }
    const invalid = definition.widgets.findIndex(widget => !validWidget(widget));
    if (invalid >= 0) {
      openSection(invalid);
      return false;
    }
    return true;
  }
  async function save() {
    if (!canSave || !validate()) return;
    const result = await form.submit(() => saved ? studioApi.revise(id, saved, effective) : studioApi.create(id, requestKey, effective));
    if (result) onSaved(result);
  }

  return (
    <div className="grid min-w-0 gap-4">
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" disabled={form.busy} onClick={onCancel}>انصراف</Button>
        <Button busy={form.busy} disabled={form.busy || !canSave} onClick={save}>{saved ? 'ذخیرهٔ نسخهٔ جدید' : 'ذخیرهٔ گزارش'}</Button>
      </div>
      <FormMessage>{form.formError}</FormMessage>
      <Panel className="min-w-0 space-y-3" aria-label="تنظیمات گزارش سفارشی">
        <h2 className="text-base font-medium">تنظیمات گزارش</h2>
        <fieldset disabled={form.busy} className="grid min-w-0 gap-3 sm:grid-cols-2">
          <TextField id="studio-title" label="عنوان گزارش" required maxLength={120} value={definition.title} error={form.fieldErrors.title} onChange={(event) => patch({ title: event.target.value })} />
          <SelectField id="studio-period" label="بازهٔ پیش‌فرض گزارش" value={String(definition.period.fiscal_year ?? '')}
            options={[{ value: '', label: 'بازهٔ دلخواه' }, ...(periods?.periods ?? []).map(({ fiscal_year }) => ({ value: String(fiscal_year), label: toPersianDigits(String(fiscal_year)) }))]}
            onChange={(event) => setPeriod(event.target.value)} />
          {customRange ? <div className="grid gap-3 sm:col-span-2 sm:grid-cols-2">
            <TextField id="studio-from" label="از تاریخ (شمسی)" calendar ltr required value={from} error={form.fieldErrors.from} onChange={event => { form.clearErrors(); setFrom(event.target.value); }} placeholder="۱۴۰۵/۰۱/۰۱" />
            <TextField id="studio-to" label="تا تاریخ (شمسی)" calendar ltr required value={to} error={form.fieldErrors.to} onChange={event => { form.clearErrors(); setTo(event.target.value); }} placeholder="۱۴۰۵/۱۲/۲۹" />
          </div> : null}
          {branches.length ? <SelectField id="studio-branch" label="شعبه" value={definition.period.branch_id ?? ''} options={[{ value: '', label: 'همهٔ شعبه‌های مجاز' }, ...branches]} onChange={(event) => setBranch(event.target.value)} /> : null}
        </fieldset>
      </Panel>
      <StudioLayout widgets={definition.widgets} sources={sources} active={activeWidget} onSelect={setActiveWidget} onChange={applyLayout}
        canUndo={Boolean(previousLayout)} onUndo={undoLayout} onEdit={openSection} onRemove={removeWidget} disabled={form.busy}
        renderSection={index => inputs[index] && <SectionPreview companyId={id} input={inputs[index]} editorId={definition.widgets[index].editorId} onReady={onReady} />} />
      {legacy && <SectionPreview companyId={id} input={legacy} editorId={0} onReady={onReady} />}
      <Dialog open={Boolean(draft)} title={draft?.index === definition.widgets.length ? 'افزودن بخش' : 'ویرایش بخش گزارش'}
        placement="end" size="lg" onClose={() => setDraft(undefined)}
        returnFocusFallback={() => document.getElementById('studio-add-section')}
        footer={<>
          <Button variant="secondary" onClick={() => setDraft(undefined)}>انصراف</Button>
          <Button onClick={applySection}>{draft?.index === definition.widgets.length ? 'افزودن بخش' : 'اعمال تغییرات'}</Button>
        </>}>
        {draft && <StudioWidgetFields companyId={id} definition={effective} widget={draft.widget} index={draft.index}
          errors={sectionForm.fieldErrors} sources={sources} branches={branches} onChange={widget => {
            setDraft({ ...draft, widget: { ...widget, editorId: draft.widget.editorId } });
            sectionForm.clearErrors();
          }} />}
      </Dialog>
    </div>
  );
}

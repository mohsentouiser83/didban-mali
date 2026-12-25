import { EyeIcon } from '@phosphor-icons/react/dist/csr/Eye';
import { useRef, useState } from 'react';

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
import { studioApi, type StudioDefinition, type StudioSaved, type StudioWidget } from '@/lib/api/report-studio';
import type { StandardReport } from '@/lib/api/standard-reports';
import { editableReport, newSection, reportDefinition, sectionReport } from '@/lib/report-studio-draft';
import { packWidgets } from '@/lib/report-widget-layout';
import { toPersianDigits } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';

import { StudioLayout } from './report-studio-layout';
import { StudioBasis, StudioResult, StudioSectionContent, StudioVersions } from './report-studio-result';
import { StudioWidgetFields } from './report-studio-widget';

function SectionPreview({ companyId, definition }: { companyId: string; definition: StudioDefinition }) {
  const preview = useResource(`section-preview:${companyId}:${JSON.stringify(definition)}`,
    signal => studioApi.preview(companyId, definition, signal));
  if (preview.loading) return <SkeletonRows />;
  if (preview.error) return <ErrorState message={errorMessage(preview.error)}
    action={<Button variant="secondary" onClick={preview.reload}>تلاش دوباره</Button>} />;
  return preview.data ? <div className="space-y-3">
    <StudioBasis report={preview.data} />
    <StudioSectionContent report={preview.data} definition={definition} index={0} />
  </div> : null;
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
  const [previousLayout, setPreviousLayout] = useState<{ widgets: StudioWidget[]; active: number }>();
  const [activeWidget, setActiveWidget] = useState(0);
  const [action, setAction] = useState<'preview' | 'save'>();
  const [preview, setPreview] = useState<{ report: StandardReport; definition: StudioDefinition }>();
  const previewRef = useRef<HTMLDivElement>(null);
  const form = useFormSubmit('studio');
  const customRange = !definition.period.fiscal_year;
  const effective = reportDefinition({ ...definition, period: customRange ? { ...definition.period, start_date: journalDateToIso(from) || null, end_date: journalDateToIso(to) || null } : definition.period });
  const reviewed = preview && JSON.stringify(preview.definition) === JSON.stringify(effective);
  const [draft, setDraft] = useState<{ index: number; widget: StudioWidget }>();
  const [sectionPreviews, setSectionPreviews] = useState<Record<number, string>>({});
  const sectionForm = useFormSubmit('studio-widget');

  function openSection(index: number) {
    sectionForm.clearErrors();
    setDraft({ index, widget: definition.widgets[index] ?? newSection(index + 1) });
  }
  function applySection(withPreview: boolean) {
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
    patch({ widgets: widgets.some(item => item.placement) ? packWidgets(widgets) : widgets });
    setActiveWidget(index);
    setDraft(undefined);
    if (withPreview) previewSection(index, widget);
  }
  const patch = (change: Partial<StudioDefinition>) => {
    if (form.fieldErrors.title && change.title?.trim()) form.clearErrors();
    if (change.widgets) setPreviousLayout(undefined);
    setDefinition((current) => ({ ...current, ...change }));
  };
  function applyLayout(widgets: StudioWidget[], active: number) {
    setSectionPreviews({});
    setPreviousLayout({ widgets: definition.widgets, active: activeWidget });
    setDefinition((current) => ({ ...current, widgets }));
    setActiveWidget(active);
  }
  function undoLayout() {
    if (!previousLayout) return;
    setSectionPreviews({});
    setDefinition((current) => ({ ...current, widgets: previousLayout.widgets }));
    setActiveWidget(previousLayout.active);
    setPreviousLayout(undefined);
  }

  function removeWidget(index: number) {
    const remaining = definition.widgets.filter((_, position) => position !== index);
    applyLayout(remaining.some(item => item.placement) ? packWidgets(remaining) : remaining, Math.max(0, index - 1));
  }
  function setPeriod(year: string) {
    form.clearErrors();
    patch({ period: { fiscal_year: year ? Number(year) : null, branch_id: definition.period.branch_id } });
  }
  function setBranch(branch: string) {
    patch({ period: { ...definition.period, branch_id: branch || null }, widgets: definition.widgets.map((item) => ({ ...item, branch_ids: branch ? item.branch_ids.filter((id) => id === branch) : item.branch_ids, branch_regions: branch ? Object.fromEntries(Object.entries(item.branch_regions ?? {}).filter(([id]) => id === branch)) : item.branch_regions })) });
  }
  function validatePeriod() {
    if (customRange && !effective.period.start_date) { form.reject({ from: 'تاریخ شروع معتبر وارد کنید.' }); return false; }
    if (customRange && (!effective.period.end_date || effective.period.end_date < effective.period.start_date!)) { form.reject({ to: 'تاریخ پایان معتبر وارد کنید.' }); return false; }
    return true;
  }
  function validate() {
    if (!definition.title.trim()) { form.reject({ title: 'عنوان گزارش را وارد کنید.' }); return false; }
    if (!validatePeriod()) return false;
    const invalid = definition.widgets.findIndex(item => !item.title.trim() || !sources.some(source => source.value === item.source));
    if (invalid >= 0) {
      openSection(invalid);
      return false;
    }
    return true;
  }
  function previewSection(index: number, widget = definition.widgets[index]) {
    if (!validatePeriod()) return;
    const input = sectionReport(effective, widget);
    setSectionPreviews(current => ({ ...current, [index]: JSON.stringify(input) }));
  }
  function renderSection(index: number) {
    if (reviewed) return <StudioSectionContent report={preview.report} definition={preview.definition} index={index} />;
    const widget = definition.widgets[index];
    if (!widget.source || !sectionPreviews[index]) return null;
    const input = sectionReport(effective, widget);
    return sectionPreviews[index] === JSON.stringify(input) ? <SectionPreview companyId={id} definition={input} /> : null;
  }
  async function generate() {
    if (!validate()) return;
    setAction('preview');
    const result = await form.submit(() => studioApi.preview(id, effective));
    if (result) {
      setSectionPreviews({});
      setPreview({ report: result, definition: effective });
      requestAnimationFrame(() => { previewRef.current?.focus({ preventScroll: true }); previewRef.current?.scrollIntoView({ block: 'nearest', behavior: 'instant' }); });
    }
    setAction(undefined);
  }
  async function save() {
    if (!reviewed || !validate()) return;
    setAction('save');
    const result = await form.submit(() => saved ? studioApi.revise(id, saved, effective) : studioApi.create(id, requestKey, effective));
    setAction(undefined);
    if (result) onSaved(result);
  }

  return (
    <div className="grid min-w-0 gap-4">
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" disabled={form.busy} onClick={onCancel}>انصراف</Button>
        <Button variant="soft" busy={form.busy && action === 'preview'} disabled={form.busy} onClick={generate}>پیش‌نمایش گزارش</Button>
        <Button busy={form.busy && action === 'save'} disabled={!reviewed || form.busy} onClick={save}>{saved ? 'ذخیرهٔ نسخهٔ جدید' : 'ذخیرهٔ گزارش'}</Button>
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
          <SelectField id="studio-visibility" label="دسترسی" value={definition.visibility} options={[{ value: 'personal', label: 'شخصی' }, { value: 'shared', label: 'مشترک' }]}
            onChange={(event) => patch({ visibility: event.target.value as StudioDefinition['visibility'], default_for_profiles: [] })} />
        </fieldset>
      </Panel>
      <div ref={previewRef} tabIndex={-1} className="min-w-0 space-y-3 outline-none">
        {preview && !reviewed && <FormMessage tone="warning">تنظیمات تغییر کرده است. پیش‌نمایش را دوباره تهیه کنید.</FormMessage>}
        {reviewed && definition.widgets.length > 0 && <StudioBasis report={preview.report} />}
        <StudioLayout widgets={definition.widgets} sources={sources} active={activeWidget} onSelect={setActiveWidget} onChange={applyLayout}
          canUndo={Boolean(previousLayout)} onUndo={undoLayout} onEdit={openSection} onRemove={removeWidget}
          onPreview={previewSection} renderSection={renderSection} previewing={action === 'preview'} disabled={form.busy} />
        {reviewed && (definition.widgets.length ? <StudioVersions report={preview.report} /> :
          <StudioResult report={preview.report} definition={preview.definition} />)}
      </div>
      <Dialog open={Boolean(draft)} title={draft?.index === definition.widgets.length ? 'افزودن بخش' : 'ویرایش بخش گزارش'}
        placement="end" size="lg" onClose={() => setDraft(undefined)}
        returnFocusFallback={() => document.getElementById('studio-add-section')}
        footer={<>
          <Button variant="secondary" onClick={() => setDraft(undefined)}>انصراف</Button>
          <Button variant="soft" onClick={() => applySection(false)}>{draft?.index === definition.widgets.length ? 'افزودن بخش' : 'اعمال تغییرات'}</Button>
          <Button icon={<EyeIcon size={18} />} onClick={() => applySection(true)}>پیش‌نمایش بخش</Button>
        </>}>
        {draft && <StudioWidgetFields companyId={id} definition={effective} widget={draft.widget} index={draft.index}
          errors={sectionForm.fieldErrors} sources={sources} branches={branches} onChange={widget => {
            setDraft({ ...draft, widget });
            sectionForm.clearErrors();
          }} />}
      </Dialog>
    </div>
  );
}

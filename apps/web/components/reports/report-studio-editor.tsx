import { ChoiceField } from '@/components/ui/choice-field';
import { ChartBarIcon } from '@phosphor-icons/react/dist/csr/ChartBar';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { FormMessage, TextField } from '@/components/ui/field';
import { Panel } from '@/components/ui/panel';
import { TabContent } from '@/components/ui/section-tabs';
import { SelectField, ViewTabs } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { amountKeys, studioApi, type StudioDefinition, type StudioSaved, type StudioWidget } from '@/lib/api/report-studio';
import type { StandardReport } from '@/lib/api/standard-reports';
import { accessApi } from '@/lib/api/access';
import { errorMessage } from '@/lib/api/messages';
import { useResource } from '@/hooks/use-resource';
import { MultiSelectField } from '@/components/ui/multi-select';
import { packWidgets } from '@/lib/report-widget-layout';
import { toPersianDigits } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';

import { StudioLayout } from './report-studio-layout';
import { StudioResult } from './report-studio-result';
import { StudioWidgetFields } from './report-studio-widget';

const newWidget = (): StudioWidget => ({ title: 'جدول داده‌ها', chart: 'table', section: 0, columns: [...amountKeys], branch_ids: [], status: null, group_by: null, pivot_by: null, formula: null });

export function StudioEditor({ initial, saved, sources, branches, onSaved, onCancel }: {
  initial: StudioDefinition; saved?: StudioSaved; sources: { value: string; label: string }[]; branches: { value: string; label: string }[];
  onSaved: (saved: StudioSaved) => void; onCancel: () => void;
}) {
  const { company, can } = useCompany();
  const { data: periods } = useCompanyPeriod();
  const id = company.company_id;
  const profiles = useResource(can('members', 'edit') && can('members', 'view') ? `access-profiles:${id}` : null, signal => accessApi.listAccessProfiles(id, { signal }));
  const [definition, setDefinition] = useState(initial);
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
  const effective = { ...definition, period: customRange ? { ...definition.period, start_date: journalDateToIso(from) || null, end_date: journalDateToIso(to) || null } : definition.period };
  const reviewed = preview && JSON.stringify(preview.definition) === JSON.stringify(effective);
  const widget = definition.widgets[activeWidget];
  const patch = (change: Partial<StudioDefinition>) => {
    if (change.widgets) setPreviousLayout(undefined);
    setDefinition((current) => ({ ...current, ...change }));
  };
  function applyLayout(widgets: StudioWidget[], active: number) {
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

  function updateWidget(next: StudioWidget) {
    patch({ widgets: definition.widgets.map((item, index) => index === activeWidget ? next : item) });
  }
  function moveWidget(direction: -1 | 1) {
    const next = activeWidget + direction;
    if (next < 0 || next >= definition.widgets.length) return;
    const widgets = [...definition.widgets];
    [widgets[activeWidget], widgets[next]] = [widgets[next], widgets[activeWidget]];
    applyLayout(widgets.some((item) => item.placement) ? packWidgets(widgets) : widgets, next);
  }
  function removeWidget() {
    const remaining = definition.widgets.filter((_, index) => index !== activeWidget);
    patch({ widgets: remaining.some((item) => item.placement) ? packWidgets(remaining) : remaining });
    setActiveWidget(Math.max(0, activeWidget - 1));
  }
  function setPeriod(year: string) {
    patch({ period: { fiscal_year: year ? Number(year) : null, branch_id: definition.period.branch_id } });
  }
  function setBranch(branch: string) {
    patch({ period: { ...definition.period, branch_id: branch || null }, widgets: definition.widgets.map((item) => ({ ...item, branch_ids: branch ? item.branch_ids.filter((id) => id === branch) : item.branch_ids, branch_regions: branch ? Object.fromEntries(Object.entries(item.branch_regions ?? {}).filter(([id]) => id === branch)) : item.branch_regions })) });
  }
  function validate() {
    if (!definition.title.trim()) { form.reject({ title: 'عنوان گزارش را وارد کنید.' }); return false; }
    if (!definition.source) { form.reject({ source: 'منبع گزارش را انتخاب کنید.' }); return false; }
    if (customRange && !effective.period.start_date) { form.reject({ from: 'تاریخ شروع معتبر وارد کنید.' }); return false; }
    if (customRange && (!effective.period.end_date || effective.period.end_date < effective.period.start_date!)) { form.reject({ to: 'تاریخ پایان معتبر وارد کنید.' }); return false; }
    const invalidWidget = definition.widgets.findIndex((item) => !item.title.trim());
    if (invalidWidget >= 0) {
      setActiveWidget(invalidWidget);
      form.reject({ [`widget-${invalidWidget}-title`]: 'عنوان بخش را وارد کنید.' });
      return false;
    }
    return true;
  }
  async function generate() {
    if (!validate()) return;
    setAction('preview');
    const result = await form.submit(() => studioApi.preview(id, effective));
    if (result) {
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
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(300px,360px)_minmax(0,1fr)]">
      <Panel className="min-w-0 space-y-3" aria-label="تنظیمات گزارش سفارشی">
        <h2 className="text-base font-medium">تنظیمات گزارش</h2>
        <fieldset disabled={form.busy} className="grid min-w-0 gap-3">
          <TextField id="studio-title" label="عنوان گزارش" required maxLength={120} value={definition.title} error={form.fieldErrors.title} onChange={(event) => patch({ title: event.target.value })} />
          <SelectField id="studio-source" label="منبع اصلی" value={definition.source} error={form.fieldErrors.source} options={sources}
            onChange={(event) => patch({ source: event.target.value, widgets: definition.widgets.map((item) => item.source ? item : { ...item, section: 0, status: null }) })} />
          <SelectField id="studio-period" label="سال مالی" value={String(definition.period.fiscal_year ?? '')}
            options={[{ value: '', label: 'بازهٔ دلخواه' }, ...(periods?.periods ?? []).map(({ fiscal_year }) => ({ value: String(fiscal_year), label: toPersianDigits(String(fiscal_year)) }))]}
            onChange={(event) => setPeriod(event.target.value)} />
          {customRange ? <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-1">
            <TextField id="studio-from" label="از تاریخ (شمسی)" calendar ltr required value={from} error={form.fieldErrors.from} onChange={(event) => setFrom(event.target.value)} placeholder="۱۴۰۵/۰۱/۰۱" />
            <TextField id="studio-to" label="تا تاریخ (شمسی)" calendar ltr required value={to} error={form.fieldErrors.to} onChange={(event) => setTo(event.target.value)} placeholder="۱۴۰۵/۱۲/۲۹" />
          </div> : null}
          {branches.length ? <SelectField id="studio-branch" label="شعبه" value={definition.period.branch_id ?? ''} options={[{ value: '', label: 'همهٔ شعبه‌های مجاز' }, ...branches]} onChange={(event) => setBranch(event.target.value)} /> : null}
          <SelectField id="studio-visibility" label="دسترسی" value={definition.visibility} options={[{ value: 'personal', label: 'شخصی' }, { value: 'shared', label: 'مشترک' }]}
            onChange={(event) => patch({ visibility: event.target.value as StudioDefinition['visibility'], default_for_profiles: [] })} />
          <ChoiceField label="نوع نمایش" value={definition.presentation} options={[{value:"report",label:"گزارش"},{value:"dashboard",label:"داشبورد"}]} onChange={value=>patch({presentation:value,mode:"fixed",default_for_profiles:[]})}/>
          {definition.presentation === 'dashboard' ? <SelectField id="studio-mode" label="مبنای داشبورد" value={definition.mode} options={[{ value: 'fixed', label: 'ثابت' }, { value: 'live', label: 'به‌روز (زنده)' }]} onChange={(event) => patch({ mode: event.target.value as StudioDefinition['mode'] })} /> : null}
          {definition.presentation === 'dashboard' && definition.visibility === 'shared' && can('members', 'edit') && can('members', 'view') ? (
            profiles.data ? <MultiSelectField id="studio-default_for_profiles" label="داشبورد پیش‌فرض دسترسی‌ها"
              options={profiles.data.map(profile => ({ value: profile.id, label: profile.name }))}
              value={definition.default_for_profiles} disabled={form.busy} error={form.fieldErrors.default_for_profiles}
              onChange={value => patch({ default_for_profiles: value })} /> : profiles.loading ? <SkeletonRows rows={2} /> :
              <ErrorState message={errorMessage(profiles.error)} action={<Button variant="secondary" type="button" onClick={profiles.reload}>تلاش دوباره</Button>} />
          ) : null}
          <div className="flex items-center justify-between gap-2 border-t border-border pt-3">
            <h3 className="text-sm font-medium">بخش‌های گزارش</h3>
            <Button icon={<PlusIcon size={18} />} variant="secondary" disabled={definition.widgets.length >= 32} onClick={() => { patch({ widgets: [...definition.widgets, newWidget()] }); setActiveWidget(definition.widgets.length); }}>افزودن بخش</Button>
          </div>
          {definition.widgets.length ? <ViewTabs label="بخش انتخاب‌شده" value={String(activeWidget)} options={definition.widgets.map((item,index)=>({value:String(index),label:`${toPersianDigits(String(index+1))} · ${item.title||"بخش بدون عنوان"}`}))} onChange={value=>setActiveWidget(Number(value))}/> : null}
          {widget ? <TabContent value={String(activeWidget)}><StudioWidgetFields key={activeWidget} companyId={id} definition={effective} widget={widget} index={activeWidget} titleError={form.fieldErrors[`widget-${activeWidget}-title`]} sources={sources} branches={branches} onChange={updateWidget} onRemove={removeWidget} onMove={moveWidget} /></TabContent> : null}
        </fieldset>
        <FormMessage>{form.formError}</FormMessage>
        <div className="grid gap-2">
          <Button variant="soft" busy={form.busy && action === 'preview'} disabled={form.busy} onClick={generate}>پیش‌نمایش گزارش</Button>
          <Button busy={form.busy && action === 'save'} disabled={!reviewed || form.busy} onClick={save}>{saved ? 'ذخیرهٔ نسخهٔ جدید' : 'ذخیرهٔ گزارش'}</Button>
          <Button variant="secondary" disabled={form.busy} onClick={onCancel}>انصراف</Button>
        </div>
      </Panel>
      <div className="min-w-0 space-y-3 xl:sticky xl:top-20 xl:max-h-[calc(100dvh-6rem)] xl:overflow-y-auto xl:overscroll-contain">
        {definition.widgets.length > 0 ? <StudioLayout widgets={definition.widgets} active={activeWidget} onSelect={setActiveWidget} onChange={applyLayout} canUndo={Boolean(previousLayout)} onUndo={undoLayout} /> : null}
        {preview && !reviewed ? <FormMessage tone="warning">تنظیمات تغییر کرده است. پیش‌نمایش را دوباره تهیه کنید.</FormMessage> : null}
        <div ref={previewRef} tabIndex={-1} className="outline-none">{form.busy && !preview ? <Panel><SkeletonRows /></Panel> : preview ? <StudioResult report={preview.report} definition={preview.definition} /> : (
          <Panel><EmptyState icon={<ChartBarIcon size={40} weight="duotone" />} title="پیش‌نمایش گزارش" description="تنظیمات گزارش را انتخاب و پیش‌نمایش را تهیه کنید." /></Panel>
        )}</div>
      </div>
    </div>
  );
}

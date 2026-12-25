import { useState } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage } from '@/components/ui/field';
import { MultiSelectField } from '@/components/ui/multi-select';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { errorMessage } from '@/lib/api/messages';
import { studioApi, type StudioSaved } from '@/lib/api/report-studio';
import { toPersianDigits } from '@/lib/format';

export function ReportDashboardDialog({ saved, onClose, onSaved }: {
  saved: StudioSaved;
  onClose: () => void;
  onSaved: (result: StudioSaved) => void;
}) {
  const { company, can } = useCompany();
  const id = company.company_id;
  const { definition } = saved;
  const [mode, setMode] = useState(definition.mode);
  const [defaults, setDefaults] = useState(definition.default_for_profiles);
  const form = useFormSubmit('dashboard');
  const manageProfiles = definition.visibility === 'shared' && can('members', 'edit') && can('members', 'view');
  const profiles = useResource(manageProfiles ? `access-profiles:${id}` : null,
    signal => accessApi.listAccessProfiles(id, { signal }));
  const title = definition.presentation === 'dashboard' ? 'تنظیمات داشبورد' : 'تنظیم به‌عنوان داشبورد';

  async function submit() {
    const result = await form.submit(() => studioApi.setDashboard(id, saved, mode, defaults));
    if (result) onSaved(result);
  }

  return <Dialog open title={title} onClose={() => { if (!form.busy) onClose(); }}
    footer={<Button busy={form.busy} disabled={manageProfiles && !profiles.data} onClick={submit}>ذخیرهٔ داشبورد</Button>}>
    <div className="space-y-4">
      <p className="wrap-anywhere">{definition.title} · نسخهٔ {toPersianDigits(String(saved.version))}</p>
      <SelectField id="dashboard-mode" label="مبنای داشبورد" value={mode} disabled={form.busy}
        options={[{ value: 'fixed', label: 'ثابت' }, { value: 'live', label: 'زنده' }]}
        onChange={event => setMode(event.target.value as typeof mode)}
        hint={mode === 'fixed' ? 'داده‌های همین نسخه نمایش داده می‌شود.' : 'داده‌ها با هر بار مشاهده به‌روز می‌شوند.'} />
      {manageProfiles && (profiles.data ? <MultiSelectField id="dashboard-default_for_profiles"
        label="داشبورد پیش‌فرض دسترسی‌ها" options={profiles.data.map(profile => ({ value: profile.id, label: profile.name }))}
        value={defaults} disabled={form.busy} error={form.fieldErrors.default_for_profiles} onChange={setDefaults} />
        : profiles.loading ? <SkeletonRows rows={2} /> : <ErrorState message={errorMessage(profiles.error)}
          action={<Button variant="secondary" onClick={profiles.reload}>تلاش دوباره</Button>} />)}
      {defaults.length > 0 && <FormMessage tone="warning">داشبورد پس از تأیید نسخهٔ جدید به‌عنوان پیش‌فرض نمایش داده می‌شود.</FormMessage>}
      <FormMessage>{form.formError}</FormMessage>
    </div>
  </Dialog>;
}

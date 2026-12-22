'use client';

import { EyeIcon } from '@phosphor-icons/react/dist/csr/Eye';
import { IdentificationCardIcon } from '@phosphor-icons/react/dist/csr/IdentificationCard';
import { PencilSimpleIcon } from '@phosphor-icons/react/dist/csr/PencilSimple';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { ShieldCheckIcon } from '@phosphor-icons/react/dist/csr/ShieldCheck';
import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { Checkbox } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { ACTION_ORDER, actionLabel, moduleLabel, permissionLabel } from '@/lib/access-labels';
import { accessApi } from '@/lib/api/access';
import { errorMessage } from '@/lib/api/messages';
import type { AccessProfile, Catalog } from '@/lib/api/types';

export function AccessProfilesView() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const profiles = useResource(`access-profiles:${companyId}`, (signal) =>
    accessApi.listAccessProfiles(companyId, { signal }),
  );
  const catalog = useResource('access-profile-catalog', (signal) => accessApi.catalog({ signal }));
  const [editing, setEditing] = useState<AccessProfile | 'new' | null>(null);

  function onSaved(profile: AccessProfile) {
    profiles.setData([...(profiles.data ?? []).filter((item) => item.id !== profile.id), profile]);
    setEditing(null);
  }

  const add = can('members', 'create') ? (
    <Button icon={<PlusIcon size={18} />} disabled={editing !== null} onClick={() => setEditing('new')}>دسترسی جدید</Button>
  ) : null;

  return (
    <>
      <PageHeader icon={<ShieldCheckIcon size={24} weight="duotone" />} title="تعریف دسترسی‌ها"
        actions={add} />
      {editing && catalog.data ? (
        <ProfileForm
          key={editing === 'new' ? 'new' : editing.id}
          profile={editing === 'new' ? null : editing}
          catalog={catalog.data}
          readOnly={!can('members', editing === 'new' ? 'create' : 'edit')}
          onSaved={onSaved}
          onCancel={() => setEditing(null)}
        />
      ) : null}
      <Panel>
        {profiles.loading && profiles.data === undefined ? <SkeletonRows rows={4} />
          : profiles.data === undefined ? <ErrorState message={errorMessage(profiles.error)}
              action={<Button variant="secondary" onClick={profiles.reload}>تلاش دوباره</Button>} />
          : <Table stickyFirstColumn caption="دسترسی‌ها" searchScope="all" actions={can('members', 'export') ? <WorkbookExportLink companyId={companyId} kind="access-profiles" /> : null}
              emptyContent={<EmptyState title="دسترسی‌ای تعریف نشده است" icon={<ShieldCheckIcon size={32} />} action={add} />}>
              <THead><tr><TH>نام دسترسی</TH><TH>تعداد مجوزها</TH><TH className="w-px"><span className="sr-only">عملیات</span></TH></tr></THead>
              <tbody>
                {profiles.data.map((profile) => (
                  <TR key={profile.id}>
                    <TD className="font-medium">{profile.name}</TD>
                    <TD>{profile.permissions.length.toLocaleString('fa-IR')}</TD>
                    <TD className="text-end w-px whitespace-nowrap">
                      <RowActions label={`عملیات ${profile.name}`} actions={[
                        { id: 'open', label: can('members', 'edit') ? 'ویرایش' : 'مشاهده',
                          icon: can('members', 'edit') ? <PencilSimpleIcon size={16} /> : <EyeIcon size={16} />,
                          disabled: editing !== null || !catalog.data, onSelect: () => setEditing(profile) },
                      ]} />
                    </TD>
                  </TR>
                ))}
              </tbody>
            </Table>}
        {editing && !catalog.data && (
          catalog.loading ? <SkeletonRows rows={3} /> : <ErrorState message={errorMessage(catalog.error)}
            action={<Button onClick={catalog.reload} variant="secondary">تلاش دوباره</Button>} />
        )}
      </Panel>
    </>
  );
}

function ProfileForm({ profile, catalog, readOnly, onSaved, onCancel }: {
  profile: AccessProfile | null;
  catalog: Catalog;
  readOnly: boolean;
  onSaved: (profile: AccessProfile) => void;
  onCancel: () => void;
}) {
  const { company } = useCompany();
  const toast = useToast();
  const [name, setName] = useState(profile?.name ?? '');
  const [grants, setGrants] = useState(() => new Set(profile?.permissions.map(([module, action]) => `${module}.${action}`)));
  const { busy, fieldErrors, formError, reject, submit } = useFormSubmit('access-profile');
  const actions = [...new Set([...ACTION_ORDER, ...catalog.modules.flatMap((module) => module.actions)])]
    .filter((action) => catalog.modules.some((module) => module.actions.includes(action)));

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (readOnly) return;
    if (!name.trim()) return reject({ name: 'نام دسترسی را وارد کنید.' });
    const permissions: [string, string][] = catalog.modules.flatMap((module) =>
      module.actions.filter((action) => grants.has(`${module.module}.${action}`))
        .map((action): [string, string] => [module.module, action]),
    );
    const next = await submit(() => profile
      ? accessApi.updateAccessProfile(company.company_id, profile.id, { version: profile.version, name, permissions })
      : accessApi.createAccessProfile(company.company_id, { name, permissions }));
    if (next) {
      toast.success('دسترسی ذخیره شد.');
      onSaved(next);
    }
  }

  return (
    <Panel>
      <PanelTitle>{profile ? `${readOnly ? 'مشاهدهٔ' : 'ویرایش'} ${profile.name}` : 'تعریف دسترسی'}</PanelTitle>
      <form className="mt-4 flex flex-col gap-4" onSubmit={save}>
        <div className="max-w-md">
          <TextField id="access-profile-name" label="نام دسترسی" required maxLength={120}
            icon={<IdentificationCardIcon size={18} />} value={name} readOnly={busy || readOnly}
            error={fieldErrors.name} onChange={(event) => setName(event.target.value)} />
        </div>
        {profile && !readOnly ? <FormMessage tone="warning">تغییر مجوزهای این دسترسی بر دسترسی اعضای دارای آن اعمال می‌شود.</FormMessage> : null}
        <Table stickyFirstColumn interactive={false} caption="انتخاب مجوز هر موجودیت و عملیات">
          <THead><tr><TH>موجودیت</TH>{actions.map((action) => <TH key={action}>{actionLabel(action)}</TH>)}</tr></THead>
          <tbody>
            {catalog.modules.map(({ module, actions: supported }) => (
              <TR key={module}>
                <TD className="whitespace-nowrap font-medium">{moduleLabel(module)}</TD>
                {actions.map((action) => {
                  const key = `${module}.${action}`;
                  return <TD key={action}>
                    {supported.includes(action) ? <label className="flex min-h-11 min-w-11 cursor-pointer items-center justify-center">
                      <Checkbox aria-label={permissionLabel(module, action)} disabled={busy || readOnly} checked={grants.has(key)}
                        onChange={(event) => setGrants((previous) => {
                          const next = new Set(previous);
                          if (event.target.checked) next.add(key); else next.delete(key);
                          return next;
                        })} />
                    </label> : <span className="block text-center text-muted">—</span>}
                  </TD>;
                })}
              </TR>
            ))}
          </tbody>
        </Table>
        {formError ? <FormMessage tone="danger">{formError}</FormMessage> : null}
        <div className="flex flex-wrap gap-2">
          {!readOnly ? <Button type="submit" disabled={busy}>{busy ? 'در حال ذخیره…' : 'ذخیرهٔ دسترسی'}</Button> : null}
          <Button onClick={onCancel} type="button" disabled={busy} variant="secondary">{readOnly ? 'بستن' : 'انصراف'}</Button>
        </div>
      </form>
    </Panel>
  );
}

'use client';

import { EyeIcon } from '@solar-icons/react/linear/eye';
import { CardholderIcon as IdentificationCardIcon } from '@solar-icons/react/line-duotone/cardholder';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { ShieldCheckIcon } from '@solar-icons/react/bold-duotone/shield-check';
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
import { ACTION_ORDER, actionLabel, permissionLabel } from '@/lib/access-labels';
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
      <PageHeader icon={<ShieldCheckIcon size={24} />} title="تعریف دسترسی‌ها"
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
      {editing && !catalog.data && (
        catalog.loading ? <SkeletonRows rows={3} /> : <ErrorState message={errorMessage(catalog.error)}
          action={<><Button onClick={catalog.reload} variant="secondary">تلاش دوباره</Button>
            <Button onClick={() => setEditing(null)} variant="cancel">انصراف</Button></>} />
      )}
      {!editing && <Panel>
        {profiles.loading && profiles.data === undefined ? <SkeletonRows rows={4} />
          : profiles.data === undefined ? <ErrorState message={errorMessage(profiles.error)}
              action={<Button variant="secondary" onClick={profiles.reload}>تلاش دوباره</Button>} />
          : <Table stickyFirstColumn caption="دسترسی‌ها" searchScope="all" actions={can('members', 'export') ? <WorkbookExportLink companyId={companyId} kind="access-profiles" /> : null}
              emptyContent={<EmptyState title="دسترسی‌ای تعریف نشده است" icon={<ShieldCheckIcon size={32} />} />}>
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
                          onSelect: () => setEditing(profile) },
                      ]} />
                    </TD>
                  </TR>
                ))}
              </tbody>
            </Table>}
      </Panel>}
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
  const actions = ACTION_ORDER.filter((action) => action !== 'post');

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
        <Table tree fixedColumns stickyFirstColumn searchScope="all" caption="انتخاب مجوز هر موجودیت و عملیات">
          <THead><tr><TH>ماژول و موجودیت</TH>{actions.map((action) => (
            <TH key={action} className="text-center">{action === 'approve' ? 'تأیید و ثبت قطعی' : actionLabel(action)}</TH>
          ))}</tr></THead>
          <tbody>
            {catalog.modules.map(({ module, label, parent, actions: supported }) => (
              <TR key={module} hoverable={false} treeNode={{ id: module, parentId: parent, label }}>
                <TD className={parent ? 'min-w-44 sm:whitespace-nowrap' : 'min-w-44 font-bold sm:whitespace-nowrap'}>{label}</TD>
                {actions.map((action) => {
                  const operations = supported.filter((item) => item === action || (action === 'approve' && item === 'post'));
                  const keys = operations.map((item) => `${module}.${item}`);
                  const selected = keys.filter((key) => grants.has(key));
                  return <TD key={action} className="py-1 text-center" value={selected.length ? 'مجاز' : ''}>
                    {keys.length ? <label className="flex min-h-11 min-w-11 cursor-pointer items-center justify-center">
                      <Checkbox aria-label={permissionLabel(label, operations.map(actionLabel).join(' و '))}
                        disabled={busy || readOnly} checked={selected.length === keys.length}
                        indeterminate={selected.length > 0 && selected.length < keys.length}
                        onChange={(event) => setGrants((previous) => {
                          const next = new Set(previous);
                          for (const key of keys) {
                            if (event.target.checked) next.add(key); else next.delete(key);
                          }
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
          <Button onClick={onCancel} type="button" disabled={busy} variant={readOnly ? 'secondary' : 'cancel'}>{readOnly ? 'بستن' : 'انصراف'}</Button>
        </div>
      </form>
    </Panel>
  );
}

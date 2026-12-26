'use client';

import { TabContent } from '@/components/ui/section-tabs';

import { EyeIcon } from '@solar-icons/react/linear/eye';
import { LetterIcon as EnvelopeSimpleIcon } from '@solar-icons/react/line-duotone/letter';
import { ShieldCheckIcon } from '@solar-icons/react/bold-duotone/shield-check';
import { LockKeyholeIcon as LockKeyIcon } from '@solar-icons/react/line-duotone/lock-keyhole';
import { UserRoundedIcon as UserIcon } from '@solar-icons/react/line-duotone/user-rounded';
import { UserPlusRoundedIcon as UserPlusIcon } from '@solar-icons/react/line-duotone/user-plus-rounded';
import { UsersGroupRoundedIcon as UsersThreeIcon } from '@solar-icons/react/bold-duotone/users-group-rounded';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useState, type FormEvent } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { ViewTabs } from '@/components/ui/selection';
import { MultiSelectField } from '@/components/ui/multi-select';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { branchScopeLabels } from '@/lib/access-labels';
import { accessApi } from '@/lib/api/access';
import { errorMessage } from '@/lib/api/messages';
import type { BranchScope } from '@/lib/api/types';

import { BranchScopeFields } from './branch-scope-fields';

export function MembersView() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const memberHref = (id: string) => `/companies/${companyId}/settings/members/${id}`;
  const members = useResource(`members:${companyId}`, (signal) => accessApi.listMembers(companyId, { signal }));
  const [adding, setAdding] = useState(false);
  const canAdd = can('members', 'create');

  const addButton = canAdd ? (
    <Button icon={<UserPlusIcon size={18} aria-hidden />} onClick={() => setAdding(true)}>
      افزودن کاربر
    </Button>
  ) : null;

  return (
    <>
      <PageHeader
        icon={<UsersThreeIcon size={24} />}
        title="تعریف کاربران"
        description="دسترسی‌ها و دامنهٔ شعبه کاربران شرکت"
        actions={addButton}
      />
      <TableToolbarScope><Panel aria-label="اعضای شرکت" className="flex flex-col gap-4">
        {can('members', 'export') ? (
          <TableExchange><WorkbookExportLink companyId={companyId} kind="members" /></TableExchange>
        ) : null}
        {members.data === undefined && members.loading ? (
          <SkeletonRows rows={4} />
        ) : members.data === undefined ? (
          <ErrorState
            message={errorMessage(members.error)}
            action={
              <Button variant="secondary" onClick={members.reload}>
                تلاش دوباره
              </Button>
            }
          />
        ) : <Table stickyFirstColumn searchScope="all" caption="کاربران شرکت با دسترسی‌ها، دامنهٔ شعبه و وضعیت" emptyContent={<EmptyState
            icon={<UsersThreeIcon size={40} />}
            title="هنوز عضوی ندارد"
            description="کاربر جدید تعریف کنید یا کاربر موجود را به شرکت اضافه کنید."
          />}>
            <THead>
              <tr>
                <TH>عضو</TH>
                <TH>دسترسی‌ها</TH>
                <TH>دامنهٔ شعبه</TH>
                <TH>وضعیت</TH>
                <TH className="w-px">
                  <span className="sr-only">عملیات</span>
                </TH>
              </tr>
            </THead>
            <tbody>
              {!(members.data.length === 0) ? members.data.map((member) => (
                <TR key={member.membership_id} detail={memberHref(member.membership_id)} className="hover:bg-field">
                  <TD>
                    <span className="block font-medium">{member.display_name}</span>
                    <span dir="ltr" className="block text-xs text-muted">
                      {member.email}
                    </span>
                  </TD>
                  <TD>
                    {member.profile_names.length ? member.profile_names.join('، ') : '—'}
                  </TD>
                  <TD className="whitespace-nowrap">{branchScopeLabels[member.branch_scope]}</TD>
                  <TD>
                    {member.is_active ? <Badge tone="success">فعال</Badge> : <Badge>غیرفعال</Badge>}
                  </TD>
                  <TD className="text-end w-px whitespace-nowrap">
                    <RowActions label={`عملیات ${member.display_name}`} actions={[
                      { id: 'details', label: 'جزئیات و مجوز‌ها', icon: <EyeIcon size={16} />,
                        href: memberHref(member.membership_id) },
                    ]} />
                  </TD>
                </TR>
              )) : null}
            </tbody>
          </Table>}
      </Panel></TableToolbarScope>
      {canAdd ? <AddMemberDialog open={adding} onClose={() => setAdding(false)} /> : null}
    </>
  );
}

function AddMemberDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { company, access, can } = useCompany();
  const companyId = company.company_id;
  const router = useRouter();
  const toast = useToast();
  const canViewBranches = can('branches', 'view');
  const branches = useResource(open && canViewBranches ? `branches:${companyId}` : null, (signal) =>
    accessApi.listBranches(companyId, { signal }),
  );

  const profiles = useResource(open ? `access-profiles:${companyId}` : null, (signal) => accessApi.listAccessProfiles(companyId, { signal }));
  const [exposedProfiles, setExposedProfiles] = useState<string[]>([]);
  const [mode, setMode] = useState<'existing' | 'new'>(access?.is_installation_admin ? 'new' : 'existing');
  const [displayName, setDisplayName] = useState('');
  const [passphrase, setPassphrase] = useState('');
  const createUser = mode === 'new' && Boolean(access?.is_installation_admin);
  const [email, setEmail] = useState('');
  const [scope, setScope] = useState<BranchScope>('all');
  const [branchIds, setBranchIds] = useState<string[]>([]);
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('member');

  function close() {
    if (busy) return;
    clearErrors();
    setPassphrase('');
    setDisplayName('');
    setEmail('');
    setExposedProfiles([]);
    setScope('all');
    setBranchIds([]);
    setMode(access?.is_installation_admin ? 'new' : 'existing');
    onClose();
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const errors: Record<string, string> = {};
    if (createUser && !displayName.trim()) errors.display_name = 'نام کاربر را وارد کنید.';
    if (!email.trim()) errors.email = 'ایمیل کاربر را وارد کنید.';
    if (createUser && passphrase.length < 12) errors.passphrase = 'عبارت عبور باید دستکم ۱۲ نویسه باشد.';
    if (scope === 'selected' && branchIds.length === 0) errors.branch_ids = 'دستکم یک شعبه انتخاب کنید.';
    if (Object.keys(errors).length) return reject(errors);
    const detail = await submit(() =>
      accessApi.addMember(companyId, {
        email: email.trim(),
        ...(createUser ? { new_user: { display_name: displayName.trim(), passphrase } } : {}),
        branch_scope: scope,
        profile_ids: exposedProfiles,
        branch_ids: scope === 'selected' ? branchIds : [],
      }),
    );
    if (!detail) return;
    toast.success(`«${detail.member.display_name}» به شرکت اضافه شد.`);
    setPassphrase('');
    onClose();
    router.push(`/companies/${companyId}/settings/members/${detail.member.membership_id}`);
  }

  return (
    <Dialog open={open} onClose={close} title="افزودن کاربر" icon={<UserPlusIcon size={22} />}>
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        {access?.is_installation_admin ? <ViewTabs label="نوع کاربر" value={mode} disabled={busy}
          options={[{ value: 'new', label: 'کاربر جدید' }, { value: 'existing', label: 'کاربر موجود' }]}
          onChange={(next) => { setMode(next); clearErrors(); }} /> : null}
        <TabContent value={mode} className="flex flex-col gap-4">{createUser ? <TextField id="member-display_name" label="نام کاربر" icon={<UserIcon size={18} />}
          value={displayName} required maxLength={120} disabled={busy} data-initial-focus
          error={fieldErrors.display_name} onChange={(event) => setDisplayName(event.target.value)} /> : null}
        <TextField
          id="member-email"
          label="ایمیل کاربر"
          type="email"
          icon={<EnvelopeSimpleIcon size={18} />}
          required
          ltr
          data-initial-focus={!createUser || undefined}
          disabled={busy}
          hint={!createUser ? "ایمیل حساب کاربری موجود را وارد کنید." : undefined}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          error={fieldErrors.email}
        />
        {createUser ? <TextField id="member-passphrase" label="عبارت عبور اولیه" icon={<LockKeyIcon size={18} />}
          value={passphrase} type="password" autoComplete="new-password" required ltr disabled={busy}
          hint="دستکم ۱۲ نویسه." error={fieldErrors.passphrase}
          onChange={(event) => setPassphrase(event.target.value)} /> : null}</TabContent>
        {profiles.data ? <MultiSelectField id="member-profile_ids" label="دسترسی" icon={<ShieldCheckIcon size={18} />}
          options={profiles.data.map(profile => ({ value: profile.id, label: profile.name }))}
          value={exposedProfiles} onChange={setExposedProfiles} disabled={busy} error={fieldErrors.profile_ids} /> : profiles.loading ? <SkeletonRows rows={2} /> :
          <ErrorState message={errorMessage(profiles.error)} action={<Button variant="secondary" type="button" onClick={profiles.reload}>تلاش دوباره</Button>} />}
        <BranchScopeFields
          idPrefix="member"
          scope={scope}
          onScopeChange={setScope}
          selected={branchIds}
          onSelectedChange={setBranchIds}
          branches={branches.data}
          branchesUnavailable={!canViewBranches}
          error={fieldErrors.branch_ids}
          disabled={busy}
        />
        <FormMessage>{formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
          <Button variant="cancel" onClick={close} disabled={busy}>
            انصراف
          </Button>
          <Button type="submit" disabled={!profiles.data} busy={busy} busyLabel="در حال افزودن">
            {createUser ? 'ساخت کاربر و تخصیص دسترسی' : 'افزودن کاربر'}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

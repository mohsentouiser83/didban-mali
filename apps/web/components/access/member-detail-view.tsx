'use client';
import { detailIcon } from '@/components/ui/detail';

import { UserIdIcon as IdentificationBadgeIcon } from '@solar-icons/react/line-duotone/user-id';
import { LockKeyholeIcon as LockKeyIcon } from '@solar-icons/react/line-duotone/lock-keyhole';
import { ShieldCheckIcon } from '@solar-icons/react/bold-duotone/shield-check';
import { UserCircleIcon } from '@solar-icons/react/bold-duotone/user-circle';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { FormMessage } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { Switch } from '@/components/ui/selection';
import { MultiSelectField } from '@/components/ui/multi-select';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { permissionLabel } from '@/lib/access-labels';
import { accessApi } from '@/lib/api/access';
import { isApiError } from '@/lib/api/client';
import { errorMessage } from '@/lib/api/messages';
import type { BranchScope, MemberDetail, PermissionEntry } from '@/lib/api/types';

import { BranchScopeFields } from './branch-scope-fields';
import { FINANCIAL_AUTHORITIES, PermissionCell, PermissionGrid } from './permission-grid';

export function MemberDetailView({ membershipId }: { membershipId: string }) {
  const { company, userId, can } = useCompany();
  const companyId = company.company_id;
  const detail = useResource(`member:${companyId}:${membershipId}`, (signal) =>
    accessApi.getMember(companyId, membershipId, { signal }),
  );
  const [conflict, setConflict] = useState<string | null>(null);

  if (detail.data === undefined) {
    return (
      <>
        <PageHeader icon={<UserCircleIcon size={24} />} title="جزئیات عضو" />
        <Panel>
          {detail.loading ? (
            <SkeletonRows rows={6} />
          ) : (
            <ErrorState
              message={errorMessage(detail.error)}
              action={
                <Button variant="secondary" onClick={detail.reload}>
                  تلاش دوباره
                </Button>
              }
            />
          )}
        </Panel>
      </>
    );
  }

  const data = detail.data;
  const isSelf = data.member.user_id === userId;
  const canEdit = can('members', 'edit') && !isSelf;

  function onSaved(next: MemberDetail) {
    setConflict(null);
    detail.setData(next);
  }

  function onConflict(message: string) {
    setConflict(message);
    detail.reload();
  }

  const entries = new Map(data.permissions.map((entry) => [`${entry.module}.${entry.action}`, entry]));
  const authorities = FINANCIAL_AUTHORITIES.map(([module, action]) => entries.get(`${module}.${action}`)).filter(
    (entry): entry is PermissionEntry => Boolean(entry),
  );

  return (
    <>
      <PageHeader
        icon={<UserCircleIcon size={24} />}
        title={data.member.display_name}
        description={data.member.email}
      />
      {isSelf ? (
        <FormMessage tone="warning">دسترسی خودتان را نمی‌توانید تغییر دهید. این کار باید توسط عضو مجاز دیگری انجام شود.</FormMessage>
      ) : null}

      <Panel aria-labelledby="membership-title">
        <PanelTitle id="membership-title" icon={<IdentificationBadgeIcon aria-hidden size={18} className="text-primary" />}>
          عضویت
        </PanelTitle>
        <MembershipForm
          key={`${data.member.membership_id}:${data.member.version}`}
          detail={data}
          disabled={!canEdit}
          canDeactivate={can('members', 'delete')}
          conflict={conflict}
          onSaved={onSaved}
          onConflict={onConflict}
        />
      </Panel>

      <Panel aria-labelledby="assigned-profiles-title">
        <PanelTitle id="assigned-profiles-title" icon={<ShieldCheckIcon aria-hidden size={18} className="text-primary" />}>
          دسترسی‌ها
        </PanelTitle>
        <ProfileAssignments key={data.member.membership_id} detail={data}
          disabled={!canEdit || !data.member.is_active} onSaved={onSaved} />
      </Panel>

      <Panel aria-labelledby="authorities-title">
        <PanelTitle id="authorities-title" icon={<ShieldCheckIcon aria-hidden size={18} className="text-primary" />}>
          اختیارات مالی مستقل
        </PanelTitle>
        <p className="mt-1 text-xs text-muted">
          ثبت قطعی، تأیید گزارش، تأیید مغایرت و مشاهدهٔ حقوق جدا از یکدیگر تعیین می‌شوند.
        </p>
        <ul className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {authorities.map((entry) => (
            <li key={`${entry.module}.${entry.action}`} className="rounded-control border border-border p-3">
              <span className="mb-2 block text-sm font-medium">{permissionLabel(entry.label, entry.action)}</span>
              <PermissionCell entry={entry} />
            </li>
          ))}
        </ul>
      </Panel>

      <Panel aria-labelledby="permissions-title">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <PanelTitle id="permissions-title" icon={<LockKeyIcon aria-hidden size={18} className="text-primary" />}>
            مجوزهای مؤثر
          </PanelTitle>
        </div>
        {!data.member.is_active ? (
          <p className="mb-3 text-xs text-muted">عضویت غیرفعال است؛ برای تغییر مجوز‌ها ابتدا آن را فعال کنید.</p>
        ) : null}
        <PermissionGrid entries={data.permissions} actions={can('members', 'export') ? (
          <WorkbookExportLink companyId={company.company_id} kind="member-permissions"
            filters={{ membership_id: data.member.membership_id }} />
        ) : null} />
      </Panel>
    </>
  );
}

function ProfileAssignments({ detail, disabled, onSaved }: {
  detail: MemberDetail;
  disabled: boolean;
  onSaved: (detail: MemberDetail) => void;
}) {
  const { company } = useCompany();
  const companyId = company.company_id;
  const toast = useToast();
  const profiles = useResource(`access-profiles:${companyId}`, (signal) =>
    accessApi.listAccessProfiles(companyId, { signal }),
  );
  const [selected, setSelected] = useState(detail.profile_ids);
  const { busy, fieldErrors, formError, submit } = useFormSubmit('profile-assignment');
  const dirty = [...selected].sort().join(',') !== [...detail.profile_ids].sort().join(',');

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = await submit(async () => {
      try {
        return await accessApi.assignAccessProfiles(
          companyId, detail.member.membership_id,
          { version: detail.member.version, profile_ids: selected },
        );
      } catch (error) {
        if (isApiError(error) && error.status === 409) {
          const current = await accessApi.getMember(companyId, detail.member.membership_id);
          onSaved(current);
        }
        throw error;
      }
    });
    if (next) {
      toast.success('دسترسی‌های کاربر ذخیره شدند.');
      setSelected(next.profile_ids);
      onSaved(next);
    }
  }

  if (!profiles.data) return profiles.loading ? <SkeletonRows rows={3} />
    : <ErrorState message={errorMessage(profiles.error)}
        action={<Button variant="secondary" onClick={profiles.reload}>تلاش دوباره</Button>} />;

  return (
    <form className="mt-3 flex flex-col gap-3" onSubmit={save}>
      <MultiSelectField id="profile-assignment-profile_ids" label="دسترسی" icon={<ShieldCheckIcon size={18} />}
        options={profiles.data.map(profile => ({ value: profile.id, label: profile.name }))}
        value={selected} onChange={setSelected} disabled={disabled || busy} error={fieldErrors.profile_ids} />
      {formError ? <FormMessage tone="danger">{formError}</FormMessage> : null}
      <div className="flex flex-wrap items-center gap-3 border-t border-border pt-4">
        {!disabled ? <Button icon={detailIcon('status')} type="submit" disabled={busy || !dirty}>{busy ? 'در حال ذخیره…' : 'ذخیرهٔ دسترسی‌ها'}</Button> : null}
        <Link href={`/companies/${companyId}/settings/access-profiles`} className="text-sm font-medium text-primary hover:underline">
          تعریف دسترسی‌ها
        </Link>
      </div>
    </form>
  );
}


function MembershipForm({
  detail,
  disabled,
  canDeactivate,
  conflict,
  onSaved,
  onConflict,
}: {
  detail: MemberDetail;
  disabled: boolean;
  canDeactivate: boolean;
  conflict: string | null;
  onSaved: (detail: MemberDetail) => void;
  onConflict: (message: string) => void;
}) {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const toast = useToast();
  const canViewBranches = can('branches', 'view');
  const branches = useResource(canViewBranches ? `branches:${companyId}` : null, (signal) =>
    accessApi.listBranches(companyId, { signal }),
  );

  const [scope, setScope] = useState<BranchScope>(detail.member.branch_scope);
  const [branchIds, setBranchIds] = useState<string[]>(detail.branch_ids);
  const [active, setActive] = useState(detail.member.is_active);
  const { busy, fieldErrors, formError, submit, reject } = useFormSubmit('membership');

  const sameBranches =
    [...branchIds].sort().join(',') === [...detail.branch_ids].sort().join(',') || scope === 'all';
  const dirty =
    scope !== detail.member.branch_scope || active !== detail.member.is_active || !sameBranches;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (scope === 'selected' && branchIds.length === 0) return reject({ branch_ids: 'دستکم یک شعبه انتخاب کنید.' });
    let conflicted = false;
    const next = await submit(async () => {
      try {
        return await accessApi.updateMember(companyId, detail.member.membership_id, {
          version: detail.member.version,
          branch_scope: scope,
          branch_ids: scope === 'selected' ? branchIds : [],
          is_active: active,
        });
      } catch (error) {
        if (isApiError(error) && error.status === 409) conflicted = true;
        throw error;
      }
    });
    if (next) {
      toast.success(`عضویت ${next.member.display_name} ذخیره شد.`);
      onSaved(next);
    } else if (conflicted) {
      onConflict('عضویت در این فاصله توسط شخص دیگری تغییر کرده است. اطلاعات تازه نمایش داده شد؛ تغییرات را دوباره اعمال کنید.');
    }
  }

  return (
    <form noValidate onSubmit={onSubmit} className="mt-4 flex flex-col gap-4">
      <div className="grid gap-4 md:grid-cols-2">
        <BranchScopeFields
          idPrefix="membership"
          scope={scope}
          onScopeChange={setScope}
          selected={branchIds}
          onSelectedChange={setBranchIds}
          branches={branches.data}
          branchesUnavailable={!canViewBranches}
          error={fieldErrors.branch_ids}
          disabled={disabled}
        />
      </div>
      <Switch
        id="membership-active"
        label="عضویت فعال"
        description={
          active
            ? 'عضو می‌تواند با دسترسی‌های تعیین‌شده در این شرکت کار کند.'
            : 'عضو به این شرکت دسترسی ندارد؛ کار‌های در صف او هنگام اجرا رد می‌شوند.'
        }
        checked={active}
        disabled={disabled || (detail.member.is_active && !canDeactivate)}
        onCheckedChange={setActive}
      />
      <FormMessage tone="warning">{conflict}</FormMessage>
      <FormMessage>{formError}</FormMessage>
      {disabled ? null : (
        <div className="flex justify-start border-t border-border pt-4">
          <Button icon={detailIcon('status')} type="submit" busy={busy} busyLabel="در حال ذخیره" disabled={!dirty}>
            ذخیرهٔ عضویت
          </Button>
        </div>
      )}
    </form>
  );
}

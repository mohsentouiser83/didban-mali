'use client';

import { ArrowRightIcon } from '@phosphor-icons/react/dist/csr/ArrowRight';
import { IdentificationBadgeIcon } from '@phosphor-icons/react/dist/csr/IdentificationBadge';
import { LockKeyIcon } from '@phosphor-icons/react/dist/csr/LockKey';
import { ShieldCheckIcon } from '@phosphor-icons/react/dist/csr/ShieldCheck';
import { UserCircleIcon } from '@phosphor-icons/react/dist/csr/UserCircle';
import Link from 'next/link';
import { useState, type FormEvent } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { FormMessage } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField, Switch } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { permissionLabel, roleLabels } from '@/lib/access-labels';
import { accessApi } from '@/lib/api/access';
import { isApiError } from '@/lib/api/client';
import { errorMessage } from '@/lib/api/messages';
import type { BranchScope, MemberDetail, PermissionEntry, Role } from '@/lib/api/types';
import { assignableRoles } from '@/lib/member-form';

import { BranchScopeFields } from './branch-scope-fields';
import { FINANCIAL_AUTHORITIES, PermissionCell, PermissionGrid, type OverrideChoice } from './permission-grid';

export function MemberDetailView({ membershipId }: { membershipId: string }) {
  const { company, userId, can } = useCompany();
  const companyId = company.company_id;
  const toast = useToast();
  const detail = useResource(`member:${companyId}:${membershipId}`, (signal) =>
    accessApi.getMember(companyId, membershipId, { signal }),
  );
  const [conflict, setConflict] = useState<string | null>(null);
  const [pendingKey, setPendingKey] = useState<string | null>(null);
  const backHref = `/companies/${companyId}/settings/members`;

  if (detail.data === undefined) {
    return (
      <>
        <PageHeader icon={<UserCircleIcon size={24} weight="duotone" />} title="جزئیات عضو" actions={<BackLink href={backHref} />} />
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

  async function changePermission(entry: PermissionEntry, choice: OverrideChoice) {
    const key = `${entry.module}.${entry.action}`;
    if (pendingKey) return;
    setPendingKey(key);
    try {
      const next = await accessApi.setPermission(companyId, membershipId, entry.module, entry.action, {
        version: data.member.version,
        effect: choice,
      });
      detail.setData(next);
      toast.success(`مجوز «${permissionLabel(entry.module, entry.action)}» برای ${data.member.display_name} ذخیره شد.`);
    } catch (error) {
      toast.error(errorMessage(error));
      // Reload so the grid shows the saved state, not the failed choice.
      detail.reload();
    } finally {
      setPendingKey(null);
    }
  }

  const entries = new Map(data.permissions.map((entry) => [`${entry.module}.${entry.action}`, entry]));
  const authorities = FINANCIAL_AUTHORITIES.map(([module, action]) => entries.get(`${module}.${action}`)).filter(
    (entry): entry is PermissionEntry => Boolean(entry),
  );
  const permissionsDisabled = !canEdit || !data.member.is_active;

  return (
    <>
      <PageHeader
        icon={<UserCircleIcon size={24} weight="duotone" />}
        title={data.member.display_name}
        description={data.member.email}
        actions={<BackLink href={backHref} />}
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

      <Panel aria-labelledby="authorities-title">
        <PanelTitle id="authorities-title" icon={<ShieldCheckIcon aria-hidden size={18} className="text-primary" />}>
          اختیارات مالی مستقل
        </PanelTitle>
        <p className="mt-1 text-xs text-muted">
          ثبت قطعی، تأیید گزارش، تأیید مغایرت و مشاهدهٔ حقوق جدا از یکدیگر تعیین می‌شوند. مالکیت به‌تنهایی هیچ‌کدام را نمی‌دهد.
        </p>
        <ul className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {authorities.map((entry) => (
            <li key={`${entry.module}.${entry.action}`} className="rounded-control border border-border p-3">
              <span className="mb-2 block text-sm font-medium">{permissionLabel(entry.module, entry.action)}</span>
              <PermissionCell
                entry={entry}
                disabled={permissionsDisabled}
                pending={pendingKey === `${entry.module}.${entry.action}`}
                onChange={changePermission}
              />
            </li>
          ))}
        </ul>
      </Panel>

      <Panel aria-labelledby="permissions-title">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <PanelTitle id="permissions-title" icon={<LockKeyIcon aria-hidden size={18} className="text-primary" />}>
            مجوز‌های ماژول‌ها
          </PanelTitle>
          <Badge tone="primary">نقش: {roleLabels[data.member.role]}</Badge>
        </div>
        {!data.member.is_active ? (
          <p className="mb-3 text-xs text-muted">عضویت غیرفعال است؛ برای تغییر مجوز‌ها ابتدا آن را فعال کنید.</p>
        ) : null}
        {can('members', 'export') ? (
          <div className="mb-3 flex flex-wrap gap-2">
            <WorkbookExportLink companyId={company.company_id} kind="member-permissions"
              filters={{ membership_id: data.member.membership_id }} />
          </div>
        ) : null}
        <PermissionGrid
          entries={data.permissions}
          disabled={permissionsDisabled}
          pendingKey={pendingKey}
          onChange={changePermission}
        />
      </Panel>
    </>
  );
}

function BackLink({ href }: { href: string }) {
  return (
    <Link
      href={href}
      className="inline-flex min-h-11 items-center gap-2 rounded-control border border-border bg-surface px-4 text-sm font-medium transition-colors motion-control hover:border-accent hover:bg-accent-soft"
    >
      <ArrowRightIcon aria-hidden size={16} />
      بازگشت به اعضا
    </Link>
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
  const { company, access, can } = useCompany();
  const companyId = company.company_id;
  const toast = useToast();
  const canViewBranches = can('branches', 'view');
  const branches = useResource(canViewBranches ? `branches:${companyId}` : null, (signal) =>
    accessApi.listBranches(companyId, { signal }),
  );

  const [role, setRole] = useState<Role>(detail.member.role);
  const [scope, setScope] = useState<BranchScope>(detail.member.branch_scope);
  const [branchIds, setBranchIds] = useState<string[]>(detail.branch_ids);
  const [active, setActive] = useState(detail.member.is_active);
  const { busy, fieldErrors, formError, submit, reject } = useFormSubmit('membership');

  // The current role stays selectable even when the caller cannot assign it.
  const roleOptions = assignableRoles(access);
  if (!roleOptions.some((option) => option.value === detail.member.role)) {
    roleOptions.unshift({ value: detail.member.role, label: roleLabels[detail.member.role] });
  }

  const sameBranches =
    [...branchIds].sort().join(',') === [...detail.branch_ids].sort().join(',') || scope === 'all';
  const dirty =
    role !== detail.member.role || scope !== detail.member.branch_scope || active !== detail.member.is_active || !sameBranches;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (scope === 'selected' && branchIds.length === 0) return reject({ branch_ids: 'دستکم یک شعبه انتخاب کنید.' });
    let conflicted = false;
    const next = await submit(async () => {
      try {
        return await accessApi.updateMember(companyId, detail.member.membership_id, {
          version: detail.member.version,
          role,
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
        <SelectField
          id="membership-role"
          label="نقش"
          icon={<IdentificationBadgeIcon size={18} />}
          required
          disabled={disabled}
          value={role}
          onChange={(event) => setRole(event.target.value as Role)}
          options={roleOptions}
          error={fieldErrors.role}
        />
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
        <div className="flex justify-end border-t border-border pt-4">
          <Button type="submit" busy={busy} busyLabel="در حال ذخیره" disabled={!dirty}>
            ذخیرهٔ عضویت
          </Button>
        </div>
      )}
    </form>
  );
}

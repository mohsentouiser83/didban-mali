'use client';

import { CaretLeftIcon } from '@phosphor-icons/react/dist/csr/CaretLeft';
import { EnvelopeSimpleIcon } from '@phosphor-icons/react/dist/csr/EnvelopeSimple';
import { IdentificationBadgeIcon } from '@phosphor-icons/react/dist/csr/IdentificationBadge';
import { UserPlusIcon } from '@phosphor-icons/react/dist/csr/UserPlus';
import { UsersThreeIcon } from '@phosphor-icons/react/dist/csr/UsersThree';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useState, type FormEvent } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { branchScopeLabels, roleLabels } from '@/lib/access-labels';
import { accessApi } from '@/lib/api/access';
import { errorMessage } from '@/lib/api/messages';
import type { BranchScope, Role } from '@/lib/api/types';
import { assignableRoles } from '@/lib/member-form';

import { BranchScopeFields } from './branch-scope-fields';

export function MembersView() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const members = useResource(`members:${companyId}`, (signal) => accessApi.listMembers(companyId, { signal }));
  const [adding, setAdding] = useState(false);
  const canAdd = can('members', 'create');

  const addButton = canAdd ? (
    <Button icon={<UserPlusIcon size={18} aria-hidden />} onClick={() => setAdding(true)}>
      افزودن عضو
    </Button>
  ) : null;

  return (
    <>
      <PageHeader
        icon={<UsersThreeIcon size={24} weight="duotone" />}
        title="اعضا و دسترسی‌ها"
        description="نقش، دامنهٔ شعبه و مجوز‌های اعضای این شرکت"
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
        ) : <Table stickyFirstColumn searchScope="all" caption="اعضای شرکت با نقش، دامنهٔ شعبه و وضعیت" emptyContent={<EmptyState
            icon={<UsersThreeIcon size={40} weight="duotone" />}
            title="هنوز عضوی ندارد"
            description="کاربران نصب را با نقش مناسب به این شرکت اضافه کنید."
            action={addButton}
          />}>
            <THead>
              <tr>
                <TH>عضو</TH>
                <TH>نقش</TH>
                <TH>دامنهٔ شعبه</TH>
                <TH>وضعیت</TH>
                <TH>
                  <span className="sr-only">جزئیات</span>
                </TH>
              </tr>
            </THead>
            <tbody>
              {!(members.data.length === 0) ? members.data.map((member) => (
                <TR key={member.membership_id} className="hover:bg-canvas">
                  <TD>
                    <span className="block font-medium">{member.display_name}</span>
                    <span dir="ltr" className="block text-xs text-muted">
                      {member.email}
                    </span>
                  </TD>
                  <TD>
                    <Badge tone="primary">{roleLabels[member.role]}</Badge>
                  </TD>
                  <TD className="whitespace-nowrap">{branchScopeLabels[member.branch_scope]}</TD>
                  <TD>
                    {member.is_active ? <Badge tone="success">فعال</Badge> : <Badge>غیرفعال</Badge>}
                  </TD>
                  <TD className="text-end">
                    <Link
                      href={`/companies/${companyId}/settings/members/${member.membership_id}`}
                      className="inline-flex min-h-11 items-center gap-1 rounded-control px-3 text-sm font-medium text-primary transition-colors motion-control hover:bg-primary-soft"
                    >
                      جزئیات و مجوز‌ها
                      <span className="sr-only"> {member.display_name}</span>
                      <CaretLeftIcon aria-hidden size={14} />
                    </Link>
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
  const roles = assignableRoles(access);
  const canViewBranches = can('branches', 'view');
  const branches = useResource(open && canViewBranches ? `branches:${companyId}` : null, (signal) =>
    accessApi.listBranches(companyId, { signal }),
  );

  const [email, setEmail] = useState('');
  const [role, setRole] = useState<Role>(roles[0]?.value ?? 'viewer');
  const [scope, setScope] = useState<BranchScope>('all');
  const [branchIds, setBranchIds] = useState<string[]>([]);
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('member');

  function close() {
    if (busy) return;
    clearErrors();
    onClose();
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const errors: Record<string, string> = {};
    if (!email.trim()) errors.email = 'ایمیل کاربر را وارد کنید.';
    if (scope === 'selected' && branchIds.length === 0) errors.branch_ids = 'دستکم یک شعبه انتخاب کنید.';
    if (Object.keys(errors).length) return reject(errors);
    const detail = await submit(() =>
      accessApi.addMember(companyId, {
        email: email.trim(),
        role,
        branch_scope: scope,
        branch_ids: scope === 'selected' ? branchIds : [],
      }),
    );
    if (!detail) return;
    toast.success(`«${detail.member.display_name}» به شرکت اضافه شد.`);
    onClose();
    router.push(`/companies/${companyId}/settings/members/${detail.member.membership_id}`);
  }

  return (
    <Dialog open={open} onClose={close} title="افزودن عضو" icon={<UserPlusIcon size={22} weight="duotone" />}>
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        <TextField
          id="member-email"
          label="ایمیل کاربر"
          type="email"
          icon={<EnvelopeSimpleIcon size={18} />}
          required
          ltr
          data-initial-focus
          hint="کاربر باید پیش‌تر توسط مدیر نصب ساخته شده باشد."
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          error={fieldErrors.email}
        />
        <SelectField
          id="member-role"
          label="نقش"
          icon={<IdentificationBadgeIcon size={18} />}
          required
          value={role}
          onChange={(event) => setRole(event.target.value as Role)}
          options={roles}
          error={fieldErrors.role}
        />
        <BranchScopeFields
          idPrefix="member"
          scope={scope}
          onScopeChange={setScope}
          selected={branchIds}
          onSelectedChange={setBranchIds}
          branches={branches.data}
          branchesUnavailable={!canViewBranches}
          error={fieldErrors.branch_ids}
        />
        <FormMessage>{formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
          <Button variant="secondary" onClick={close} disabled={busy}>
            انصراف
          </Button>
          <Button type="submit" busy={busy} busyLabel="در حال افزودن">
            افزودن عضو
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

'use client';

import { ArrowsLeftRightIcon } from '@phosphor-icons/react/dist/csr/ArrowsLeftRight';
import { CheckIcon } from '@phosphor-icons/react/dist/csr/Check';
import { LinkSimpleIcon } from '@phosphor-icons/react/dist/csr/LinkSimple';
import { TreeStructureIcon } from '@phosphor-icons/react/dist/csr/TreeStructure';
import { useMemo, useState, type FormEvent } from 'react';

import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { VersionReview } from '@/components/ui/version-review';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { chartApi, type AccountRole, type ChartAccount } from '@/lib/api/chart';
import { isApiError } from '@/lib/api/client';
import { errorMessage } from '@/lib/api/messages';
import { roleLabel } from '@/lib/chart-labels';
import { findSettingsEntry, settingsHref } from '@/lib/settings-catalog';

type EditableRole = Pick<AccountRole, 'role' | 'account_id' | 'version'>;

export function AccountRolesView() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const origin = useResource(`chart-origin:${companyId}`, (signal) => chartApi.origin(companyId, { signal }));
  const hasChart = Boolean(origin.data?.chart);
  const accounts = useResource(hasChart ? `chart-accounts:${companyId}` : null, (signal) =>
    chartApi.accounts(companyId, { signal }),
  );
  const roles = useResource(hasChart ? `chart-roles:${companyId}` : null, (signal) => chartApi.roles(companyId, { signal }));
  const catalog = useResource(hasChart ? `chart-role-catalog:${companyId}` : null, (signal) =>
    chartApi.operatingRoles(companyId, { signal }),
  );
  const [editing, setEditing] = useState<EditableRole | null>(null);
  const canEdit = can('chart_of_accounts', 'edit');

  const byId = useMemo(() => new Map((accounts.data ?? []).map((a) => [a.id, a])), [accounts.data]);
  const mappedRoles = new Map((roles.data ?? []).map((role) => [role.role, role]));
  const roleCodes = Array.from(new Set([...(catalog.data ?? []), ...mappedRoles.keys()]));
  const failed = origin.error ?? accounts.error ?? roles.error ?? catalog.error;
  const loading = origin.data === undefined || (
    hasChart && (accounts.data === undefined || roles.data === undefined || catalog.data === undefined)
  );
  const hasSubsidiary = accounts.data?.some((account) => account.level === 'subsidiary' && account.is_active);

  return (
    <>
      <PageHeader
        icon={<LinkSimpleIcon size={24} weight="duotone" />}
        title="حساب‌های پیش‌فرض عملیات"
      />
      <TableToolbarScope><Panel aria-label="حساب‌های پیش‌فرض عملیات" className="flex flex-col gap-4">
        {can('chart_of_accounts', 'export') ? <TableExchange>
          <WorkbookExportLink companyId={companyId} kind="account-roles" />
        </TableExchange> : null}
        {failed && loading ? (
          <ErrorState message={errorMessage(failed)} />
        ) : loading ? (
          <SkeletonRows rows={6} />
        ) : (
          <>
            <Table emptyContent={<EmptyState
            icon={<TreeStructureIcon size={40} weight="duotone" />}
            title="سرفصل حساب‌ها هنوز ساخته نشده است"
            action={
              <ButtonLink href={settingsHref(companyId, findSettingsEntry('chart-of-accounts'))}>
                رفتن به سرفصل حساب‌ها
              </ButtonLink>
            }
          />} stickyFirstColumn searchScope="all" caption="هر عملیات و حساب معین پیش‌فرض آن">
              <THead>
                <tr>
                  <TH><span className="sr-only">عملیات</span></TH>
                  <TH>حساب معین</TH>
                  {canEdit ? (
                    <TH className="w-px">
                      <span className="sr-only">عملیات ردیف</span>
                    </TH>
                  ) : null}
                </tr>
              </THead>
              <tbody>
                {(hasChart ? roleCodes : []).map((code) => {
                  const role = mappedRoles.get(code) ?? { role: code, account_id: '', version: 0 };
                  const account = byId.get(role.account_id);
                  return (
                    <TR key={role.role}>
                      <TD className="font-medium">
                        <div className="flex flex-col">
                          <span>{roleLabel(role.role)}</span>
                          <span dir="ltr" className="self-end font-mono text-xs text-muted">
                            {role.role}
                          </span>
                        </div>
                      </TD>
                      <TD>
                        {account ? (
                          <span className="flex items-center gap-2 whitespace-nowrap">
                            <span dir="ltr" className="font-mono tabular-nums">
                              {account.code}
                            </span>
                            <span>{account.title}</span>
                          </span>
                        ) : (
                          <span className="text-muted">{role.version ? 'حساب در دسترس نیست' : 'تعیین نشده'}</span>
                        )}
                      </TD>
                      {canEdit ? (
                        <TD className="text-end w-px whitespace-nowrap">
                          <RowActions
                            label={`عملیات ${roleLabel(role.role)}`}
                            actions={[
                              {
                                id: 'change',
                                label: role.version ? 'تغییر حساب' : 'تعیین حساب',
                                icon: <ArrowsLeftRightIcon size={16} />,
                                disabled: !hasSubsidiary,
                                onSelect: () => setEditing(role),
                              },
                            ]}
                          />
                        </TD>
                      ) : null}
                    </TR>
                  );
                })}
              </tbody>
            </Table>
          </>
        )}
      </Panel></TableToolbarScope>
      <DialogPresence>{editing ? (
        <ChangeRoleDialog
          key={`${editing.role}:${editing.version}`}
          role={editing}
          current={mappedRoles.get(editing.role)}
          accounts={accounts.data ?? []}
          onClose={() => setEditing(null)}
          onSaved={(saved) => {
            roles.setData([...(roles.data ?? []).filter((item) => item.role !== saved.role), saved]);
            setEditing(null);
          }}
          onConflict={roles.reload}
        />
      ) : null}</DialogPresence>
    </>
  );
}

function ChangeRoleDialog({
  role,
  current,
  accounts,
  onClose,
  onSaved,
  onConflict,
}: {
  role: EditableRole;
  current?: AccountRole;
  accounts: ChartAccount[];
  onClose: () => void;
  onSaved: (role: AccountRole) => void;
  onConflict: () => void;
}) {
  const { company } = useCompany();
  const toast = useToast();
  const [accountId, setAccountId] = useState(role.account_id);
  const [query, setQuery] = useState('');
  const [version, setVersion] = useState(role.version);
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('role');
  const hasNewVersion = current && current.version > version;
  const currentAccount = current ? accounts.find((account) => account.id === current.account_id) : undefined;
  const options = accounts
    .filter((a) => a.level === 'subsidiary' && a.is_active)
    .map((a) => ({ value: a.id, label: `${a.code} — ${a.title}` }));
  const filteredOptions = options.filter(
    (option) => option.value === accountId || option.label.toLocaleLowerCase('fa').includes(query.trim().toLocaleLowerCase('fa')),
  );

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (hasNewVersion) return;
    if (!options.some((o) => o.value === accountId)) return reject({ account_id: 'یک حساب معین فعال انتخاب کنید.' });
    let conflicted = false;
    const saved = await submit(async () => {
      try {
        return await chartApi.setRole(company.company_id, role.role, { account_id: accountId, version });
      } catch (error) {
        if (isApiError(error) && error.status === 409 && !error.field) conflicted = true;
        throw error;
      }
    });
    if (saved) {
      toast.success(`حساب پیش‌فرض «${roleLabel(role.role)}» ذخیره شد.`);
      onSaved(saved);
    } else if (conflicted) {
      onConflict();
    }
  }

  return (
    <Dialog
      open
      onClose={busy ? () => undefined : onClose}
      title={`حساب پیش‌فرض ${roleLabel(role.role)}`}
      icon={<LinkSimpleIcon size={22} weight="duotone" />}
    >
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        {options.length > 10 ? (
          <TextField id="role-search" label="جست‌وجوی کد یا عنوان حساب"
            value={query} onChange={(event) => setQuery(event.target.value)} />
        ) : null}
        <SelectField
          id="role-account_id"
          label="حساب معین"
          required
          data-initial-focus
          options={filteredOptions}
          placeholder={filteredOptions.length ? 'انتخاب حساب' : 'حسابی پیدا نشد'}
          value={accountId}
          onChange={(event) => setAccountId(event.target.value)}
          error={fieldErrors.account_id}
        />
        {hasNewVersion ? (
          <VersionReview onAccept={() => { setVersion(current.version); clearErrors(); }}>
            <p>{currentAccount ? `${currentAccount.code} — ${currentAccount.title}` : 'حساب فعلی در دسترس نیست'}</p>
          </VersionReview>
        ) : null}
        <FormMessage>{formError}</FormMessage>
        <div className="flex justify-end gap-3">
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            انصراف
          </Button>
          <Button type="submit" busy={busy} disabled={hasNewVersion} busyLabel="در حال ذخیره" icon={<CheckIcon size={18} aria-hidden />}>
            ذخیره
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

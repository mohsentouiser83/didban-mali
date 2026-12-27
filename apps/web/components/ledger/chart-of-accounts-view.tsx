'use client';

import { ArchiveIcon } from '@solar-icons/react/line-duotone/archive';
import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import { LockIcon as LockSimpleIcon } from '@solar-icons/react/line-duotone/lock';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { StructureIcon as TreeStructureIcon } from '@solar-icons/react/line-duotone/structure';
import { useState } from 'react';

import { ChartAccountDialog } from '@/components/ledger/chart-account-dialog';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DialogPresence, ConfirmDialog } from '@/components/ui/dialog';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { activityBatch } from './activity-batch';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { chartApi, type ChartAccount, type DetailPosition } from '@/lib/api/chart';
import { errorMessage } from '@/lib/api/messages';
import { balanceLabels, detailLabels, levelLabels, templateLabel } from '@/lib/chart-labels';
import { cn } from '@/lib/cn';
import { formatDateTime, toPersianDigits } from '@/lib/format';

function detailText(detail: DetailPosition | null): string {
  if (!detail) return '—';
  return `${detailLabels[detail.type]} (${detail.required ? 'الزامی' : 'اختیاری'})`;
}

export function ChartOfAccountsView() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const toast = useToast();
  const origin = useResource(`chart-origin:${companyId}`, (signal) => chartApi.origin(companyId, { signal }));
  const hasChart = Boolean(origin.data?.chart);
  const accounts = useResource(hasChart ? `chart-accounts:${companyId}` : null, (signal) =>
    chartApi.accounts(companyId, { signal }),
  );
  const [confirming, setConfirming] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [editor, setEditor] = useState<{ account?: ChartAccount } | null>(null);
  const [activity, setActivity] = useState<ChartAccount | null>(null);
  const canCreate = can('chart_of_accounts', 'create');
  const canEdit = can('chart_of_accounts', 'edit');
  const canDelete = can('chart_of_accounts', 'delete');
  const canApplyTemplate = company.profile === 'commercial' && canCreate;
  const canImport = can('chart_of_accounts', 'create') && !accounts.data?.some((account) => account.has_postings);
  const canExport = can('chart_of_accounts', 'export');

  function reloadAccounts() {
    origin.reload();
    if (hasChart) accounts.reload();
  }

  function activityLabel(account: ChartAccount) {
    if (account.is_active) return canDelete ? 'بایگانی' : undefined;
    return canEdit ? 'فعال‌سازی' : undefined;
  }

  function actions(account: ChartAccount): RowAction[] {
    const changeActivity = activityLabel(account);
    return [
      ...(canEdit ? [{
        id: 'edit', label: 'ویرایش', icon: <PencilSimpleIcon size={16} />,
        onSelect: () => setEditor({ account }),
      }] : []),
      ...(changeActivity ? [{
        id: 'activity', label: changeActivity,
        icon: account.is_active ? <ArchiveIcon size={16} /> : <CheckCircleIcon size={16} />,
        destructive: account.is_active, onSelect: () => setActivity(account),
      }] : []),
    ];
  }

  async function create() {
    setCreating(true);
    setCreateError(null);
    try {
      await chartApi.create(companyId, 'commercial');
      toast.success('سرفصل حساب‌ها از الگوی بازرگانی ساخته شد.');
      setConfirming(false);
      origin.reload();
    } catch (error) {
      setCreateError(errorMessage(error));
    } finally {
      setCreating(false);
    }
  }

  const failed = origin.error ?? accounts.error;
  const chart = origin.data?.chart ?? null;

  const createAction = canCreate ? (
    <Button icon={<PlusIcon size={18} aria-hidden />} onClick={() => setEditor({})}>افزودن حساب</Button>
  ) : null;
  return (
    <>
      <PageHeader
        icon={<TreeStructureIcon size={24} />}
        title="سرفصل حساب‌ها"
        actions={createAction}
      />
      <TableToolbarScope><Panel aria-label="سرفصل حساب‌ها" className="flex flex-col gap-4">
        {canImport || canExport ? (
          <TableExchange>
            {canImport ? <WorkbookImportButton kind="chart" onConfirmed={reloadAccounts} /> : null}
            {canExport ? <WorkbookExportLink companyId={companyId} kind="chart" /> : null}
          </TableExchange>
        ) : null}
        {failed && (origin.data === undefined || (hasChart && accounts.data === undefined)) ? (
          <ErrorState message={errorMessage(failed)} />
        ) : origin.data === undefined || (hasChart && accounts.data === undefined) ? (
          <SkeletonRows rows={6} />
        ) : (
          <>
            <Table key={companyId} onBatchComplete={reloadAccounts} emptyContent={<EmptyState
            icon={<TreeStructureIcon size={40} />}
            title="سرفصل حساب‌ها هنوز ساخته نشده است"
            action={
              canApplyTemplate ? (
                <Button variant="secondary" icon={<TreeStructureIcon size={18} aria-hidden />} onClick={() => setConfirming(true)}>
                  ساخت از الگوی بازرگانی
                </Button>
              ) : null
            }
          />} tree stickyFirstColumn searchScope="all" caption="درخت سرفصل حساب‌ها با سطح، ماهیت، تفصیلی‌ها و وضعیت هر حساب">
              <THead>
                <tr>
                  <TH>کد</TH>
                  <TH>عنوان</TH>
                  <TH>سطح</TH>
                  <TH>ماهیت</TH>
                  <TH>تفصیلی ۱</TH>
                  <TH>تفصیلی ۲</TH>
                  <TH>وضعیت</TH>
                  {canEdit || canDelete ? <TH className="w-px"><span className="sr-only">عملیات ردیف</span></TH> : null}
                </tr>
              </THead>
              <tbody>
                {(accounts.data ?? []).map((account) => {
                  const subsidiary = account.level === 'subsidiary';
                  const change = activityLabel(account);
                  return (
                    <TR key={account.id} batch={change && !failed ? activityBatch(
                      account, `${account.title}، ${account.code}`, change,
                      () => chartApi.activateAccount(companyId, account), subsidiary ? 2 : account.parent_id ? 1 : 0,
                    ) : undefined} treeNode={{ id: account.id, parentId: account.parent_id, label: `${account.title}، ${account.code}` }}>
                      <TD>
                        <span dir="ltr" className="whitespace-nowrap font-mono tabular-nums">
                          {account.code}
                        </span>
                      </TD>
                      <TD className={cn('whitespace-nowrap', subsidiary ? null : 'font-medium')}>
                        {account.title}
                      </TD>
                      <TD className="whitespace-nowrap text-muted">{levelLabels[account.level]}</TD>
                      <TD className="whitespace-nowrap">
                        {account.normal_balance ? balanceLabels[account.normal_balance] : '—'}
                      </TD>
                      <TD className="whitespace-nowrap">{subsidiary ? detailText(account.detail1) : '—'}</TD>
                      <TD className="whitespace-nowrap">{subsidiary ? detailText(account.detail2) : '—'}</TD>
                      <TD>
                        <div className="flex flex-wrap gap-1.5">
                          {account.is_active ? <Badge tone="success">فعال</Badge> : <Badge>بایگانی</Badge>}
                          {account.has_postings ? (
                            <Badge icon={<LockSimpleIcon size={14} aria-hidden />}>کد قفل</Badge>
                          ) : null}
                        </div>
                      </TD>
                      {canEdit || canDelete ? (
                        <TD className="text-end w-px whitespace-nowrap">
                          <RowActions label={`عملیات ${account.title}، ${account.code}`} actions={actions(account)} />
                        </TD>
                      ) : null}
                    </TR>
                  );
                })}
              </tbody>
            </Table>
            {chart && <p className="text-xs leading-6 text-muted">
              {templateLabel(chart.template_code)}، نسخهٔ {toPersianDigits(String(chart.template_version))}،{' '}
              {formatDateTime(chart.created_at)}
            </p>}
          </>
        )}
      </Panel></TableToolbarScope>
      <ConfirmDialog
        open={confirming}
        onCancel={() => {
          setConfirming(false);
          setCreateError(null);
        }}
        onConfirm={create}
        title="ساخت سرفصل از الگوی بازرگانی"
        confirmLabel="ساخت سرفصل"
        busy={creating}
        busyLabel="در حال ساخت"
        error={createError}
        description="الگوی بازرگانی ۱۳۴ حساب ایجاد می‌کند."
      />
      <DialogPresence>{editor ? (
        <ChartAccountDialog companyId={companyId} accounts={accounts.data ?? []} account={editor.account}
          current={accounts.data?.find((account) => account.id === editor.account?.id)}
          onClose={() => setEditor(null)} onConflict={reloadAccounts}
          onSaved={() => { setEditor(null); reloadAccounts(); }} />
      ) : null}</DialogPresence>
      <DialogPresence>{activity ? (
        <AccountActivityDialog companyId={companyId} account={activity}
          onClose={() => setActivity(null)}
          onSaved={() => { setActivity(null); reloadAccounts(); }} />
      ) : null}</DialogPresence>
    </>
  );
}

function AccountActivityDialog({ companyId, account, onClose, onSaved }: {
  companyId: string;
  account: ChartAccount;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const { busy, formError, submit } = useFormSubmit('chart-activity');
  const label = account.is_active ? 'بایگانی حساب' : 'فعال‌سازی حساب';

  async function save() {
    const result = await submit(() => chartApi.activateAccount(companyId, account));
    if (result) {
      toast.success(result.is_active ? 'حساب فعال شد.' : 'حساب بایگانی شد.');
      onSaved();
    }
  }

  return (
    <ConfirmDialog
      open
      onCancel={onClose}
      onConfirm={save}
      title={label}
      confirmLabel={label}
      destructive={account.is_active}
      busy={busy}
      error={formError}
      description={account.is_active
        ? `«${account.title}» در سوابق حفظ می‌شود و برای ثبت جدید در دسترس نخواهد بود.`
        : `«${account.title}» دوباره برای ثبت جدید در دسترس خواهد بود.`}
    />
  );
}

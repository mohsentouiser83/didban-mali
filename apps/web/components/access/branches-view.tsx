'use client';

import { BranchingPathsDownIcon as GitBranchIcon } from '@solar-icons/react/line-duotone/branching-paths-down';
import { HashtagIcon as HashIcon } from '@solar-icons/react/linear/hashtag';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { TextFormatIcon as TextAaIcon } from '@solar-icons/react/line-duotone/text-format';
import { useState, type FormEvent } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { Switch } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useBranchForm } from '@/hooks/use-branch-form';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { errorMessage } from '@/lib/api/messages';
import type { Branch } from '@/lib/api/types';

export function BranchesView() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const branches = useResource(`branches:${companyId}`, (signal) => accessApi.listBranches(companyId, { signal }));
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<Branch | null>(null);
  const canCreate = can('branches', 'create');
  const canEdit = can('branches', 'edit');

  const addButton = canCreate ? (
    <Button icon={<PlusIcon size={18} aria-hidden />} onClick={() => setCreating(true)}>
      شعبهٔ جدید
    </Button>
  ) : null;

  return (
    <>
      <PageHeader
        inlineActions
        icon={<GitBranchIcon size={24} />}
        title="شعبه‌ها"
        actions={addButton}
      />
      <TableToolbarScope><Panel aria-label="شعبه‌های شرکت" className="flex flex-col gap-4">
        {can('branches', 'export') ? (
          <TableExchange><WorkbookExportLink companyId={companyId} kind="branches" /></TableExchange>
        ) : null}
        {branches.data === undefined && branches.loading ? (
          <SkeletonRows rows={3} />
        ) : branches.data === undefined ? (
          <ErrorState
            message={errorMessage(branches.error)}
            action={
              <Button variant="secondary" onClick={branches.reload}>
                تلاش دوباره
              </Button>
            }
          />
        ) : <Table stickyFirstColumn searchScope="all" caption="شعبه‌های شرکت با کد و وضعیت" emptyContent={<EmptyState
            icon={<GitBranchIcon size={40} />}
            title="هنوز شعبه‌ای تعریف نشده است"
            description="اگر شرکت فقط یک محل فعالیت دارد، به شعبه نیازی نیست و همهٔ اعضا دامنهٔ «همهٔ شعبه‌ها» دارند."
          />}>
            <THead>
              <tr>
                <TH>کد</TH>
                <TH>نام</TH>
                <TH>وضعیت</TH>
                {canEdit ? (
                  <TH className="w-px">
                    <span className="sr-only">عملیات</span>
                  </TH>
                ) : null}
              </tr>
            </THead>
            <tbody>
              {!(branches.data.length === 0) ? branches.data.map((branch) => (
                <TR key={branch.id}>
                  <TD>
                    <span dir="ltr" className="font-mono">
                      {branch.code}
                    </span>
                  </TD>
                  <TD className="font-medium">{branch.name}</TD>
                  <TD>{branch.is_active ? <Badge tone="success">فعال</Badge> : <Badge>غیرفعال</Badge>}</TD>
                  {canEdit ? (
                    <TD className="text-end w-px whitespace-nowrap">
                      <RowActions label={`عملیات ${branch.name}`} actions={[{
                        id: 'edit', label: 'ویرایش', icon: <PencilSimpleIcon size={16} />,
                        onSelect: () => setEditing(branch),
                      }]} />
                    </TD>
                  ) : null}
                </TR>
              )) : null}
            </tbody>
          </Table>}
      </Panel></TableToolbarScope>
      <DialogPresence>{(canCreate && creating) || (canEdit && editing) ? (
        <BranchDialog
          key={editing?.id ?? 'new'}
          branch={editing}
          onConflict={branches.reload}
          onClose={() => {
            setCreating(false);
            setEditing(null);
          }}
          onSaved={(saved) => {
            const rows = branches.data ?? [];
            branches.setData(editing
              ? rows.map((item) => item.id === saved.id ? saved : item)
              : [...rows, saved]);
            setCreating(false);
            setEditing(null);
          }}
        />
      ) : null}</DialogPresence>
    </>
  );
}

function BranchDialog({
  branch,
  onConflict,
  onClose,
  onSaved,
}: {
  branch: Branch | null;
  onConflict: () => void;
  onClose: () => void;
  onSaved: (branch: Branch) => void;
}) {
  const toast = useToast();
  const form = useBranchForm(branch, onConflict);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const saved = await form.save();
    if (saved) {
      toast.success(branch ? `شعبهٔ «${saved.name}» ذخیره شد.` : `شعبهٔ «${saved.name}» ساخته شد.`);
      onSaved(saved);
    }
  }

  return (
    <Dialog
      open
      onClose={form.busy ? () => undefined : onClose}
      title={branch ? `ویرایش شعبهٔ ${branch.name}` : 'ساخت شعبه'}
      icon={branch ? <PencilSimpleIcon size={22} /> : <GitBranchIcon size={22} />}
    >
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        {branch ? (
          <div className="flex flex-col gap-1">
            <span className="text-xs text-muted">کد شعبه</span>
            <span dir="ltr" className="text-start font-mono">{branch.code}</span>
          </div>
        ) : (
          <TextField
            id="branch-code"
            label="کد شعبه"
            icon={<HashIcon size={18} />}
            required
            ltr
            data-initial-focus
            maxLength={20}
            hint="کد پس از ساخت تغییر نمی‌کند."
            value={form.code}
            onChange={(event) => form.setCode(event.target.value)}
            error={form.fieldErrors.code}
          />
        )}
        <TextField
          id="branch-name"
          label="نام شعبه"
          icon={<TextAaIcon size={18} />}
          required
          data-initial-focus={branch ? true : undefined}
          maxLength={200}
          value={form.name}
          onChange={(event) => form.setName(event.target.value)}
          error={form.fieldErrors.name}
        />
        {branch ? (
          <Switch
            id="branch-active"
            label="شعبهٔ فعال"
            description={
              branch.is_active && !form.canDeactivate
                ? 'برای غیرفعال کردن شعبه به مجوز حذف شعبه نیاز دارید.'
                : 'شعبهٔ غیرفعال برای عضویت‌ها و سند‌های تازه انتخاب نمی‌شود؛ سابقهٔ آن حفظ می‌شود.'
            }
            checked={form.active}
            disabled={branch.is_active && !form.canDeactivate}
            onCheckedChange={form.setActive}
          />
        ) : null}
        <FormMessage>{form.formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
          <Button variant="cancel" onClick={onClose} disabled={form.busy}>
            انصراف
          </Button>
          <Button
            type="submit"
            busy={form.busy}
            busyLabel={branch ? 'در حال ذخیره' : 'در حال ساخت'}
            disabled={!!branch && !form.dirty}
          >
            {branch ? 'ذخیرهٔ شعبه' : 'ساخت شعبه'}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

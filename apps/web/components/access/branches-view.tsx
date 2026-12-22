'use client';

import { GitBranchIcon } from '@phosphor-icons/react/dist/csr/GitBranch';
import { HashIcon } from '@phosphor-icons/react/dist/csr/Hash';
import { PencilSimpleIcon } from '@phosphor-icons/react/dist/csr/PencilSimple';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { TextAaIcon } from '@phosphor-icons/react/dist/csr/TextAa';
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
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { isApiError } from '@/lib/api/client';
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
        icon={<GitBranchIcon size={24} weight="duotone" />}
        title="شعبه‌ها"
        description="شعبه‌های شرکت برای دامنهٔ دسترسی اعضا و گزارش‌ها"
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
            icon={<GitBranchIcon size={40} weight="duotone" />}
            title="هنوز شعبه‌ای تعریف نشده است"
            description="اگر شرکت فقط یک محل فعالیت دارد، به شعبه نیازی نیست و همهٔ اعضا دامنهٔ «همهٔ شعبه‌ها» دارند."
            action={addButton}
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
      {canCreate ? (
        <CreateBranchDialog
          open={creating}
          onClose={() => setCreating(false)}
          onCreated={(branch) => branches.setData([...(branches.data ?? []), branch])}
        />
      ) : null}
      <DialogPresence>{editing ? (
        <EditBranchDialog
          key={`${editing.id}:${editing.version}`}
          branch={editing}
          onClose={() => setEditing(null)}
          onSaved={(saved) => {
            branches.setData((branches.data ?? []).map((item) => (item.id === saved.id ? saved : item)));
            setEditing(null);
          }}
          onConflict={() => {
            setEditing(null);
            branches.reload();
          }}
        />
      ) : null}</DialogPresence>
    </>
  );
}

function CreateBranchDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (branch: Branch) => void;
}) {
  const { company } = useCompany();
  const toast = useToast();
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('branch');

  function close() {
    if (busy) return;
    clearErrors();
    onClose();
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const errors: Record<string, string> = {};
    if (!code.trim()) errors.code = 'کد شعبه را وارد کنید.';
    if (!name.trim()) errors.name = 'نام شعبه را وارد کنید.';
    if (Object.keys(errors).length) return reject(errors);
    const branch = await submit(() => accessApi.createBranch(company.company_id, { code: code.trim(), name: name.trim() }));
    if (!branch) return;
    toast.success(`شعبهٔ «${branch.name}» ساخته شد.`);
    onCreated(branch);
    setCode('');
    setName('');
    onClose();
  }

  return (
    <Dialog open={open} onClose={close} title="ساخت شعبه" icon={<GitBranchIcon size={22} weight="duotone" />}>
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        <TextField
          id="branch-code"
          label="کد شعبه"
          icon={<HashIcon size={18} />}
          required
          ltr
          data-initial-focus
          maxLength={20}
          hint="کد پس از ساخت تغییر نمی‌کند."
          value={code}
          onChange={(event) => setCode(event.target.value)}
          error={fieldErrors.code}
        />
        <TextField
          id="branch-name"
          label="نام شعبه"
          icon={<TextAaIcon size={18} />}
          required
          maxLength={200}
          value={name}
          onChange={(event) => setName(event.target.value)}
          error={fieldErrors.name}
        />
        <FormMessage>{formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
          <Button variant="secondary" onClick={close} disabled={busy}>
            انصراف
          </Button>
          <Button type="submit" busy={busy} busyLabel="در حال ساخت">
            ساخت شعبه
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function EditBranchDialog({
  branch,
  onClose,
  onSaved,
  onConflict,
}: {
  branch: Branch;
  onClose: () => void;
  onSaved: (branch: Branch) => void;
  onConflict: () => void;
}) {
  const { company, can } = useCompany();
  const toast = useToast();
  const [name, setName] = useState(branch.name);
  const [active, setActive] = useState(branch.is_active);
  const { busy, fieldErrors, formError, submit, reject } = useFormSubmit('branch-edit');
  const canDeactivate = can('branches', 'delete');
  const dirty = name.trim() !== branch.name || active !== branch.is_active;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!name.trim()) return reject({ name: 'نام شعبه را وارد کنید.' });
    let conflicted = false;
    const saved = await submit(async () => {
      try {
        return await accessApi.updateBranch(company.company_id, branch.id, {
          version: branch.version,
          name: name.trim() !== branch.name ? name.trim() : undefined,
          is_active: active !== branch.is_active ? active : undefined,
        });
      } catch (error) {
        if (isApiError(error) && error.status === 409) conflicted = true;
        throw error;
      }
    });
    if (saved) {
      toast.success(`شعبهٔ «${saved.name}» ذخیره شد.`);
      onSaved(saved);
    } else if (conflicted) {
      toast.error('این شعبه در این فاصله تغییر کرده است. فهرست تازه بارگذاری شد؛ دوباره ویرایش کنید.');
      onConflict();
    }
  }

  return (
    <Dialog open onClose={busy ? () => undefined : onClose} title={`ویرایش شعبهٔ ${branch.name}`} icon={<PencilSimpleIcon size={22} weight="duotone" />}>
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        <div className="flex flex-col gap-1">
          <span className="text-xs text-muted">کد شعبه</span>
          <span dir="ltr" className="text-start font-mono">
            {branch.code}
          </span>
        </div>
        <TextField
          id="branch-edit-name"
          label="نام شعبه"
          icon={<TextAaIcon size={18} />}
          required
          data-initial-focus
          maxLength={200}
          value={name}
          onChange={(event) => setName(event.target.value)}
          error={fieldErrors.name}
        />
        <Switch
          id="branch-edit-active"
          label="شعبهٔ فعال"
          description={
            branch.is_active && !canDeactivate
              ? 'برای غیرفعال کردن شعبه به مجوز حذف شعبه نیاز دارید.'
              : 'شعبهٔ غیرفعال برای عضویت‌ها و سند‌های تازه انتخاب نمی‌شود؛ سابقهٔ آن حفظ می‌شود.'
          }
          checked={active}
          disabled={branch.is_active && !canDeactivate}
          onCheckedChange={setActive}
        />
        <FormMessage>{formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            انصراف
          </Button>
          <Button type="submit" busy={busy} busyLabel="در حال ذخیره" disabled={!dirty}>
            ذخیرهٔ شعبه
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

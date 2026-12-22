'use client';

import { GitBranchIcon } from '@phosphor-icons/react/dist/csr/GitBranch';
import { HashIcon } from '@phosphor-icons/react/dist/csr/Hash';
import { MapPinIcon } from '@phosphor-icons/react/dist/csr/MapPin';
import { PencilSimpleIcon } from '@phosphor-icons/react/dist/csr/PencilSimple';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { ReceiptIcon } from '@phosphor-icons/react/dist/csr/Receipt';
import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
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
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { isApiError } from '@/lib/api/client';
import { companyApi, type TaxUnit } from '@/lib/api/company';
import { errorMessage } from '@/lib/api/messages';
import type { Branch } from '@/lib/api/types';

const CONFLICT = 'واحد مالیاتی این شعبه در این فاصله تغییر کرده است. فهرست تازه بارگذاری شد؛ دوباره ویرایش کنید.';

type Editing = { mode: 'create' } | { mode: 'edit'; unit: TaxUnit };

export function TaxUnitsView() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const units = useResource(`tax-units:${companyId}`, (signal) => companyApi.taxUnits(companyId, { signal }));
  const canEdit = can('company_settings', 'edit');
  // Choosing a branch for a new unit needs the branch list, which has its own permission.
  const canPickBranch = canEdit && can('branches', 'view');
  const [editing, setEditing] = useState<Editing | null>(null);

  const addButton = canPickBranch ? (
    <Button icon={<PlusIcon size={18} aria-hidden />} onClick={() => setEditing({ mode: 'create' })}>
      واحد مالیاتی جدید
    </Button>
  ) : null;

  return (
    <>
      <PageHeader
        icon={<ReceiptIcon size={24} weight="duotone" />}
        title="واحد‌های مالیاتی شعبه"
        description="کد شعبهٔ مالیاتی و نشانی شعبه‌هایی که جداگانه در سامانهٔ مالیاتی ثبت شده‌اند"
        actions={addButton}
      />
      <TableToolbarScope><Panel aria-label="واحد‌های مالیاتی شعبه" className="flex flex-col gap-4">
        {can('company_settings', 'export') ? (
          <TableExchange><WorkbookExportLink companyId={companyId} kind="tax-units" /></TableExchange>
        ) : null}
        {units.data === undefined && units.error ? (
          <ErrorState
            message={errorMessage(units.error)}
            action={
              <Button variant="secondary" onClick={units.reload}>
                تلاش دوباره
              </Button>
            }
          />
        ) : units.data === undefined ? (
          <SkeletonRows rows={3} />
        ) : <Table stickyFirstColumn searchScope="all" caption="واحد‌های مالیاتی شعبه با کد و نشانی" emptyContent={<EmptyState
            icon={<ReceiptIcon size={40} weight="duotone" />}
            title="هنوز واحد مالیاتی شعبه‌ای ثبت نشده است"
            description="اگر شعبه‌ها کد مالیاتی جداگانه ندارند، اسناد با هویت مالیاتی خود شرکت صادر می‌شوند."
            action={addButton}
          />}>
            <THead>
              <tr>
                <TH>شعبه</TH>
                <TH>کد شعبهٔ مالیاتی</TH>
                <TH>کد پستی</TH>
                <TH>نشانی</TH>
                {canEdit ? (
                  <TH className="w-px">
                    <span className="sr-only">عملیات</span>
                  </TH>
                ) : null}
              </tr>
            </THead>
            <tbody>
              {!(units.data.length === 0) ? units.data.map((unit) => (
                <TR key={unit.branch_id}>
                  <TD className="font-medium">
                    {unit.branch_name}{' '}
                    <span dir="ltr" className="whitespace-nowrap font-mono text-xs text-muted">
                      {unit.branch_code}
                    </span>
                  </TD>
                  <TD>
                    <span dir="ltr" className="whitespace-nowrap font-mono tabular-nums">
                      {unit.tax_branch_code}
                    </span>
                  </TD>
                  <TD>
                    {unit.postal_code ? (
                      <span dir="ltr" className="whitespace-nowrap font-mono tabular-nums">
                        {unit.postal_code}
                      </span>
                    ) : (
                      <span className="text-muted">ندارد</span>
                    )}
                  </TD>
                  <TD className="max-w-64 truncate text-muted" title={unit.address ?? undefined}>
                    {unit.address || 'ندارد'}
                  </TD>
                  {canEdit ? (
                    <TD className="text-end w-px whitespace-nowrap">
                      <RowActions label={`عملیات ${unit.branch_name}`} actions={[{
                        id: 'edit', label: 'ویرایش', icon: <PencilSimpleIcon size={16} />,
                        onSelect: () => setEditing({ mode: 'edit', unit }),
                      }]} />
                    </TD>
                  ) : null}
                </TR>
              )) : null}
            </tbody>
          </Table>}
        {!canEdit ? <p className="text-sm text-muted">مجوز ویرایش واحد‌های مالیاتی را ندارید.</p> : null}
      </Panel></TableToolbarScope>
      <DialogPresence>{editing ? (
        <TaxUnitDialog
          key={editing.mode === 'edit' ? `${editing.unit.branch_id}:${editing.unit.version}` : 'create'}
          unit={editing.mode === 'edit' ? editing.unit : null}
          existing={units.data ?? []}
          onClose={() => setEditing(null)}
          onSaved={(saved) => {
            const rest = (units.data ?? []).filter((item) => item.branch_id !== saved.branch_id);
            units.setData([...rest, saved].sort((a, b) => a.tax_branch_code.localeCompare(b.tax_branch_code)));
            setEditing(null);
          }}
          onConflict={() => {
            setEditing(null);
            units.reload();
          }}
        />
      ) : null}</DialogPresence>
    </>
  );
}

function TaxUnitDialog({
  unit,
  existing,
  onClose,
  onSaved,
  onConflict,
}: {
  unit: TaxUnit | null;
  existing: TaxUnit[];
  onClose: () => void;
  onSaved: (unit: TaxUnit) => void;
  onConflict: () => void;
}) {
  const { company } = useCompany();
  const companyId = company.company_id;
  const toast = useToast();
  const creating = unit === null;
  const branches = useResource(creating ? `branches:${companyId}` : null, (signal) =>
    accessApi.listBranches(companyId, { signal }),
  );
  const [branchId, setBranchId] = useState('');
  const [code, setCode] = useState(unit?.tax_branch_code ?? '');
  const [postal, setPostal] = useState(unit?.postal_code ?? '');
  const [address, setAddress] = useState(unit?.address ?? '');
  const { busy, fieldErrors, formError, submit, reject } = useFormSubmit('tax-unit');

  const taken = new Set(existing.map((item) => item.branch_id));
  const available: Branch[] = (branches.data ?? []).filter((branch) => branch.is_active && !taken.has(branch.id));
  const dirty = creating
    ? true
    : code.trim() !== unit.tax_branch_code || postal.trim() !== (unit.postal_code ?? '') || address.trim() !== (unit.address ?? '');

  function close() {
    if (!busy) onClose();
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const errors: Record<string, string> = {};
    if (creating && !branchId) errors.branch_id = 'شعبه را انتخاب کنید.';
    if (!code.trim()) errors.tax_branch_code = 'کد شعبهٔ مالیاتی را وارد کنید.';
    if (Object.keys(errors).length) return reject(errors);
    let conflicted = false;
    const target = creating ? branchId : unit.branch_id;
    const saved = await submit(async () => {
      try {
        return await companyApi.setTaxUnit(companyId, target, {
          version: creating ? 0 : unit.version,
          tax_branch_code: code.trim(),
          postal_code: postal.trim() || null,
          address: address.trim() || null,
        });
      } catch (error) {
        if (isApiError(error) && error.status === 409 && !error.field) conflicted = true;
        throw error;
      }
    });
    if (saved) {
      toast.success(`واحد مالیاتی «${saved.branch_name}» ذخیره شد.`);
      onSaved(saved);
    } else if (conflicted) {
      toast.error(CONFLICT);
      onConflict();
    }
  }

  return (
    <Dialog
      open
      onClose={close}
      title={creating ? 'واحد مالیاتی جدید' : `واحد مالیاتی ${unit.branch_name}`}
      icon={<ReceiptIcon size={22} weight="duotone" />}
    >
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        {creating ? (
          branches.data === undefined && branches.error ? (
            <FormMessage>{errorMessage(branches.error)}</FormMessage>
          ) : branches.data === undefined ? (
            <SkeletonRows rows={1} />
          ) : available.length === 0 ? (
            <p className="rounded-control bg-canvas px-3 py-2 text-sm leading-6 text-muted">
              همهٔ شعبه‌های فعال واحد مالیاتی دارند. برای شعبهٔ تازه، اول آن را در «شعبه‌ها» بسازید.
            </p>
          ) : (
            <SelectField
              id="tax-unit-branch_id"
              label="شعبه"
              icon={<GitBranchIcon size={18} />}
              required
              data-initial-focus
              placeholder="انتخاب شعبه"
              options={available.map((branch) => ({ value: branch.id, label: `${branch.name} (${branch.code})` }))}
              value={branchId}
              onChange={(event) => setBranchId(event.target.value)}
              error={fieldErrors.branch_id}
            />
          )
        ) : (
          <div className="flex flex-col gap-1">
            <span className="text-xs text-muted">شعبه</span>
            <span className="font-medium">
              {unit.branch_name}{' '}
              <span dir="ltr" className="font-mono text-xs text-muted">
                {unit.branch_code}
              </span>
            </span>
          </div>
        )}
        <TextField
          id="tax-unit-tax_branch_code"
          label="کد شعبهٔ مالیاتی"
          icon={<HashIcon size={18} />}
          required
          ltr
          inputMode="numeric"
          maxLength={20}
          data-initial-focus={creating ? undefined : true}
          hint="حداکثر ۱۰ رقم، همان‌طور که در سامانهٔ مالیاتی ثبت شده است."
          value={code}
          onChange={(event) => setCode(event.target.value)}
          error={fieldErrors.tax_branch_code}
        />
        <TextField
          id="tax-unit-postal_code"
          label="کد پستی"
          icon={<HashIcon size={18} />}
          ltr
          inputMode="numeric"
          maxLength={40}
          hint="۱۰ رقم"
          value={postal}
          onChange={(event) => setPostal(event.target.value)}
          error={fieldErrors.postal_code}
        />
        <TextField
          id="tax-unit-address"
          label="نشانی"
          icon={<MapPinIcon size={18} />}
          maxLength={500}
          value={address}
          onChange={(event) => setAddress(event.target.value)}
          error={fieldErrors.address}
        />
        <FormMessage>{formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
          <Button variant="secondary" onClick={close} disabled={busy}>
            انصراف
          </Button>
          <Button
            type="submit"
            busy={busy}
            busyLabel="در حال ذخیره"
            disabled={!dirty || (creating && available.length === 0)}
          >
            ذخیره
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

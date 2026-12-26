'use client';

import { BranchingPathsDownIcon as GitBranchIcon } from '@solar-icons/react/line-duotone/branching-paths-down';
import { HashtagIcon as HashIcon } from '@solar-icons/react/linear/hashtag';
import { MapPointIcon as MapPinIcon } from '@solar-icons/react/line-duotone/map-point';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { BillListIcon as ReceiptIcon } from '@solar-icons/react/line-duotone/bill-list';
import { ShieldCheckIcon } from '@solar-icons/react/bold-duotone/shield-check';
import { useId, useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog, DialogPresence } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { TabContent } from '@/components/ui/section-tabs';
import { SelectField, ViewTabs } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import {
  unitLabels, useBranchUnitForm, useBranchUnits, type UnitKind, type UnitRow,
} from '@/hooks/use-branch-units';
import { errorMessage } from '@/lib/api/messages';

const tabs = [
  { value: 'tax', label: 'مالیاتی' },
  { value: 'insurance', label: 'بیمه' },
] as const;

export function BranchUnitsView() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const id = useId();
  const [kind, setKind] = useState<UnitKind>('tax');
  const [editing, setEditing] = useState<{ unit: UnitRow | null } | null>(null);
  const units = useBranchUnits(companyId, kind);
  const canEdit = can('tax_units', 'edit');
  const canCreate = canEdit && can('branches', 'view');
  const { name, code } = unitLabels[kind];
  const Icon = kind === 'tax' ? ReceiptIcon : ShieldCheckIcon;

  return (
    <>
      <PageHeader
        inlineActions
        icon={<Icon size={24} />}
        title="واحدهای مالیاتی و بیمه"
        actions={canCreate ? (
          <Button
            icon={<PlusIcon size={18} aria-hidden />}
            disabled={!units.data || units.loading}
            onClick={() => setEditing({ unit: null })}
          >
            {name} جدید
          </Button>
        ) : null}
      />
      <ViewTabs label="نوع واحد" value={kind} options={tabs} onChange={setKind} panelIdPrefix={id} />
      <TabContent value={kind}>
        {tabs.map((tab) => (
          <div
            key={tab.value}
            role="tabpanel"
            id={`${id}-panel-${tab.value}`}
            aria-labelledby={`${id}-tab-${tab.value}`}
            hidden={tab.value !== kind}
          >
            {tab.value === kind ? (
              <TableToolbarScope>
                <Panel aria-label={name} className="flex flex-col gap-4">
                  {can('tax_units', 'export') ? (
                    <TableExchange>
                      <WorkbookExportLink companyId={companyId} kind={`${kind}-units`} />
                    </TableExchange>
                  ) : null}
                  {units.error ? (
                    <ErrorState
                      message={errorMessage(units.error)}
                      action={<Button variant="secondary" onClick={units.reload}>تلاش دوباره</Button>}
                    />
                  ) : !units.data ? (
                    <SkeletonRows rows={3} />
                  ) : (
                    <Table
                      stickyFirstColumn
                      searchScope="all"
                      caption={`${name} شعبه‌ها`}
                      emptyContent={<EmptyState icon={<Icon size={40} />} title={`هنوز ${name} ثبت نشده است`} />}
                    >
                      <THead>
                        <tr>
                          <TH>شعبه</TH>
                          <TH>{code}</TH>
                          {kind === 'tax' ? <TH>نشانی مالیاتی</TH> : null}
                          {canEdit ? <TH className="w-px"><span className="sr-only">عملیات</span></TH> : null}
                        </tr>
                      </THead>
                      <tbody>
                        {units.data.map((unit) => (
                          <TR key={unit.branch_id}>
                            <TD className="font-medium">
                              {unit.branch_name}{' '}
                              <span dir="ltr" className="whitespace-nowrap font-mono text-xs text-muted">
                                {unit.branch_code}
                              </span>
                            </TD>
                            <TD>
                              <span dir="ltr" className="whitespace-nowrap font-mono tabular-nums">{unit.code}</span>
                            </TD>
                            {kind === 'tax' ? (
                              <TD className="max-w-64 truncate text-muted" title={unit.address ?? undefined}>
                                {unit.address || 'ندارد'}
                              </TD>
                            ) : null}
                            {canEdit ? (
                              <TD className="w-px whitespace-nowrap text-end">
                                <RowActions label={`عملیات ${unit.branch_name}`} actions={[{
                                  id: 'edit', label: 'ویرایش', icon: <PencilSimpleIcon size={16} />,
                                  onSelect: () => setEditing({ unit }),
                                }]} />
                              </TD>
                            ) : null}
                          </TR>
                        ))}
                      </tbody>
                    </Table>
                  )}
                </Panel>
              </TableToolbarScope>
            ) : null}
          </div>
        ))}
      </TabContent>
      <DialogPresence>
        {editing ? (
          <UnitDialog
            key={`${kind}:${editing.unit?.branch_id ?? 'new'}`}
            companyId={companyId}
            kind={kind}
            unit={editing.unit}
            existing={units.data ?? []}
            onClose={() => setEditing(null)}
            onReload={units.reload}
          />
        ) : null}
      </DialogPresence>
    </>
  );
}

function UnitDialog({ companyId, kind, unit, existing, onClose, onReload }: {
  companyId: string;
  kind: UnitKind;
  unit: UnitRow | null;
  existing: UnitRow[];
  onClose: () => void;
  onReload: () => void;
}) {
  const toast = useToast();
  const form = useBranchUnitForm(companyId, kind, unit, existing, onReload);
  const { name, code, field } = unitLabels[kind];
  const isTax = kind === 'tax';

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const saved = await form.save();
    if (saved) {
      toast.success(`${name} «${saved.branch_name}» ذخیره شد.`);
      onReload();
      onClose();
    }
  }

  return (
    <Dialog
      open
      onClose={form.busy ? () => undefined : onClose}
      title={unit ? `ویرایش ${name} ${unit.branch_name}` : `${name} جدید`}
      icon={isTax ? <ReceiptIcon size={22} /> : <ShieldCheckIcon size={22} />}
    >
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        {unit ? (
          <div className="flex flex-col gap-1">
            <span className="text-xs text-muted">شعبه</span>
            <span className="font-medium">
              {unit.branch_name}{' '}
              <span dir="ltr" className="font-mono text-xs text-muted">{unit.branch_code}</span>
            </span>
          </div>
        ) : form.branches.error ? (
          <>
            <FormMessage>{errorMessage(form.branches.error)}</FormMessage>
            <Button variant="secondary" onClick={form.branches.reload}>تلاش دوباره</Button>
          </>
        ) : form.branches.loading ? (
          <SkeletonRows rows={1} />
        ) : !form.available.length ? (
          <p className="text-sm text-muted">
            {form.branches.data?.some((branch) => branch.is_active)
              ? `همهٔ شعبه‌های فعال ${name} دارند.`
              : 'ابتدا یک شعبهٔ فعال در «شعبه‌ها» تعریف کنید.'}
          </p>
        ) : (
          <SelectField
            id="branch-unit-branch_id"
            label="شعبه"
            icon={<GitBranchIcon size={18} />}
            required
            data-initial-focus
            placeholder="انتخاب شعبه"
            options={form.available.map((branch) => ({ value: branch.id, label: `${branch.name} (${branch.code})` }))}
            value={form.branchId}
            onChange={(event) => form.setBranchId(event.target.value)}
            error={form.fieldErrors.branch_id}
          />
        )}
        <TextField
          id={`branch-unit-${field}`}
          label={code}
          icon={<HashIcon size={18} />}
          required
          ltr
          data-initial-focus={!!unit || undefined}
          inputMode={isTax ? 'numeric' : 'text'}
          maxLength={isTax ? 20 : 40}
          hint={isTax ? 'حداکثر ۱۰ رقم، مطابق ثبت در سامانهٔ مالیاتی.' : undefined}
          value={form.code}
          onChange={(event) => form.setCode(event.target.value)}
          error={form.fieldErrors[field]}
        />
        {isTax ? (
          <TextField
            id="branch-unit-address"
            label="نشانی مالیاتی"
            icon={<MapPinIcon size={18} />}
            maxLength={500}
            value={form.address}
            onChange={(event) => form.setAddress(event.target.value)}
            error={form.fieldErrors.address}
          />
        ) : null}
        <FormMessage>{form.formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
          <Button variant="cancel" onClick={onClose} disabled={form.busy}>انصراف</Button>
          <Button type="submit" busy={form.busy} busyLabel="در حال ذخیره" disabled={!form.canSave}>
            ذخیره
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

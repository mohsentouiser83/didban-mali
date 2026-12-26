'use client';

import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { RulerIcon } from '@solar-icons/react/line-duotone/ruler';
import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog, DialogPresence } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { matchesColumn, normalizeTableText, type ColumnFilter } from '@/components/ui/table-data';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { masterApi, type MeasurementUnit } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';

export function UnitsView() {
  const { company, access, can } = useCompany();
  const companyId = company.company_id;
  const units = useResource(`units:${companyId}`, signal => masterApi.units(companyId, signal));
  const canCreate = can('items', 'create') && access?.branch_scope === 'all';
  const canComplete = can('items', 'edit') && access?.branch_scope === 'all';
  const [dialog, setDialog] = useState<{ parent?: MeasurementUnit; child?: MeasurementUnit } | null>(null);
  const [open, setOpen] = useState(() => new Set<string>());
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState<ColumnFilter>({ query: '' });
  const [factorFilter, setFactorFilter] = useState<ColumnFilter>({ query: '' });
  const rows = units.data ?? [];
  const byId = new Map(rows.map(row => [row.id, row]));
  const matches = new Set(rows.filter(unit =>
    normalizeTableText(unit.name).includes(normalizeTableText(search)) &&
    matchesColumn(unit.name, filter, 'text') &&
    matchesColumn(unit.base_quantity ?? '', factorFilter, 'amount')));
  const parents = new Set([...matches].map(unit => unit.parent_id));
  const visible = rows.filter(unit => parents.has(unit.id) || matches.has(unit));

  function saved(unit: MeasurementUnit) {
    setDialog(null);
    const parentId = unit.parent_id;
    if (parentId) setOpen(previous => new Set(previous).add(parentId));
    units.reload();
  }

  return (
    <>
      <PageHeader inlineActions title="واحدها" icon={<RulerIcon size={24} />} actions={canCreate && (
        <Button icon={<PlusIcon size={18} />} onClick={() => setDialog({})}>افزودن واحد پایه</Button>
      )} />
      <Panel aria-label="واحدها" className="space-y-4">
        {units.error ? (
          <ErrorState message={errorMessage(units.error)}
            action={<Button variant="secondary" onClick={units.reload}>تلاش دوباره</Button>} />
        ) : !units.data ? <SkeletonRows rows={3} /> : (
          <Table tree stickyFirstColumn caption="واحدها" treeExpansion={{ open, onChange: setOpen }}
            serverSearch={{ value: search, onChange: setSearch }}
            serverFilters={{
              0: { condition: filter, onConditionChange: setFilter },
              1: { condition: factorFilter, onConditionChange: setFactorFilter, exact: true },
            }}
            actions={can('items', 'export') && (
              <WorkbookExportLink companyId={companyId} kind="units" filters={{
                search: search || undefined, unit_name: filter.query || undefined,
                unit_exact: filter.operator === 'equals' ? 1 : undefined,
                unit_factor: parseOrderDecimal(factorFilter.query) ?? undefined,
              }} />
            )}
            emptyContent={rows.length ? undefined : <EmptyState title="واحدی ثبت نشده است" />}>
            <THead><tr>
              <TH type="text">نام واحد</TH>
              <TH type="amount">ضریب تبدیل</TH>
              {(canCreate || canComplete) && <TH className="w-px"><span className="sr-only">عملیات ردیف</span></TH>}
            </tr></THead>
            <tbody>{visible.map(unit => (
              <TR key={unit.id} treeNode={{ id: unit.id, parentId: unit.parent_id, label: unit.name }}>
                <TD className={unit.parent_id ? 'break-all' : 'break-all font-medium'}>{unit.name}</TD>
                <TD className="whitespace-nowrap tabular-nums" value={unit.base_quantity ?? ''}>
                  {unit.base_quantity ? formatOrderQuantity(unit.base_quantity) : unit.parent_id ? 'ثبت نشده' : '—'}
                </TD>
                {(canCreate || canComplete) && <TD className="w-px text-end">
                  {canCreate && !unit.parent_id && <RowActions label={`عملیات ${unit.name}`} actions={[{
                    id: 'add-child', label: 'افزودن واحد فرعی', icon: <PlusIcon size={16} />,
                    onSelect: () => setDialog({ parent: unit }),
                  }]} />}
                  {canComplete && unit.parent_id && !unit.base_quantity && (
                    <RowActions label={`عملیات ${unit.name}`} actions={[{
                      id: 'set-factor', label: 'ثبت ضریب تبدیل', icon: <PlusIcon size={16} />,
                      onSelect: () => setDialog({ parent: byId.get(unit.parent_id!), child: unit }),
                    }]} />
                  )}
                </TD>}
              </TR>
            ))}</tbody>
          </Table>
        )}
      </Panel>
      <DialogPresence>{dialog && (
        <UnitDialog companyId={companyId} {...dialog} onSaved={saved} onClose={() => setDialog(null)} />
      )}</DialogPresence>
    </>
  );
}

function UnitDialog({ companyId, parent, child, onClose, onSaved }: {
  companyId: string;
  parent?: MeasurementUnit;
  child?: MeasurementUnit;
  onClose: () => void;
  onSaved: (unit: MeasurementUnit) => void;
}) {
  const [name, setName] = useState(child?.name ?? '');
  const [factor, setFactor] = useState('');
  const quantity = parseOrderDecimal(factor);
  const { busy, fieldErrors, formError, submit, reject } = useFormSubmit('unit');

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!name.trim()) return reject({ name: 'نام واحد را وارد کنید.' });
    if (parent && (!quantity || quantity === '0')) {
      return reject({ base_quantity: 'ضریب مثبت با حداکثر ۶ رقم اعشار وارد کنید.' });
    }
    const saved = await submit(() => child && quantity
      ? masterApi.setUnitFactor(companyId, child.id, quantity)
      : masterApi.createUnit(companyId, name.trim(), parent?.id ?? null, quantity));
    if (saved) onSaved(saved);
  }

  return (
    <Dialog open title={child ? 'ثبت ضریب تبدیل' : parent ? 'افزودن واحد فرعی' : 'افزودن واحد پایه'}
      onClose={busy ? () => undefined : onClose}>
      <form noValidate onSubmit={save} className="grid gap-4">
        {parent && <dl className="flex items-center gap-2 text-sm">
          <dt className="text-muted">واحد پایه</dt><dd className="font-medium">{parent.name}</dd>
        </dl>}
        {child ? <dl className="flex items-center gap-2 text-sm">
          <dt className="text-muted">واحد فرعی</dt><dd className="font-medium">{child.name}</dd>
        </dl> : <TextField id="unit-name" label={parent ? 'نام واحد فرعی' : 'نام واحد پایه'}
          required data-initial-focus maxLength={40} disabled={busy} value={name}
          error={fieldErrors.name} onChange={event => setName(event.target.value)} />}
        {parent && <TextField id="unit-base_quantity" label="ضریب تبدیل" required
          data-initial-focus={child ? true : undefined} inputMode="decimal" disabled={busy}
          value={factor} error={fieldErrors.base_quantity} onChange={event => setFactor(event.target.value)}
          hint={`هر ۱ ${name.trim() || 'واحد فرعی'} برابر با ${quantity && quantity !== '0' ? formatOrderQuantity(quantity) : '…'} ${parent.name} است.`} />}
        <FormMessage>{formError}</FormMessage>
        <div className="flex justify-end gap-2">
          <Button variant="cancel" disabled={busy} onClick={onClose}>انصراف</Button>
          <Button type="submit" busy={busy} busyLabel="در حال ذخیره">ذخیره</Button>
        </div>
      </form>
    </Dialog>
  );
}

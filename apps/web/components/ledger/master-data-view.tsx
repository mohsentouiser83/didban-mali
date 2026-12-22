'use client';

import { ArchiveIcon } from '@phosphor-icons/react/dist/csr/Archive';
import { BuildingsIcon } from '@phosphor-icons/react/dist/csr/Buildings';
import { CheckCircleIcon } from '@phosphor-icons/react/dist/csr/CheckCircle';
import { CurrencyCircleDollarIcon } from '@phosphor-icons/react/dist/csr/CurrencyCircleDollar';
import { HashIcon } from '@phosphor-icons/react/dist/csr/Hash';
import { ListBulletsIcon } from '@phosphor-icons/react/dist/csr/ListBullets';
import { PencilSimpleIcon } from '@phosphor-icons/react/dist/csr/PencilSimple';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { RulerIcon } from '@phosphor-icons/react/dist/csr/Ruler';
import { TextAaIcon } from '@phosphor-icons/react/dist/csr/TextAa';
import { useState, type FormEvent } from 'react';

import { CounterpartyProfileDialog } from './counterparty-profile-dialog';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DialogPresence, ConfirmDialog, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { CheckboxField, SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { VersionReview } from '@/components/ui/version-review';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { ItemProfileDialog } from '@/components/inventory/item-profile-dialog';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { isApiError } from '@/lib/api/client';
import { masterApi, masterDataKind, type MasterInput, type MasterKind, type MasterRecord } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import type { Branch } from '@/lib/api/types';

const isMonetaryRegister = (kind: MasterKind) => kind === 'bank_account' || kind === 'cash_box';
const hasBranchField = (kind: MasterKind) => kind === 'warehouse' || isMonetaryRegister(kind);
const functionalCurrency = { value: 'IRR', label: 'IRR — ریال ایران' };
const workbookKind = {
  counterparty: 'counterparties', item: 'items', warehouse: 'warehouses', bank_account: 'bank-accounts',
  cash_box: 'cashboxes', employee: 'employees', project: 'dimensions', cost_center: 'dimensions', sales_channel: 'dimensions',
} as const;

type Props = {
  companyId: string;
  kind: MasterKind;
  canCreate: boolean;
  canEdit: boolean;
  canDelete: boolean;
};

export function MasterDataView({ companyId, kind, canCreate, canEdit, canDelete }: Props) {
  const { access, can } = useCompany();
  const { label, plural, module } = masterDataKind[kind];
  const exchangeKind = workbookKind[kind];
  const canImport = can(module, 'import') && (kind !== 'employee' || can('payroll', 'view'));
  const canExport = can(module, 'export');
  const fullScope = access?.branch_scope === 'all';
  const branched = hasBranchField(kind);
  const monetary = isMonetaryRegister(kind);
  const records = useResource(`master-data:${companyId}:${kind}`, (signal) => masterApi.list(companyId, kind, signal));
  const branches = useResource(
    branched && can('branches', 'view') ? `master-branches:${companyId}` : null,
    (signal) => accessApi.listBranches(companyId, { signal }),
  );
  const currencies = useResource(
    monetary && can('company_settings', 'view') ? `master-currencies:${companyId}` : null,
    (signal) => masterApi.currencies(companyId, signal),
  );
  const [editor, setEditor] = useState<{ record?: MasterRecord } | null>(null);
  const [profile,setProfile]=useState<MasterRecord|null>(null);
  const [counterpartyProfile,setCounterpartyProfile]=useState<MasterRecord|null>(null);
  const [activity, setActivity] = useState<MasterRecord | null>(null);
  const names = new Map((branches.data ?? []).map((branch) => [branch.id, branch.name]));
  const branchChoices = (branches.data ?? []).filter((branch) => branch.is_active);
  const allowCreate = canCreate && (fullScope || (branched && branchChoices.length > 0));
  const itemProfileAllowed = kind==='item' && (can('inventory','view') || can('sales','view'));
  const showActions = canEdit || canDelete || itemProfileAllowed || kind==='counterparty';

  function actions(record: MasterRecord): RowAction[] {
    const profileActions:RowAction[]=kind==='counterparty'?[{id:'commercial-profile',label:'مشخصات تجاری',icon:<ListBulletsIcon size={16}/>,onSelect:()=>setCounterpartyProfile(record)}]:[];
    if (itemProfileAllowed && !record.is_service) profileActions.push({id:'profile',label:'پرونده کالا',icon:<RulerIcon size={16}/>,onSelect:()=>setProfile(record)});
    if (!fullScope && !record.branch_id) return profileActions;
    const canChangeActivity = record.is_active ? canDelete : canEdit;
    return [
      ...profileActions,
      ...(canEdit ? [{
        id: 'edit', label: 'ویرایش', icon: <PencilSimpleIcon size={16} />,
        onSelect: () => setEditor({ record }),
      }] : []),
      ...(canChangeActivity
        ? [{
          id: 'activity', label: record.is_active ? 'بایگانی' : 'فعال‌سازی',
          icon: record.is_active ? <ArchiveIcon size={16} /> : <CheckCircleIcon size={16} />,
          destructive: record.is_active, onSelect: () => setActivity(record),
        }]
        : []),
    ];
  }

  const currencyChoices = currencies.data
    ? currencies.data.map((currency) => ({ value: currency.code, label: `${currency.code} — ${currency.name}` }))
    : [functionalCurrency];

  return (
    <>
      <PageHeader
        icon={<ListBulletsIcon size={24} weight="duotone" />}
        title={kind === 'employee' ? 'پرسنل و حقوق و دستمزد' : plural}
        actions={<>
          {allowCreate ? (
          <Button icon={<PlusIcon size={18} aria-hidden />} onClick={() => setEditor({})}>
            افزودن {label}
          </Button>
        ) : null}</>}
      />
      <TableToolbarScope><Panel aria-label={plural} className="flex flex-col gap-4">
        {canImport || canExport ? (
          <TableExchange>
            {canImport ? <WorkbookImportButton kind={exchangeKind} onConfirmed={records.reload} /> : null}
            {kind === 'employee' && canImport && <>
              <WorkbookImportButton kind="employment-agreements" title="ورود قرارداد‌های پرسنلی" label="ورود قرارداد‌ها از اکسل" onConfirmed={records.reload} />
              <WorkbookImportButton kind="payroll-attendance" title="ورود کارکرد پرسنل" label="ورود کارکرد از اکسل" onConfirmed={records.reload} />
            </>}
            {canExport ? <WorkbookExportLink companyId={companyId} kind={exchangeKind}
              dimension={exchangeKind === 'dimensions' ? kind : undefined} /> : null}
          </TableExchange>
        ) : null}
        {records.error ? <ErrorState message={errorMessage(records.error)} /> : null}
        {!records.data ? (
          records.loading ? <SkeletonRows rows={5} /> : null
        ) : <Table stickyFirstColumn searchScope="all" caption={plural} emptyContent={<EmptyState icon={<ListBulletsIcon size={40} weight="duotone" />} title={`فهرست ${plural} خالی است`} />}>
            <THead>
              <tr>
                <TH>کد</TH>
                <TH>نام</TH>
                {branched ? <TH>شعبه</TH> : null}
                {kind==='warehouse'?<TH>انبار اصلی</TH>:null}
                {monetary ? <TH>ارز</TH> : null}
                {kind === 'item' ? <TH>واحد پایه</TH> : null}
                <TH>وضعیت</TH>
                {showActions ? <TH className="w-px"><span className="sr-only">عملیات ردیف</span></TH> : null}
              </tr>
            </THead>
            <tbody>
              {records.data.length ? records.data.map((record) => (
                <TR key={record.id}>
                  <TD><bdi dir="ltr" className="whitespace-nowrap font-mono">{record.code}</bdi></TD>
                  <TD className="min-w-32 font-medium">{kind === 'employee' ? <TableDataLink href={`/companies/${companyId}/payroll/${record.id}`}>{record.name}</TableDataLink> : record.name}</TD>
                  {branched ? <TD>{record.branch_id ? names.get(record.branch_id) ?? '—' : 'سطح شرکت'}</TD> : null}
                  {kind==='warehouse'?<TD>{record.parent_warehouse_id?records.data?.find(row=>row.id===record.parent_warehouse_id)?.name??'—':'—'}</TD>:null}
                  {monetary ? <TD><bdi dir="ltr" className="font-mono">{record.currency_code}</bdi></TD> : null}
                  {kind === 'item' ? <TD>{record.unit} · {record.is_service ? 'خدمت' : 'کالا'}</TD> : null}
                  <TD>{record.is_active ? <Badge tone="success">فعال</Badge> : <Badge>بایگانی</Badge>}</TD>
                  {showActions ? (
                    <TD className="text-end w-px whitespace-nowrap">
                      <RowActions label={`عملیات ${record.name}`} actions={actions(record)} />
                    </TD>
                  ) : null}
                </TR>
              )) : null}
            </tbody>
          </Table>}
      </Panel></TableToolbarScope>
      <DialogPresence>{editor ? (
        <MasterRecordDialog
          companyId={companyId}
          kind={kind}
          record={editor.record}
          current={records.data?.find((record) => record.id === editor.record?.id)}
          branches={branches.data ?? []}
          warehouses={kind==='warehouse'?records.data??[]:[]}
          fullScope={fullScope}
          currencies={currencyChoices}
          onClose={() => setEditor(null)}
          onSaved={() => { records.reload(); setEditor(null); }}
          onConflict={records.reload}
        />
      ) : null}</DialogPresence>
      <DialogPresence>{profile?<ItemProfileDialog record={profile} onClose={()=>setProfile(null)}/>:null}</DialogPresence>
      <DialogPresence>{counterpartyProfile?<CounterpartyProfileDialog record={counterpartyProfile} canEdit={!!fullScope&&canEdit} onClose={()=>setCounterpartyProfile(null)}/>:null}</DialogPresence>
      <DialogPresence>{activity ? (
        <MasterActivityDialog
          companyId={companyId}
          record={activity}
          onClose={() => setActivity(null)}
          onSaved={() => { records.reload(); setActivity(null); }}
          onConflict={records.reload}
        />
      ) : null}</DialogPresence>
    </>
  );
}

function MasterRecordDialog({
  companyId, kind, record, current, branches, warehouses, fullScope, currencies, onClose, onSaved, onConflict,
}: {
  companyId: string;
  kind: MasterKind;
  record?: MasterRecord;
  current?: MasterRecord;
  branches: Branch[];
  warehouses: MasterRecord[];
  fullScope: boolean;
  currencies: { value: string; label: string }[];
  onClose: () => void;
  onSaved: () => void;
  onConflict: () => void;
}) {
  const { label } = masterDataKind[kind];
  const {can}=useCompany();
  const toast = useToast();
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('master');
  const [version, setVersion] = useState(record?.version ?? 0);
  const [code, setCode] = useState(record?.code ?? '');
  const [name, setName] = useState(record?.name ?? '');
  const [branchId, setBranchId] = useState(record?.branch_id ?? '');
  const [parentWarehouse,setParentWarehouse]=useState(record?.parent_warehouse_id??'');
  const warehouseRoot=warehouses.find(row=>row.id===parentWarehouse);
  const [currency, setCurrency] = useState(record?.currency_code ?? 'IRR');
  const [unit, setUnit] = useState(record?.unit ?? '');
  const [tracksLots,setTracksLots]=useState(false);const [tracksSerials,setTracksSerials]=useState(false);
  const [service,setService]=useState(record?.is_service??false);
  const hasNewVersion = current && current.version > version;
  const branchOptions = [
    ...(fullScope ? [{ value: '', label: 'سطح شرکت' }] : []),
    ...branches.filter((branch) => branch.is_active || branch.id === record?.branch_id)
      .map((branch) => ({ value: branch.id, label: branch.name })),
  ];
  if (record?.branch_id && !branchOptions.some((option) => option.value === record.branch_id)) {
    branchOptions.push({ value: record.branch_id, label: 'شعبهٔ فعلی' });
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (hasNewVersion) return;
    const errors: FieldErrors = {};
    if (!code.trim()) errors.code = 'کد را وارد کنید.';
    if (!name.trim()) errors.name = 'نام را وارد کنید.';
    if (hasBranchField(kind) && !fullScope && !branchId) errors.branch_id = 'شعبه را انتخاب کنید.';
    if (kind === 'item' && !unit.trim()) errors.unit = 'واحد پایه را وارد کنید.';
    if (Object.keys(errors).length) return reject(errors);
    const body: MasterInput = {
      code: code.trim(),
      name: name.trim(),
      branch_id: hasBranchField(kind) && branchId ? branchId : null,
      ...(kind==='warehouse'?{parent_warehouse_id:parentWarehouse||null}:{}),
      currency_code: isMonetaryRegister(kind) ? currency : null,
      unit: kind === 'item' ? unit.trim() : null,
    };
    const saved = await submit(async () => {
      try {
        return await (record ? masterApi.update(companyId, { ...record, version }, body) : masterApi.create(companyId, kind, {...body,...(kind==='item'?{is_service:service,tracks_lots:!service&&(tracksLots||tracksSerials),tracks_serials:!service&&tracksSerials}:{})}));
      } catch (error) {
        if (isApiError(error) && error.status === 409 && error.field === 'version') onConflict();
        throw error;
      }
    });
    if (saved) {
      toast.success(`${label} ذخیره شد.`);
      onSaved();
    }
  }

  return (
    <Dialog open onClose={busy ? () => undefined : onClose} title={`${record ? 'ویرایش' : 'افزودن'} ${label}`}>
      <form noValidate onSubmit={save} className="flex flex-col gap-4">
        <TextField id="master-code" label="کد" icon={<HashIcon size={16} />} required ltr maxLength={40}
          value={code} error={fieldErrors.code} onChange={(event) => setCode(event.target.value)} data-initial-focus />
        <TextField id="master-name" label="نام" icon={<TextAaIcon size={16} />} required maxLength={200}
          value={name} error={fieldErrors.name} onChange={(event) => setName(event.target.value)} />
        {kind==='warehouse'?<SelectField id="master-parent_warehouse_id" label="انبار اصلی" options={[{value:'',label:'انبار مستقل'},...warehouses.filter(row=>!row.parent_warehouse_id&&(row.is_active||row.id===parentWarehouse)&&row.id!==record?.id&&(fullScope||row.branch_id)).map(row=>({value:row.id,label:`${row.name} · ${row.code}`}))]} value={parentWarehouse} disabled={Boolean(record)} error={fieldErrors.parent_warehouse_id} onChange={(event)=>{const parent=warehouses.find(row=>row.id===event.target.value);setParentWarehouse(event.target.value);if(parent)setBranchId(parent.branch_id??'');}}/>:null}
        {hasBranchField(kind) ? (
          <SelectField id="master-branch_id" label="شعبه" icon={<BuildingsIcon size={16} />}
            required={!fullScope} placeholder={fullScope ? undefined : 'انتخاب شعبه'} options={branchOptions}
            value={branchId} disabled={Boolean(warehouseRoot)||Boolean(record&&kind==='warehouse'&&warehouses.some(row=>row.parent_warehouse_id===record.id))} error={fieldErrors.branch_id} onChange={(event) => setBranchId(event.target.value)} />
        ) : null}
        {isMonetaryRegister(kind) ? (
          record ? (
            <TextField id="master-currency_code" label="ارز حساب" ltr readOnly value={currency}
              icon={<CurrencyCircleDollarIcon size={16} />} error={fieldErrors.currency_code} />
          ) : (
            <SelectField id="master-currency_code" label="ارز حساب" required
              icon={<CurrencyCircleDollarIcon size={16} />} options={currencies}
              value={currency} error={fieldErrors.currency_code} onChange={(event) => setCurrency(event.target.value)} />
          )
        ) : null}
        {kind === 'item' ? (
          <TextField id="master-unit" label="واحد پایه" icon={<RulerIcon size={16} />} required maxLength={40}
            value={unit} error={fieldErrors.unit} onChange={(event) => setUnit(event.target.value)} />
        ) : null}
        {kind==='item'&&!record&&<CheckboxField id="master-is_service" label="خدمت (بدون گردش انبار)" checked={service} onChange={event=>setService(event.target.checked)}/>}
        {kind==='item'&&!record&&!service&&can('inventory','create')?<div className="space-y-2"><CheckboxField id="master-tracks_lots" checked={tracksLots||tracksSerials} disabled={tracksSerials} label="ردیابی بچ / سری ساخت" onChange={(e)=>setTracksLots(e.target.checked)}/><CheckboxField id="master-tracks_serials" checked={tracksSerials} label="ردیابی شماره سریال تکی" onChange={(e)=>setTracksSerials(e.target.checked)}/></div>:null}
        {hasNewVersion ? (
          <VersionReview onAccept={() => { setVersion(current.version); clearErrors(); }}>
            <p>
              <bdi dir="ltr" className="font-mono">{current.code}</bdi> — {current.name}
              {current.unit ? `، ${current.unit}` : ''}
              {current.branch_id ? `، ${branches.find((branch) => branch.id === current.branch_id)?.name ?? 'شعبه'}` : ''}
              {current.is_active ? '، فعال' : '، بایگانی'}
            </p>
          </VersionReview>
        ) : null}
        <FormMessage>{formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose} disabled={busy}>انصراف</Button>
          <Button type="submit" busy={busy} disabled={hasNewVersion} busyLabel="در حال ذخیره">ذخیره</Button>
        </div>
      </form>
    </Dialog>
  );
}

function MasterActivityDialog({
  companyId, record, onClose, onSaved, onConflict,
}: {
  companyId: string;
  record: MasterRecord;
  onClose: () => void;
  onSaved: () => void;
  onConflict: () => void;
}) {
  const toast = useToast();
  const { busy, formError, submit } = useFormSubmit('master-activity');
  const label = record.is_active ? 'بایگانی' : 'فعال‌سازی';

  async function save() {
    const saved = await submit(async () => {
      try {
        return await masterApi.activate(companyId, record);
      } catch (error) {
        if (isApiError(error) && error.field === 'version') onConflict();
        throw error;
      }
    });
    if (saved) {
      toast.success(`«${record.name}» ${saved.is_active ? 'فعال' : 'بایگانی'} شد.`);
      onSaved();
    }
  }

  return (
    <ConfirmDialog
      open
      title={`${label} ${masterDataKind[record.kind].label}`}
      description={record.is_active
        ? `«${record.name}» در سوابق حفظ می‌شود و برای ثبت‌های جدید در دسترس نخواهد بود.`
        : `«${record.name}» دوباره برای ثبت‌های جدید در دسترس خواهد بود.`}
      confirmLabel={label}
      destructive={record.is_active}
      busy={busy}
      error={formError}
      onCancel={onClose}
      onConfirm={save}
    />
  );
}

'use client';

import { ArchiveIcon } from '@solar-icons/react/line-duotone/archive';
import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import { UsersGroupRoundedIcon as UsersThreeIcon } from '@solar-icons/react/bold-duotone/users-group-rounded';
import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { DollarMinimalisticIcon as CurrencyCircleDollarIcon } from '@solar-icons/react/line-duotone/dollar-minimalistic';
import { HashtagIcon as HashIcon } from '@solar-icons/react/linear/hashtag';
import { ListUnorderedIcon as ListBulletsIcon } from '@solar-icons/react/linear/list-unordered';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { PercentIcon } from '@solar-icons/react/linear/percent';
import { BarcodeIcon } from '@solar-icons/react/line-duotone/barcode';
import { ItemUnitField } from '@/components/inventory/item-unit-field';
import { TextFormatIcon as TextAaIcon } from '@solar-icons/react/line-duotone/text-format';
import { useState, type FormEvent } from 'react';

import { CounterpartyFields, CounterpartyProfileDialog, emptyProfile, useCounterpartyProfile, validateProfile } from './counterparty-profile-dialog';
import { CheckbookCreateDialog } from '@/components/treasury/check-forms';
import { acceptsCheckbook } from '@/components/treasury/credit-controls';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DialogPresence, ConfirmDialog, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { CheckboxField, SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { activityBatch } from './activity-batch';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { VersionReview } from '@/components/ui/version-review';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { isApiError } from '@/lib/api/client';
import { bankAccountTypes, counterpartyRoles, masterApi, masterDataKind, type BankAccountType, type CounterpartyCommercialProfile, type MasterInput, type MasterKind, type MasterRecord, type MeasurementUnit } from '@/lib/api/master-data';
import { latinDigits } from '@/lib/journal-format';
import { errorMessage } from '@/lib/api/messages';
import { formatOrderQuantity } from '@/lib/trade-orders';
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
  const canImport = can(module, 'create') && (kind !== 'employee' || can('payroll', 'view'));
  const canExport = can(module, 'export');
  const fullScope = access?.branch_scope === 'all';
  const branched = hasBranchField(kind);
  const monetary = isMonetaryRegister(kind);
  const [editor, setEditor] = useState<{ record?: MasterRecord } | null>(null);
  const commercial = useCounterpartyProfile(companyId, kind === 'counterparty' ? editor?.record?.id : undefined);
  const records = useResource(`master-data:${companyId}:${kind}`, (signal) => masterApi.list(companyId, kind, signal));
  const units = useResource(kind === 'item' ? `units:${companyId}` : null, signal => masterApi.units(companyId, signal));
  const unitChoices = units.data ?? [];
  const branches = useResource(
    branched && can('branches', 'view') ? `master-branches:${companyId}` : null,
    (signal) => accessApi.listBranches(companyId, { signal }),
  );
  const currencies = useResource(
    monetary && can('company_settings', 'view') ? `master-currencies:${companyId}` : null,
    (signal) => masterApi.currencies(companyId, signal),
  );
  const [counterpartyProfile,setCounterpartyProfile]=useState<MasterRecord|null>(null);
  const [activity, setActivity] = useState<MasterRecord | null>(null);
  const [bookAccount, setBookAccount] = useState<MasterRecord | null>(null);
  const names = new Map((branches.data ?? []).map((branch) => [branch.id, branch.name]));
  const branchChoices = (branches.data ?? []).filter((branch) => branch.is_active);
  const allowCreate = canCreate && (fullScope || (branched && branchChoices.length > 0));
  const inactiveLabel = kind === 'counterparty' ? 'غیرفعال' : 'بایگانی';
  const warehouseOperations = kind === 'warehouse' && can('inventory', 'view');
  const canCreateBook = kind === 'bank_account' && can('checkbooks', 'create');
  const showActions = warehouseOperations || canEdit || canDelete || kind==='counterparty' || canCreateBook;

  function recordDetail(record: MasterRecord) {
    if (kind === 'employee') return `/companies/${companyId}/payroll/${record.id}`;
    if (kind === 'counterparty') {
      return canEdit && (fullScope || !!record.branch_id)
        ? () => setEditor({ record })
        : () => setCounterpartyProfile(record);
    }
  }

  function activityLabel(record: MasterRecord) {
    if ((!fullScope && !record.branch_id) || !(record.is_active ? canDelete : canEdit)) return;
    if (!record.is_active) return 'فعال‌سازی';
    return kind === 'counterparty' ? 'غیرفعال‌سازی' : 'بایگانی';
  }

  function batch(record: MasterRecord) {
    const change = activityLabel(record);
    if (!change || records.error) return;
    return activityBatch(record, `${record.name}، ${record.code}`, change,
      () => masterApi.activate(companyId, record), record.parent_warehouse_id ? 1 : 0);
  }

  function actions(record: MasterRecord): RowAction[] {
    const editRecord = canEdit && (fullScope || !!record.branch_id);
    const profileActions:RowAction[]=kind==='counterparty'&&!editRecord?[{id:'commercial-profile',label:'مشاهده طرف حساب',icon:<ListBulletsIcon size={16}/>,onSelect:()=>setCounterpartyProfile(record)}]:[];
    if (canCreateBook && acceptsCheckbook(record) && (!record.branch_id || branchChoices.some(branch => branch.id === record.branch_id))) {
      profileActions.push({ id: 'checkbook', label: 'ثبت دسته‌چک', icon: <PlusIcon size={16} />, onSelect: () => setBookAccount(record) });
    }
    if (warehouseOperations) {
      const scope = new URLSearchParams({ warehouse_id: record.id });
      const base = `/companies/${companyId}/inventory`;
      profileActions.push(
        ...(can('stock_allowances', 'view') ? [{ id: 'adjustments', label: 'تعدیلات انبار', href: `${base}/adjustments?${scope}` }] : []),
        { id: 'cardex', label: 'گردش کالا', href: `${base}/cardex?${scope}` },
      );
    }
    if (!fullScope && !record.branch_id) return profileActions;
    const change = activityLabel(record);
    return [
      ...profileActions,
      ...(canEdit ? [{
        id: 'edit', label: 'ویرایش', icon: <PencilSimpleIcon size={16} />,
        onSelect: () => setEditor({ record }),
      }] : []),
      ...(change
        ? [{
          id: 'activity', label: change,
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
        inlineActions={kind === 'bank_account'}
        icon={<ListBulletsIcon size={24} />}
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
        ) : <Table stickyFirstColumn searchScope="all" caption={plural} onBatchComplete={records.reload}
          statistics={kind === 'employee' ? { loading: records.loading, error: records.error, metrics: [
            { label: 'تعداد کارکنان', kind: 'count', icon: UsersThreeIcon },
            { label: 'فعال', kind: 'count', icon: CheckCircleIcon, group: 'active' },
            { label: 'بایگانی', kind: 'count', icon: ArchiveIcon, group: 'archived' },
            { label: 'شعب دارای کارکنان', kind: 'distinct', icon: BuildingsIcon, by: 'branch' },
          ] } : undefined}
          emptyContent={<EmptyState icon={<ListBulletsIcon size={40} />} title={`فهرست ${plural} خالی است`} />}>
            <THead>
              <tr>
                <TH>کد</TH>
                <TH>نام</TH>
                {kind === 'counterparty' && <TH type="options">نقش طرف حساب</TH>}
                {branched ? <TH>شعبه</TH> : null}
                {kind==='warehouse'?<TH>انبار اصلی</TH>:null}
                {monetary ? <TH>ارز</TH> : null}
                {kind === 'bank_account' && <TH>نوع حساب</TH>}
                {kind === 'bank_account' && <TH>شماره حساب</TH>}
                {kind === 'bank_account' && <TH>شماره شبا</TH>}
                {kind === 'item' ? <TH>واحد پایه</TH> : null}
                <TH>وضعیت</TH>
                {showActions ? <TH className="w-px"><span className="sr-only">عملیات ردیف</span></TH> : null}
              </tr>
            </THead>
            <tbody>
              {records.data.length ? records.data.map((record) => (
                <TR key={record.id} statistics={kind === 'employee' ? { groups: [record.is_active ? 'active' : 'archived'], ids: { branch: record.branch_id ?? 'central' } } : undefined}
                  detail={recordDetail(record)}
                  batch={batch(record)}>
                  <TD><bdi dir="ltr" className="whitespace-nowrap font-mono">{record.code}</bdi></TD>
                  <TD className="min-w-32 font-medium">{kind === 'employee' ? <TableDataLink href={`/companies/${companyId}/payroll/${record.id}`}>{record.name}</TableDataLink> : record.name}</TD>
                  {kind === 'counterparty' && <TD>{counterpartyRoles[record.counterparty_role ?? 'both']}</TD>}
                  {branched ? <TD>{record.branch_id ? names.get(record.branch_id) ?? '—' : 'شعبه مرکزی'}</TD> : null}
                  {kind==='warehouse'?<TD>{record.parent_warehouse_id?records.data?.find(row=>row.id===record.parent_warehouse_id)?.name??'—':'—'}</TD>:null}
                  {monetary ? <TD><bdi dir="ltr" className="font-mono">{record.currency_code}</bdi></TD> : null}
                  {kind === 'bank_account' && <TD>{record.bank_account_type ? bankAccountTypes[record.bank_account_type] : 'تعیین نشده'}</TD>}
                  {kind === 'bank_account' && <TD><bdi dir="ltr" className="font-mono">{record.bank_account_number || '—'}</bdi></TD>}
                  {kind === 'bank_account' && <TD><bdi dir="ltr" className="font-mono">{record.bank_iban || '—'}</bdi></TD>}
                  {kind === 'item' ? <TD>{record.unit} · {record.is_service ? 'خدمت' : 'کالا'}</TD> : null}
                  <TD value={record.is_active ? 'فعال' : inactiveLabel}>{record.is_active ? <Badge tone="success">فعال</Badge> : <Badge>{inactiveLabel}</Badge>}</TD>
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
      <DialogPresence>{bookAccount && canCreateBook && (
        <CheckbookCreateDialog account={bookAccount} onClose={() => setBookAccount(null)}
          onCreated={() => setBookAccount(null)} />
      )}</DialogPresence>
      <DialogPresence>{editor ? (
        commercial.loading || commercial.error ? (
          <Dialog open placement="end" title="ویرایش طرف حساب" onClose={() => setEditor(null)}>
            {commercial.loading ? <SkeletonRows /> : <ErrorState message={errorMessage(commercial.error)}
              action={<Button onClick={commercial.reload}>تلاش مجدد</Button>} />}
          </Dialog>
        ) : <MasterRecordDialog
          initialProfile={commercial.data ?? emptyProfile}
          key={editor.record?.id ?? 'new'}
          unitChoices={unitChoices}
          unitError={units.error ? errorMessage(units.error) : undefined}
          unitsLoading={units.loading}
          reloadUnits={units.reload}
          companyId={companyId}
          kind={kind}
          record={editor.record}
          current={records.data?.find((record) => record.id === editor.record?.id)}
          branches={branches.data ?? []}
          warehouses={kind==='warehouse'?records.data??[]:[]}
          fullScope={fullScope}
          currencies={currencyChoices}
          onClose={() => setEditor(null)}
          onSaved={() => {
            records.reload();
            setEditor(null);
          }}
          onConflict={records.reload}
        />
      ) : null}</DialogPresence>
      <DialogPresence>{counterpartyProfile?<CounterpartyProfileDialog record={counterpartyProfile} onClose={()=>setCounterpartyProfile(null)}/>:null}</DialogPresence>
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
  companyId, kind, record, current, branches, warehouses, fullScope, currencies, unitChoices, initialProfile,
  unitError, unitsLoading, reloadUnits,
  onClose, onSaved, onConflict,
}: {
  companyId: string;
  kind: MasterKind;
  initialProfile: CounterpartyCommercialProfile;
  unitChoices: MeasurementUnit[];
  unitError?: string;
  unitsLoading: boolean;
  reloadUnits: () => void;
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
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('master', {
    'bank_details.account_number': 'account_number',
    'bank_details.iban': 'iban',
    'bank_details.account_type': 'account_type',
  });
  const [commercial, setCommercial] = useState(initialProfile);
  const [discard, setDiscard] = useState(false);
  const isParty = kind === 'counterparty';
  const [version, setVersion] = useState(record?.version ?? 0);
  const [code, setCode] = useState(record?.code ?? '');
  const [name, setName] = useState(record?.name ?? '');
  const [branchId, setBranchId] = useState(record?.branch_id ?? '');
  const [parentWarehouse,setParentWarehouse]=useState(record?.parent_warehouse_id??'');
  const warehouseRoot=warehouses.find(row=>row.id===parentWarehouse);
  const [currency, setCurrency] = useState(record?.currency_code ?? 'IRR');
  const [accountType, setAccountType] = useState<BankAccountType | ''>(record?.bank_account_type ?? '');
  const [accountNumber, setAccountNumber] = useState(record?.bank_account_number ?? '');
  const [iban, setIban] = useState(record?.bank_iban ?? '');
  const [unit, setUnit] = useState(record?.unit ?? '');
  const [secondaryUnit, setSecondaryUnit] = useState(record?.secondary_unit ?? '');
  const [taxItemId, setTaxItemId] = useState(record?.tax_item_id ?? '');
  const [vatPercent, setVatPercent] = useState(record?.vat_percent ?? '');
  const baseUnits = unitChoices.filter(row => !row.parent_id);
  const baseId = baseUnits.find(row => row.name === unit)?.id;
  const secondaryUnits = unitChoices.filter(row => row.parent_id === baseId &&
    (row.base_quantity !== null || row.name === record?.secondary_unit));
  const factor = secondaryUnits.find(row => row.name === secondaryUnit)?.base_quantity;
  const rate = latinDigits(vatPercent.trim()).replace('٫', '.');
  const [tracksLots,setTracksLots]=useState(false);const [tracksSerials,setTracksSerials]=useState(false);
  const [service,setService]=useState(record?.is_service??false);
  const isItem = kind === 'item';
  const dirty = (isParty || isItem) && (
    code !== (record?.code ?? '') || name !== (record?.name ?? '') ||
    (isParty && commercial !== initialProfile) ||
    (isItem && (
      unit !== (record?.unit ?? '') || secondaryUnit !== (record?.secondary_unit ?? '') ||
      taxItemId !== (record?.tax_item_id ?? '') || vatPercent !== (record?.vat_percent ?? '') ||
      service !== (record?.is_service ?? false) || tracksLots || tracksSerials
    ))
  );
  const hasNewVersion = current && current.version > version;
  const branchOptions = [
    ...(fullScope ? [{ value: '', label: 'شعبه مرکزی' }] : []),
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
    if (kind === 'item') {
      if (!unit) errors.unit = 'واحد پایه را انتخاب کنید.';
      if (taxItemId.trim() && !/^[0-9]{13}$/.test(latinDigits(taxItemId.trim()))) {
        errors.tax_item_id = 'شناسهٔ مالیاتی باید ۱۳ رقم باشد.';
      }
      if (rate && (!/^\d{1,3}(?:\.\d{1,4})?$/.test(rate) || Number(rate) > 100)) {
        errors.vat_percent = 'درصد بین صفر و صد با حداکثر ۴ رقم اعشار وارد کنید.';
      }
    }
    if (isParty) validateProfile(commercial, errors);
    if (Object.keys(errors).length) return reject(errors);
    const body: MasterInput = {
      code: code.trim(),
      name: name.trim(),
      branch_id: hasBranchField(kind) && branchId ? branchId : null,
      ...(kind==='warehouse'?{parent_warehouse_id:parentWarehouse||null}:{}),
      currency_code: isMonetaryRegister(kind) ? currency : null,
      ...(kind === 'bank_account' ? { bank_details: {
        account_type: accountType || null, account_number: accountNumber.trim() || null, iban: iban.trim() || null,
      } } : {}),
      unit: kind === 'item' ? unit.trim() : null,
      ...(kind === 'item' ? {
        secondary_unit: secondaryUnit || null,
        tax_item_id: latinDigits(taxItemId.trim()) || null,
        vat_percent: rate || null,
      } : {}),
      ...(isParty ? { commercial_profile: commercial } : {}),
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

  const drawer = isParty || isItem || (kind === 'bank_account' && !record);
  function close() {
    if (busy) return;
    if (dirty) setDiscard(true);
    else onClose();
  }
  const actions = <>
    <Button variant="cancel" onClick={close} disabled={busy}>انصراف</Button>
    <Button type="submit" form="master-form" busy={busy} disabled={hasNewVersion} busyLabel="در حال ذخیره">ذخیره</Button>
  </>;

  const form = <form id="master-form" noValidate onSubmit={save} className="flex flex-col gap-4">
        <TextField id="master-code" label="کد" icon={<HashIcon size={16} />} required ltr maxLength={40}
          value={code} error={fieldErrors.code} onChange={(event) => setCode(event.target.value)} data-initial-focus />
        <TextField id="master-name" label="نام" icon={<TextAaIcon size={16} />} required maxLength={200}
          value={name} error={fieldErrors.name} onChange={(event) => setName(event.target.value)} />
        {isParty && <CounterpartyFields profile={commercial} onChange={setCommercial} fieldErrors={fieldErrors} busy={busy} />}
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
        {kind === 'bank_account' && <>
          <SelectField id="master-account_type" label="نوع حساب" icon={<BankIcon size={16} />} value={accountType}
            options={[{ value: '', label: 'تعیین نشده' }, ...Object.entries(bankAccountTypes).map(([value, label]) => ({ value, label }))]}
            onChange={event => setAccountType(event.target.value as BankAccountType | '')} error={fieldErrors.account_type} />
          <TextField id="master-account_number" label="شماره حساب" icon={<HashIcon size={16} />} ltr maxLength={80} value={accountNumber}
            onChange={event => setAccountNumber(latinDigits(event.target.value))} error={fieldErrors.account_number} />
          <TextField id="master-iban" label="شماره شبا" icon={<HashIcon size={16} />} ltr maxLength={34} value={iban}
            onChange={event => setIban(latinDigits(event.target.value).replace(/\s/g, '').toUpperCase())} error={fieldErrors.iban} />
        </>}
        {kind === 'item' && <>
          <div className="grid gap-4 sm:grid-cols-2">
            <ItemUnitField id="master-unit" label="واحد پایه" units={baseUnits.map(row => row.name)}
              value={unit} error={fieldErrors.unit} disabled={busy || unitsLoading || !!unitError}
              onChange={value => { setUnit(value); setSecondaryUnit(''); }} />
            <SelectField id="master-secondary_unit" label="واحد فرعی" value={secondaryUnit}
              options={secondaryUnits.map(row => ({ value: row.name, label: row.name }))}
              placeholder="بدون واحد فرعی" error={fieldErrors.secondary_unit}
              disabled={busy || !baseId || !secondaryUnits.length}
              onChange={event => setSecondaryUnit(event.target.value)} />
          </div>
          {secondaryUnit && <p className="text-sm text-muted" role="status">
            {factor
              ? `هر ۱ ${secondaryUnit} برابر با ${formatOrderQuantity(factor)} ${unit} است.`
              : 'ضریب تبدیل این واحد در بخش «واحدها» ثبت نشده است.'}
          </p>}
          {unitError ? <ErrorState message={unitError}
            action={<Button variant="secondary" onClick={reloadUnits}>تلاش دوباره</Button>} />
            : !unitsLoading && !baseUnits.length && <FormMessage tone="warning">
              ابتدا در «اطلاعات پایه» بخش «واحدها» یک واحد پایه تعریف کنید.
            </FormMessage>}
          <div className="grid gap-4 sm:grid-cols-2">
            <TextField id="master-tax_item_id" label="شناسه کالای مالیاتی" icon={<BarcodeIcon size={16} />}
              ltr inputMode="numeric" maxLength={13} value={taxItemId} error={fieldErrors.tax_item_id}
              onChange={event => setTaxItemId(event.target.value)} />
            <TextField id="master-vat_percent" label="درصد ارزش افزوده" icon={<PercentIcon size={16} />}
              inputMode="decimal" value={vatPercent} error={fieldErrors.vat_percent}
              onChange={event => setVatPercent(event.target.value)} />
          </div>
        </>}
        {kind==='item'&&!record&&<CheckboxField id="master-is_service" label="خدمت (بدون گردش انبار)" checked={service} onChange={event=>setService(event.target.checked)}/>}
        {kind==='item'&&!record&&!service&&can('inventory','create')?<div className="space-y-2"><CheckboxField id="master-tracks_lots" checked={tracksLots||tracksSerials} disabled={tracksSerials} label="ردیابی بچ / سری ساخت" onChange={(e)=>setTracksLots(e.target.checked)}/><CheckboxField id="master-tracks_serials" checked={tracksSerials} label="ردیابی شماره سریال تکی" onChange={(e)=>setTracksSerials(e.target.checked)}/></div>:null}
        {hasNewVersion ? (
          <VersionReview onAccept={() => { setVersion(current.version); clearErrors(); }}>
            <p>
              <bdi dir="ltr" className="font-mono">{current.code}</bdi> — {current.name}
              {current.unit ? `، ${current.unit}` : ''}
              {current.secondary_unit ? `، ${current.secondary_unit}` : ''}
              {current.tax_item_id ? `، ${current.tax_item_id}` : ''}
              {current.vat_percent != null ? `، ${current.vat_percent}٪` : ''}
              {current.branch_id ? `، ${branches.find((branch) => branch.id === current.branch_id)?.name ?? 'شعبه'}` : ''}
              {current.is_active ? '، فعال' : kind === 'counterparty' ? '، غیرفعال' : '، بایگانی'}
            </p>
          </VersionReview>
        ) : null}
        <FormMessage>{formError}</FormMessage>
        {!drawer && <div className="flex flex-wrap justify-end gap-2">{actions}</div>}
      </form>;

  return <>
    <Dialog open onClose={close} title={`${record ? 'ویرایش' : 'افزودن'} ${label}`}
      placement={drawer ? 'end' : 'center'} footer={drawer ? actions : undefined}>
      {form}
    </Dialog>
    <ConfirmDialog open={discard} title="تغییرات ذخیره نشده‌اند" description={`تغییرات ${label} را کنار می‌گذارید؟`}
      onCancel={() => setDiscard(false)} onConfirm={onClose} confirmLabel="کنار گذاشتن تغییرات" destructive />
  </>;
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
  const inactiveLabel = record.kind === 'counterparty' ? 'غیرفعال' : 'بایگانی';
  const label = record.is_active ? (record.kind === 'counterparty' ? 'غیرفعال‌سازی' : 'بایگانی') : 'فعال‌سازی';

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
      toast.success(`«${record.name}» ${saved.is_active ? 'فعال' : inactiveLabel} شد.`);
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

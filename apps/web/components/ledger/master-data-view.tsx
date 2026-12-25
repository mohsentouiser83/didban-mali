'use client';

import { ArchiveIcon } from '@phosphor-icons/react/dist/csr/Archive';
import { BuildingsIcon } from '@phosphor-icons/react/dist/csr/Buildings';
import { CheckCircleIcon } from '@phosphor-icons/react/dist/csr/CheckCircle';
import { CurrencyCircleDollarIcon } from '@phosphor-icons/react/dist/csr/CurrencyCircleDollar';
import { HashIcon } from '@phosphor-icons/react/dist/csr/Hash';
import { ListBulletsIcon } from '@phosphor-icons/react/dist/csr/ListBullets';
import { PencilSimpleIcon } from '@phosphor-icons/react/dist/csr/PencilSimple';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { ItemUnitField } from '@/components/inventory/item-unit-field';
import { RulerIcon } from '@phosphor-icons/react/dist/csr/Ruler';
import { TextAaIcon } from '@phosphor-icons/react/dist/csr/TextAa';
import { useState, type FormEvent } from 'react';

import { CounterpartyProfileDialog, CounterpartyProfilePanel } from './counterparty-profile-dialog';
import { CheckbookCreateDialog } from '@/components/treasury/check-forms';
import { acceptsCheckbook } from '@/components/treasury/credit-controls';
import { AmountField } from '@/components/ui/amount-field';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DialogPresence, ConfirmDialog, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { CheckboxField, SelectField } from '@/components/ui/selection';
import { SectionTabs } from '@/components/ui/section-tabs';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { VersionReview } from '@/components/ui/version-review';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { ItemProfileDialog, ItemProfilePanel } from '@/components/inventory/item-profile-dialog';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { isApiError } from '@/lib/api/client';
import { bankAccountTypes, masterApi, masterDataKind, type BankAccountType, type MasterInput, type MasterKind, type MasterRecord, type OpeningInputValues } from '@/lib/api/master-data';
import { latinDigits } from '@/lib/journal-format';
import { errorMessage } from '@/lib/api/messages';
import type { FiscalPeriod } from '@/lib/api/periods';
import { formatDate } from '@/lib/format';
import type { Branch } from '@/lib/api/types';

const isMonetaryRegister = (kind: MasterKind) => kind === 'bank_account' || kind === 'cash_box';
const hasBranchField = (kind: MasterKind) => kind === 'warehouse' || isMonetaryRegister(kind);
const openingLabels = {
  balance_irr: 'موجودی در شروع دوره (ریال)',
  receivable_irr: 'طلب ما از این شخص (ریال)',
  payable_irr: 'بدهی ما به این شخص (ریال)',
} as const;
const monetaryFields = ['balance_irr'] as const;
const partyFields = ['receivable_irr', 'payable_irr'] as const;
const emptyOpening: OpeningInputValues = { balance_irr: null, receivable_irr: null, payable_irr: null, reference: '' };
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
  const { period } = useCompanyPeriod();
  const canEnterOpening = (monetary || kind === 'counterparty') && can('journals', 'create');
  const opening = useResource(
    period && canEnterOpening && can(module, 'view') ? `master-opening:${companyId}:${period.fiscal_year}:${kind}` : null,
    signal => masterApi.openingInputs(companyId, period!.fiscal_year, kind, signal),
  );
  const records = useResource(`master-data:${companyId}:${kind}`, (signal) => masterApi.list(companyId, kind, signal));
  const unitChoices = kind === 'item' ? (records.data ?? []).flatMap(row => row.unit ? [row.unit] : []) : [];
  const branches = useResource(
    branched && can('branches', 'view') ? `master-branches:${companyId}` : null,
    (signal) => accessApi.listBranches(companyId, { signal }),
  );
  const currencies = useResource(
    monetary && can('company_settings', 'view') ? `master-currencies:${companyId}` : null,
    (signal) => masterApi.currencies(companyId, signal),
  );
  const [editor, setEditor] = useState<{ record?: MasterRecord; continueWithProfile?: boolean } | null>(null);
  const [profile,setProfile]=useState<MasterRecord|null>(null);
  const [counterpartyProfile,setCounterpartyProfile]=useState<MasterRecord|null>(null);
  const [activity, setActivity] = useState<MasterRecord | null>(null);
  const [bookAccount, setBookAccount] = useState<MasterRecord | null>(null);
  const names = new Map((branches.data ?? []).map((branch) => [branch.id, branch.name]));
  const branchChoices = (branches.data ?? []).filter((branch) => branch.is_active);
  const allowCreate = canCreate && (fullScope || (branched && branchChoices.length > 0));
  const itemProfileAllowed = kind==='item' && (can('tax','view') || can('inventory','view') || can('sales','view'));
  const inactiveLabel = kind === 'counterparty' ? 'غیرفعال' : 'بایگانی';
  const warehouseOperations = kind === 'warehouse' && can('inventory', 'view');
  const canCreateBook = kind === 'bank_account' && can('checkbooks', 'create');
  const showActions = warehouseOperations || canEdit || canDelete || itemProfileAllowed || kind==='counterparty' || canCreateBook;

  function actions(record: MasterRecord): RowAction[] {
    const editRecord = canEdit && (fullScope || !!record.branch_id);
    const profileActions:RowAction[]=kind==='counterparty'&&!editRecord?[{id:'commercial-profile',label:'مشخصات تجاری',icon:<ListBulletsIcon size={16}/>,onSelect:()=>setCounterpartyProfile(record)}]:[];
    if (itemProfileAllowed && (!record.is_service || can('tax', 'view')) && !editRecord) profileActions.push({id:'profile',label:'پرونده کالا',icon:<RulerIcon size={16}/>,onSelect:()=>setProfile(record)});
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
    const canChangeActivity = record.is_active ? canDelete : canEdit;
    return [
      ...profileActions,
      ...(canEdit ? [{
        id: 'edit', label: 'ویرایش', icon: <PencilSimpleIcon size={16} />,
        onSelect: () => setEditor({ record }),
      }] : []),
      ...(canChangeActivity
        ? [{
          id: 'activity', label: record.is_active ? (kind === 'counterparty' ? 'غیرفعال‌سازی' : 'بایگانی') : 'فعال‌سازی',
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
        ) : <Table stickyFirstColumn searchScope="all" caption={plural} emptyContent={<EmptyState icon={<ListBulletsIcon size={40} />} title={`فهرست ${plural} خالی است`} />}>
            <THead>
              <tr>
                <TH>کد</TH>
                <TH>نام</TH>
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
                <TR key={record.id}>
                  <TD><bdi dir="ltr" className="whitespace-nowrap font-mono">{record.code}</bdi></TD>
                  <TD className="min-w-32 font-medium">{kind === 'employee' ? <TableDataLink href={`/companies/${companyId}/payroll/${record.id}`}>{record.name}</TableDataLink> : record.name}</TD>
                  {branched ? <TD>{record.branch_id ? names.get(record.branch_id) ?? '—' : 'شعبه مرکزی'}</TD> : null}
                  {kind==='warehouse'?<TD>{record.parent_warehouse_id?records.data?.find(row=>row.id===record.parent_warehouse_id)?.name??'—':'—'}</TD>:null}
                  {monetary ? <TD><bdi dir="ltr" className="font-mono">{record.currency_code}</bdi></TD> : null}
                  {kind === 'bank_account' && <TD>{record.bank_account_type ? bankAccountTypes[record.bank_account_type] : 'تعیین نشده'}</TD>}
                  {kind === 'bank_account' && <TD><bdi dir="ltr" className="font-mono">{record.bank_account_number || '—'}</bdi></TD>}
                  {kind === 'bank_account' && <TD><bdi dir="ltr" className="font-mono">{record.bank_iban || '—'}</bdi></TD>}
                  {kind === 'item' ? <TD>{record.unit} · {record.is_service ? 'خدمت' : 'کالا'}</TD> : null}
                  <TD>{record.is_active ? <Badge tone="success">فعال</Badge> : <Badge>{inactiveLabel}</Badge>}</TD>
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
        <MasterRecordDialog
          key={`${editor.record?.id ?? 'new'}:${period?.fiscal_year ?? ''}`}
          openingPeriod={canEnterOpening ? period : undefined}
          openingValues={editor.record ? opening.data?.rows[editor.record.id] : undefined}
          openingEditable={Boolean(opening.data?.editable) && !opening.loading && !opening.error && editor.record?.is_active !== false}
          openingError={opening.error ? errorMessage(opening.error) : undefined}
          reloadOpening={opening.reload}
          continueWithProfile={editor.continueWithProfile}
          showItemProfile={itemProfileAllowed}
          unitChoices={unitChoices}
          companyId={companyId}
          kind={kind}
          record={editor.record}
          current={records.data?.find((record) => record.id === editor.record?.id)}
          branches={branches.data ?? []}
          warehouses={kind==='warehouse'?records.data??[]:[]}
          fullScope={fullScope}
          currencies={currencyChoices}
          onClose={() => setEditor(null)}
          onSaved={(saved) => {
            records.reload();
            if (canEnterOpening) opening.reload();
            const continueWithProfile = !editor.record && canEdit && (kind === 'counterparty' || itemProfileAllowed);
            setEditor(continueWithProfile ? { record: saved, continueWithProfile } : null);
          }}
          onConflict={() => { records.reload(); if (canEnterOpening) opening.reload(); }}
        />
      ) : null}</DialogPresence>
      <DialogPresence>{profile?<ItemProfileDialog record={profile} unitChoices={unitChoices} onClose={()=>setProfile(null)}/>:null}</DialogPresence>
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
  companyId, kind, record, current, branches, warehouses, fullScope, currencies, continueWithProfile, showItemProfile, unitChoices,
  openingPeriod, openingValues, openingEditable, openingError, reloadOpening, onClose, onSaved, onConflict,
}: {
  companyId: string;
  kind: MasterKind;
  continueWithProfile?: boolean;
  showItemProfile: boolean;
  unitChoices: string[];
  record?: MasterRecord;
  current?: MasterRecord;
  branches: Branch[];
  warehouses: MasterRecord[];
  fullScope: boolean;
  currencies: { value: string; label: string }[];
  openingPeriod?: FiscalPeriod;
  openingValues?: OpeningInputValues;
  openingEditable: boolean;
  openingError?: string;
  reloadOpening: () => void;
  onClose: () => void;
  onSaved: (record: MasterRecord) => void;
  onConflict: () => void;
}) {
  const { label } = masterDataKind[kind];
  const {can}=useCompany();
  const toast = useToast();
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('master', {
    'bank_details.account_number': 'account_number',
    'bank_details.iban': 'iban',
    'bank_details.account_type': 'account_type',
    'opening_inputs.balance_irr': 'balance_irr',
    'opening_inputs.receivable_irr': 'receivable_irr',
    'opening_inputs.payable_irr': 'payable_irr',
    'opening_inputs.reference': 'reference',
  });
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
  const [tracksLots,setTracksLots]=useState(false);const [tracksSerials,setTracksSerials]=useState(false);
  const [service,setService]=useState(record?.is_service??false);
  const [openingChanges, setOpeningChanges] = useState<Partial<OpeningInputValues>>({});
  const opening = { ...(openingValues ?? emptyOpening), ...openingChanges };
  const showOpening = Boolean(openingPeriod && (kind === 'counterparty' || currency === 'IRR'));
  const openingFields = kind === 'counterparty' ? partyFields : monetaryFields;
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
    if (kind === 'item' && !unit.trim()) errors.unit = 'واحد پایه را وارد کنید.';
    const openingChanged = showOpening && Object.keys(openingChanges).length > 0;
    if (openingChanged && !openingEditable) errors.opening_inputs = 'مانده‌های شروع کار را دوباره بارگیری کنید.';
    if (openingChanged) {
      for (const field of openingFields) {
        const value = opening[field];
        if (value !== null && !(field === 'balance_irr' ? /^-?\d{1,24}$/ : /^\d{1,24}$/).test(value)) {
          errors[field] = field === 'balance_irr' ? 'مبلغ ریالی را بدون اعشار وارد کنید.' : 'مبلغ ریالی نامنفی را بدون اعشار وارد کنید.';
        }
      }
    }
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
      ...(openingChanged && openingPeriod ? { opening_inputs: { ...opening, fiscal_year: openingPeriod.fiscal_year } } : {}),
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
      onSaved(saved);
    }
  }

  const profile = record && (kind === 'counterparty'
    ? <CounterpartyProfilePanel record={record} canEdit={fullScope} />
    : showItemProfile && (!record.is_service || can('tax', 'view')) ? <ItemProfilePanel record={record} unitChoices={unitChoices} /> : null);

  return (
    <Dialog open onClose={busy ? () => undefined : onClose} title={`${record ? 'ویرایش' : 'افزودن'} ${label}`}>
      <SectionTabs label={label} initialValue={continueWithProfile ? 'profile' : 'definition'} sections={[
        { value: 'definition', label: 'تعریف', content: <form noValidate onSubmit={save} className="flex flex-col gap-4">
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
        {kind === 'bank_account' && <>
          <SelectField id="master-account_type" label="نوع حساب" value={accountType}
            options={[{ value: '', label: 'تعیین نشده' }, ...Object.entries(bankAccountTypes).map(([value, label]) => ({ value, label }))]}
            onChange={event => setAccountType(event.target.value as BankAccountType | '')} error={fieldErrors.account_type} />
          <TextField id="master-account_number" label="شماره حساب" ltr maxLength={80} value={accountNumber}
            onChange={event => setAccountNumber(latinDigits(event.target.value))} error={fieldErrors.account_number} />
          <TextField id="master-iban" label="شماره شبا" ltr maxLength={34} value={iban}
            onChange={event => setIban(latinDigits(event.target.value).replace(/\s/g, '').toUpperCase())} error={fieldErrors.iban} />
        </>}
        {showOpening && openingPeriod && (openingEditable || openingValues || openingError || Object.keys(openingChanges).length > 0) ? (
          <fieldset id="master-opening_inputs" tabIndex={-1} className="grid gap-3 rounded-lg border border-border p-3">
            <legend className="px-1 text-sm font-medium">ماندهٔ شروع کار · {formatDate(openingPeriod.start_date)}</legend>
            {openingFields.map(field => <AmountField
              key={field} id={`master-${field}`} label={openingLabels[field]} value={opening[field] ?? ''}
              error={fieldErrors[field]} readOnly={!openingEditable}
              onValueChange={value => setOpeningChanges(previous => ({ ...previous, [field]: value || null }))}
            />)}
            <TextField id="master-reference" label="مرجع مانده (اختیاری)" value={opening.reference} maxLength={200}
              readOnly={!openingEditable} error={fieldErrors.reference}
              onChange={event => setOpeningChanges(previous => ({ ...previous, reference: event.target.value }))} />
            <FormMessage>{fieldErrors.opening_inputs || openingError}</FormMessage>
            {openingError && <Button variant="secondary" onClick={reloadOpening}>بارگیری دوبارهٔ مانده</Button>}
          </fieldset>
        ) : null}
        {kind === 'item' ? (
          <ItemUnitField id="master-unit" label="واحد پایه" units={unitChoices}
            value={unit} error={fieldErrors.unit} onChange={setUnit} disabled={busy} />
        ) : null}
        {kind==='item'&&!record&&<CheckboxField id="master-is_service" label="خدمت (بدون گردش انبار)" checked={service} onChange={event=>setService(event.target.checked)}/>}
        {kind==='item'&&!record&&!service&&can('inventory','create')?<div className="space-y-2"><CheckboxField id="master-tracks_lots" checked={tracksLots||tracksSerials} disabled={tracksSerials} label="ردیابی بچ / سری ساخت" onChange={(e)=>setTracksLots(e.target.checked)}/><CheckboxField id="master-tracks_serials" checked={tracksSerials} label="ردیابی شماره سریال تکی" onChange={(e)=>setTracksSerials(e.target.checked)}/></div>:null}
        {hasNewVersion ? (
          <VersionReview onAccept={() => { setVersion(current.version); clearErrors(); }}>
            <p>
              <bdi dir="ltr" className="font-mono">{current.code}</bdi> — {current.name}
              {current.unit ? `، ${current.unit}` : ''}
              {current.branch_id ? `، ${branches.find((branch) => branch.id === current.branch_id)?.name ?? 'شعبه'}` : ''}
              {current.is_active ? '، فعال' : kind === 'counterparty' ? '، غیرفعال' : '، بایگانی'}
            </p>
          </VersionReview>
        ) : null}
        <FormMessage>{formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose} disabled={busy}>انصراف</Button>
          <Button type="submit" busy={busy} disabled={hasNewVersion} busyLabel="در حال ذخیره">ذخیره</Button>
        </div>
      </form> },
        { value: 'profile', label: kind === 'counterparty' ? 'مشخصات تجاری' : 'پرونده کالا', content: profile },
      ]} />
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

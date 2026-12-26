'use client';

import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { CheckIcon } from '@solar-icons/react/linear/check';
import { CoinsIcon } from '@solar-icons/react/line-duotone/coins';
import { HashtagIcon as HashIcon } from '@solar-icons/react/linear/hashtag';
import { CardholderIcon as IdentificationCardIcon } from '@solar-icons/react/line-duotone/cardholder';
import { LockIcon as LockSimpleIcon } from '@solar-icons/react/line-duotone/lock';
import { MapPointIcon as MapPinIcon } from '@solar-icons/react/line-duotone/map-point';
import { PhoneIcon } from '@solar-icons/react/line-duotone/phone';
import { ShieldCheckIcon } from '@solar-icons/react/bold-duotone/shield-check';
import { TextFormatIcon as TextAaIcon } from '@solar-icons/react/line-duotone/text-format';
import { UserRoundedIcon as UserIcon } from '@solar-icons/react/line-duotone/user-rounded';
import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { isApiError } from '@/lib/api/client';
import {
  companyApi,
  jalaliMonths,
  type CompanySettings,
  type CompanySettingsValues,
  type DisplayUnit,
  type EntityType,
} from '@/lib/api/company';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, toPersianDigits } from '@/lib/format';

type FormValues = { [K in keyof CompanySettingsValues]: string };

const fieldLabels: Record<keyof CompanySettingsValues, string> = {
  entity_type: 'نوع شخص',
  legal_name: 'نام',
  national_id: 'شناسهٔ ملی',
  registration_number: 'شمارهٔ ثبت',
  owner_national_code: 'کد ملی مالک',
  economic_code: 'کد اقتصادی',
  postal_code: 'کد پستی',
  address: 'نشانی',
  phone: 'تلفن',
  display_unit: 'واحد نمایش مبلغ',
  fiscal_year_start_month: 'آغاز سال مالی',
  letterhead_footer: 'پاورقی سربرگ',
  separate_posting_approval: 'تفکیک تهیه‌کننده و تأیید‌کنندهٔ سند',
};

const editableKeys = Object.keys(fieldLabels) as (keyof CompanySettingsValues)[];

// Identifiers that belong to one entity type; saving the other type clears them (D24).
const identityKeys = ['national_id', 'registration_number', 'owner_national_code'] as const;

/** Labels of saved identifiers that the request would clear. */
function clearedIdentifiers(saved: CompanySettings, request: CompanySettingsValues): string[] {
  return identityKeys.filter((key) => saved[key] && !request[key]).map((key) => fieldLabels[key]);
}

const entityOptions = [
  { value: 'legal', label: 'شخص حقوقی' },
  { value: 'natural', label: 'شخص حقیقی' },
];
const unitOptions = [
  { value: 'IRR', label: 'ریال' },
  { value: 'IRT', label: 'تومان' },
];
const separationOptions = [
  { value: 'false', label: 'خاموش' },
  { value: 'true', label: 'روشن' },
];
const monthOptions = jalaliMonths.map((month, index) => ({ value: String(index + 1), label: month }));

function toForm(settings: CompanySettings): FormValues {
  const values = {} as FormValues;
  for (const key of editableKeys) values[key] = String(settings[key] ?? '');
  return values;
}

function toRequest(values: FormValues, version: number): CompanySettingsValues & { version: number } {
  const optional = (value: string) => (value.trim() ? value.trim() : null);
  const legal = values.entity_type === 'legal';
  return {
    version,
    entity_type: values.entity_type as EntityType,
    legal_name: values.legal_name.trim(),
    national_id: legal ? optional(values.national_id) : null,
    registration_number: legal ? optional(values.registration_number) : null,
    owner_national_code: legal ? null : optional(values.owner_national_code),
    economic_code: optional(values.economic_code),
    postal_code: optional(values.postal_code),
    address: optional(values.address),
    phone: optional(values.phone),
    display_unit: values.display_unit as DisplayUnit,
    fiscal_year_start_month: Number(values.fiscal_year_start_month),
    letterhead_footer: optional(values.letterhead_footer),
    separate_posting_approval: values.separate_posting_approval === 'true',
  };
}

export function CompanyProfileView() {
  const { company } = useCompany();
  const settings = useResource(`company-settings:${company.company_id}`, (signal) =>
    companyApi.settings(company.company_id, { signal }),
  );

  return (
    <>
      <PageHeader
        icon={<BuildingsIcon size={24} />}
        title="مشخصات شرکت"
        description="هویت حقوقی و مالیاتی که در اسناد رسمی، فاکتور‌ها و سربرگ به کار می‌رود"
      />
      {settings.data === undefined && settings.loading ? (
        <Panel aria-label="مشخصات شرکت">
          <SkeletonRows rows={6} />
        </Panel>
      ) : settings.data === undefined ? (
        <Panel aria-label="مشخصات شرکت">
          <ErrorState
            message={errorMessage(settings.error)}
            action={
              <Button variant="secondary" onClick={settings.reload}>
                تلاش دوباره
              </Button>
            }
          />
        </Panel>
      ) : (
        <ProfileForm key={settings.data.version} initial={settings.data} onSaved={settings.setData} />
      )}
    </>
  );
}

function ProfileForm({ initial, onSaved }: { initial: CompanySettings; onSaved: (settings: CompanySettings) => void }) {
  const { company, can } = useCompany();
  const toast = useToast();
  const canEdit = can('company_settings', 'edit');
  const [base, setBase] = useState(initial);
  const [values, setValues] = useState(() => toForm(initial));
  const [conflict, setConflict] = useState<string[] | null>(null);
  const [pendingClear, setPendingClear] = useState<string[] | null>(null);
  const { busy, fieldErrors, formError, submit, reject } = useFormSubmit('company');

  const saved = toForm(base);
  const dirty = editableKeys.some((key) => values[key].trim() !== saved[key].trim());
  const legal = values.entity_type === 'legal';
  const locked = base.fiscal_calendar_locked;

  const bind = (key: keyof CompanySettingsValues) => ({
    value: values[key],
    onChange: (event: { target: { value: string } }) => setValues((current) => ({ ...current, [key]: event.target.value })),
    error: fieldErrors[key],
  });

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!values.legal_name.trim()) return reject({ legal_name: 'نام را وارد کنید.' });
    const cleared = clearedIdentifiers(base, toRequest(values, base.version));
    if (cleared.length) return setPendingClear(cleared);
    void save();
  }

  function confirmClear() {
    setPendingClear(null);
    void save();
  }

  async function save() {
    let conflicted = false;
    const result = await submit(async () => {
      try {
        return await companyApi.updateSettings(company.company_id, toRequest(values, base.version));
      } catch (error) {
        if (isApiError(error) && error.status === 409 && !error.field) conflicted = true;
        throw error;
      }
    });
    if (result) {
      setConflict(null);
      toast.success('مشخصات شرکت ذخیره شد.');
      onSaved(result);
      return;
    }
    if (conflicted) {
      // Keep the entered values; show what changed on the server and save on top of it.
      try {
        const latest = await companyApi.settings(company.company_id);
        const latestForm = toForm(latest);
        setConflict(editableKeys.filter((key) => latestForm[key] !== saved[key]).map((key) => fieldLabels[key]));
        setBase(latest);
      } catch (error) {
        toast.error(errorMessage(error));
      }
    }
  }

  return (
    <form noValidate onSubmit={onSubmit} className="flex flex-col gap-5" aria-label="مشخصات شرکت">
      <fieldset disabled={!canEdit} className="contents">
        <Panel aria-labelledby="company-identity-title" className="flex flex-col gap-4">
          <PanelTitle id="company-identity-title" icon={<IdentificationCardIcon size={18} aria-hidden className="text-primary" />}>
            هویت حقوقی و مالیاتی
          </PanelTitle>
          <div className="grid gap-4 md:grid-cols-2">
            <SelectField
              id="company-entity_type"
              label="نوع شخص"
              icon={<UserIcon size={18} />}
              required
              options={entityOptions}
              {...bind('entity_type')}
            />
            <TextField
              id="company-legal_name"
              label={legal ? 'نام ثبت‌شدهٔ شرکت' : 'نام و نام خانوادگی مالک'}
              icon={<TextAaIcon size={18} />}
              required
              maxLength={200}
              {...bind('legal_name')}
            />
            {legal ? (
              <>
                <TextField
                  id="company-national_id"
                  label="شناسهٔ ملی"
                  icon={<HashIcon size={18} />}
                  ltr
                  inputMode="numeric"
                  hint="۱۱ رقم"
                  {...bind('national_id')}
                />
                <TextField
                  id="company-registration_number"
                  label="شمارهٔ ثبت"
                  icon={<HashIcon size={18} />}
                  ltr
                  inputMode="numeric"
                  {...bind('registration_number')}
                />
              </>
            ) : (
              <TextField
                id="company-owner_national_code"
                label="کد ملی مالک"
                icon={<HashIcon size={18} />}
                ltr
                inputMode="numeric"
                hint="۱۰ رقم"
                {...bind('owner_national_code')}
              />
            )}
            <TextField
              id="company-economic_code"
              label="کد اقتصادی"
              icon={<HashIcon size={18} />}
              ltr
              inputMode="numeric"
              hint="۱۱ تا ۱۴ رقم"
              {...bind('economic_code')}
            />
          </div>
          <p className="text-xs leading-6 text-muted">
            قالب شناسه‌ها اکنون فقط از نظر تعداد رقم بررسی می‌شود. بررسی قانونی قالب و رقم کنترل پیش از پذیرش نهایی انجام می‌شود.
          </p>
        </Panel>

        <Panel aria-labelledby="company-contact-title" className="flex flex-col gap-4">
          <PanelTitle id="company-contact-title" icon={<MapPinIcon size={18} aria-hidden className="text-primary" />}>
            نشانی و تماس
          </PanelTitle>
          <div className="grid gap-4 md:grid-cols-2">
            <TextField
              id="company-postal_code"
              label="کد پستی"
              icon={<HashIcon size={18} />}
              ltr
              inputMode="numeric"
              hint="۱۰ رقم"
              {...bind('postal_code')}
            />
            <TextField
              id="company-phone"
              label="تلفن"
              icon={<PhoneIcon size={18} />}
              ltr
              inputMode="tel"
              maxLength={30}
              {...bind('phone')}
            />
            <div className="md:col-span-2">
              <TextField
                id="company-address"
                label="نشانی"
                icon={<MapPinIcon size={18} />}
                maxLength={500}
                {...bind('address')}
              />
            </div>
          </div>
        </Panel>

        <Panel aria-labelledby="company-fiscal-title" className="flex flex-col gap-4">
          <PanelTitle id="company-fiscal-title" icon={<CalendarBlankIcon size={18} aria-hidden className="text-primary" />}>
            نمایش مبلغ و سال مالی
          </PanelTitle>
          <div className="grid gap-4 md:grid-cols-2">
            <SelectField
              id="company-display_unit"
              label="واحد نمایش مبلغ"
              icon={<CoinsIcon size={18} />}
              required
              options={unitOptions}
              {...bind('display_unit')}
            />
            <SelectField
              id="company-fiscal_year_start_month"
              label="آغاز سال مالی"
              icon={<CalendarBlankIcon size={18} />}
              required
              disabled={locked}
              aria-describedby="company-fiscal-help"
              options={monthOptions}
              {...bind('fiscal_year_start_month')}
            />
          </div>
          <p id="company-fiscal-help" className="flex items-start gap-2 text-xs leading-6 text-muted">
            {locked ? <LockSimpleIcon size={16} aria-hidden className="mt-1 shrink-0" /> : null}
            {locked
              ? 'دورهٔ مالی ساخته شده است؛ آغاز سال مالی دیگر تغییر نمی‌کند.'
              : 'سال مالی از روز اول این ماه شروع می‌شود و به نام سالی که در آن پایان می‌یابد نامیده می‌شود. پس از ساخت نخستین دورهٔ مالی تغییر نمی‌کند.'}
          </p>
          <dl className="grid gap-1 rounded-control border border-border bg-surface px-4 py-3 text-sm">
            <dt className="text-muted">سال مالی جاری</dt>
            <dd className="font-medium">
              {toPersianDigits(String(base.current_fiscal_year.name))} — از {formatDate(base.current_fiscal_year.start)} تا{' '}
              {formatDate(base.current_fiscal_year.end)}
            </dd>
          </dl>
          <p className="text-xs leading-6 text-muted">
            مبلغ‌ها همیشه دقیق و به ریال نگهداری می‌شوند. اسناد رسمی و مالیاتی همیشه ریال نشان می‌دهند.
          </p>
        </Panel>

        <Panel aria-labelledby="company-controls-title" className="flex flex-col gap-4">
          <PanelTitle id="company-controls-title" icon={<ShieldCheckIcon size={18} aria-hidden className="text-primary" />}>
            کنترل ثبت اسناد
          </PanelTitle>
          <div className="grid gap-4 md:grid-cols-2">
            <SelectField
              id="company-separate_posting_approval"
              label="تفکیک تهیه‌کننده و تأیید‌کنندهٔ سند"
              icon={<ShieldCheckIcon size={18} />}
              aria-describedby="company-separation-help"
              options={separationOptions}
              {...bind('separate_posting_approval')}
            />
          </div>
          <p id="company-separation-help" className="text-xs leading-6 text-muted">
            وقتی روشن است، کسی که هر نسخه‌ای از پیش‌نویس سند را ساخته نمی‌تواند همان سند را تأیید و ثبت قطعی کند. تغییر فقط روی ثبت‌های بعدی اثر دارد.
          </p>
        </Panel>
      </fieldset>

      {conflict ? (
        <FormMessage tone="warning">
          {conflict.length
            ? `در این فاصله این موارد تغییر کرده است: ${conflict.join('، ')}. مقادیر شما حفظ شد؛ بررسی و دوباره ذخیره کنید.`
            : 'تنظیمات در این فاصله ذخیره شده است. مقادیر شما حفظ شد؛ بررسی و دوباره ذخیره کنید.'}
        </FormMessage>
      ) : null}
      <FormMessage>{formError}</FormMessage>
      <ConfirmDialog
        open={pendingClear !== null}
        onCancel={() => setPendingClear(null)}
        onConfirm={confirmClear}
        title={legal ? 'تغییر به شخص حقوقی' : 'تغییر به شخص حقیقی'}
        confirmLabel="حذف و ذخیره"
        destructive
        description={
          <>
            <p>با این تغییر، این شناسه‌های ذخیره‌شده از مشخصات شرکت حذف می‌شوند: {pendingClear?.join('، ')}.</p>
            <p className="text-muted">مقدار قبلی در تاریخچهٔ نسخه‌ها می‌ماند و اسنادی که با نسخهٔ قبلی صادر شده‌اند تغییر نمی‌کنند.</p>
          </>
        }
      />
      {canEdit ? (
        <div className="flex justify-end">
          <Button type="submit" busy={busy} busyLabel="در حال ذخیره" disabled={!dirty} icon={<CheckIcon size={18} aria-hidden />}>
            ذخیرهٔ مشخصات
          </Button>
        </div>
      ) : (
        <p className="text-sm text-muted">مجوز ویرایش مشخصات شرکت را ندارید.</p>
      )}
    </form>
  );
}

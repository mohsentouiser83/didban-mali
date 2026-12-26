'use client';

import { LetterIcon as EnvelopeIcon } from '@solar-icons/react/line-duotone/letter';
import { HashtagIcon as HashIcon } from '@solar-icons/react/linear/hashtag';
import { MapPointIcon as MapPinIcon } from '@solar-icons/react/line-duotone/map-point';
import { PhoneIcon } from '@solar-icons/react/line-duotone/phone';
import { TextFormatIcon as TextAaIcon } from '@solar-icons/react/line-duotone/text-format';
import { UserRoundedIcon as UserIcon } from '@solar-icons/react/line-duotone/user-rounded';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { FieldErrors } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { counterpartyRoles, masterApi, type CounterpartyCommercialProfile, type MasterRecord } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { toPersianDigits } from '@/lib/format';
import { latinDigits } from '@/lib/journal-format';

export const emptyProfile: CounterpartyCommercialProfile = {
  version: 0, role: 'both', details: { contacts: [], addresses: [] },
};

export function useCounterpartyProfile(companyId: string, recordId?: string) {
  return useResource(recordId ? `counterparty-commercial:${companyId}:${recordId}` : null,
    signal => masterApi.counterpartyProfile(companyId, recordId!, signal));
}

export function CounterpartyProfileDialog({record, onClose}: {record: MasterRecord; onClose: () => void}) {
  const {company: {company_id}} = useCompany();
  const profile = useCounterpartyProfile(company_id, record.id);
  return <Dialog open placement="end" title={`طرف حساب · ${record.name}`} onClose={onClose}>
    {profile.loading ? <SkeletonRows /> : profile.error ?
      <ErrorState message={errorMessage(profile.error)} action={<Button onClick={profile.reload}>تلاش مجدد</Button>} /> :
      profile.data && <CounterpartyFields profile={profile.data} />}
  </Dialog>;
}

export function validateProfile(profile: CounterpartyCommercialProfile, errors: FieldErrors) {
  profile.details.contacts.forEach((contact, index) => {
    if (!contact.name.trim()) errors[`commercial_profile.details.contacts.${index}.name`] = 'نام مخاطب را وارد کنید.';
  });
  profile.details.addresses.forEach((address, index) => {
    const prefix = `commercial_profile.details.addresses.${index}`;
    if (!address.label.trim()) errors[`${prefix}.label`] = 'عنوان نشانی را وارد کنید.';
    if (!address.address.trim()) errors[`${prefix}.address`] = 'نشانی را وارد کنید.';
    if (address.postal_code && !/^[0-9]{10}$/.test(address.postal_code)) {
      errors[`${prefix}.postal_code`] = 'کد پستی باید ۱۰ رقم باشد.';
    }
  });
}

export function CounterpartyFields({ profile, onChange, fieldErrors = {}, busy = false }: {
  profile: CounterpartyCommercialProfile;
  onChange?: (profile: CounterpartyCommercialProfile) => void;
  fieldErrors?: FieldErrors;
  busy?: boolean;
}) {
  const { role, details } = profile;
  const canEdit = Boolean(onChange);
  const disabled = !canEdit || busy;
  const setContacts = (contacts: typeof details.contacts) => onChange?.({ ...profile, details: { ...details, contacts } });
  const setAddresses = (addresses: typeof details.addresses) => onChange?.({ ...profile, details: { ...details, addresses } });
  const updateContact = (index: number, patch: Partial<typeof details.contacts[number]>) =>
    setContacts(details.contacts.map((row, i) => i === index ? { ...row, ...patch } : row));
  const updateAddress = (index: number, patch: Partial<typeof details.addresses[number]>) =>
    setAddresses(details.addresses.map((row, i) => i === index ? { ...row, ...patch } : row));

  return <div className="space-y-4">
    <SelectField id="master-commercial_profile.role" label="نقش طرف حساب" icon={<UserIcon size={16} />}
      value={role} options={Object.entries(counterpartyRoles).map(([value, label]) => ({ value, label }))} disabled={disabled} error={fieldErrors['commercial_profile.role']}
      onChange={event => onChange?.({ ...profile, role: event.target.value as typeof role })} />
    <section className="space-y-3" aria-label="اطلاعات تماس">
      <div className="flex items-center justify-between">
        <h3 className="font-medium">اطلاعات تماس</h3>
        {canEdit && <Button variant="secondary" disabled={disabled || details.contacts.length >= 20}
          onClick={() => setContacts([...details.contacts, { name: '', phone: '', email: '' }])}>
          افزودن اطلاعات تماس
        </Button>}
      </div>
      {!details.contacts.length && <p className="text-sm text-muted">اطلاعات تماسی ثبت نشده است.</p>}
      {details.contacts.map((contact, index) => {
        const prefix = `commercial_profile.details.contacts.${index}`;
        return <div key={index} className="grid gap-2 rounded-control border border-border p-3 sm:grid-cols-2">
          <TextField id={`master-${prefix}.name`} icon={<UserIcon size={16} />} maxLength={120}
            label={`نام مخاطب ${toPersianDigits(String(index + 1))}`} required value={contact.name}
            disabled={disabled} error={fieldErrors[`${prefix}.name`]}
            onChange={event => updateContact(index, { name: event.target.value })} />
          <TextField id={`master-${prefix}.phone`} label="تلفن" icon={<PhoneIcon size={16} />}
            maxLength={80} ltr value={contact.phone} disabled={disabled} error={fieldErrors[`${prefix}.phone`]}
            onChange={event => updateContact(index, { phone: event.target.value })} />
          <TextField id={`master-${prefix}.email`} label="ایمیل" icon={<EnvelopeIcon size={16} />}
            maxLength={180} ltr value={contact.email} disabled={disabled} error={fieldErrors[`${prefix}.email`]}
            onChange={event => updateContact(index, { email: event.target.value })} />
          {canEdit && <Button className="self-end" variant="secondary" disabled={disabled}
            onClick={() => setContacts(details.contacts.filter((_, i) => i !== index))}>
            حذف اطلاعات تماس
          </Button>}
        </div>;
      })}
    </section>
    <section className="space-y-3" aria-label="نشانی‌ها">
      <div className="flex items-center justify-between">
        <h3 className="font-medium">نشانی‌ها</h3>
        {canEdit && <Button variant="secondary" disabled={disabled || details.addresses.length >= 20}
          onClick={() => setAddresses([...details.addresses, { label: '', address: '', postal_code: null }])}>
          افزودن نشانی
        </Button>}
      </div>
      {!details.addresses.length && <p className="text-sm text-muted">نشانی‌ای ثبت نشده است.</p>}
      {details.addresses.map((address, index) => {
        const prefix = `commercial_profile.details.addresses.${index}`;
        return <div key={index} className="space-y-2 rounded-control border border-border p-3">
          <TextField id={`master-${prefix}.label`} maxLength={60} label="عنوان نشانی" icon={<TextAaIcon size={16} />}
            required value={address.label} disabled={disabled} error={fieldErrors[`${prefix}.label`]}
            onChange={event => updateAddress(index, { label: event.target.value })} />
          <TextField id={`master-${prefix}.address`} maxLength={500} label="نشانی" icon={<MapPinIcon size={16} />}
            required value={address.address} disabled={disabled} error={fieldErrors[`${prefix}.address`]}
            onChange={event => updateAddress(index, { address: event.target.value })} />
          <TextField id={`master-${prefix}.postal_code`} label="کد پستی" icon={<HashIcon size={16} />}
            ltr inputMode="numeric" maxLength={10} value={address.postal_code ?? ''} disabled={disabled}
            error={fieldErrors[`${prefix}.postal_code`]}
            onChange={event => updateAddress(index, { postal_code: latinDigits(event.target.value) || null })} />
          {canEdit && <Button variant="secondary" disabled={disabled}
            onClick={() => setAddresses(details.addresses.filter((_, i) => i !== index))}>
            حذف نشانی
          </Button>}
        </div>;
      })}
    </section>
  </div>;
}

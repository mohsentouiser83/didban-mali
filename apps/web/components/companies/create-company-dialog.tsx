'use client';

import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { useToast } from '@/components/ui/toast';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { profileLabels } from '@/lib/access-labels';
import { accessApi } from '@/lib/api/access';
import type { CompanyProfile } from '@/lib/api/types';

export function CreateCompanyDialog({ open, onClose, allowManufacturing }: { open: boolean; onClose: () => void; allowManufacturing: boolean }) {
  const router = useRouter();
  const toast = useToast();
  const [name, setName] = useState('');
  const [profile, setProfile] = useState<CompanyProfile>('commercial');
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('company');

  function close() {
    if (busy) return;
    clearErrors();
    onClose();
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!name.trim()) return reject({ name: 'نام شرکت را وارد کنید.' });
    const company = await submit(() => accessApi.createCompany({ name: name.trim(), profile }));
    if (!company) return;
    toast.success(`شرکت «${company.name}» ساخته شد.`);
    setName('');
    onClose();
    router.push(`/companies/${company.company_id}`);
    router.refresh();
  }

  return (
    <Dialog open={open} onClose={close} title="ساخت شرکت" icon={<BuildingsIcon size={22} />}>
      <form id="company-form" noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        <TextField
          id="company-name"
          label="نام شرکت"
          icon={<BuildingsIcon size={18} />}
          required
          maxLength={200}
          data-initial-focus
          value={name}
          onChange={(event) => setName(event.target.value)}
          error={fieldErrors.name}
        />
        {allowManufacturing && <SelectField
          id="company-profile"
          label="نوع فعالیت"
          required
          value={profile}
          onChange={(event) => setProfile(event.target.value as CompanyProfile)}
          options={(Object.keys(profileLabels) as CompanyProfile[]).map((value) => ({ value, label: profileLabels[value] }))}
          error={fieldErrors.profile}
        />}
        <FormMessage>{formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
          <Button variant="cancel" onClick={close} disabled={busy}>
            انصراف
          </Button>
          <Button type="submit" busy={busy} busyLabel="در حال ساخت">
            ساخت شرکت
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

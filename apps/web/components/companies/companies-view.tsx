'use client';

import { BuildingsIcon, CaretLeftIcon, PlusIcon, UsersIcon } from '@phosphor-icons/react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useState, type FormEvent } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { profileLabels, roleLabels } from '@/lib/access-labels';
import { accessApi } from '@/lib/api/access';
import type { Company, CompanyProfile } from '@/lib/api/types';

export function CompaniesView({ companies, canCreate }: { companies: Company[]; canCreate: boolean }) {
  const [creating, setCreating] = useState(false);
  const addButton = canCreate ? (
    <Button icon={<PlusIcon size={18} aria-hidden />} onClick={() => setCreating(true)}>
      شرکت جدید
    </Button>
  ) : null;
  const headerActions = canCreate ? (
    <>
      <Link
        href="/settings/users"
        className="inline-flex min-h-11 items-center gap-2 rounded-control border border-border bg-surface px-4 text-sm font-medium hover:border-lilac hover:bg-lilac-soft"
      >
        <UsersIcon aria-hidden size={18} />
        کاربران نصب
      </Link>
      {addButton}
    </>
  ) : null;

  return (
    <>
      <PageHeader
        icon={<BuildingsIcon size={24} weight="duotone" />}
        title="شرکتها"
        description="شرکتهایی که در آنها عضو هستید"
        actions={headerActions}
      />
      <Panel aria-label="فهرست شرکتها">
        {companies.length === 0 ? (
          <EmptyState
            icon={<BuildingsIcon size={40} weight="duotone" />}
            title="هنوز شرکتی ندارید"
            description={
              canCreate
                ? 'نخستین شرکت را بسازید و سپس اعضا و دسترسیها را تعیین کنید.'
                : 'مدیر نصب یا مالک شرکت باید شما را به شرکت اضافه کند.'
            }
            action={addButton}
          />
        ) : (
          <ul className="grid gap-3 md:grid-cols-2">
            {companies.map((company) => (
              <li key={company.company_id}>
                <Link
                  href={`/companies/${company.company_id}`}
                  className="flex min-h-16 items-center justify-between gap-3 rounded-control border border-border px-4 py-3 transition-colors duration-(--duration-control) hover:border-lilac hover:bg-lilac-soft"
                >
                  <span className="min-w-0">
                    <span className="block truncate font-medium">{company.name}</span>
                    <span className="mt-1 flex flex-wrap gap-1.5">
                      <Badge>{profileLabels[company.profile]}</Badge>
                      {company.role ? <Badge tone="primary">{roleLabels[company.role]}</Badge> : <Badge>مدیر نصب</Badge>}
                    </span>
                  </span>
                  <CaretLeftIcon aria-hidden size={18} className="shrink-0 text-muted" />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <CreateCompanyDialog open={creating} onClose={() => setCreating(false)} />
    </>
  );
}

function CreateCompanyDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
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
  }

  return (
    <Dialog open={open} onClose={close} title="ساخت شرکت" icon={<BuildingsIcon size={22} weight="duotone" />}>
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
        <SelectField
          id="company-profile"
          label="نوع فعالیت"
          required
          value={profile}
          onChange={(event) => setProfile(event.target.value as CompanyProfile)}
          options={(Object.keys(profileLabels) as CompanyProfile[]).map((value) => ({ value, label: profileLabels[value] }))}
          error={fieldErrors.profile}
        />
        <FormMessage>{formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
          <Button variant="secondary" onClick={close} disabled={busy}>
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

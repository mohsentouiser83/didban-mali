'use client';

import { Buildings2Icon as BuildingOfficeIcon } from '@solar-icons/react/line-duotone/buildings-2';
import { CheckIcon } from '@solar-icons/react/linear/check';
import { LetterIcon as EnvelopeSimpleIcon } from '@solar-icons/react/line-duotone/letter';
import { LockKeyholeIcon as LockKeyIcon } from '@solar-icons/react/line-duotone/lock-keyhole';
import { UserRoundedIcon as UserIcon } from '@solar-icons/react/line-duotone/user-rounded';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { FormMessage, TextField } from '@/components/ui/field';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { accessApi } from '@/lib/api/access';

const MIN_PASSPHRASE = 12;

// First-run setup: the organization and its installation administrator.
export function SetupForm() {
  const router = useRouter();
  const [values, setValues] = useState({
    organization_name: '',
    display_name: '',
    email: '',
    passphrase: '',
    confirm: '',
  });
  const { busy, fieldErrors, formError, submit, reject } = useFormSubmit('setup');
  const set = (field: keyof typeof values) => (event: { target: { value: string } }) =>
    setValues((current) => ({ ...current, [field]: event.target.value }));

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const errors: FieldErrors = {};
    if (!values.organization_name.trim()) errors.organization_name = 'نام سازمان را وارد کنید.';
    if (!values.display_name.trim()) errors.display_name = 'نام خود را وارد کنید.';
    if (!values.email.trim()) errors.email = 'ایمیل را وارد کنید.';
    if (values.passphrase.length < MIN_PASSPHRASE) errors.passphrase = 'عبارت عبور باید دستکم ۱۲ نویسه باشد.';
    else if (values.passphrase !== values.confirm) errors.confirm = 'تکرار عبارت عبور با خود آن یکسان نیست.';
    if (Object.keys(errors).length) return reject(errors);
    const user = await submit(() =>
      accessApi.setup({
        organization_name: values.organization_name.trim(),
        display_name: values.display_name.trim(),
        email: values.email.trim(),
        passphrase: values.passphrase,
      }),
    );
    if (!user) return;
    router.replace('/');
    router.refresh();
  }

  return (
    <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
      <TextField
        id="setup-organization_name"
        label="نام سازمان"
        icon={<BuildingOfficeIcon size={18} />}
        required
        maxLength={200}
        value={values.organization_name}
        onChange={set('organization_name')}
        error={fieldErrors.organization_name}
      />
      <TextField
        id="setup-display_name"
        label="نام مدیر نصب"
        icon={<UserIcon size={18} />}
        required
        autoComplete="name"
        maxLength={120}
        value={values.display_name}
        onChange={set('display_name')}
        error={fieldErrors.display_name}
      />
      <TextField
        id="setup-email"
        label="ایمیل"
        type="email"
        icon={<EnvelopeSimpleIcon size={18} />}
        required
        ltr
        autoComplete="username"
        value={values.email}
        onChange={set('email')}
        error={fieldErrors.email}
      />
      <TextField
        id="setup-passphrase"
        label="عبارت عبور"
        type="password"
        icon={<LockKeyIcon size={18} />}
        required
        ltr
        autoComplete="new-password"
        hint="دستکم ۱۲ نویسه؛ یک جملهٔ کوتاه و به‌یادماندنی مناسب است."
        value={values.passphrase}
        onChange={set('passphrase')}
        error={fieldErrors.passphrase}
      />
      <TextField
        id="setup-confirm"
        label="تکرار عبارت عبور"
        type="password"
        icon={<LockKeyIcon size={18} />}
        required
        ltr
        autoComplete="new-password"
        value={values.confirm}
        onChange={set('confirm')}
        error={fieldErrors.confirm}
      />
      <FormMessage>{formError}</FormMessage>
      <Button type="submit" busy={busy} busyLabel="در حال راه‌اندازی" icon={<CheckIcon size={18} aria-hidden />} className="w-full">
        راه‌اندازی
      </Button>
    </form>
  );
}

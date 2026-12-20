'use client';

import { EnvelopeSimpleIcon } from '@phosphor-icons/react/dist/csr/EnvelopeSimple';
import { LockKeyIcon } from '@phosphor-icons/react/dist/csr/LockKey';
import { SignInIcon } from '@phosphor-icons/react/dist/csr/SignIn';
import { useRouter } from 'next/navigation';
import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { FormMessage, TextField } from '@/components/ui/field';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { accessApi } from '@/lib/api/access';

export function LoginForm({ next }: { next?: string }) {
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [passphrase, setPassphrase] = useState('');
  const { busy, fieldErrors, formError, submit, reject } = useFormSubmit('login');

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const errors: FieldErrors = {};
    if (!email.trim()) errors.email = 'ایمیل را وارد کنید.';
    if (!passphrase) errors.passphrase = 'عبارت عبور را وارد کنید.';
    if (Object.keys(errors).length) return reject(errors);
    const user = await submit(() => accessApi.login({ email: email.trim(), passphrase }));
    if (!user) return;
    router.replace(next ?? '/');
    router.refresh();
  }

  return (
    <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
      <TextField
        id="login-email"
        label="ایمیل"
        type="email"
        autoComplete="username"
        icon={<EnvelopeSimpleIcon size={18} />}
        required
        ltr
        value={email}
        onChange={(event) => setEmail(event.target.value)}
        error={fieldErrors.email}
      />
      <TextField
        id="login-passphrase"
        label="عبارت عبور"
        type="password"
        autoComplete="current-password"
        icon={<LockKeyIcon size={18} />}
        required
        ltr
        value={passphrase}
        onChange={(event) => setPassphrase(event.target.value)}
        error={fieldErrors.passphrase}
      />
      <FormMessage>{formError}</FormMessage>
      <Button type="submit" busy={busy} busyLabel="در حال ورود" icon={<SignInIcon size={18} aria-hidden />} className="w-full">
        ورود
      </Button>
    </form>
  );
}

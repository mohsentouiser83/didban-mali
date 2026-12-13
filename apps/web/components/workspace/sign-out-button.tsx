'use client';

import { SignOutIcon } from '@phosphor-icons/react';
import { useRouter } from 'next/navigation';
import { useState } from 'react';

import { Button } from '@/components/ui/button';
import { useToast } from '@/components/ui/toast';
import { accessApi } from '@/lib/api/access';
import { errorMessage } from '@/lib/api/messages';

export function SignOutButton() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  async function signOut() {
    setBusy(true);
    try {
      await accessApi.logout();
      router.replace('/login');
      router.refresh();
    } catch (error) {
      toast.error(errorMessage(error));
      setBusy(false);
    }
  }
  return (
    <Button variant="secondary" onClick={signOut} busy={busy} busyLabel="در حال خروج" icon={<SignOutIcon size={18} aria-hidden />}>
      <span className="max-md:sr-only">خروج</span>
    </Button>
  );
}

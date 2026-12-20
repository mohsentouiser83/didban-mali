import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { AuthShell } from '@/components/auth/auth-shell';
import { SetupForm } from '@/components/auth/setup-form';
import { getSessionState } from '@/lib/server-session';

export const metadata: Metadata = { title: 'راه‌اندازی اولیه' };
export const dynamic = 'force-dynamic';

export default async function SetupPage() {
  const state = await getSessionState();
  if (state.kind === 'api_unreachable') redirect('/');
  if (state.kind === 'signed_in') redirect('/');
  if (state.kind === 'signed_out' && state.initialized) redirect('/login');
  return (
    <AuthShell title="راه‌اندازی اولیه" description="سازمان و حساب مدیر نصب را بسازید. این کار فقط یک بار انجام می‌شود.">
      <SetupForm />
    </AuthShell>
  );
}

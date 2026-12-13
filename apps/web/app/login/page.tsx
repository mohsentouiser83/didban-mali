import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { AuthShell } from '@/components/auth/auth-shell';
import { LoginForm } from '@/components/auth/login-form';
import { getSessionState } from '@/lib/server-session';

export const metadata: Metadata = { title: 'ورود' };
export const dynamic = 'force-dynamic';

export default async function LoginPage() {
  const state = await getSessionState();
  if (state.kind === 'signed_in') redirect('/');
  if (state.kind === 'signed_out' && !state.initialized) redirect('/setup');
  return (
    <AuthShell title="ورود" description="با ایمیل و عبارت عبور حساب خود وارد شوید.">
      <LoginForm />
    </AuthShell>
  );
}

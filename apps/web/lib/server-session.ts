import 'server-only';

import { cookies } from 'next/headers';
import { cache } from 'react';
import type { JournalSummary } from './api/journals';
import type { FiscalPeriods } from './api/periods';
import type { CompanyAccess, Me } from './api/types';

type Workspace = { access: CompanyAccess; periods: FiscalPeriods | null };

export const getWorkspace = cache(async (companyId: string): Promise<Workspace | undefined> => {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) return;
  try {
    const response = await getJson(`/api/companies/${companyId}/periods/workspace`, token);
    if (response.status === 200) return response.body as Workspace;
  } catch {
    // The existing client requests handle independent access and period errors.
  }
});

export async function getInitialJournals(companyId: string, limit: number) {
  const workspace = await getWorkspace(companyId);
  if (!workspace?.access.permissions.some(p => p.module === 'journals' && p.action === 'view')) return;
  const year = workspace.periods?.current_fiscal_year;
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) return;
  const query = new URLSearchParams({ limit: String(limit) });
  if (year) query.set('fiscal_year', String(year));
  try {
    const response = await getJson(`/api/companies/${companyId}/journals/summaries?${query}`, token);
    if (response.status === 200) return { year, rows: response.body as JournalSummary[] };
  } catch {
    // Let the client retry and surface an error in the list.
  }
}

const apiUrl = process.env.DIDBAN_API_URL || 'http://127.0.0.1:8000';
const SESSION_COOKIE = 'didban_session';

export type SessionState =
  | { kind: 'signed_in'; me: Me }
  | { kind: 'signed_out'; initialized: boolean }
  | { kind: 'api_unreachable' };

async function getJson(path: string, cookie?: string): Promise<{ status: number; body: unknown }> {
  const response = await fetch(`${apiUrl}${path}`, {
    cache: 'no-store',
    headers: cookie ? { Cookie: `${SESSION_COOKIE}=${cookie}` } : undefined,
    signal: AbortSignal.timeout(3000),
  });
  return { status: response.status, body: await response.json().catch(() => null) };
}

// Resolve the current user on the server before rendering a protected page.
// The server rechecks the session on every API call; this only chooses the page.
export async function getSessionState(): Promise<SessionState> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  try {
    if (token) {
      const me = await getJson('/api/auth/me', token);
      if (me.status === 200) return { kind: 'signed_in', me: me.body as Me };
    }
    const setup = await getJson('/api/setup/status');
    const initialized = Boolean((setup.body as { initialized?: boolean } | null)?.initialized);
    return { kind: 'signed_out', initialized };
  } catch {
    return { kind: 'api_unreachable' };
  }
}

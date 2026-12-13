import 'server-only';

import { cookies } from 'next/headers';

import type { Me } from './api/types';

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

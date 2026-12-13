import 'server-only';

export type SystemStatus =
  | { kind: 'ready'; schemaVersion: string }
  | { kind: 'schema_incompatible'; schemaVersion: string | null; expected: string | null }
  | { kind: 'database_unavailable' }
  | { kind: 'api_unreachable' };

type Readiness = {
  status: string;
  schema_version: string | null;
  expected_schema_version: string | null;
};

const apiUrl = process.env.DIDBAN_API_URL || 'http://127.0.0.1:8000';

export async function getSystemStatus(): Promise<SystemStatus> {
  let body: Readiness;
  try {
    const response = await fetch(`${apiUrl}/api/health/ready`, {
      cache: 'no-store',
      signal: AbortSignal.timeout(3000),
    });
    body = (await response.json()) as Readiness;
  } catch {
    return { kind: 'api_unreachable' };
  }
  if (body.status === 'ok' && body.schema_version) {
    return { kind: 'ready', schemaVersion: body.schema_version };
  }
  if (body.status === 'schema_incompatible') {
    return { kind: 'schema_incompatible', schemaVersion: body.schema_version, expected: body.expected_schema_version };
  }
  return { kind: 'database_unavailable' };
}

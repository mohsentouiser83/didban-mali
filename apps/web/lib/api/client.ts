// Browser client for the same-origin API. State-changing requests carry the
// header the server's cross-site guard requires; the session stays in an
// HttpOnly cookie that scripts never read.

const REQUEST_HEADER = 'X-Didban-Request';

export class ApiRequestError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly field: string | null,
  ) {
    super(message);
    this.name = 'ApiRequestError';
  }
}

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

type ErrorBody = { error?: { code?: string; message?: string; field?: string | null } };

export async function apiRequest<T>(
  path: string,
  options: { method?: Method; body?: unknown; signal?: AbortSignal; headers?: Record<string, string>; responseType?: 'blob' } = {},
): Promise<T> {
  const { method = 'GET', body, signal } = options;
  const headers: Record<string, string> = { ...options.headers, [REQUEST_HEADER]: '1', Accept: options.responseType === 'blob' ? 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' : 'application/json' };
  // A Blob (for example a selected File) is sent as raw bytes with its own type.
  const raw = typeof Blob !== 'undefined' && body instanceof Blob;
  if (raw) headers['Content-Type'] = (body as Blob).type || 'application/octet-stream';
  else if (body !== undefined) headers['Content-Type'] = 'application/json';

  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: raw ? (body as Blob) : body === undefined ? undefined : JSON.stringify(body),
      credentials: 'same-origin',
      cache: 'no-store',
      signal,
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new ApiRequestError(0, 'network', 'network unavailable', null);
  }

  if (response.status === 204) return undefined as T;
  if (response.ok && options.responseType === 'blob') return await response.blob() as T;
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = (data as ErrorBody | null)?.error;
    throw new ApiRequestError(
      response.status,
      detail?.code ?? 'unknown',
      detail?.message ?? response.statusText,
      detail?.field ?? null,
    );
  }
  return data as T;
}

export function isApiError(error: unknown): error is ApiRequestError {
  return error instanceof ApiRequestError;
}

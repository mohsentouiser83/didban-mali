import { apiRequest } from './client';
import type { OrderKind } from './trade-orders';
import type { TradeDocumentLineInput } from './trade-documents';

export type AssistantResult = { path: string; record_id: string | null; version: number | null; title: string };
export type AssistantRequest = {
  id: string; version: number; operation: string; status: string;
  required_field: string | null; question: string | null; result: AssistantResult | null;
  channel: string | null; context: Record<string, string> | null; message?: string | null;
};
export type InvoiceIntent = {
  operation: 'draft_invoice'; kind: OrderKind; order_id?: string; warehouse_id?: string;
  document_date?: string; lines?: TradeDocumentLineInput[];
};
export type VoiceNote = {
  id: string; version: number; digest: string; status: 'queued' | 'review' | 'model_unavailable' | 'forwarded' | 'cancelled';
  transcript: string | null; reviewed_transcript: string | null; reason: string | null; path: string; model_version: string | null;
};
type Evidence = { field: string; value: string; evidence: string; page: number };
export type Intake = {
  id: string; trade_kind: OrderKind; version: number; digest: string; status: string; media_type: string;
  snapshot: {
    extraction?: { fields: Evidence[]; questions: string[] }; reason?: string; model_version?: string;
    workbook?: { status: string; sheets?: { name: string; headers: string[]; header_rows: string[][] }[];
      rows?: { row: number; values: Record<string, string | null>; errors: { field: string | null; code: string }[] }[];
      proposed_invoice?: InvoiceIntent | null };
  };
};
export type IntakeHints = {
  counterparties: { record_id: string; code: string; name: string }[];
  accounts: { record_id: string; code: string; name: string }[];
  possible_duplicates: { invoice_id: string; reference: string; document_date: string; booked_amount_irr: string }[];
  limitations: string[];
};
export type Batch = {
  id: string; version: number; digest: string; status: string;
  question: { item_id: string; field: string; text: string } | null;
  items: { id: string; status: string; field: string | null; reason: string | null; subtotal_irr: string | null;
    candidate: { invoice: InvoiceIntent; source_id: string | null }; draft: AssistantResult | null; posting: AssistantResult | null }[];
};
export type { FinancialExplanation as Explanation } from './financial-review';
export type PendingWork = { id: string; status: string; due_on: string; amount_irr: string | null; reason: string; review_path: string; source_path: string };

const root = (id: string) => `/api/companies/${id}/assistant`;
const thread = (id: string, threadId: string) => `${root(id)}/threads/${threadId}`;
const intake = (id: string) => `/api/companies/${id}/invoice-intake`;
export const assistantApi = {
  threads: (id: string, signal?: AbortSignal) => apiRequest<string[]>(`${root(id)}/threads`, { signal }),
  start: (id: string) => apiRequest<{ id: string }>(`${root(id)}/threads`, { method: 'POST' }),
  history: (id: string, threadId: string, signal?: AbortSignal) => apiRequest<AssistantRequest[]>(thread(id, threadId), { signal }),
  attach: (id: string, threadId: string, file: File, key: string) =>
    apiRequest<AssistantRequest>(`${thread(id, threadId)}/attachments`, {
      method: 'POST',
      body: file.slice(0, file.size, 'application/octet-stream'),
      headers: { 'Idempotency-Key': key, 'X-Didban-Source-Name': encodeURIComponent(file.name) },
    }),
  text: (id: string, threadId: string, body: { request_key: string; text: string }) =>
    apiRequest<AssistantRequest>(`${thread(id, threadId)}/text`, { method: 'POST', body }),
  answer: (id: string, threadId: string, request: AssistantRequest, answer: Record<string, unknown>) =>
    apiRequest<AssistantRequest>(`${thread(id, threadId)}/requests/${request.id}/answer`, { method: 'POST', body: { version: request.version, answer } }),
  voices: (id: string, threadId: string, signal?: AbortSignal) => apiRequest<VoiceNote[]>(`${thread(id, threadId)}/voice`, { signal }),
  uploadVoice: (id: string, threadId: string, body: Blob, key: string) =>
    apiRequest<VoiceNote>(`${thread(id, threadId)}/voice`, { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
  resolveVoice: (note: VoiceNote, transcript: string | null) =>
    apiRequest<VoiceNote>(`${note.path}/${transcript === null ? 'cancel' : 'confirm'}`, { method: 'POST', body: { version: note.version, digest: note.digest, ...(transcript === null ? {} : { transcript }) } }),
  batches: (id: string, threadId: string, signal?: AbortSignal) => apiRequest<Batch[]>(`${thread(id, threadId)}/batches`, { signal }),
  createBatch: (id: string, threadId: string, key: string, items: { invoice: InvoiceIntent; source_id: string }[]) =>
    apiRequest<Batch>(`${thread(id, threadId)}/batches`, { method: 'POST', body: { request_key: key, items } }),
  batchAction: (id: string, threadId: string, batch: Batch, action: Record<string, unknown>) =>
    apiRequest<Batch>(`${thread(id, threadId)}/batches/${batch.id}/actions`, { method: 'POST', body: { ...action, version: batch.version, digest: batch.digest } }),
  uploadInvoice: (id: string, kind: OrderKind, file: File) =>
    apiRequest<Intake>(`${intake(id)}/sources/${kind}`, { method: 'POST', body: file }),
  intake: (id: string, sourceId: string, signal?: AbortSignal) => apiRequest<Intake>(`${intake(id)}/${sourceId}`, { signal }),
  intakeHints: (id: string, source: Intake, signal?: AbortSignal) =>
    apiRequest<IntakeHints>(`${intake(id)}/${source.id}/versions/${source.version}/review-hints`, { signal }),
  mapWorkbook: (id: string, source: Intake, mapping: { sheet: string; header_row: number; columns: Record<string, number> }) =>
    apiRequest<Intake>(`${intake(id)}/${source.id}/workbook-mapping`, { method: 'POST', body: { version: source.version, digest: source.digest, mapping } }),
  templateUrl: (id: string, kind: OrderKind) => `${intake(id)}/templates/${kind}/xlsx`,
  sourceUrl: (id: string, sourceId: string) => `${intake(id)}/${sourceId}/source`,
};

import { apiRequest } from './client';
import type { StudioSaved } from './report-studio';
import type { Role } from './types';

export type DeliveryChannel = 'email' | 'telegram' | 'bale';
export type DeliveryStatus = 'queued' | 'in_flight' | 'accepted' | 'rejected' | 'retryable' | 'renewal_required' | 'inquiry_required';
export type Delivery = {
  id: string; report_id: string; report_version: number; recipient_membership_id: string; channel: DeliveryChannel;
  scheduled_for: string; status: DeliveryStatus; provider_version: number; revoked: boolean;
  recipient_name: string | null; provider_reason: string | null; created_at: string; revoked_at: string | null; retry_pending: boolean;
};
export type DeliveryEvent = { version: number; status: DeliveryStatus; reason: string | null; created_at: string };
export type DeliveryRecipient = { membership_id: string; display_name: string; role: Role; email: string | null; channels: DeliveryChannel[] };
export type DeliveryIntent = { recipient_membership_id: string; channel: DeliveryChannel; request_key: string; scheduled_for: string | null };
export type DeliverySchedule = {
  id: string; version: number; enabled: boolean; first_run_at: string; interval_days: number | null;
  action: { action: 'report_delivery'; report_id: string; version: number; digest: string; recipient_membership_id: string; channel: DeliveryChannel };
};
export type DeliveryRun = { due_at: string; version: number; status: string; outcome: string; record_id: string | null };
const root = (id: string) => `/api/companies/${encodeURIComponent(id)}`;
const base = (id: string) => `${root(id)}/report-deliveries`;
const automation = (id: string) => `${root(id)}/finance-automation`;
const reportQuery = (saved: StudioSaved, extra: Record<string, string> = {}) => new URLSearchParams({ report_id: saved.id, report_version: String(saved.version), ...extra });

export const reportDeliveryApi = {
  list: (id: string, saved: StudioSaved, offset: number, limit: number, signal?: AbortSignal) =>
    apiRequest<Delivery[]>(`${base(id)}?${reportQuery(saved, { offset: String(offset), limit: String(limit) })}`, { signal }),
  recipients: (id: string, saved: StudioSaved, signal?: AbortSignal) =>
    apiRequest<DeliveryRecipient[]>(`${base(id)}/recipients?${reportQuery(saved)}`, { signal }),
  create: (id: string, saved: StudioSaved, intent: DeliveryIntent) =>
    apiRequest<Delivery>(base(id), { method: 'POST', body: { report_id: saved.id, report_version: saved.version, digest: saved.digest, ...intent } }),
  get: (id: string, deliveryId: string, signal?: AbortSignal) => apiRequest<Delivery>(`${base(id)}/${encodeURIComponent(deliveryId)}`, { signal }),
  events: (id: string, deliveryId: string, signal?: AbortSignal) => apiRequest<DeliveryEvent[]>(`${base(id)}/${encodeURIComponent(deliveryId)}/events`, { signal }),
  retry: (id: string, item: Delivery) => apiRequest<Delivery>(`${base(id)}/${encodeURIComponent(item.id)}/retry`, { method: 'POST', body: { version: item.provider_version } }),
  revoke: (id: string, item: Delivery) => apiRequest<Delivery>(`${base(id)}/${encodeURIComponent(item.id)}/revoke`, { method: 'POST' }),
  schedules: (id: string, saved: StudioSaved, signal?: AbortSignal) => apiRequest<DeliverySchedule[]>(`${base(id)}/schedules?${reportQuery(saved)}`, { signal }),
  createSchedule: (id: string, saved: StudioSaved, intent: DeliveryIntent, intervalDays: number) => apiRequest<DeliverySchedule>(automation(id), {
    method: 'POST', body: { request_key: intent.request_key, first_run_at: intent.scheduled_for, interval_days: intervalDays, action: { action: 'report_delivery', report_id: saved.id, version: saved.version, digest: saved.digest, recipient_membership_id: intent.recipient_membership_id, channel: intent.channel } },
  }),
  cancelSchedule: (id: string, item: DeliverySchedule) => apiRequest<DeliverySchedule>(`${automation(id)}/${encodeURIComponent(item.id)}/cancel`, { method: 'POST', body: { version: item.version } }),
  scheduleHistory: (id: string, scheduleId: string, signal?: AbortSignal) => apiRequest<DeliveryRun[]>(`${automation(id)}/${encodeURIComponent(scheduleId)}/history`, { signal }),
};

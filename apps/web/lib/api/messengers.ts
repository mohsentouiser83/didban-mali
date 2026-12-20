import { apiRequest } from './client';

export type MessengerChannel = 'telegram' | 'bale';
export type MessengerPairing = { id: string; channel: MessengerChannel; expires_at: string; confirmed_at: string | null; revoked_at: string | null };
export type PairingChallenge = { id: string; token: string; expires_at: string };
const root = (id: string) => `/api/companies/${encodeURIComponent(id)}/messengers`;
export const messengersApi = {
  channels: (id: string, signal?: AbortSignal) => apiRequest<MessengerChannel[]>(`${root(id)}/channels`, { signal }),
  list: (id: string, signal?: AbortSignal) => apiRequest<MessengerPairing[]>(`${root(id)}/pairings`, { signal }),
  challenge: (id: string, channel: MessengerChannel) => apiRequest<PairingChallenge>(`${root(id)}/${channel}/pairings`, { method: 'POST' }),
  revoke: (id: string, pairingId: string) => apiRequest<void>(`${root(id)}/pairings/${encodeURIComponent(pairingId)}`, { method: 'DELETE' }),
};

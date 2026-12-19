import { apiRequest } from './client';

export type Floor = { version: number; floor_irr: string | null };
export type Verification = { instrument_id: string; balance_date: string; version: number; balance_irr: string; restricted_irr: string; evidence: string; verified_at: string; verified_by: string };
export type CashAccount = { instrument_id: string; kind: 'bank_account' | 'cash_box'; name: string; currency_code: string | null; branch_id: string | null; active: boolean; verification: Verification | null; reconciliation_status: string | null; status: string; current_balance_irr: string | null };
export type CashPosition = { as_of: string; bank_irr: string | null; cash_irr: string | null; restricted_irr: string | null; usable_irr: string | null; coverage_limits: string[]; accounts: CashAccount[] };
export type Driver = { kind: string; source_id: string; position: number | null; reference: string; direction: 'inflow' | 'outflow'; amount_irr: string | null; due_date: string | null; expected_date: string | null; timing: string | null; missing: string | null };
export type ForecastDay = { day: string; known_inflow_irr: string; known_outflow_irr: string; closing_irr: string | null; operating_floor_shortfall_irr: string | null; negative_cash_shortfall_irr: string | null; drivers: Driver[] };
type DatedAmount = { day: string; amount_irr: string };
export type Projection = { days: ForecastDay[]; unknown_drivers: Driver[]; coverage_limits: string[]; first_floor_shortfall: DatedAmount | null; first_negative_cash: DatedAmount | null; lowest_balance: DatedAmount | null; closing_irr: string | null };
export type Forecast = { as_of: string; opening: CashPosition; floor: Floor; baseline: Projection; scenarios: { name: string; projection: Projection; closing_change_irr: string | null; lowest_balance_change_irr: string | null }[]; unavailable_sources: string[]; horizon_days: number };
export type SavedForecast = { id: string; as_of: string; created_at: string; policy_version: number; opening_irr: string | null; projected_closing_irr: string | null; coverage_limits: string[] };
export type ForecastActuals = { forecast: SavedForecast; through: string; days: { day: string; projected_closing_irr: string | null; forecast_known_net_irr: string; actual_closing_irr: string | null; actual_change_irr: string | null; closing_variance_irr: string | null; actual_limits: string[] }[] };
type VerifyInput = Pick<Verification, 'balance_date' | 'version' | 'balance_irr' | 'restricted_irr' | 'evidence'>;
type Change = Pick<Driver, 'kind' | 'source_id' | 'position'> & { expected_date: string };
const root = (id: string) => `/api/companies/${id}/liquidity`;
const query = (date: string) => new URLSearchParams({ as_of: date });
export const liquidityApi = {
  balances: (id: string, date: string, signal?: AbortSignal) => apiRequest<CashPosition>(`${root(id)}/balances?${query(date)}`, { signal }),
  verify: (id: string, instrument: string, body: VerifyInput) => apiRequest<Verification>(`${root(id)}/balances/${instrument}/verify`, { method: 'POST', body }),
  floor: (id: string, signal?: AbortSignal) => apiRequest<Floor>(`${root(id)}/operating-floor`, { signal }),
  setFloor: (id: string, body: Floor) => apiRequest<Floor>(`${root(id)}/operating-floor`, { method: 'PUT', body }),
  forecast: (id: string, date: string, signal?: AbortSignal) => apiRequest<Forecast>(`${root(id)}/forecast?${query(date)}`, { signal }),
  saveForecast: (id: string, date: string, key: string) => apiRequest<SavedForecast>(`${root(id)}/forecast/snapshots`, { method: 'POST', body: { as_of: date }, headers: { 'Idempotency-Key': key } }),
  actuals: (id: string, snapshot: string, through: string, signal?: AbortSignal) => apiRequest<ForecastActuals>(`${root(id)}/forecast/snapshots/${snapshot}/actuals?${new URLSearchParams({ through })}`, { signal }),
  compare: (id: string, date: string, name: string, changes: Change[]) => apiRequest<Forecast>(`${root(id)}/forecast/compare`, { method: 'POST', body: { as_of: date, scenarios: [{ name, changes }] } }),
};

// Company settings API calls (D24). The server rechecks membership,
// company settings permission, and the current version on every call.

import { apiRequest } from './client';

export type EntityType = 'legal' | 'natural';
export type DisplayUnit = 'IRR' | 'IRT';

export type FiscalYear = { name: number; start: string; end: string };

export type CompanySettingsValues = {
  entity_type: EntityType;
  legal_name: string;
  national_id: string | null;
  registration_number: string | null;
  owner_national_code: string | null;
  economic_code: string | null;
  postal_code: string | null;
  address: string | null;
  phone: string | null;
  display_unit: DisplayUnit;
  fiscal_year_start_month: number;
  letterhead_footer: string | null;
  /** D27: the preparer of a journal cannot approve and post it. */
  separate_posting_approval: boolean;
};

export type CompanySettings = CompanySettingsValues & {
  fiscal_calendar_locked: boolean;
  has_logo: boolean;
  version: number;
  updated_at: string;
  current_fiscal_year: FiscalYear;
};

export type TaxUnitValues = {
  tax_branch_code: string;
  address: string | null;
};

export type BranchUnit = {
  branch_id: string;
  branch_code: string;
  branch_name: string;
  version: number;
};

export type TaxUnit = BranchUnit & TaxUnitValues;
export type InsuranceUnit = BranchUnit & { insurance_code: string };

export type NumberSeries = {
  document_type: string;
  label: string;
  fiscal_year: number;
  prefix: string;
  digits: number;
  last_number: number;
  version: number;
  locked: boolean;
  configured: boolean;
  example: string;
};

type Opts = { signal?: AbortSignal };
const company = (companyId: string) => `/api/companies/${encodeURIComponent(companyId)}`;

export const companyApi = {
  settings: (companyId: string, { signal }: Opts = {}) =>
    apiRequest<CompanySettings>(`${company(companyId)}/company-settings`, { signal }),
  updateSettings: (companyId: string, body: CompanySettingsValues & { version: number }) =>
    apiRequest<CompanySettings>(`${company(companyId)}/company-settings`, { method: 'PUT', body }),
  updateLetterheadFooter: (companyId: string, version: number, footer: string | null) =>
    apiRequest<CompanySettings>(`${company(companyId)}/company-settings/letterhead-footer`, {
      method: 'PUT',
      body: { version, footer },
    }),
  uploadLogo: (companyId: string, version: number, file: Blob) =>
    apiRequest<CompanySettings>(`${company(companyId)}/company-settings/logo?version=${version}`, {
      method: 'PUT',
      body: file,
    }),
  removeLogo: (companyId: string, version: number) =>
    apiRequest<CompanySettings>(`${company(companyId)}/company-settings/logo?version=${version}`, {
      method: 'DELETE',
    }),
  /** Same-origin, authorized image URL; the version busts the browser cache after a change. */
  logoUrl: (companyId: string, version: number) => `${company(companyId)}/company-settings/logo?v=${version}`,

  taxUnits: (companyId: string, { signal }: Opts = {}) =>
    apiRequest<TaxUnit[]>(`${company(companyId)}/tax-units`, { signal }),
  setTaxUnit: (
    companyId: string,
    branchId: string,
    body: TaxUnitValues & { version: number },
  ) =>
    apiRequest<TaxUnit>(`${company(companyId)}/tax-units/${encodeURIComponent(branchId)}`, {
      method: 'PUT',
      body,
    }),

  insuranceUnits: (companyId: string, { signal }: Opts = {}) =>
    apiRequest<InsuranceUnit[]>(`${company(companyId)}/insurance-units`, { signal }),
  setInsuranceUnit: (companyId: string, branchId: string, body: { insurance_code: string; version: number }) =>
    apiRequest<InsuranceUnit>(`${company(companyId)}/insurance-units/${encodeURIComponent(branchId)}`, {
      method: 'PUT',
      body,
    }),

  numberSeries: (companyId: string, fiscalYear: number | null, { signal }: Opts = {}) =>
    apiRequest<NumberSeries[]>(
      `${company(companyId)}/number-series${fiscalYear ? `?fiscal_year=${fiscalYear}` : ''}`,
      { signal },
    ),
  updateSeries: (
    companyId: string,
    documentType: string,
    fiscalYear: number,
    body: { version: number; prefix: string; digits: number },
  ) =>
    apiRequest<NumberSeries>(
      `${company(companyId)}/number-series/${encodeURIComponent(documentType)}/${fiscalYear}`,
      { method: 'PUT', body },
    ),

};

export const jalaliMonths = [
  'فروردین',
  'اردیبهشت',
  'خرداد',
  'تیر',
  'مرداد',
  'شهریور',
  'مهر',
  'آبان',
  'آذر',
  'دی',
  'بهمن',
  'اسفند',
] as const;

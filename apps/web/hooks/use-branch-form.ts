'use client';

import { useState } from 'react';

import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { isApiError } from '@/lib/api/client';
import { companyApi, type TaxUnitValues } from '@/lib/api/company';
import type { Branch } from '@/lib/api/types';

const EMPTY_TAX: TaxUnitValues = { tax_branch_code: '', postal_code: null, address: null };
const TAX_FIELD_MAP = {
  'tax_unit.tax_branch_code': 'tax_branch_code',
  'tax_unit.postal_code': 'postal_code',
  'tax_unit.address': 'address',
};

export function useBranchForm(branch: Branch | null, onConflict: () => void) {
  const { company, can, access } = useCompany();
  const companyId = company.company_id;
  const [code, setCode] = useState(branch?.code ?? '');
  const [name, setName] = useState(branch?.name ?? '');
  const [active, setActive] = useState(branch?.is_active ?? true);
  const [taxDraft, setTaxDraft] = useState<TaxUnitValues | null>(null);
  const form = useFormSubmit('branch', TAX_FIELD_MAP);

  const canViewTax = !!branch && can('tax_units', 'view');
  const canEditTax = can('tax_units', 'edit') &&
    (branch ? canViewTax : access?.branch_scope === 'all' || access?.is_installation_admin === true);
  const tax = useResource(canViewTax ? `branch-tax:${companyId}:${branch.id}` : null,
    (signal) => companyApi.taxUnit(companyId, branch!.id, { signal }));
  const currentTax = tax.data ?? EMPTY_TAX;
  const taxValues = taxDraft ?? currentTax;
  const normalizedTax = {
    tax_branch_code: taxValues.tax_branch_code.trim(),
    postal_code: taxValues.postal_code?.trim() || null,
    address: taxValues.address?.trim() || null,
  };
  const writeTax = canEditTax && (!branch || (tax.data !== undefined && !tax.loading && !tax.error)) &&
    (normalizedTax.tax_branch_code !== currentTax.tax_branch_code ||
      normalizedTax.postal_code !== currentTax.postal_code ||
      normalizedTax.address !== currentTax.address);
  const newName = name.trim() !== branch?.name ? name.trim() : undefined;
  const newActive = active !== branch?.is_active ? active : undefined;

  async function save() {
    const errors: FieldErrors = {};
    if (!branch && !code.trim()) errors.code = 'کد شعبه را وارد کنید.';
    if (!name.trim()) errors.name = 'نام شعبه را وارد کنید.';
    if (writeTax && !normalizedTax.tax_branch_code) {
      errors.tax_branch_code = 'کد شعبهٔ مالیاتی را وارد کنید.';
    }
    if (Object.keys(errors).length) return form.reject(errors);
    return form.submit(async () => {
      if (!branch) {
        return accessApi.createBranch(companyId, {
          code: code.trim(),
          name: name.trim(),
          tax_unit: writeTax ? normalizedTax : undefined,
        });
      }
      try {
        return await accessApi.updateBranch(companyId, branch.id, {
          version: branch.version,
          name: newName,
          is_active: newActive,
          tax_unit: writeTax ? { ...normalizedTax, version: tax.data?.version ?? 0 } : undefined,
        });
      } catch (error) {
        if (isApiError(error) && error.status === 409 && !error.field) onConflict();
        throw error;
      }
    });
  }

  return {
    ...form, code, setCode, name, setName, active, setActive,
    canDeactivate: can('branches', 'delete'),
    showTax: canViewTax || canEditTax, canEditTax, tax, taxValues, setTaxDraft,
    dirty: !!branch && (newName !== undefined || newActive !== undefined || writeTax),
    save,
  };
}

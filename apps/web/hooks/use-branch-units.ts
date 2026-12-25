'use client';

import { useState } from 'react';

import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { isApiError } from '@/lib/api/client';
import { companyApi, type BranchUnit } from '@/lib/api/company';

export type UnitKind = 'tax' | 'insurance';

export const unitLabels = {
  tax: { name: 'واحد مالیاتی', code: 'کد شعبهٔ مالیاتی', field: 'tax_branch_code' },
  insurance: { name: 'واحد بیمه', code: 'کد واحد بیمه', field: 'insurance_code' },
};

export type UnitRow = BranchUnit & { code: string; address: string | null };

export function useBranchUnits(companyId: string, kind: UnitKind) {
  return useResource(`${kind}-units:${companyId}`, async (signal): Promise<UnitRow[]> => {
    if (kind === 'tax') {
      const units = await companyApi.taxUnits(companyId, { signal });
      return units.map((unit) => ({ ...unit, code: unit.tax_branch_code }));
    }
    const units = await companyApi.insuranceUnits(companyId, { signal });
    return units.map((unit) => ({ ...unit, code: unit.insurance_code, address: null }));
  });
}

export function useBranchUnitForm(
  companyId: string,
  kind: UnitKind,
  unit: UnitRow | null,
  existing: UnitRow[],
  onConflict: () => void,
) {
  const [branchId, setBranchId] = useState(unit?.branch_id ?? '');
  const [code, setCode] = useState(unit?.code ?? '');
  const [address, setAddress] = useState(unit?.address ?? '');
  const form = useFormSubmit('branch-unit');
  const branches = useResource(unit ? null : `branches:${companyId}`, (signal) =>
    accessApi.listBranches(companyId, { signal }),
  );
  const taken = new Set(existing.map((item) => item.branch_id));
  const available = (branches.data ?? []).filter((branch) => branch.is_active && !taken.has(branch.id));
  const dirty = !unit || code.trim() !== unit.code || address.trim() !== (unit.address ?? '');

  async function save(): Promise<BranchUnit | undefined> {
    const errors: FieldErrors = {};
    const labels = unitLabels[kind];
    if (!branchId) errors.branch_id = 'شعبه را انتخاب کنید.';
    if (!code.trim()) errors[labels.field] = `${labels.code} را وارد کنید.`;
    if (Object.keys(errors).length) {
      form.reject(errors);
      return;
    }

    const version = unit?.version ?? 0;
    return form.submit(async () => {
      try {
        if (kind === 'tax') {
          return await companyApi.setTaxUnit(companyId, branchId, {
            version, tax_branch_code: code.trim(), address: address.trim() || null,
          });
        }
        return await companyApi.setInsuranceUnit(companyId, branchId, {
          version, insurance_code: code.trim(),
        });
      } catch (error) {
        if (isApiError(error) && error.status === 409 && (!error.field || error.field === 'version')) {
          onConflict();
        }
        throw error;
      }
    });
  }

  return {
    ...form, branches, available, branchId, setBranchId, code, setCode, address, setAddress,
    canSave: dirty && (!!unit || available.length > 0),
    save,
  };
}

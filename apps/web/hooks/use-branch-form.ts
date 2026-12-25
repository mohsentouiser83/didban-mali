'use client';

import { useState } from 'react';

import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { accessApi } from '@/lib/api/access';
import { isApiError } from '@/lib/api/client';
import type { Branch } from '@/lib/api/types';

export function useBranchForm(branch: Branch | null, onConflict: () => void) {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const [code, setCode] = useState(branch?.code ?? '');
  const [name, setName] = useState(branch?.name ?? '');
  const [active, setActive] = useState(branch?.is_active ?? true);
  const form = useFormSubmit('branch');
  const newName = name.trim() !== branch?.name ? name.trim() : undefined;
  const newActive = active !== branch?.is_active ? active : undefined;

  async function save() {
    const errors: FieldErrors = {};
    if (!branch && !code.trim()) errors.code = 'کد شعبه را وارد کنید.';
    if (!name.trim()) errors.name = 'نام شعبه را وارد کنید.';
    if (Object.keys(errors).length) return form.reject(errors);
    return form.submit(async () => {
      if (!branch) {
        return accessApi.createBranch(companyId, {
          code: code.trim(),
          name: name.trim(),
        });
      }
      try {
        return await accessApi.updateBranch(companyId, branch.id, {
          version: branch.version,
          name: newName,
          is_active: newActive,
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
    dirty: !!branch && (newName !== undefined || newActive !== undefined),
    save,
  };
}

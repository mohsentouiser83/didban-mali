'use client';

import { BranchingPathsDownIcon as GitBranchIcon } from '@solar-icons/react/line-duotone/branching-paths-down';

import { FieldError } from '@/components/ui/field';
import { CheckboxField, SelectField } from '@/components/ui/selection';
import { branchScopeLabels } from '@/lib/access-labels';
import type { Branch, BranchScope } from '@/lib/api/types';

// Branch scope selector. The branch list is rendered only for the "selected"
// scope, so the inactive field is excluded from the DOM and validation.
export function BranchScopeFields({
  idPrefix,
  scope,
  onScopeChange,
  selected,
  onSelectedChange,
  branches,
  branchesUnavailable,
  error,
  disabled,
}: {
  idPrefix: string;
  scope: BranchScope;
  onScopeChange: (scope: BranchScope) => void;
  selected: string[];
  onSelectedChange: (ids: string[]) => void;
  branches: Branch[] | undefined;
  branchesUnavailable?: boolean;
  error?: string | null;
  disabled?: boolean;
}) {
  const active = (branches ?? []).filter((branch) => branch.is_active || selected.includes(branch.id));
  const toggle = (id: string, checked: boolean) =>
    onSelectedChange(checked ? [...selected, id] : selected.filter((value) => value !== id));

  return (
    <div className="flex flex-col gap-3">
      <SelectField
        id={`${idPrefix}-branch_scope`}
        label="دامنهٔ شعبه"
        icon={<GitBranchIcon size={18} />}
        required
        disabled={disabled}
        value={scope}
        onChange={(event) => onScopeChange(event.target.value as BranchScope)}
        options={(Object.keys(branchScopeLabels) as BranchScope[]).map((value) => ({
          value,
          label: branchScopeLabels[value],
        }))}
      />
      {scope === 'selected' ? (
        <fieldset
          id={`${idPrefix}-branch_ids`}
          tabIndex={-1}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${idPrefix}-branch_ids-error` : undefined}
          className="rounded-control border border-border px-3 py-2 aria-invalid:border-danger"
        >
          <legend className="px-1 text-sm font-medium">
            شعبه‌های مجاز <span aria-hidden className="text-danger">*</span>
            <span className="sr-only">(الزامی)</span>
          </legend>
          {branchesUnavailable ? (
            <p className="py-2 text-xs text-muted">برای انتخاب شعبه به مجوز مشاهدهٔ شعبه‌ها نیاز دارید.</p>
          ) : !branches ? (
            <p className="py-2 text-xs text-muted">در حال بارگذاری شعبه‌ها</p>
          ) : active.length === 0 ? (
            <p className="py-2 text-xs text-muted">هنوز شعبهٔ فعالی تعریف نشده است.</p>
          ) : (
            <div className="grid sm:grid-cols-2">
              {active.map((branch) => (
                <CheckboxField
                  key={branch.id}
                  id={`${idPrefix}-branch-${branch.id}`}
                  disabled={disabled}
                  checked={selected.includes(branch.id)}
                  onChange={(event) => toggle(branch.id, event.target.checked)}
                  label={
                    <>
                      {branch.name}{' '}
                      <span dir="ltr" className="font-mono text-xs text-muted">
                        {branch.code}
                      </span>
                      {branch.is_active ? null : <span className="text-xs text-muted"> (غیرفعال)</span>}
                    </>
                  }
                />
              ))}
            </div>
          )}
          <FieldError id={`${idPrefix}-branch_ids-error`}>{error}</FieldError>
        </fieldset>
      ) : null}
    </div>
  );
}

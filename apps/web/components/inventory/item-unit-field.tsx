'use client';

import { SelectField } from '@/components/ui/selection';

export function ItemUnitField({ id, label, value, units, onChange, error, disabled }: {
  id: string;
  label: string;
  value: string;
  units: readonly string[];
  onChange: (value: string) => void;
  error?: string;
  disabled?: boolean;
}) {
  const options = [...new Set([...units, value].filter(Boolean))]
    .sort((a, b) => a.localeCompare(b, 'fa')).map(unit => ({ value: unit, label: unit }));
  return <SelectField id={id} label={label} required placeholder="انتخاب واحد" value={value}
    options={options} onChange={event => onChange(event.target.value)} error={error} disabled={disabled} />;
}

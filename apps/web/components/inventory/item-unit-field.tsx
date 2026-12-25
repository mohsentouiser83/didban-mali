'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { TextField } from '@/components/ui/field';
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
  const [previous, setPrevious] = useState<string | null>(null);
  const options = [...new Set([...units, value].filter(Boolean))]
    .sort((a, b) => a.localeCompare(b, 'fa')).map(unit => ({ value: unit, label: unit }));
  return <div className="space-y-2">
    {previous !== null
      ? <TextField id={id} label={label} required maxLength={40} value={value}
          onChange={event => onChange(event.target.value)} error={error} disabled={disabled} />
      : <SelectField id={id} label={label} required placeholder="انتخاب واحد" value={value}
          options={options} onChange={event => onChange(event.target.value)} error={error} disabled={disabled} />}
    <Button type="button" variant="secondary" disabled={disabled}
      onClick={() => {
        if (previous !== null) {
          onChange(previous);
          setPrevious(null);
        } else {
          setPrevious(value);
          onChange('');
        }
      }}>
      {previous === null ? 'افزودن واحد' : 'انتخاب از فهرست واحدها'}
    </Button>
  </div>;
}

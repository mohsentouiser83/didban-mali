import { HashIcon } from '@phosphor-icons/react/dist/csr/Hash';
import { MapPinIcon } from '@phosphor-icons/react/dist/csr/MapPin';

import { TextField } from '@/components/ui/field';
import type { FieldErrors } from '@/hooks/use-form-submit';
import type { TaxUnitValues } from '@/lib/api/company';

export function TaxUnitFields({
  prefix,
  values,
  errors,
  onChange,
  codeRequired,
  initialFocus,
}: {
  prefix: string;
  values: TaxUnitValues;
  errors: FieldErrors;
  onChange?: (values: TaxUnitValues) => void;
  codeRequired?: boolean;
  initialFocus?: boolean;
}) {
  return (
    <>
      <TextField
        id={`${prefix}-tax_branch_code`}
        label="کد شعبهٔ مالیاتی"
        icon={<HashIcon size={18} />}
        required={codeRequired}
        readOnly={!onChange}
        ltr
        inputMode="numeric"
        maxLength={20}
        data-initial-focus={initialFocus || undefined}
        hint={onChange ? 'حداکثر ۱۰ رقم، مطابق ثبت در سامانهٔ مالیاتی.' : undefined}
        value={values.tax_branch_code}
        onChange={(event) => onChange?.({ ...values, tax_branch_code: event.target.value })}
        error={errors.tax_branch_code}
      />
      <TextField
        id={`${prefix}-postal_code`}
        label="کد پستی"
        icon={<HashIcon size={18} />}
        readOnly={!onChange}
        ltr
        inputMode="numeric"
        maxLength={40}
        hint={onChange ? '۱۰ رقم' : undefined}
        value={values.postal_code ?? ''}
        onChange={(event) => onChange?.({ ...values, postal_code: event.target.value })}
        error={errors.postal_code}
      />
      <TextField
        id={`${prefix}-address`}
        label="نشانی مالیاتی"
        icon={<MapPinIcon size={18} />}
        readOnly={!onChange}
        maxLength={500}
        value={values.address ?? ''}
        onChange={(event) => onChange?.({ ...values, address: event.target.value })}
        error={errors.address}
      />
    </>
  );
}

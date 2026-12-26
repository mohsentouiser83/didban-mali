import { useState } from 'react';
import { fixedAssetsApi, type PurchaseBatch, type PurchaseSource, type PurchaseUnit } from '@/lib/api/fixed-assets';
import { useFormSubmit, type FieldErrors } from './use-form-submit';

export function usePurchaseAssets(source: PurchaseSource, batch: PurchaseBatch, onSaved: (batch: PurchaseBatch) => void) {
  const form = useFormSubmit('purchase-assets');
  const [units, setUnits] = useState<PurchaseUnit[]>(() => batch.units.map(unit => ({
    unit_number: unit.unit_number, name: unit.name, code: unit.code, cost_irr: unit.cost_irr,
    serial_number: unit.serial_number, location: unit.location, custodian: unit.custodian,
  })));
  const [common, setCommon] = useState({ location: '', custodian: '' });
  const total = units.reduce((sum, unit) => sum + (/^\d{1,24}$/.test(unit.cost_irr) ? BigInt(unit.cost_irr) : 0n), 0n);
  const difference = BigInt(batch.total_irr) - total;

  function update(index: number, field: keyof PurchaseUnit, value: string) {
    const errors = [`units.${index}.${field}`];
    if (field === 'cost_irr') errors.push('units.0.cost_irr');
    form.clearFieldErrors(errors);
    setUnits(rows => rows.map((row, i) => i === index ? { ...row, [field]: value } : row));
  }

  function applyCommon() {
    form.clearErrors();
    setUnits(rows => rows.map(row => ({ ...row,
      location: common.location.trim() || row.location,
      custodian: common.custodian.trim() || row.custodian,
    })));
  }

  async function save() {
    const errors: FieldErrors = {};
    const codes = new Set<string>();
    const serials = new Set<string>();
    const normalized = units.map((row, index) => {
      const prefix = `units.${index}.`;
      const code = row.code.trim();
      const serial = row.serial_number?.trim() || null;
      if (!code) errors[prefix + 'code'] = 'کد دارایی را وارد کنید.';
      else if (codes.has(code)) errors[prefix + 'code'] = 'کد دارایی تکراری است.';
      codes.add(code);
      if (!row.name.trim()) errors[prefix + 'name'] = 'نام دارایی را وارد کنید.';
      if (serial && serials.has(serial)) errors[prefix + 'serial_number'] = 'شماره سریال تکراری است.';
      if (serial) serials.add(serial);
      if (!row.location.trim()) errors[prefix + 'location'] = 'محل استقرار را وارد کنید.';
      if (!/^\d{1,24}$/.test(row.cost_irr) || BigInt(row.cost_irr) <= 0n) {
        errors[prefix + 'cost_irr'] = 'مبلغ مثبت ریالی وارد کنید.';
      }
      return { ...row, code, name: row.name.trim(), location: row.location.trim(),
        serial_number: serial, custodian: row.custodian?.trim() || null };
    });
    if (difference) errors['units.0.cost_irr'] ??= 'جمع مبالغ باید با بهای ثبت‌شده برابر باشد.';
    if (Object.keys(errors).length) return form.reject(errors);
    const saved = await form.submit(() => fixedAssetsApi.completePurchase(source, batch, normalized));
    if (saved) onSaved(saved);
  }

  return { ...form, units, common, setCommon, applyCommon, update, total, difference, save };
}

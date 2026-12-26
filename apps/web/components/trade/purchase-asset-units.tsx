'use client';

import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button, ButtonLink } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { usePurchaseAssets } from '@/hooks/use-purchase-assets';
import { useResource } from '@/hooks/use-resource';
import { fixedAssetsApi, type PurchaseBatch, type PurchaseSource } from '@/lib/api/fixed-assets';
import { errorMessage } from '@/lib/api/messages';
import type { TradeDocumentLine } from '@/lib/api/trade-documents';
import { toPersianDigits } from '@/lib/format';
import { formatOrderAmount, formatOrderQuantity } from '@/lib/trade-orders';

export function PurchaseAssetUnits({ source, line }: { source: PurchaseSource; line: TradeDocumentLine }) {
  const { can } = useCompany();
  const [open, setOpen] = useState(false);
  const [registered, setRegistered] = useState(line.assets_registered);
  const toast = useToast();
  const resource = useResource(open ? `purchase-units:${source.companyId}:${source.invoiceId}:${line.id}` : null,
    signal => fixedAssetsApi.purchaseUnits(source, signal));
  const batch = resource.data;
  const count = formatOrderQuantity(line.quantity);
  const canCreate = can('asset_register', 'create');
  const label = registered || !canCreate ? 'مشاهدهٔ شناسنامه‌ها' : `تکمیل ${count} شناسنامه`;

  function onSaved(saved: PurchaseBatch) {
    resource.setData(saved);
    setRegistered(true);
    toast.success(`${count} شناسنامه ثبت شد.`);
  }

  return <>
    <Button variant="soft" onClick={() => setOpen(true)}>{label}</Button>
    {open && (resource.loading || resource.error || !batch ? (
      <Dialog open title={line.item_name} onClose={() => setOpen(false)}>
        {resource.loading ? <SkeletonRows /> : <ErrorState message={errorMessage(resource.error)}
          action={<Button onClick={resource.reload}>تلاش مجدد</Button>} />}
      </Dialog>
    ) : batch.units[0]?.asset_id || !canCreate ? (
      <Dialog open size="lg" title={line.item_name} onClose={() => setOpen(false)}>
        <div className="grid gap-3">
          <p>{batch.category_name} · {formatOrderAmount(batch.total_irr)}</p>
          {batch.units.map(unit => <div key={unit.unit_number} className="grid gap-1 border-b border-border py-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              {unit.asset_id ? <ButtonLink variant="soft" href={`/companies/${source.companyId}/fixed-assets/${unit.asset_id}`}>
                {unit.name} · <bdi dir="ltr">{unit.code}</bdi>
              </ButtonLink> : <span>پیش‌نویس {toPersianDigits(String(unit.unit_number))}</span>}
              <bdi>{formatOrderAmount(unit.cost_irr)}</bdi>
            </div>
            {unit.asset_id && <p className="text-sm text-muted">
              {[unit.location, unit.custodian, unit.serial_number].filter(Boolean).join(' · ')}
            </p>}
          </div>)}
        </div>
      </Dialog>
    ) : <BatchForm source={source} batch={batch} onSaved={onSaved} onClose={() => setOpen(false)} />)}
  </>;
}

function BatchForm({ source, batch, onSaved, onClose }: {
  source: PurchaseSource;
  batch: PurchaseBatch;
  onSaved: (saved: PurchaseBatch) => void;
  onClose: () => void;
}) {
  const form = usePurchaseAssets(source, batch, onSaved);
  const { common, setCommon, units, fieldErrors, busy } = form;
  return <Dialog open size="lg" title={`تکمیل ${toPersianDigits(String(units.length))} شناسنامه`}
    onClose={() => { if (!busy) onClose(); }}
    footer={<div className="flex w-full flex-wrap items-center justify-between gap-2">
      <div role="status" className="text-sm">
        <p>جمع شناسنامه‌ها {formatOrderAmount(String(form.total))}</p>
        {form.difference !== 0n && <p className="text-danger">اختلاف {formatOrderAmount(String(form.difference))}</p>}
      </div>
      <Button busy={busy} onClick={form.save}>ثبت شناسنامه‌ها</Button>
    </div>}>
    <div className="grid gap-4">
      <p>{batch.category_name} · بهای ثبت‌شده {formatOrderAmount(batch.total_irr)}</p>
      {units.length > 1 && <div className="grid gap-3 sm:grid-cols-2">
        <TextField id="purchase-common-location" label="محل استقرار مشترک" value={common.location}
          disabled={busy} maxLength={200} onChange={event => setCommon({ ...common, location: event.target.value })} />
        <TextField id="purchase-common-custodian" label="مسئول نگهداری مشترک" value={common.custodian}
          disabled={busy} maxLength={200} onChange={event => setCommon({ ...common, custodian: event.target.value })} />
        <Button className="justify-self-start" variant="secondary" onClick={form.applyCommon}
          disabled={busy || !(common.location.trim() || common.custodian.trim())}>اعمال برای همه</Button>
      </div>}
      {units.map((unit, index) => {
        const field = `units.${index}.`;
        const id = 'purchase-assets-' + field;
        return <fieldset key={unit.unit_number} className="grid min-w-0 gap-3 border-t border-border pt-3 sm:grid-cols-2">
          <legend className="pe-2 font-medium">دارایی {toPersianDigits(String(unit.unit_number))}</legend>
          <TextField id={id + 'code'} label="کد دارایی" required ltr maxLength={40} disabled={busy}
            value={unit.code} error={fieldErrors[field + 'code']} onChange={event => form.update(index, 'code', event.target.value)} />
          <TextField id={id + 'name'} label="نام دارایی" required maxLength={200} disabled={busy}
            value={unit.name} error={fieldErrors[field + 'name']} onChange={event => form.update(index, 'name', event.target.value)} />
          <TextField id={id + 'serial_number'} label="شماره سریال" ltr maxLength={120} disabled={busy}
            value={unit.serial_number ?? ''} error={fieldErrors[field + 'serial_number']}
            onChange={event => form.update(index, 'serial_number', event.target.value)} />
          <AmountField id={id + 'cost_irr'} label="بهای دارایی (ریال)" required disabled={busy}
            value={unit.cost_irr} error={fieldErrors[field + 'cost_irr']}
            onValueChange={value => form.update(index, 'cost_irr', value)} />
          <TextField id={id + 'location'} label="محل استقرار" required maxLength={200} disabled={busy}
            value={unit.location} error={fieldErrors[field + 'location']} onChange={event => form.update(index, 'location', event.target.value)} />
          <TextField id={id + 'custodian'} label="مسئول نگهداری" maxLength={200} disabled={busy}
            value={unit.custodian ?? ''} error={fieldErrors[field + 'custodian']}
            onChange={event => form.update(index, 'custodian', event.target.value)} />
        </fieldset>;
      })}
      <FormMessage>{form.formError}</FormMessage>
    </div>
  </Dialog>;
}

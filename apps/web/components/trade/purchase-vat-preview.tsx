'use client';

import { Button } from '@/components/ui/button';
import { usePurchaseDraftVat, type PurchaseVatLine } from '@/hooks/use-purchase-draft-vat';
import { errorMessage } from '@/lib/api/messages';
import type { InvoiceCostDraft } from '@/lib/trade-documents';
import { formatOrderAmount } from '@/lib/trade-orders';
import { InvoiceTotals } from './invoice-entry';

export function PurchaseVatPreview({ companyId, date, lines, currency, allowed, subtotal, costs }: {
  companyId: string;
  date: string;
  lines: PurchaseVatLine[];
  currency: string;
  allowed: boolean;
  subtotal: string | null;
  costs: InvoiceCostDraft[];
}) {
  const vat = usePurchaseDraftVat(companyId, date, lines, !currency && allowed);
  const partial = vat.data?.missing_rules || vat.data?.calculated_vat_irr === null;
  const amount = partial || vat.data?.fractional_rial ? null : vat.data?.calculated_vat_irr ?? null;
  return <InvoiceTotals subtotal={subtotal} currency={currency} vat={amount} costs={costs}>
    <div className="space-y-2 text-xs leading-6 text-muted">
      {currency ? <p>محاسبهٔ مالیات خرید کالا برای فاکتور ریالی در دسترس است.</p>
        : !allowed ? <p>مشاهدهٔ محاسبه به دسترسی مالیات نیاز دارد.</p>
        : vat.loading ? <p>در حال محاسبهٔ مالیات…</p>
        : vat.error ? <><p>{errorMessage(vat.error)}</p><Button variant="secondary" onClick={vat.reload}>تلاش مجدد</Button></>
        : !vat.data ? <p>برای محاسبهٔ مالیات، تاریخ، کالا، مقدار و قیمت هر ردیف را وارد کنید.</p>
        : <>
          {partial && <p>قاعدهٔ مالیاتی تأییدشده برای همهٔ اقلام در دسترس نیست.
            {vat.data.calculated_vat_irr && vat.data.calculated_vat_irr !== '0' && <>
              {' '}مالیات اقلام دارای قاعده <bdi>{formatOrderAmount(vat.data.calculated_vat_irr)}</bdi>
            </>}
          </p>}
          {vat.data.fractional_rial && <p>مالیات بعضی ردیف‌ها کسری ریال دارد و به بررسی نیاز دارد.</p>}
        </>}
    </div>
  </InvoiceTotals>;
}

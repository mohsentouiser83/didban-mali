'use client';

import { Button } from '@/components/ui/button';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { usePurchaseDraftVat, type PurchaseVatLine } from '@/hooks/use-purchase-draft-vat';
import { errorMessage } from '@/lib/api/messages';
import { formatOrderAmount } from '@/lib/trade-orders';

export function PurchaseVatPreview({ companyId, date, lines, foreign, allowed }: {
  companyId: string; date: string; lines: PurchaseVatLine[]; foreign: boolean; allowed: boolean;
}) {
  const vat = usePurchaseDraftVat(companyId, date, lines, !foreign && allowed);
  return <Panel className="space-y-3">
    <PanelTitle>مالیات بر ارزش افزوده</PanelTitle>
    <div aria-live="polite">
      {foreign ? <p>محاسبه ارزش افزودهٔ خرید کالا برای فاکتور ریالی در دسترس است.</p>
        : !allowed ? <p>مشاهدهٔ محاسبه به دسترسی مالیات نیاز دارد.</p>
        : vat.loading ? <p>در حال محاسبهٔ مالیات…</p>
        : vat.error ? <div className="flex flex-wrap items-center gap-2"><p>{errorMessage(vat.error)}</p><Button type="button" variant="secondary" onClick={vat.reload}>تلاش مجدد</Button></div>
        : !vat.data ? <p>برای محاسبه، تاریخ، کالا، مقدار و قیمت هر ردیف را وارد کنید.</p>
        : <div className="space-y-2">
          <dl className="grid gap-3 sm:grid-cols-2">
            <div><dt className="text-muted">مبلغ پس از تخفیف</dt><dd>{formatOrderAmount(vat.data.basis_irr)}</dd></div>
            <div><dt className="text-muted">مالیات محاسبه‌شده</dt><dd>{vat.data.calculated_vat_irr === null ? 'ناموجود' : formatOrderAmount(vat.data.calculated_vat_irr)}</dd></div>
          </dl>
          {vat.data.calculated_vat_irr === null ? <p>برای یک یا چند کالا در تاریخ فاکتور قاعده مالیاتی تأییدشده وجود ندارد.</p> : null}
          {vat.data.fractional_rial ? <p>مالیات بعضی ردیف‌ها کسری ریال دارد و به بررسی نیاز دارد.</p> : null}
        </div>}
    </div>
  </Panel>;
}

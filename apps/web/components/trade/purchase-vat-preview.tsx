'use client';
import { DetailField } from '@/components/ui/field';
import { detailIcon } from '@/components/ui/detail';

import { Button } from '@/components/ui/button';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { usePurchaseDraftVat, type PurchaseVatLine } from '@/hooks/use-purchase-draft-vat';
import { errorMessage } from '@/lib/api/messages';
import { formatOrderAmount } from '@/lib/trade-orders';

export function PurchaseVatPreview({ companyId, date, lines, foreign, allowed }: {
  companyId: string; date: string; lines: PurchaseVatLine[]; foreign: boolean; allowed: boolean;
}) {
  const vat = usePurchaseDraftVat(companyId, date, lines, !foreign && allowed);
  return <Panel className="space-y-2">
    <PanelTitle>مالیات بر ارزش افزوده</PanelTitle>
    <div aria-live="polite">
      {foreign ? <p>محاسبه ارزش افزودهٔ خرید کالا برای فاکتور ریالی در دسترس است.</p>
        : !allowed ? <p>مشاهدهٔ محاسبه به دسترسی مالیات نیاز دارد.</p>
        : vat.loading ? <p>در حال محاسبهٔ مالیات…</p>
        : vat.error ? <div className="flex flex-wrap items-center gap-2"><p>{errorMessage(vat.error)}</p><Button type="button" variant="secondary" onClick={vat.reload}>تلاش مجدد</Button></div>
        : !vat.data ? <p>برای محاسبه، تاریخ، کالا، مقدار و قیمت هر ردیف را وارد کنید.</p>
        : <div className="space-y-2">
          <dl className="grid gap-2 sm:grid-cols-2">
            <DetailField label="مبلغ پس از تخفیف" icon={detailIcon('amount')}>{formatOrderAmount(vat.data.basis_irr)}</DetailField>
            <DetailField label="مالیات محاسبه‌شده" icon={detailIcon('amount')}>
              {vat.data.calculated_vat_irr === null || vat.data.missing_rules ? '—' : formatOrderAmount(vat.data.calculated_vat_irr)}
            </DetailField>
          </dl>
          {vat.data.missing_rules || vat.data.calculated_vat_irr === null ? <p>
            برای همهٔ اقلام، قاعدهٔ مالیاتی تأییدشده در تاریخ فاکتور در دسترس نیست.
            {vat.data.calculated_vat_irr && vat.data.calculated_vat_irr !== '0' && <>
              {' '}مالیات اقلام دارای قاعده <bdi>{formatOrderAmount(vat.data.calculated_vat_irr)}</bdi>
            </>}
          </p> : null}
          {vat.data.fractional_rial ? <p>مالیات بعضی ردیف‌ها کسری ریال دارد و به بررسی نیاز دارد.</p> : null}
        </div>}
    </div>
  </Panel>;
}

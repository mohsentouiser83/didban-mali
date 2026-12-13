'use client';

import { BuildingsIcon, CalendarBlankIcon, HashIcon, PackageIcon, PlusIcon, TagIcon, TrashIcon, UserCircleIcon } from '@phosphor-icons/react';

import { AmountField } from '@/components/ui/amount-field';
import { Button, ButtonLink } from '@/components/ui/button';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { orderLineLimit, useTradeOrderEditor, useTradeOrderOptions } from '@/hooks/use-trade-orders';
import { errorMessage } from '@/lib/api/messages';
import type { OrderKind } from '@/lib/api/trade-orders';
import { toPersianDigits } from '@/lib/format';
import { formatOrderAmount, tradeOrderKind, tradeOrderPath } from '@/lib/trade-orders';

import { orderIcons } from './order-icons';

type Options = NonNullable<ReturnType<typeof useTradeOrderOptions>['data']>;

function nameAndCode({ id, name, code }: { id: string; name: string; code: string }) {
  return { value: id, label: `${name} · ${code}` };
}

export function OrderEditorView({ kind }: { kind: OrderKind }) {
  const { company: { company_id: id }, can } = useCompany();
  const options = useTradeOrderOptions();
  const config = tradeOrderKind[kind];
  const Icon = orderIcons[kind];
  const base = `/companies/${id}`;
  const back = can(config.module, 'view') ? tradeOrderPath(id, kind) : base;
  const data = options.data;
  const missingBranches = options.branchRequired && !data?.branches.length;

  return (
    <>
      <PageHeader icon={<Icon size={24} weight="duotone" />} title={`سفارش ${config.title} جدید`}
        actions={<ButtonLink href={back}>بازگشت</ButtonLink>} />
      {options.loading ? <Panel><SkeletonRows rows={6} /></Panel> : !options.canChooseReferences ? (
        <Panel><ErrorState message="برای انتخاب طرف حساب، کالا و شعبهٔ الزامی، به مجوز مشاهدهٔ آن‌ها نیاز دارید." /></Panel>
      ) : options.error || !data ? (
        <Panel><ErrorState message={errorMessage(options.error)} action={
          <Button variant="secondary" onClick={options.reload}>تلاش دوباره</Button>
        } /></Panel>
      ) : !data.parties.length || !data.items.length || missingBranches ? (
        <Panel>
          <EmptyState icon={<PackageIcon size={40} weight="duotone" />}
            title="اطلاعات لازم برای سفارش آماده نیست"
            description={[
              !data.parties.length ? 'طرف حساب فعالی در دسترس نیست.' : '',
              !data.items.length ? 'کالای فعالی در دسترس نیست.' : '',
              missingBranches ? 'شعبهٔ فعالی در محدودهٔ دسترسی شما نیست.' : '',
            ].filter(Boolean).join(' ')}
            action={(
              <div className="flex flex-wrap justify-center gap-2">
                {!data.parties.length ? (
                  <ButtonLink href={`${base}/settings/master-data/counterparty`}>طرف‌های حساب</ButtonLink>
                ) : null}
                {!data.items.length ? <ButtonLink href={`${base}/settings/master-data/item`}>کالاها</ButtonLink> : null}
                <Button variant="secondary" onClick={options.reload}>تلاش دوباره</Button>
              </div>
            )}
          />
        </Panel>
      ) : <OrderForm kind={kind} options={data} branchRequired={options.branchRequired} />}
    </>
  );
}

function OrderForm({ kind, options, branchRequired }: { kind: OrderKind; options: Options; branchRequired: boolean }) {
  const editor = useTradeOrderEditor(kind, branchRequired);
  const config = tradeOrderKind[kind];
  const branches = options.branches.map(nameAndCode);
  if (!branchRequired) branches.unshift({ value: '', label: 'بدون تخصیص شعبه' });
  const parties = options.parties.map(nameAndCode);
  const items = options.items.map((item) => {
    const option = nameAndCode(item);
    return { ...option, label: item.unit ? `${option.label} · ${item.unit}` : option.label };
  });

  return (
    <form noValidate onSubmit={editor.onSubmit} className="flex min-w-0 flex-col gap-5" aria-busy={editor.busy}>
      <Panel aria-label="مشخصات سفارش" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <TextField id="trade-order-order_date" label="تاریخ سفارش (شمسی)" icon={<CalendarBlankIcon size={16} />} required ltr
          value={editor.date} onChange={(event) => editor.setDate(event.target.value)} error={editor.fieldErrors.order_date} disabled={editor.busy} />
        {branchRequired || options.branches.length ? (
          <SelectField id="trade-order-branch_id" label="شعبه" icon={<BuildingsIcon size={16} />} required={branchRequired}
            placeholder={branchRequired ? 'انتخاب شعبه' : undefined} value={editor.branch} options={branches} disabled={editor.busy}
            onChange={(event) => editor.setBranch(event.target.value)} error={editor.fieldErrors.branch_id} />
        ) : null}
        <SelectField id="trade-order-counterparty_id" label={config.party} icon={<UserCircleIcon size={16} />} required
          placeholder={`انتخاب ${config.party}`} value={editor.party} options={parties} disabled={editor.busy}
          onChange={(event) => editor.setParty(event.target.value)} error={editor.fieldErrors.counterparty_id} />
      </Panel>
      <Panel aria-labelledby="trade-order-lines-title" className="flex min-w-0 flex-col gap-4">
        <PanelTitle id="trade-order-lines-title">اقلام سفارش</PanelTitle>
        {editor.lines.map((line, index) => {
          const field = `lines.${index}`;
          const row = toPersianDigits(String(index + 1));
          return (
            <section key={line.key} aria-label={`ردیف ${row}`}
              className="grid min-w-0 items-start gap-3 rounded-control border border-border p-3 md:grid-cols-2 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_auto]">
              <SelectField id={`trade-order-${field}.item_id`} label={`کالا · ردیف ${row}`} icon={<PackageIcon size={16} />} required
                placeholder="انتخاب کالا" value={line.item_id} options={items} disabled={editor.busy}
                onChange={(event) => editor.changeLine(line.key, 'item_id', event.target.value)} error={editor.fieldErrors[`${field}.item_id`]} />
              <TextField id={`trade-order-${field}.quantity`} label="مقدار" icon={<HashIcon size={16} />} required ltr inputMode="decimal"
                value={line.quantity} disabled={editor.busy}
                onChange={(event) => editor.changeLine(line.key, 'quantity', event.target.value)} error={editor.fieldErrors[`${field}.quantity`]} />
              <AmountField id={`trade-order-${field}.unit_price_irr`} label="قیمت واحد (ریال)" icon={<TagIcon size={16} />} required
                value={line.unit_price_irr} disabled={editor.busy}
                onValueChange={(value) => editor.changeLine(line.key, 'unit_price_irr', value)} error={editor.fieldErrors[`${field}.unit_price_irr`]} />
              {editor.lines.length > 1 ? (
                <Button className="self-start xl:mt-6" variant="secondary" aria-label={`حذف ردیف ${row}`}
                  icon={<TrashIcon aria-hidden size={16} />} disabled={editor.busy} onClick={() => editor.removeLine(line.key)}>
                  حذف
                </Button>
              ) : null}
            </section>
          );
        })}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Button variant="secondary" icon={<PlusIcon aria-hidden size={18} />} onClick={editor.addLine}
            disabled={editor.busy || editor.lines.length >= orderLineLimit}>افزودن کالا</Button>
          {editor.subtotal !== null ? (
            <p className="text-sm font-medium tabular-nums">جمع سفارش <bdi>{formatOrderAmount(editor.subtotal)}</bdi></p>
          ) : null}
        </div>
      </Panel>
      <FormMessage>{editor.formError}</FormMessage>
      <div className="flex justify-end">
        <Button type="submit" busy={editor.busy} busyLabel="در حال ذخیره">ذخیرهٔ پیش‌نویس</Button>
      </div>
    </form>
  );
}

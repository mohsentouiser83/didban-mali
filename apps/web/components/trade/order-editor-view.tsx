'use client';

import { useState } from 'react';
import { BuildingsIcon } from '@phosphor-icons/react/dist/csr/Buildings';
import { CalendarBlankIcon } from '@phosphor-icons/react/dist/csr/CalendarBlank';
import { HashIcon } from '@phosphor-icons/react/dist/csr/Hash';
import { PackageIcon } from '@phosphor-icons/react/dist/csr/Package';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { TagIcon } from '@phosphor-icons/react/dist/csr/Tag';
import { TrashIcon } from '@phosphor-icons/react/dist/csr/Trash';
import { UserCircleIcon } from '@phosphor-icons/react/dist/csr/UserCircle';

import { AmountField } from '@/components/ui/amount-field';
import { Button, ButtonLink } from '@/components/ui/button';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { orderLineLimit, useTradeOrderEditor, useTradeOrderOptions } from '@/hooks/use-trade-orders';
import { commercialApi, type PriceRule } from '@/lib/api/commercial';
import { useResource } from '@/hooks/use-resource';
import { journalDateToIso } from '@/lib/journal-format';
import { errorMessage } from '@/lib/api/messages';
import type { OrderKind } from '@/lib/api/trade-orders';
import { toPersianDigits } from '@/lib/format';
import { formatOrderAmount, parseOrderDecimal, tradeOrderKind, tradeOrderPath } from '@/lib/trade-orders';

import { OrderQuantitySourceFields } from './order-quantity-source-fields';
import { orderIcons } from './order-icons';

type Options = NonNullable<ReturnType<typeof useTradeOrderOptions>['data']>;

function nameAndCode({ id, name, code }: { id: string; name: string; code: string }) {
  return { value: id, label: `${name} · ${code}` };
}

export function OrderEditorView({ kind, quote = false }: { kind: OrderKind; quote?: boolean }) {
  const { company: { company_id: id }, can } = useCompany();
  const options = useTradeOrderOptions();
  const config = tradeOrderKind[kind];
  const Icon = orderIcons[kind];
  const base = `/companies/${id}`;
  const back = can(config.module, 'view') ? `${tradeOrderPath(id, kind)}${quote ? "/quotes" : ""}` : base;
  const data = options.data;
  const missingBranches = options.branchRequired && !data?.branches.length;

  return (
    <>
      <PageHeader icon={<Icon size={24} weight="duotone" />} title={quote ? "پیش‌فاکتور جدید" : `سفارش ${config.title} جدید`}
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
                {!data.items.length ? <ButtonLink href={`${base}/settings/master-data/item`}>کالا‌ها</ButtonLink> : null}
                <Button variant="secondary" onClick={options.reload}>تلاش دوباره</Button>
              </div>
            )}
          />
        </Panel>
      ) : <OrderForm kind={kind} quote={quote} options={data} branchRequired={options.branchRequired} />}
    </>
  );
}

function OrderForm({ kind, options, branchRequired, quote }: { kind: OrderKind; quote: boolean; options: Options; branchRequired: boolean }) {
  const {can}=useCompany();
  const editor = useTradeOrderEditor(kind, branchRequired, quote);
  const config = tradeOrderKind[kind];
  const branches = options.branches.map(nameAndCode);
  if (!branchRequired) branches.unshift({ value: '', label: 'بدون تخصیص شعبه' });
  const parties = options.parties.map(nameAndCode);
  const items = options.items.filter(item=>!item.is_service).map((item) => {
    const option = nameAndCode(item);
    return { ...option, label: item.unit ? `${option.label} · ${item.unit}` : option.label };
  });

  return (
    <form noValidate onSubmit={editor.onSubmit} className="flex min-w-0 flex-col gap-5" aria-busy={editor.busy}>
      <Panel aria-label="مشخصات سفارش" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <TextField id="trade-order-order_date" label={quote ? "تاریخ پیش‌فاکتور (شمسی)" : "تاریخ سفارش (شمسی)"} calendar icon={<CalendarBlankIcon size={16} />} required ltr
          value={editor.date} onChange={(event) => editor.setDate(event.target.value)} error={editor.fieldErrors.order_date} disabled={editor.busy} />
        {quote ? <TextField id="trade-order-valid_until" label="اعتبار تا (شمسی)" calendar required ltr value={editor.validUntil} onChange={(event) => editor.setValidUntil(event.target.value)} error={editor.fieldErrors.valid_until} disabled={editor.busy} /> : null}
        {branchRequired || options.branches.length ? (
          <SelectField id="trade-order-branch_id" label="شعبه" icon={<BuildingsIcon size={16} />} required={branchRequired}
            placeholder={branchRequired ? 'انتخاب شعبه' : undefined} value={editor.branch} options={branches} disabled={editor.busy}
            onChange={(event) => editor.setBranch(event.target.value)} error={editor.fieldErrors.branch_id} />
        ) : null}
        <SelectField id="trade-order-counterparty_id" label={config.party} icon={<UserCircleIcon size={16} />} required
          placeholder={`انتخاب ${config.party}`} value={editor.party} options={parties} disabled={editor.busy}
          onChange={(event) => editor.setParty(event.target.value)} error={editor.fieldErrors.counterparty_id} />
        {kind === 'sale' && !quote ? <>
          {editor.contracts.data?.length ? <SelectField id="trade-order-contract_id" label="قرارداد" value={editor.contract} options={[{value:'',label:'بدون قرارداد'},...editor.contracts.data.filter((contract)=>contract.status==='active'&&contract.valid_from<=(journalDateToIso(editor.date)??'')&&(!contract.valid_to||contract.valid_to>=(journalDateToIso(editor.date)??''))).map((contract)=>({value:contract.id,label:`${contract.contract_kind} · ${contract.valid_from}`}))]} onChange={(e)=>editor.setContract(e.target.value)} error={editor.fieldErrors.contract_id}/> : null}
          {editor.channels.data?.length ? <SelectField id="trade-order-sales_channel_id" label="کانال فروش" value={editor.channel} options={[{value:'',label:'بدون کانال'},...editor.channels.data.filter((channel)=>channel.is_active&&(!channel.branch_id||channel.branch_id===editor.branch)).map(nameAndCode)]} onChange={(e)=>editor.setChannel(e.target.value)} error={editor.fieldErrors.sales_channel_id}/> : null}
          {editor.contracts.error ? <FormMessage>{errorMessage(editor.contracts.error)}</FormMessage> : null}
          {editor.channels.error ? <FormMessage>{errorMessage(editor.channels.error)}</FormMessage> : null}
        </> : null}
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
              <TextField id={`trade-order-${field}.quantity`} label={line.quantity_source?"مقدار پایه":"مقدار"} icon={<HashIcon size={16} />} required ltr inputMode="decimal"
                value={line.quantity} disabled={editor.busy}
                onChange={(event) => editor.changeLine(line.key, 'quantity', event.target.value)} error={editor.fieldErrors[`${field}.quantity`]} />
              <AmountField id={`trade-order-${field}.unit_price_irr`} label="قیمت واحد (ریال)" icon={<TagIcon size={16} />} required
                value={line.unit_price_irr} disabled={editor.busy}
                onValueChange={(value) => editor.changeLine(line.key, 'unit_price_irr', value)} error={editor.fieldErrors[`${field}.unit_price_irr`]} />
              {!quote&&can('inventory','view')?<div className="md:col-span-2 xl:col-span-full"><OrderQuantitySourceFields fieldId={`trade-order-${field}.quantity_source`} itemId={line.item_id} source={line.quantity_source??null} items={options.items.filter(item=>!item.is_service)} disabled={editor.busy} onItem={(itemId)=>editor.changeLine(line.key,'item_id',itemId)} onApply={(itemId,quantity,source)=>editor.applyQuantity(line.key,itemId,quantity,source)} errors={editor.fieldErrors}/></div>:null}
              {kind === 'sale' && line.item_id ? <div className="md:col-span-2 xl:col-span-full"><PriceRulePicker key={`${line.item_id}:${editor.party}`} itemId={line.item_id} defaultGroup={editor.commercialProfile.data?.details.price_group??''} fieldId={`price-group-${line.key}`} date={editor.date} quantity={line.quantity} branch={editor.branch} channel={editor.channel} contract={editor.contract} selected={line.price_rule_id??null} onSelect={(rule)=>editor.applyPrice(line.key,rule)}/>{editor.fieldErrors[`${field}.price_rule_id`] ? <FormMessage>{editor.fieldErrors[`${field}.price_rule_id`]}</FormMessage> : null}</div> : null}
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
        <Button type="submit" busy={editor.busy} busyLabel="در حال ذخیره">{quote ? "ثبت پیش‌فاکتور" : "ذخیرهٔ پیش‌نویس"}</Button>
      </div>
    </form>
  );
}

function PriceRulePicker({itemId,defaultGroup,fieldId,date,quantity,branch,channel,contract,selected,onSelect}:{itemId:string;defaultGroup:string;fieldId:string;date:string;quantity:string;branch:string;channel:string;contract:string;selected:string|null;onSelect:(rule:PriceRule)=>void}) {
  const {company:{company_id:id},can}=useCompany();
  const [chosenGroup,setGroup]=useState<string|null>(null);
  const rules=useResource(can('sales','view')?`order-price-groups:${id}:${itemId}`:null,(signal)=>commercialApi.prices(id,itemId,signal));
  const iso=journalDateToIso(date),qty=parseOrderDecimal(quantity);
  const groups=[...new Set((rules.data??[]).filter((rule)=>(!rule.contract_id||rule.contract_id===contract)&&(!rule.branch_id||rule.branch_id===branch)&&(!rule.sales_channel_id||rule.sales_channel_id===channel)).map((rule)=>rule.price_group))];
  const group=chosenGroup??(groups.includes(defaultGroup)?defaultGroup:'');
  const price=useResource(group&&iso&&qty&&qty!=='0'?`order-price:${id}:${itemId}:${group}:${iso}:${qty}:${branch}:${channel}:${contract}`:null,(signal)=>commercialApi.effectivePrice(id,itemId,group,iso!,qty!,signal,branch,channel,contract));
  if(!groups.length&&!rules.error)return null;
  return <div className="flex flex-wrap items-end gap-2">
    {rules.error?<FormMessage>{errorMessage(rules.error)}</FormMessage>:<SelectField id={fieldId} label="گروه قیمت" value={group} options={[{value:'',label:'انتخاب گروه'},...groups.map((value)=>({value,label:value}))]} onChange={(e)=>setGroup(e.target.value)}/>}
    {price.loading?<SkeletonRows rows={1}/>:price.error?<FormMessage>{errorMessage(price.error)}</FormMessage>:price.data?<Button variant="secondary" disabled={selected===price.data.id} onClick={()=>onSelect(price.data!)}>{selected===price.data.id?'قیمت اعمال شد':`اعمال ${formatOrderAmount(price.data.unit_price_irr)}`}</Button>:group&&iso&&qty?<p className="text-sm text-muted">قیمت مؤثر یافت نشد.</p>:null}
  </div>;
}

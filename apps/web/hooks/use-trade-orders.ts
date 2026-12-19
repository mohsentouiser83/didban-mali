'use client';

import { useRouter } from 'next/navigation';
import { useRef, useState, type FormEvent } from 'react';

import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { masterApi } from '@/lib/api/master-data';
import { tradeOrdersApi, type OrderInput, type OrderKind, type OrderLineInput, type QuantitySource } from '@/lib/api/trade-orders';
import { commercialApi, type PriceRule } from '@/lib/api/commercial';
import { salesQuotesApi } from '@/lib/api/sales-quotes';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { orderDraftSubtotal, orderPageSize, parseOrderDecimal, tradeOrderKind, tradeOrderPath } from '@/lib/trade-orders';

export const orderLineLimit = 100;

export function useTradeDraftRequestKey() {
  const requests = useRef(new Map<string, string>());
  return (body: object) => {
    const payload = JSON.stringify(body);
    const key = requests.current.get(payload) ?? crypto.randomUUID();
    requests.current.set(payload, key);
    return key;
  };
}

export function useTradeOrderList(kind: OrderKind, page: number) {
  const { company: { company_id: id } } = useCompany();
  return useResource(`trade-orders:${id}:${kind}:${page}`, (signal) =>
    tradeOrdersApi.list(id, kind, orderPageSize + 1, page * orderPageSize, signal),
  );
}

export function useTradeOrder(kind: OrderKind, orderId: string) {
  const { company: { company_id: id } } = useCompany();
  return useResource(`trade-order:${id}:${kind}:${orderId}`, (signal) =>
    tradeOrdersApi.get(id, kind, orderId, signal),
  );
}

export function useTradeOrderBranches(enabled: boolean) {
  const { company: { company_id: id }, can } = useCompany();
  return useResource(enabled && can('branches', 'view') ? `trade-order-branches:${id}` : null, (signal) =>
    accessApi.listBranches(id, { signal }),
  );
}

export function useTradeOrderOptions() {
  const { company: { company_id: id }, access, can } = useCompany();
  const branchRequired = access?.branch_scope === 'selected';
  const branchesAllowed = can('branches', 'view');
  const canChooseReferences = can('counterparties', 'view') && can('items', 'view') && (!branchRequired || branchesAllowed);
  const resource = useResource(canChooseReferences ? `trade-order-options:${id}:${branchRequired}:${branchesAllowed}` : null, async (signal) => {
    const [parties, items, branches] = await Promise.all([
      masterApi.list(id, 'counterparty', signal),
      masterApi.list(id, 'item', signal),
      branchesAllowed ? accessApi.listBranches(id, { signal }) : [],
    ]);
    const allowedBranches = branchRequired ? new Set(access?.branch_ids ?? []) : null;
    return {
      parties: parties.filter((party) => party.is_active),
      items: items.filter((item) => item.is_active),
      branches: branches.filter((branch) => branch.is_active && (!allowedBranches || allowedBranches.has(branch.id))),
    };
  });
  return { ...resource, canChooseReferences, branchRequired };
}

type DraftLine = OrderLineInput & { key: number };

function newLine(key: number): DraftLine {
  return { key, item_id: '', quantity: '', unit_price_irr: '' };
}

export function useTradeOrderEditor(kind: OrderKind, branchRequired: boolean, quote = false) {
  const { company: { company_id: companyId }, can } = useCompany();
  const router = useRouter();
  const toast = useToast();
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('trade-order');
  const [date, setDateValue] = useState(journalDateInput);
  const [validUntil, setValidUntil] = useState(journalDateInput);
  const [branch, setBranchValue] = useState('');
  const [party, setPartyValue] = useState('');
  const [contract,setContractValue] = useState('');
  const [channel,setChannelValue] = useState('');
  const [lines, setLines] = useState(() => [newLine(0)]);
  const nextLineKey = useRef(1);
  const requestKey = useTradeDraftRequestKey();
  const config = tradeOrderKind[kind];

  const contracts = useResource(kind === 'sale' && !quote && party ? `order-contracts:${companyId}:${party}` : null,
    (signal) => commercialApi.contracts(companyId,party,signal));
  const channels = useResource(kind === 'sale' && !quote && can('dimensions','view') ? `order-channels:${companyId}` : null,
    (signal) => masterApi.list(companyId,'sales_channel',signal));
  const commercialProfile = useResource(kind==='sale'&&party&&can('counterparties','view')?`order-party-profile:${companyId}:${party}`:null,(signal)=>masterApi.counterpartyProfile(companyId,party,signal));

  function setDate(value: string) {
    setDateValue(value);
    setContractValue('');
    setLines((current) => current.map((line) => ({...line,price_rule_id:null})));
  }

  function setBranch(value:string){
    setBranchValue(value);setChannelValue('');
    setLines((current)=>current.map((line)=>({...line,price_rule_id:null})));
  }
  function setContract(value:string){
    setContractValue(value);
    setLines((current)=>current.map((line)=>({...line,price_rule_id:null})));
  }
  function setChannel(value:string){
    setChannelValue(value);
    setLines((current)=>current.map((line)=>({...line,price_rule_id:null})));
  }

  function setParty(value: string) {
    setPartyValue(value);
    setContractValue('');
    setLines((current)=>current.map((line)=>({...line,price_rule_id:null})));
  }

  function changeLine(key: number, field: 'item_id'|'quantity'|'unit_price_irr', value: string) {
    setLines((current) => current.map((line) => (line.key === key ? { ...line, [field]: value, price_rule_id: null, ...(field==='item_id'||field==='quantity'?{quantity_source:null}:{}) } : line)));
  }

  function applyQuantity(key:number,itemId:string,quantity:string,source:QuantitySource){
    setLines((current)=>current.map((line)=>line.key===key?{...line,item_id:itemId,quantity,quantity_source:source,price_rule_id:null}:line));
  }

  function applyPrice(key: number, rule: PriceRule) {
    setLines((current) => current.map((line) => line.key === key ? {...line, unit_price_irr:rule.unit_price_irr, price_rule_id:rule.id} : line));
  }

  function addLine() {
    const key = nextLineKey.current++;
    setLines((current) => [...current, newLine(key)]);
    // Let React render the new select before moving keyboard focus to it.
    window.setTimeout(() => document.getElementById(`trade-order-lines.${lines.length}.item_id`)?.focus(), 0);
  }

  function removeLine(key: number) {
    clearErrors();
    const index = lines.findIndex((line) => line.key === key);
    const adjacent = index + 1 < lines.length ? index + 1 : index - 1;
    setLines((current) => current.filter((line) => line.key !== key));
    document.getElementById(`trade-order-lines.${adjacent}.item_id`)?.focus();
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;

    const errors: FieldErrors = {};
    const orderDate = journalDateToIso(date);
    const validity = quote ? journalDateToIso(validUntil) : null;
    if (quote && (!validity || (orderDate && validity < orderDate))) errors.valid_until = 'تاریخ اعتبار باید از تاریخ پیشنهاد عقب‌تر نباشد.';
    if (!orderDate) errors.order_date = 'تاریخ شمسی سفارش را وارد کنید.';
    if (branchRequired && !branch) errors.branch_id = 'شعبه را انتخاب کنید.';
    if (!party) errors.counterparty_id = `${config.party} را انتخاب کنید.`;

    const normalizedLines = lines.map((line, index) => {
      const quantity = parseOrderDecimal(line.quantity);
      const price = parseOrderDecimal(line.unit_price_irr);
      if (!line.item_id) errors[`lines.${index}.item_id`] = 'کالا را انتخاب کنید.';
      if (!quantity || quantity === '0') {
        errors[`lines.${index}.quantity`] = 'مقدار مثبت با حداکثر ۱۸ رقم صحیح و ۶ رقم اعشار وارد کنید.';
      }
      if (price === null) errors[`lines.${index}.unit_price_irr`] = 'قیمت را با حداکثر ۱۸ رقم صحیح و ۶ رقم اعشار وارد کنید.';
      return { item_id: line.item_id, quantity: quantity ?? '', unit_price_irr: price ?? '', ...(line.price_rule_id ? {price_rule_id:line.price_rule_id} : {}), ...(!quote&&line.quantity_source?{quantity_source:line.quantity_source}:{}) };
    });
    if (!orderDate || Object.keys(errors).length) {
      reject(errors);
      return;
    }

    const body: OrderInput = {
      order_date: orderDate,
      branch_id: branch || null,
      counterparty_id: party,
      ...(kind === 'sale' && !quote ? {contract_id:contract||null,sales_channel_id:channel||null} : {}),
      lines: normalizedLines,
    };
    if (quote && validity) {
      const quoteBody = { quoted_on: orderDate, valid_until: validity, branch_id: body.branch_id, customer_id: party, lines: normalizedLines };
      const saved = await submit(() => salesQuotesApi.create(companyId, quoteBody, requestKey(quoteBody)));
      if (saved) {
        toast.success('پیشنهاد فروش ثبت شد.');
        router.push(can('sales', 'view') ? `${tradeOrderPath(companyId, kind)}/quotes` : `/companies/${companyId}`);
      }
      return;
    }
    const saved = await submit(() => tradeOrdersApi.create(companyId, kind, body, requestKey(body)));
    if (saved) {
      toast.success(`پیش‌نویس سفارش ${config.title} ذخیره شد.`);
      const path = can(config.module, 'view') ? `${tradeOrderPath(companyId, kind)}/${saved.id}` : `/companies/${companyId}`;
      router.push(path);
    }
  }

  return {
    date, setDate, validUntil, setValidUntil, branch, setBranch, party, setParty, commercialProfile, lines, changeLine, addLine, removeLine, contracts, contract, setContract, channels, channel, setChannel, applyPrice, applyQuantity,
    subtotal: orderDraftSubtotal(lines), busy, fieldErrors, formError, onSubmit,
  };
}

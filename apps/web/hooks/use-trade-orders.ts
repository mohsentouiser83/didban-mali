'use client';

import { useRouter } from 'next/navigation';
import { useRef, useState, type FormEvent } from 'react';

import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { masterApi } from '@/lib/api/master-data';
import { tradeOrdersApi, type OrderInput, type OrderKind, type OrderLineInput } from '@/lib/api/trade-orders';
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

export function useTradeOrderEditor(kind: OrderKind, branchRequired: boolean) {
  const { company: { company_id: companyId }, can } = useCompany();
  const router = useRouter();
  const toast = useToast();
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('trade-order');
  const [date, setDate] = useState(journalDateInput);
  const [branch, setBranch] = useState('');
  const [party, setParty] = useState('');
  const [lines, setLines] = useState(() => [newLine(0)]);
  const nextLineKey = useRef(1);
  const requestKey = useTradeDraftRequestKey();
  const config = tradeOrderKind[kind];

  function changeLine(key: number, field: keyof OrderLineInput, value: string) {
    setLines((current) => current.map((line) => (line.key === key ? { ...line, [field]: value } : line)));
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
      return { item_id: line.item_id, quantity: quantity ?? '', unit_price_irr: price ?? '' };
    });
    if (!orderDate || Object.keys(errors).length) {
      reject(errors);
      return;
    }

    const body: OrderInput = {
      order_date: orderDate,
      branch_id: branch || null,
      counterparty_id: party,
      lines: normalizedLines,
    };
    const saved = await submit(() => tradeOrdersApi.create(companyId, kind, body, requestKey(body)));
    if (saved) {
      toast.success(`پیش‌نویس سفارش ${config.title} ذخیره شد.`);
      const path = can(config.module, 'view') ? `${tradeOrderPath(companyId, kind)}/${saved.id}` : `/companies/${companyId}`;
      router.push(path);
    }
  }

  return {
    date, setDate, branch, setBranch, party, setParty, lines, changeLine, addLine, removeLine,
    subtotal: orderDraftSubtotal(lines), busy, fieldErrors, formError, onSubmit,
  };
}

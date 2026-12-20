import { apiRequest } from './client';

export const purchaseStatuses = {
  requested: 'درخواست خرید',
  draft: 'در انتظار تأیید',
  approved: 'سفارش تأییدشده',
  partial_receipt: 'ثبت رسید جزئی',
  full_receipt: 'ثبت رسید کامل',
  completed: 'رسید و فاکتور کامل',
  dismissed: 'درخواست ردشده',
} as const;

export type PurchaseStatus = keyof typeof purchaseStatuses;
export type PurchaseWorkflowRow = {
  id: string;
  order_id: string | null;
  requisition_id: string | null;
  order_date: string;
  status: PurchaseStatus;
  counterparty_name: string | null;
  item_id: string | null;
  warehouse_id: string | null;
  quantity: string | null;
  subtotal_irr: string | null;
};

export function readPurchaseStatus(value: string | string[] | undefined): PurchaseStatus | '' {
  return typeof value === 'string' && Object.hasOwn(purchaseStatuses, value) ? value as PurchaseStatus : '';
}

export function purchaseListPath(path: string, page: number, status: PurchaseStatus | '') {
  const query = new URLSearchParams();
  if (page > 0) query.set('page', String(page + 1));
  if (status) query.set('status', status);
  return query.size ? `${path}?${query}` : path;
}

export const purchaseWorkflowApi = {
  list(companyId: string, limit: number, offset: number, status: PurchaseStatus | '', signal: AbortSignal) {
    const query = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (status) query.set('status', status);
    return apiRequest<PurchaseWorkflowRow[]>(`/api/companies/${companyId}/trade/purchase/workflow?${query}`, { signal });
  },
};

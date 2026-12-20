export const receiptTypes = {
  purchase_receipt: 'رسید خرید',
  sales_return: 'برگشت از فروش',
  branch_receipt: 'دریافت از شعبه',
  transfer_receipt: 'دریافت از انبار دیگر',
  location_receipt: 'ورود به محل انبار',
  consignment_receipt: 'دریافت امانی',
  stocktake_surplus: 'مازاد انبارگردانی',
  release: 'آزادسازی از قرنطینه',
  purchase_arrival: 'دریافت کالای خرید در راه',
  opening: 'رسید افتتاحیه',
  other: 'سایر رسیدها',
} as const;

export const issueTypes = {
  sales_issue: 'حواله فروش',
  purchase_return: 'برگشت از خرید',
  branch_dispatch: 'ارسال به شعبه',
  transfer_dispatch: 'ارسال به انبار دیگر',
  location_dispatch: 'خروج از محل انبار',
  consignment_return: 'برگشت کالای امانی',
  promotion: 'خروج تبلیغاتی',
  stocktake_shortage: 'کسری و ضایعات انبارگردانی',
  branch_loss: 'کسری در مسیر انتقال',
  quarantine: 'انتقال به قرنطینه',
  other: 'سایر حواله‌ها',
} as const;

export const inventoryDocumentLabels = {...receiptTypes, ...issueTypes};
export type InventoryDocumentType = keyof typeof inventoryDocumentLabels;
export type InventoryDirection = 'in' | 'out';

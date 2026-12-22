type PermissionCheck = (module: string, action: string) => boolean;

const registers = [
  { path: 'receipts', label: 'اسناد دریافت', modules: ['settlements', 'sales', 'counterparties'] },
  { path: 'payments', label: 'اسناد پرداخت', modules: ['settlements', 'purchasing', 'counterparties'] },
  { path: 'receivables', label: 'مطالبات باز', modules: ['settlements', 'sales', 'counterparties'] },
  { path: 'payables', label: 'بدهی‌های باز', modules: ['settlements', 'purchasing', 'counterparties'] },
  { path: 'checks', label: 'چک‌ها', modules: ['treasury'] },
  { path: 'transfers', label: 'انتقال وجوه', modules: ['treasury'] },
  { path: 'activity', label: 'گردش حساب‌ها', modules: ['treasury', 'reports'] },
  { path: 'channels', label: 'کانال‌های پرداخت', modules: ['treasury'] },
  { path: 'operations/cash-count', label: 'شمارش صندوق', modules: ['treasury', 'cashboxes'] },
  { path: 'operations/bank-fee', label: 'کارمزد بانکی', modules: ['treasury', 'bank_accounts'] },
  { path: 'operations/petty-funding', label: 'تأمین تنخواه', modules: ['treasury', 'payroll'] },
  { path: 'operations/petty-expense', label: 'هزینه از تنخواه', modules: ['treasury', 'payroll'] },
  { path: 'operations/petty-return', label: 'برگشت مانده تنخواه', modules: ['treasury', 'payroll'] },
  { path: 'liquidity', label: 'وضعیت نقدینگی', modules: ['treasury', 'reports'] },
  { path: 'liquidity/forecast', label: 'پیش‌بینی نقدینگی', modules: ['treasury', 'reports'] },
  { path: 'exchange', label: 'ارز و تسعیر', modules: ['treasury'] },
  { path: 'commitments', label: 'تسهیلات و ضمانت‌نامه‌ها', modules: ['treasury'] },
] as const;

export type TreasuryPath = typeof registers[number]['path'];
export type TreasuryRegister = { path: TreasuryPath; label: string };
export type TreasuryGroup = { label: string; paths: readonly TreasuryPath[] };

const groups: readonly TreasuryGroup[] = [
  { label: 'دریافت‌ها', paths: ['receipts'] },
  { label: 'پرداخت‌ها', paths: ['payments'] },
  { label: 'مطالبات و بدهی‌ها', paths: ['receivables', 'payables'] },
  { label: 'چک‌ها', paths: ['checks'] },
  { label: 'عملیات خزانه‌داری', paths: ['transfers', 'activity', 'channels', 'operations/cash-count', 'operations/bank-fee', 'operations/petty-funding', 'operations/petty-expense', 'operations/petty-return'] },
  { label: 'نقدینگی', paths: ['liquidity', 'liquidity/forecast'] },
  { label: 'ارز و تسعیر', paths: ['exchange'] },
  { label: 'تسهیلات و ضمانت‌نامه‌ها', paths: ['commitments'] },
];

export function treasuryRegisters(can: PermissionCheck): TreasuryRegister[] {
  return registers.filter(register => register.modules.every(module => can(module, 'view')));
}

export function treasuryGroups(can: PermissionCheck) {
  const allowed = treasuryRegisters(can);
  return groups.map(group => ({
    label: group.label,
    registers: group.paths.flatMap(path => allowed.filter(register => register.path === path)),
  })).filter(group => group.registers.length > 0);
}

export function isPettyCashPath(path: string) {
  return path.startsWith('operations/petty-');
}

export function areTreasuryTabRoutes(previous: string, next: string) {
  const treasuryRoute = /^(\/companies\/[^/]+\/treasury)\/(.+)$/;
  const from = treasuryRoute.exec(previous);
  const to = treasuryRoute.exec(next);
  if (!from || !to || from[1] !== to[1]) return false;
  return groups.some(group => group.paths.some(path => path === from[2]) && group.paths.some(path => path === to[2]));
}

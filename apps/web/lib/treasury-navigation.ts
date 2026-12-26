import type { Direction } from './api/settlements';

type PermissionCheck = (module: string, action: string) => boolean;

const registers = [
  { path: 'receipts', label: 'اسناد دریافت', modules: ['settlements', 'sales', 'counterparties'] },
  { path: 'payments', label: 'اسناد پرداخت', modules: ['settlements', 'purchasing', 'counterparties'] },
  { path: 'receivables', label: 'مطالبات باز', modules: ['settlements', 'sales', 'counterparties'] },
  { path: 'payables', label: 'بدهی‌های باز', modules: ['settlements', 'purchasing', 'counterparties'] },
  { path: 'checks', label: 'چک‌ها', modules: ['checks'] },
  { path: 'transfers', label: 'انتقال وجه', modules: ['treasury_transfers'] },
  { path: 'activity', label: 'گردش حساب‌ها', modules: ['cash_activity', 'reports'] },
  { path: 'operations', label: 'شمارش صندوق', modules: ['treasury_documents', 'cashboxes'] },
  { path: 'liquidity', label: 'وضعیت نقدینگی', modules: ['treasury', 'reports', 'reconciliation', 'bank_accounts', 'cashboxes'] },
  { path: 'liquidity/forecast', label: 'پیش‌بینی نقدینگی', modules: ['treasury', 'reports', 'reconciliation', 'bank_accounts', 'cashboxes'] },
  { path: 'exchange', label: 'ارز و تسعیر', modules: ['treasury'] },
  { path: 'commitments', label: 'تسهیلات و ضمانت‌نامه‌ها', modules: ['treasury_commitments'] },
] as const;

export type TreasuryPath = typeof registers[number]['path'];
export type TreasuryRegister = { path: TreasuryPath; label: string };
type TreasuryGroup = { label: string; paths: readonly TreasuryPath[] };

const groups: readonly TreasuryGroup[] = [
  { label: 'گردش حساب‌ها', paths: ['activity'] },
  { label: 'چک‌ها', paths: ['checks'] },
  { label: 'شمارش صندوق', paths: ['operations'] },
  { label: 'نقدینگی', paths: ['liquidity', 'liquidity/forecast'] },
  { label: 'ارز و تسهیلات', paths: ['exchange', 'commitments'] },
];

export function treasuryRegisters(can: PermissionCheck): TreasuryRegister[] {
  return registers.filter(register => {
    if (register.path === 'exchange' && can('exchange_rates', 'view') && can('currencies', 'view')) return true;
    return register.modules.every(module => can(module, 'view'));
  });
}

export function treasuryGroups(can: PermissionCheck) {
  const allowed = treasuryRegisters(can);
  return groups.map(group => ({
    ...group,
    registers: group.paths.flatMap(path => allowed.filter(register => register.path === path)),
  })).filter(group => group.registers.length > 0);
}

export function settlementDirections(can: PermissionCheck): Direction[] {
  const allowed = treasuryRegisters(can);
  const directions: Direction[] = [];
  if (allowed.some(row => row.path === 'receipts')) directions.push('receipt');
  if (allowed.some(row => row.path === 'payments')) directions.push('payment');
  return directions;
}

export function settlementLists(can: PermissionCheck) {
  const allowed = treasuryRegisters(can);
  return [
    { path: 'open-items', label: 'مطالبات و بدهی‌های باز', aliases: ['receivables', 'payables'] },
    { path: 'settlements', label: 'اسناد دریافت و پرداخت', aliases: ['receipts', 'payments', 'transfers'] },
  ].flatMap(list => {
    const sources = allowed.filter(row => list.aliases.includes(row.path));
    if (!sources.length) return [];
    return [{
      path: list.path,
      label: sources.length === 1 ? sources[0].label : list.label,
      paths: [list.path, ...sources.map(row => row.path)],
    }];
  });
}

export function bankingSections(can: PermissionCheck) {
  return treasuryGroups(can).map(group => {
    const paths = group.registers.map(row => row.path);
    return {
      path: paths[0],
      label: group.registers.length === 1 ? group.registers[0].label : group.label,
      paths: paths,
    };
  });
}

export function areTreasuryTabRoutes(previous: string, next: string) {
  const treasuryRoute = /^(\/companies\/[^/]+\/treasury)\/(.+)$/;
  const from = treasuryRoute.exec(previous);
  const to = treasuryRoute.exec(next);
  if (!from || !to || from[1] !== to[1]) return false;
  return groups.some(group => group.paths.some(path => path === from[2]) && group.paths.some(path => path === to[2]));
}

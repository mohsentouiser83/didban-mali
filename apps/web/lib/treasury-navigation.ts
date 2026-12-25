import type { Direction } from './api/settlements';
import type { CashOperationKind } from './api/treasury-documents';
import { masterDataKind } from './api/master-data';

type PermissionCheck = (module: string, action: string) => boolean;

const operationScopes = {
  cash_count: 'cash_box',
  bank_fee: 'bank_account',
  petty_funding: 'employee',
  petty_expense: 'employee',
  petty_return: 'employee',
} as const satisfies Record<CashOperationKind, keyof typeof masterDataKind>;

export function operationScope(kind: CashOperationKind) {
  return operationScopes[kind];
}

export function cashOperationKinds(can: PermissionCheck, scope?: CashOperationKind) {
  if (!can('treasury', 'view')) return [];
  return (Object.keys(operationScopes) as CashOperationKind[]).filter(kind =>
    (!scope || scope === kind) && can(masterDataKind[operationScope(kind)].module, 'view'));
}

const registers = [
  { path: 'receipts', label: 'اسناد دریافت', modules: ['settlements', 'sales', 'counterparties'] },
  { path: 'payments', label: 'اسناد پرداخت', modules: ['settlements', 'purchasing', 'counterparties'] },
  { path: 'receivables', label: 'مطالبات باز', modules: ['settlements', 'sales', 'counterparties'] },
  { path: 'payables', label: 'بدهی‌های باز', modules: ['settlements', 'purchasing', 'counterparties'] },
  { path: 'checks', label: 'چک‌ها', modules: ['checks', 'checkbooks'] },
  { path: 'transfers', label: 'انتقال وجوه', modules: ['treasury'] },
  { path: 'activity', label: 'گردش حساب‌ها', modules: ['treasury', 'reports'] },
  { path: 'channels', label: 'کانال‌های پرداخت', modules: ['treasury'] },
  { path: 'operations/cash-count', label: 'شمارش صندوق', modules: ['treasury', masterDataKind[operationScope('cash_count')].module] },
  { path: 'operations/bank-fee', label: 'کارمزد بانکی', modules: ['treasury', masterDataKind[operationScope('bank_fee')].module] },
  { path: 'operations/petty-funding', label: 'تأمین تنخواه', modules: ['treasury', masterDataKind[operationScope('petty_funding')].module] },
  { path: 'operations/petty-expense', label: 'هزینه از تنخواه', modules: ['treasury', masterDataKind[operationScope('petty_expense')].module] },
  { path: 'operations/petty-return', label: 'برگشت مانده تنخواه', modules: ['treasury', masterDataKind[operationScope('petty_return')].module] },
  { path: 'liquidity', label: 'وضعیت نقدینگی', modules: ['treasury', 'reports'] },
  { path: 'liquidity/forecast', label: 'پیش‌بینی نقدینگی', modules: ['treasury', 'reports'] },
  { path: 'exchange', label: 'ارز و تسعیر', modules: ['treasury'] },
  { path: 'commitments', label: 'تسهیلات و ضمانت‌نامه‌ها', modules: ['treasury'] },
] as const;

export type TreasuryPath = typeof registers[number]['path'];
export type TreasuryRegister = { path: TreasuryPath; label: string };
type TreasuryGroup = { label: string; paths: readonly TreasuryPath[]; combinedPath?: string };

const groups: readonly TreasuryGroup[] = [
  { label: 'گردش و انتقال وجوه', paths: ['activity', 'transfers'] },
  { label: 'چک‌ها', paths: ['checks'] },
  { label: 'عملیات بانک و صندوق', combinedPath: 'operations', paths: [
    'operations/cash-count', 'operations/bank-fee', 'operations/petty-funding', 'operations/petty-expense', 'operations/petty-return',
  ] },
  { label: 'کانال‌های پرداخت', paths: ['channels'] },
  { label: 'نقدینگی', paths: ['liquidity', 'liquidity/forecast'] },
  { label: 'ارز و تسهیلات', paths: ['exchange', 'commitments'] },
];

export function treasuryRegisters(can: PermissionCheck): TreasuryRegister[] {
  return registers.filter(register => register.path === 'checks'
    ? register.modules.some(module => can(module, 'view'))
    : register.modules.every(module => can(module, 'view')));
}

function authorizedGroups(can: PermissionCheck) {
  const allowed = treasuryRegisters(can);
  return groups.map(group => ({
    ...group,
    registers: group.paths.flatMap(path => allowed.filter(register => register.path === path)),
  })).filter(group => group.registers.length > 0);
}

export function treasuryGroups(can: PermissionCheck) {
  return authorizedGroups(can).filter(group => !group.combinedPath);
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
    { path: 'settlements', label: 'اسناد دریافت و پرداخت', aliases: ['receipts', 'payments'] },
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
  return authorizedGroups(can).map(group => {
    const paths = group.registers.map(row => row.path);
    return {
      path: group.combinedPath ?? paths[0],
      label: group.registers.length === 1 && !group.combinedPath ? group.registers[0].label : group.label,
      paths: group.combinedPath ? [group.combinedPath, ...paths] : paths,
    };
  });
}

export function areTreasuryTabRoutes(previous: string, next: string) {
  const treasuryRoute = /^(\/companies\/[^/]+\/treasury)\/(.+)$/;
  const from = treasuryRoute.exec(previous);
  const to = treasuryRoute.exec(next);
  if (!from || !to || from[1] !== to[1]) return false;
  return groups.some(group => !group.combinedPath && group.paths.some(path => path === from[2]) && group.paths.some(path => path === to[2]));
}

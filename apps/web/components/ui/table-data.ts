import { Children, isValidElement, type ReactElement, type ReactNode } from 'react';
import type { RowBatch } from './table-selection';
import type { RowStatistics } from './list-statistics';

export type TableTreeNode = { id: string; parentId: string | null; label: string };

export type TableElement = ReactElement<{
  children?: ReactNode;
  className?: string;
  colSpan?: number;
  rowSpan?: number;
  value?: string | null;
  type?: string;
  treeNode?: TableTreeNode;
  statistics?: RowStatistics;
  batch?: RowBatch;
  detail?: string | (() => void);
  'data-collapsed'?: boolean;
  'aria-hidden'?: boolean;
  'aria-selected'?: boolean;
  hidden?: boolean;
  inert?: boolean;
}>;

export function elements(children: ReactNode): TableElement[] {
  return Children.toArray(children).flatMap(child => isValidElement(child) ? [child as TableElement] : []);
}

export function tableText(node: ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number' || typeof node === 'bigint') return String(node);
  if (Array.isArray(node)) return node.map(tableText).join(' ');
  if (isValidElement<{ children?: ReactNode; className?: string }>(node)) {
    if (node.props.className?.includes('sr-only')) return '';
    return tableText(node.props.children);
  }
  return '';
}

export function normalizeTableText(value: string) {
  return value.replace(/[۰-۹]/g, digit => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit)))
    .replace(/[٠-٩]/g, digit => String('٠١٢٣٤٥٦٧٨٩'.indexOf(digit)))
    .replace(/[\u200e\u200f\u061c]/g, '').replace(/ي/g, 'ی').replace(/ك/g, 'ک').trim().toLocaleLowerCase('fa');
}

type Decimal = { coefficient: bigint; scale: number };
export function numericTableValue(value: string): Decimal | null {
  const normalized = normalizeTableText(value).replace(/[٬,\s]/g, '').replace(/(?:ریال|تومان|درصد|٪|%)$/, '').replace('٫', '.').replace('−', '-');
  const match = normalized.match(/^([-+]?\d+)(?:\.(\d+))?$/);
  if (!match) return null;
  const fraction = match[2] ?? '';
  return { coefficient: BigInt(match[1] + fraction), scale: fraction.length };
}

function compareDecimal(a: Decimal, b: Decimal) {
  const scale = Math.max(a.scale, b.scale);
  const first = a.coefficient * 10n ** BigInt(scale - a.scale);
  const second = b.coefficient * 10n ** BigInt(scale - b.scale);
  return first < second ? -1 : first > second ? 1 : 0;
}

function compareTyped(a: Decimal | string, b: Decimal | string) {
  if (typeof a === 'string' && typeof b === 'string') return a.localeCompare(b);
  if (typeof a !== 'string' && typeof b !== 'string') return compareDecimal(a, b);
  return 0;
}

const months = ['فروردین','اردیبهشت','خرداد','تیر','مرداد','شهریور','مهر','آبان','آذر','دی','بهمن','اسفند'];
export function dateTableValue(value: string): string | null {
  const text = normalizeTableText(value);
  const match = text.match(/^(\d{1,2})\s+(\S+)\s+(\d{4})(?:.*?(\d{1,2}):(\d{2}))?$/);
  if (match && months.includes(match[2])) return `${match[3]}-${String(months.indexOf(match[2]) + 1).padStart(2, '0')}-${match[1].padStart(2, '0')} ${match[4]?.padStart(2, '0') ?? '00'}:${match[5] ?? '00'}`;
  const iso = text.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/);
  return iso ? `${iso[1]}-${iso[2].padStart(2, '0')}-${iso[3].padStart(2, '0')} 00:00` : null;
}

export type ColumnType = 'amount' | 'date' | 'options' | 'text';
export function columnType(label: string, values: string[] = []): ColumnType {
  const known = values.filter(value => value && !/^(?:—|نامشخص|ناموجود)$/.test(value));
  if (known.length && known.every(value => dateTableValue(value) !== null)) return 'date';
  if (known.length && known.every(value => numericTableValue(value) !== null) && !/کد|شماره|شناسه|مرجع|حساب|نسخه|سال/.test(label)) return 'amount';
  if (/تاریخ|سررسید|زمان|مهلت|انقضا/.test(label) && !known.length) return 'date';
  if (/مبلغ|مانده|بدهکار|بستانکار|تعداد|مقدار|قیمت|هزینه|درآمد|سود|نرخ|ارزش/.test(label) && !known.length) return 'amount';
  if (/وضعیت|نوع|سطح|ماهیت|ارز|واحد|گروه|مرحله|جهت|مالکیت|قاعده|مبنا/.test(label)) return 'options';
  return 'text';
}

export type ColumnFilter = { query: string; choices?: string[]; through?: string; operator?: 'contains' | 'equals' | 'min' | 'max' | 'range' };
export function matchesColumn(value: string, filter: ColumnFilter, type: ColumnType) {
  if (filter.choices?.length) return filter.choices.some(choice => normalizeTableText(choice) === normalizeTableText(value));
  if (!filter.query && !filter.through) return true;
  const query = normalizeTableText(filter.query);
  const text = normalizeTableText(value);
  if (type === 'amount' || type === 'date') {
    const parse = type === 'amount' ? numericTableValue : dateTableValue;
    const parsedCurrent = parse(value), parsedStart = parse(filter.query), parsedEnd = parse(filter.through ?? '');
    const current = typeof parsedCurrent === 'string' ? parsedCurrent.slice(0, 10) : parsedCurrent;
    const start = typeof parsedStart === 'string' ? parsedStart.slice(0, 10) : parsedStart;
    const end = typeof parsedEnd === 'string' ? parsedEnd.slice(0, 10) : parsedEnd;
    if (current === null) return false;
    if (filter.operator === 'min') return start !== null && compareTyped(current, start) >= 0;
    if (filter.operator === 'max') return start !== null && compareTyped(current, start) <= 0;
    if (filter.operator === 'range') return (!filter.query || (start !== null && compareTyped(current, start) >= 0)) && (!filter.through || (end !== null && compareTyped(current, end) <= 0));
    return start !== null && compareTyped(current, start) === 0;
  }
  return filter.operator === 'equals' || type === 'options' ? text === query : text.includes(query);
}

export function compareTableValues(a: string, b: string, type: ColumnType) {
  const parse = type === 'amount' ? numericTableValue : type === 'date' ? dateTableValue : null;
  if (parse) {
    const first = parse(a), second = parse(b);
    if (first === null || second === null) return first === second ? 0 : first === null ? 1 : -1;
    return compareTyped(first, second);
  }
  return normalizeTableText(a).localeCompare(normalizeTableText(b), 'fa', { numeric: true });
}

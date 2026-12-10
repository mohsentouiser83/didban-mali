import type { CashDay } from "./api";

export interface ChequeDueBucket {
  amount: string;
  count: number;
  overdue_amount: string;
  overdue_count: number;
}

export interface ChequeDueSummary {
  as_of: string;
  horizon_end: string;
  horizon_days: number;
  receivable: ChequeDueBucket;
  payable: ChequeDueBucket;
}

const INTEGER = /^-?\d+$/;

function parse(value: string | null | undefined): bigint | null {
  const text = value?.trim();
  return text && INTEGER.test(text) ? BigInt(text) : null;
}

/** Exact integer (rial) sum; any missing or non-integer amount makes the result unavailable. */
export function exactSum(values: (string | null | undefined)[]): string | null {
  let total = BigInt(0);
  for (const value of values) {
    const parsed = parse(value);
    if (parsed === null) return null;
    total += parsed;
  }
  return total.toString();
}

export function negateAmount(value: string | null | undefined): string | null {
  const parsed = parse(value);
  return parsed === null ? null : (-parsed).toString();
}

export function isNegativeAmount(value: string | null | undefined): boolean {
  const parsed = parse(value);
  return parsed !== null && parsed < BigInt(0);
}

export function firstShortageDay(days: CashDay[] | undefined): CashDay | null {
  return days?.find((day) => isNegativeAmount(day.balance)) ?? null;
}

/** Bank balance plus open receivable cheques minus open payable cheques due in the horizon. */
export function reliableBalance(
  cash: string | null | undefined,
  summary: ChequeDueSummary | null | undefined,
): string | null {
  if (!summary) return null;
  return exactSum([cash, summary.receivable.amount, negateAmount(summary.payable.amount)]);
}

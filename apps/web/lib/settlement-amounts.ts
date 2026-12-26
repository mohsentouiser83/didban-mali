import { parseOrderDecimal } from './trade-orders';

export function positiveRials(value: string) {
  return /^\d{1,24}$/.test(value) && /[1-9]/.test(value);
}

export function scaledCurrency(value: string) {
  const [whole, fraction = ''] = value.split('.');
  return BigInt(whole + fraction.padEnd(10, '0'));
}

export function currencyDecimal(value: bigint) {
  const digits = value.toString().padStart(11, '0');
  return digits.slice(0, -10) + '.' + digits.slice(-10);
}

// Both operands carry at most ten decimal places. Settlement requires an exact whole rial.
export function settlementRials(original: string, rate: string): string | null {
  const amount = parseOrderDecimal(original, true);
  const price = parseOrderDecimal(rate, true);
  if (!amount || !price) return null;
  const product = scaledCurrency(amount) * scaledCurrency(price);
  const scale = 10n ** 20n;
  if (product % scale !== 0n) return null;
  const result = (product / scale).toString();
  return positiveRials(result) ? result : null;
}

import { AmountField } from '@/components/ui/amount-field';
import { formatOrderAmount } from '@/lib/trade-orders';

type Direction = 'receipt' | 'payment' | 'transfer';

export function bankFeeError(amount: string, fee: string, direction: Direction) {
  if (!fee) return;
  if (!/^\d{1,24}$/.test(fee)) return 'کارمزد را به ریال و بدون اعشار وارد کنید.';
  if (!/^\d{1,24}$/.test(amount)) return;
  if (direction === 'receipt' && BigInt(fee) >= BigInt(amount)) {
    return 'کارمزد باید کمتر از مبلغ دریافت باشد.';
  }
  if (direction === 'payment' && BigInt(fee) + BigInt(amount) >= 10n ** 24n) {
    return 'مجموع پرداخت و کارمزد باید حداکثر ۲۴ رقم باشد.';
  }
}

export function BankFeeField({ id, amount, fee, direction, error, onChange, disabled }: {
  id: string;
  amount: string;
  fee: string;
  direction: Direction;
  error?: string;
  disabled?: boolean;
  onChange: (value: string) => void;
}) {
  const valid = fee && /^\d{1,24}$/.test(amount) && !bankFeeError(amount, fee, direction);
  const net = valid && direction !== 'transfer'
    ? BigInt(amount) + (direction === 'receipt' ? -BigInt(fee) : BigInt(fee))
    : null;
  const hint = direction === 'transfer' ? 'کارمزد در سند جداگانه ثبت می‌شود.'
    : net === null ? undefined
    : `${direction === 'receipt' ? 'واریز به حساب' : 'برداشت از حساب'}: ${formatOrderAmount(net.toString())}`;
  return <AmountField id={id} label="کارمزد بانکی (ریال)" value={fee} disabled={disabled}
    onValueChange={onChange} hint={hint} error={error} />;
}

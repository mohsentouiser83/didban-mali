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

export function netBankAmount(amount: string, fee: string, direction: Direction) {
  if (!/^\d{1,24}$/.test(amount) || bankFeeError(amount, fee, direction)) return null;
  return (BigInt(amount) + (direction === 'receipt' ? -BigInt(fee || '0') : BigInt(fee || '0'))).toString();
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
  const net = fee && direction !== 'transfer' ? netBankAmount(amount, fee, direction) : null;
  const hint = direction === 'transfer' ? 'کارمزد در سند جداگانه ثبت می‌شود.'
    : net === null ? undefined
    : `${direction === 'receipt' ? 'واریز به حساب' : 'برداشت از حساب'} ${formatOrderAmount(net)}`;
  return <AmountField id={id} label="کارمزد بانکی (ریال)" value={fee} disabled={disabled}
    onValueChange={onChange} hint={hint} error={error} />;
}

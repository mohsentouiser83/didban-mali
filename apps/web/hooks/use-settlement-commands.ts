import type { Settlement } from '@/lib/api/settlements';
import { commandAmount, matchingReferences, rowNumber } from '@/lib/assistant-commands';
import { toPersianDigits } from '@/lib/format';
import { positiveRials } from '@/lib/settlement-amounts';
import { formatOrderAmount } from '@/lib/trade-orders';
import { useLiveForm } from './use-live-form';
import type { useSettlementDraft } from './use-settlement-draft';
import type { useSettlementAllocations } from './use-settlement-allocations';

export function useSettlementCommands(draft: ReturnType<typeof useSettlementDraft>, enabled: boolean) {
  useLiveForm(enabled, draft.busy, command => {
    if (draft.loading || draft.failure || !draft.methods.length) return;
    if (/^(?:مانده|مبلغ|مبلغ سند|مبلغ دریافت|مبلغ پرداخت)(?: چقدره| چقدر است)?$/.test(command)) {
      return { text: draft.amountIrr ? 'مبلغ سند · ' + formatOrderAmount(draft.amountIrr) : 'مبلغ سند را تکمیل کنید.' };
    }
    const party = /^(?:مشتری|تامین کننده|تأمین کننده|طرف حساب) (.+)$/.exec(command);
    if (party) {
      const matches = matchingReferences(draft.partyOptions, party[1]);
      if (matches.length !== 1) return { text: 'نام یا کد دقیق طرف حساب را وارد کنید.' };
      draft.changeParty(matches[0].id);
      return { text: 'طرف حساب · ' + matches[0].name + ' · ' + matches[0].code };
    }
    const amount = /^مبلغ(?: دریافت| پرداخت)?(?: را| رو)? (?:به )?([\d.,٬٫]+)(?: (تومان|ریال))?(?: کن| بزن| تغییر بده)?$/.exec(command);
    if (amount) {
      if (draft.currency || draft.kind === 'check') return { text: 'مبلغ را در فرم و با واحد سند بررسی کنید.' };
      const value = commandAmount(amount[1], amount[2]);
      if (!value || !positiveRials(value)) return { text: 'مبلغ باید معادل عدد صحیح و مثبت ریالی باشد.' };
      draft.changeAmount(value);
      return { text: 'مبلغ · ' + (draft.amount ? formatOrderAmount(draft.amount) : 'خالی') + ' ← ' + formatOrderAmount(value) };
    }
    if (/^(?:ثبتش کن|ثبت کن|ذخیره کن)$/.test(command)) return { text: 'پس از بررسی مبلغ و ابزار تسویه، «ثبت اولیه» را در فرم بزنید.' };
  });
}

export function useAllocationCommands(item: Settlement, review: ReturnType<typeof useSettlementAllocations>, enabled: boolean, busy: boolean) {
  useLiveForm(enabled, busy, command => {
    if (!/^(?:تخصیص|مبلغ|مانده|باقی |بعد از ثبت|اگر ثبت کنم|اگه ثبت کنم)/.test(command)) return;
    if (review.openItems.loading || review.openItems.error || item.currency_code) return { text: 'تخصیص را در فرم بررسی کنید.' };
    const remaining = review.remaining;
    const change = /^(?:تخصیص|مبلغ) ردیف (\S+)(?: رو| را)? (?:به )?([\d.,٬٫]+)(?: (تومان|ریال))?(?: کن| بزن| تغییر بده)?$/.exec(command);
    if (change) {
      const row = review.rows[rowNumber(change[1]) - 1];
      const value = commandAmount(change[2], change[3]);
      if (!row || !value || !positiveRials(value) || BigInt(value) > BigInt(row.open_irr)) return { text: 'ردیف و ماندهٔ فاکتور را بررسی کنید.' };
      const old = review.values[row.invoice_id] || '0';
      if (remaining === null || BigInt(value) > remaining + BigInt(old)) return { text: 'مبلغ و جمع تخصیص‌ها را بررسی کنید.' };
      review.change(row.invoice_id, value);
      return { text: row.invoice_reference + ' · ' + formatOrderAmount(old) + ' ← ' + formatOrderAmount(value) };
    }
    if (remaining === null) return { text: 'ابتدا خطاهای تخصیص را برطرف کنید.' };
    if (/^(?:مانده|باقی مانده|باقی مونده)(?: چقدره| چقدر است)?$/.test(command)) {
      return { text: 'مبلغ تخصیص‌نیافته · ' + formatOrderAmount(String(remaining)) };
    }
    if (/^(?:باقی مانده|باقی مونده|مانده) (?:را |رو )?(?:بده به|به) قدیمی ترین فاکتور(?: باز)?(?: بعدی)?(?: بده| تخصیص بده)?$/.test(command)) {
      if (!remaining) return { text: 'کل مبلغ تخصیص یافته است.' };
      const candidates = review.rows.filter(row => !review.values[row.invoice_id]).sort((a, b) => a.invoice_date.localeCompare(b.invoice_date));
      const first = candidates[0];
      if (!first) return { text: 'فاکتور باز دیگری در این فرم وجود ندارد.' };
      if (first.invoice_date === candidates[1]?.invoice_date) return { text: 'چند فاکتور هم‌تاریخ هستند. ردیف را مشخص کنید.' };
      const value = remaining < BigInt(first.open_irr) ? remaining : BigInt(first.open_irr);
      review.change(first.invoice_id, String(value));
      return { text: 'فاکتور ' + first.invoice_reference + ' · ' + formatOrderAmount(String(value)) + ' تخصیص یافت. باقی‌مانده ' + formatOrderAmount(String(remaining - value)) };
    }
    if (/^(?:بعد از ثبت|اگر ثبت کنم|اگه ثبت کنم)(?:.*)چقدره$/.test(command)) {
      const total = review.rows.reduce((sum, row) => sum + BigInt(row.open_irr), 0n);
      return { text: 'ماندهٔ فاکتورهای این فرم در تاریخ سند · ' + formatOrderAmount(String(total)) + ' · پس از تخصیص · ' +
        formatOrderAmount(String(total - BigInt(item.amount_irr) + remaining)) + ' · ' + toPersianDigits(String(review.rows.length)) + ' فاکتور' };
    }
  });
}

import { toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import type { ComparisonStatus, FiscalSubject, ObservationStatus, VatTreatment } from '@/lib/api/tax';

export const treatmentLabels:Record<VatTreatment,string>={taxable:'مشمول مالیات',exempt:'معاف',zero_rated:'نرخ صفر'};
export const directionLabels={purchase:'خرید',sale:'فروش'};
export const subjectLabels:Record<FiscalSubject,string>={original:'اصلی',correction:'اصلاحی',cancellation:'ابطالی',return:'برگشت از فروش یا خرید'};
export const observationLabels:Record<ObservationStatus,string>={accepted:'پذیرفته‌شده',rejected:'رد‌شده',pending:'در انتظار نتیجه',unknown:'نامشخص'};
export const comparisonLabels:Record<ComparisonStatus,string>={unlinked:'بدون فاکتور مرتبط',differences:'دارای اختلاف',matched_available_fields:'مطابق اقلام قابل مقایسه'};
export const fiscalFields:Record<string,string>={document_date:'تاریخ صورت‌حساب',company_economic_code:'کد اقتصادی شرکت',counterparty_economic_code:'کد اقتصادی طرف حساب',net_irr:'خالص',vat_irr:'ارزش افزوده',other_levies_irr:'سایر عوارض',gross_irr:'ناخالص',local_invoice:'فاکتور داخلی',additional_fiscal_identity:'شناسه مالیاتی اضافی'};
export const money=(value:string|null|undefined)=>value==null?'نامشخص':formatOrderAmount(value);
export const percent=(value:string|null|undefined)=>value==null?'نامشخص':`${toPersianDigits(value)}٪`;

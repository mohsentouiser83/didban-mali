import fs from 'node:fs';
const path = 'docs/current-implementation.fa.md';
const lines = fs.readFileSync(path, 'utf8').split('\n');
const index = lines.findIndex((line) => line.startsWith('تکمیل ۲۰۲۶/۱۲/۰۹: مهاجرت'));
if (index < 0) throw new Error('target line not found');
lines[index] = 'تکمیل ۲۰۲۶/۱۲/۰۹: مهاجرت نسخه‌دار v13 (`template_free_import_pipeline`) برای هشت جدول `import_*` ثبت شد و `SCHEMA_VERSION` به ۱۳ رسید؛ پایگاه‌های موجود با `python -m didban.migrate` جدول‌ها را از مسیر `create_all` دریافت و نسخهٔ ۱۳ را در `didban_schema_migrations` ثبت می‌کنند. مسیر `GET /companies/{company_id}/import-sessions/{session_id}/questions` فاقد decorator بود و اکنون ثبت شده است. شواهد: ۳۰ آزمون migration، schema readiness و هستهٔ import موفق؛ `tsc --noEmit` کامل وب بدون خطا (خطاهای قبلی `roles-view.tsx` دیگر وجود ندارند)؛ ۱۶ آزمون `table.test.tsx` موفق؛ lint کامل وب بدون خطا ولی با ۵ هشدار قبلی در `client-contracts-view.tsx`، `payroll-dashboard-view.tsx` و `petty-cash-view.tsx` به‌دلیل سقف صفر هشدار شکست می‌خورد؛ مهاجرت روی PostgreSQL واقعی، آزمون مرورگر و provider واقعی مدل انجام نشده‌اند.';
fs.writeFileSync(path, lines.join('\n'));
console.log('fixed', index + 1);

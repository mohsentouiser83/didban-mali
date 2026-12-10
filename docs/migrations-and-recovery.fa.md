> طبقه‌بندی مستند — ۲۰۲۶/۱۲/۰۸: راهنمای مرجع مهاجرت پایگاه داده، کنترل آمادگی (`readiness`) و بازیابی برای نصب تازه و داده‌دار (فاز ۲).

# مهاجرت نسخه‌دار پایگاه داده و بازیابی

## ۱. تفکیک `readiness` از `migration`

- **بررسی آمادگی در شروع سرویس (`initialize()` با `production=True`)**:
  - در محیط عملیاتی (`upgrade=False`)، `create_all` و `ALTER TABLE` اجرا **نمی‌شوند**.
  - `db._prepare_schema(upgrade=False)` بررسی می‌کند که پایگاه داده نصب شده باشد، `didban_schema_version.version == SCHEMA_VERSION` باشد، `require_current_schema` همهٔ جدول‌ها، ستون‌ها و کلیدهای یکتای `(company_id, id)` را تأیید کند، و همهٔ نسخه‌های ثبت‌شده در `didban_schema_migrations` (`verify_migrations_applied`) اعمال شده باشند.
  - در صورت ناهماهنگی یا عقب‌بودن نسخه، برنامه با `RuntimeError` متوقف می‌شود و اجرای `python -m didban.migrate` را مطالبه می‌کند.
- **اجرای مهاجرت صریح (`python -m didban.migrate`)**:
  - تنها مسیر مجاز ارتقای schema در محیط عملیاتی است و در یک تراکنش واحد زیر قفل `pg_advisory_xact_lock(SCHEMA_LOCK)` در PostgreSQL اجرا می‌شود.
  - رجیستری نسخه‌دار در [migrations.py](file:///Users/mohsentouiserkani/Projects/didban-mali/apps/api/didban/migrations.py) هر گام را با شمارهٔ نسخه، نام، checksum و نشانگر `irreversible` در جدول `didban_schema_migrations` ثبت می‌کند.

---

## ۲. مرجع PostgreSQL در برابر SQLite

- **PostgreSQL 17** مرجع اصلی مهاجرت، قفل تراکنشی، سیاست‌های RLS (`ENABLE/FORCE ROW LEVEL SECURITY` روی ۱۴۱ جدول دارای `company_id`)، تریگرهای تغییرناپذیری (`deny_fact_change` روی ۶۷ جدول `IMMUTABLE`) و نوع `numeric(38,6)` است.
- **SQLite** فقط برای توسعهٔ محلی و آزمون‌های واحد مناسب آن استفاده می‌شود و هرگز جایگزین آزمون PostgreSQL یا اثبات RLS نیست.

---

## ۳. سیاست rollback و recovery برای مهاجرت‌های برگشت‌ناپذیر

- **مهاجرت‌های مالی خودسرانه `down` نمی‌شوند**: تغییرهای schema که به اسناد قطعی، ردیف‌های دفتر، شواهد مالی، فاکتورها یا گردش انبار مرتبط‌اند (`irreversible=True`) بدون از دست دادن شواهد قابل برگشت مستقیم با `DROP COLUMN/TABLE` نیستند.
- **مسیر بازیابی مجاز پیش از ارتقا**:
  1. پیش از اجرای `python -m didban.migrate` روی محیط داده‌دار، از پایگاه دادهٔ PostgreSQL (`pg_dump` / snapshot) و فضای فایل خصوصی پشتیبان معتبر تهیه شود.
  2. در صورت بروز خطا هنگام مهاجرت، تراکنش واحد (`engine.begin()`) به‌صورت خودکار rollback می‌شود و نسخهٔ قبلی دست‌نخورده می‌ماند.
  3. اگر نیاز به بازگشت پس از اتمام موفق یک مهاجرت برگشت‌ناپذیر باشد، بازگشت باید از **بازیابی snapshot پیش از ارتقا** یا **مهاجرت اصلاحی پیش‌رو (forward-only)** انجام شود، نه با حذف داده‌های مالی.

---

## ۴. قیدهای کلید خارجی مرکب و موارد میراثی برای سخت‌سازی

در ممیزی ORM ([test_schema_migrations.py](file:///Users/mohsentouiserkani/Projects/didban-mali/apps/api/tests/test_schema_migrations.py)):
- ۱۵۰ جدول ORM در رجیستری و ۱۴۱ جدول دارای `company_id` (همگی دارای سیاست `tenant_isolation` در `postgres_security_statements()`) وجود دارند.
- ۶۷ جدول تغییرناپذیر توسط `resolve_immutable_tables()` پوشش داده می‌شوند.
- ۱۵ کلید خارجی میراثی به جداول دارای `company_id` هنوز ستون `company_id` را در قید FK خود ندارند (فهرست قفل‌شده در `KNOWN_NON_COMPOSITE_TENANT_FKS`). افزودن هر FK غیرمرکب جدید در آزمون مسدود است و سخت‌سازی این ۱۵ مورد در ارتقاهای داده‌دار آتی باید با backfill و migration نسخه‌دار انجام شود.

## نسخهٔ ۱۰ — `analysis_insights` (۲۰۲۶/۱۲/۰۹)

`SCHEMA_VERSION = 10`. این مهاجرت برگشت‌ناپذیر جدول مشتق `analysis_insights` را با سیاست `tenant_isolation` و تریگر تغییرناپذیری اضافه می‌کند و دادهٔ موجود را تغییر نمی‌دهد. بازگشت از snapshot پیش از ارتقا انجام می‌شود؛ چون بینش‌ها فقط از منابع ثابت مشتق‌اند، در صورت نیاز از همان منابع دوباره تولید می‌شوند و حذف شواهد مالی لازم نیست.

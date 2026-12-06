# گزارش مراحل ۶۰۱ تا ۶۴۰ — اتصال Runtime به API
تاریخ: ۶ دسامبر ۲۰۲۶

## مبنا و آزمون پایه
- ورودی: `forex_project_steps451-600_2026-12-06.zip`
- ابتدا تمام آزمون‌های نسخه ورودی اجرا شد: **۷۲۹ passed و ۶ subtests passed**.
- پس از تغییرات، کل مجموعه: **۷۵۴ passed و ۶ subtests passed**.
- بنابراین ۲۵ آزمون جدید افزوده و اجرا شد.
- `python -m compileall -q .`: موفق.
- `node --check app/static/sw.js`: موفق.

## دامنه واقعی تغییرات
این بسته ۴۰ شماره مرحله (در چهار گروه ده‌مرحله‌ای) را پوشش می‌دهد؛ اما مانند بسته‌های قبلی، شماره مرحله به معنی قابلیت مستقل نیست.

### ۶۰۱–۶۱۰: لایه Runtime یکپارچه
- ساخت `IntegrationRuntime` برای هماهنگی وضعیت Provider، پذیرش snapshot و وضعیت readiness.
- نگهداری state با قفل thread-safe.
- جداسازی state عملیاتی از پاسخ API.

### ۶۱۱–۶۲۰: پذیرش quote و cache
- عبور quoteهای EURUSD/GBPUSD از کنترل نماد، تایم‌فریم، timestamp، تازگی و Bid/Ask.
- الزام source برای هر quote.
- رد داده کهنه، آینده، crossed و بدون منبع.
- اتصال cache محدود و کنترل replay/out-of-order به مسیر ingest.
- گزارش جداگانه نمادهای پذیرفته و ردشده.

### ۶۲۱–۶۳۰: Provider و secrets
- allowlist وضعیت Providerها و جلوگیری از ثبت وضعیت ناشناخته.
- READY فقط با پرچم authenticated صریح.
- نمایش نام متغیرهای secret تنظیم‌شده بدون نمایش مقدار.
- وجود متغیر محیطی به‌تنهایی احراز هویت Provider محسوب نمی‌شود.

### ۶۳۱–۶۴۰: API و آزمون یکپارچه
- افزودن endpoint فقط‌خواندنی `GET /api/integration/status`.
- اتصال ingest snapshot به runtime هنگام دریافت snapshot.
- حفظ no-store و محدودیت‌های امنیتی موجود API.
- افزودن آزمون‌های قرارداد API، عدم افشای secret، WAIT پیش‌فرض و عدم اجرای سفارش.

## فایل‌های افزوده/تغییریافته
- افزوده: `integration_runtime_steps601_640.py`
- افزوده: `test_integration_runtime_steps601_640.py`
- افزوده: `test_api_integration_status_steps601_640.py`
- تغییر: `app/api_server.py`
- به‌روزرسانی: `PROJECT_ROADMAP_FA.md`, `README_NEXT_STEPS_FA.txt`

## وضعیت ایمنی
- `execution_enabled=false`
- `deployment_allowed=false`
- `orders_sent=0`
- این runtime هیچ اتصال شبکه‌ای به Provider ایجاد نمی‌کند و هیچ سیگنال قابل معامله تولید نمی‌کند.
- token واقعی، feed مستقل، TLS/staging، Push، دستگاه Android و APK در این محیط آزمایش نشده‌اند.
- وضعیت readiness بدون شواهد واقعی همچنان WAIT است.

## گام بعدی
۶۴۱ تا ۶۸۰: اتصال کنترل‌شده cache و candle manager به مسیر اسکن با تست‌های gap، تازگی، هم‌ترازی و replay؛ سپس آزمون‌های API و کل suite. اتصال زنده فقط در محیط دارای secrets امن و دسترسی واقعی قابل پذیرش است.

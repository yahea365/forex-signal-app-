# گزارش مراحل ۱۴۶۱ تا ۱۷۶۰ — سخت‌سازی پذیرش Providerها
تاریخ: ۶ دسامبر ۲۰۲۶

## دامنه و روش
این بسته ۳۰۰ شماره مرحله را در شش محور ۵۰مرحله‌ای سازمان‌دهی می‌کند. این شماره‌گذاری به معنی ۳۰۰ قابلیت مستقل یا اتصال زنده نیست؛ خروجی واقعی، یک لایه قرارداد/کنترل آفلاین به‌همراه ۳۰ آزمون جدید است.

### ۱۴۶۱ تا ۱۵۱۰ — امضای منشأ و ضد Replay
- امضای HMAC-SHA256 روی رکورد canonical با کلید تزریق‌شده در زمان اجرا؛ حداقل طول کلید ۳۲ بایت.
- بررسی constant-time امضا و رد envelope دستکاری‌شده یا دارای ساختار اضافی.
- ReplayGuard محدود و thread-safe با TTL، ظرفیت قابل‌کنترل و رد nonce تکراری/نامعتبر.
- هیچ کلید واقعی ذخیره یا داخل ZIP قرار داده نشده است.

### ۱۵۱۱ تا ۱۵۶۰ — انضباط ساعت و تازگی داده
- سیاست freshness با محدوده‌های اعتبارسنجی‌شده برای سن داده و skew آینده.
- داده قدیمی، timestamp آینده خارج از تلورانس و timestamp نامعتبر نتیجه WAIT می‌دهند.
- هیچ timestamp یا داده‌ای به‌صورت خودکار اصلاح نمی‌شود.

### ۱۵۶۱ تا ۱۶۱۰ — Circuit Breaker و هم‌زمانی
- ماشین حالت CLOSED/OPEN/HALF_OPEN و اجازه تنها یک probe نیمه‌باز.
- قفل thread-safe برای ثبت شکست، موفقیت و probe.
- شکست probe دوباره مدار را باز می‌کند؛ موفقیت مدار را reset می‌کند.

### ۱۶۱۱ تا ۱۶۶۰ — Adapterهای fixture و قرارداد schema
- نرمال‌سازی fixtureهای Tiingo و DXY به ساختار مشترک Bid/Ask/timestamp.
- اخبار فقط metadata هستند و صریحاً quote_eligible=false می‌مانند.
- ورودی نامعتبر، crossed market و مقادیر boolean رد می‌شوند.
- این adapterها اثبات سازگاری با API زنده یا مستندات جاری Provider نیستند.

### ۱۶۶۱ تا ۱۷۱۰ — دروازه شواهد Staging
- چک‌لیست fail-closed برای بازبینی میزبان، TLS، secret manager، احراز هویت، feed مستقل و تأیید اپراتور.
- فقط شناسه شواهد پذیرفته می‌شود؛ مقادیر secret وارد این چک‌لیست نمی‌شوند.
- حتی PASS این چک‌لیست، deployment را مجاز نمی‌کند؛ خروجی deployment_allowed=false باقی می‌ماند.

### ۱۷۱۱ تا ۱۷۶۰ — Metrics امن و Readiness
- شمارنده‌های allowlist‌شده و thread-safe بدون ثبت URL، payload، header یا secret.
- readiness سخت‌گیرانه: تمام شش کنترل باید دقیقاً boolean true باشند.
- readiness صرفاً گزارش است و مسیر سفارش یا انتشار را فعال نمی‌کند.

## نتایج آزمون
- آزمون‌های نسخه ورودی: ۸۸۸ passed و ۶ subtests passed.
- آزمون‌های جدید این بسته: ۳۰ passed.
- کل آزمون‌ها پس از تغییر: **۹۱۸ passed و ۶ subtests passed**.
- `python -m compileall -q .`: موفق.
- `node --check app/static/sw.js`: موفق، در صورت وجود فایل.
- `node --check app/static/app.js`: موفق، در صورت وجود فایل.
- درخواست شبکه زنده: صفر.

## محدودیت‌ها
- امضای HMAC تنها وقتی اصالت را ثابت می‌کند که کلید از منبع امن و مورد اعتماد تزریق شده باشد؛ این بسته secret manager واقعی ندارد.
- nonce ledger درون‌حافظه‌ای است و برای چند replica یا restart، persistence/distributed coordination لازم دارد.
- adapterها صرفاً fixture contract هستند؛ API زنده، auth واقعی، TLS، certificate pinning و rate-limit واقعی Provider آزمایش نشده‌اند.
- Staging واقعی، داده مستقل تأییدشده، APK بومی، Push واقعی و آزمایش دستگاه Android انجام نشده‌اند.

## خط قرمزها
`execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

# گزارش مراحل ۲۹۱ تا ۳۰۰ — پایداری و بازیابی کنترل‌شده

## مبنای کار
ZIP مراحل ۲۸۱ تا ۲۹۰ استخراج شد؛ نقشه‌راه و گزارش عملیاتی مطالعه شد. اجرای پایه پیش از تغییر: ۵۵۵ آزمون موفق و ۶ subtests موفق.

## تغییرات
فایل `app/operational_recovery.py` افزوده شد:
- `RecoveryConfig`: تنظیمات معتبر برای تأخیر پایه/حداکثر، ضریب backoff، سقف restart و دوره اتصال پایدار.
- `BoundedRecoveryPolicy`: retry محدود با backoff نمایی، عدم retry برای خطای غیرقابل‌تکرار، توقف پس از اتمام بودجه و reset پس از پایداری کافی.
- `readiness_decision`: readiness fail-closed؛ هر اختلال DB یا storage یا قدیمی‌بودن داده بازار یا shutdown، readiness و اجازه صدور سیگنال را مسدود می‌کند.

آزمون جدید `tests/test_operational_recovery_steps291_300.py` شامل ۱۳ مورد آزمون/حالت پارامتری برای رشد و سقف backoff، بودجه restart، خطای غیرقابل‌تکرار، reset، readiness، shutdown و اعتبارسنجی ورودی‌ها اضافه شد.

## نتایج
- اجرای پایه پیش از تغییر: ۵۵۵ passed، ۶ subtests passed.
- اجرای نهایی کل pytest: **۵۶۸ passed، ۶ subtests passed**.
- `python -m compileall -q app tests scripts`: موفق (کد خروجی صفر).
- `node --check app/static/sw.js`: موفق.

## محدودیت‌های مهم
- این مرحله سیاست تصمیم‌گیری و دروازه readiness را پیاده‌سازی می‌کند؛ خودش فرایند سیستم‌عامل را restart نمی‌کند و جایگزین systemd/Docker/orchestrator نیست.
- restart واقعی روی سرور staging، قطع/وصل شبکه واقعی، خرابی میزبان/دیسک، آزمون بار و بازیابی پس از راه‌اندازی مجدد در این محیط انجام نشده است.
- endpointهای readiness موجودند، اما اتصال `readiness_decision` به provider زنده باید در پذیرش staging و با داده معتبر بررسی شود.
- هیچ کلید provider یا اعتبارنامه واقعی در ZIP قرار داده نشده است.

## ایمنی محصول
محصول همچنان ابزار تحلیل/هشدار درخواستی است، نه ربات معامله‌گر. `deployment_allowed=false`، `execution_enabled=false` و `orders_sent=0` حفظ می‌شوند. داده ناقص/کهنه/نامعتبر باید WAIT باشد. هیچ سفارش بروکری ارسال نمی‌شود.

## گام بعدی
مراحل ۳۰۱ تا ۳۱۰: آماده‌سازی و اعتبارسنجی منبع قیمت زنده و قرارداد داده؛ فقط با secret manager و بدون قراردادن کلیدها در چت یا ZIP. پذیرش واقعی staging و آزمون‌های restart/شبکه همچنان دروازه‌ای جداگانه و الزامی‌اند.

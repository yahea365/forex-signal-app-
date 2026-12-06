# گزارش مراحل ۱۰۰۴۷ تا ۱۰۰۴۹ — سخت‌سازی سرور ابری

## تغییرات
- limiter sliding-window با lock thread-safe و سقف ۴۰۹۶ کلید.
- محدودسازی مستقل برای سه عملیات POST پرهزینه با پاسخ HTTP 429 و Retry-After.
- عدم اتکا به X-Forwarded-For خام؛ کلید peer از ASGI request client گرفته می‌شود.
- آزمون‌های حد، expiry، جداسازی کلیدها، memory cap و policy validation.

## اعتبارسنجی انجام‌شده
- کل آزمون‌ها: **۱۱۰۸ passed، ۶ subtests passed**.
- compileall و بررسی syntax ماژول limiter و API انجام شد.
- فایل ZIP پس از ساخت با `unzip -t` بررسی می‌شود.

## موارد انجام‌نشده
- هیچ VM یا حساب ابری به محیط متصل نیست.
- Docker Compose، DNS، TLS عمومی، پایش بیرونی و restore روی میزبان واقعی اجرا نشده‌اند.
- این بسته مجوز انتشار یا فعال‌سازی معامله ایجاد نمی‌کند.

## تصمیم معماری
Limiter فعلی process-local است. چون استقرار هدف فعلاً تک‌نمونه‌ای است، برای این مرحله کافی است؛ در صورت نیاز به چند replica، باید rate-limit به storage مشترک اتمیک منتقل و آزمون race/concurrency توزیع‌شده انجام شود.

`execution_enabled=false` · `deployment_allowed=false` · `orders_sent=0`

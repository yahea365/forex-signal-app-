# گزارش مراحل ۱۰۰۳۱ تا ۱۰۰۴۰ — آماده‌سازی سرور ابری

تاریخ: ۶ دسامبر ۲۰۲۶

## خروجی پیاده‌سازی

۱. Compose production برای دو سرویس `fx-app` و `caddy` ساخته شد.  
۲. برنامه فقط روی شبکه خصوصی و پورت داخلی 8765 قرار دارد؛ فقط Caddy پورت‌های 80/443 را منتشر می‌کند.  
۳. volumeهای مستقل برای SQLite، backup و داده/پیکربندی Caddy تعریف شدند.  
۴. hardening کانتینر شامل کاربر غیرریشه موجود، read-only root filesystem، حذف capabilityها، no-new-privileges، tmpfs محدود، init، healthcheck و log rotation شد.  
۵. Caddyfile برای TLS خودکار، reverse proxy و security headers اضافه شد.  
۶. bootstrap امن `.env` با دامنه و نام مدیر، secret تصادفی، رمز تصادفی و مجوز فایل 600 ساخته شد؛ از overwrite جلوگیری می‌کند و هیچ secret در ZIP قرار نمی‌گیرد.  
۷. cloud preflight با گزارش بدون secret برای Docker، Compose، دامنه، HTTPS، auth، allowlist، proxy و provider key presence افزوده شد.  
۸. ابزار backup آنلاین SQLite و verify integrity اضافه شد.  
۹. runbook فارسی مالک سرور و مستند معماری/محدودیت‌ها اضافه شد.  
۱۰. پنج آزمون اختصاصی topology، bootstrap، validation، عدم افشای secret و backup round-trip اضافه شد.

## نتایج آزمون

- آزمون کامل پروژه: **۱۰۹۲ passed، ۶ subtests passed**.
- آزمون جدید Cloud: **۵ passed**.
- Python compileall: PASS.
- Parse فایل YAML Compose: PASS.
- Android Manifest XML parse: PASS.
- اجرای `scripts/cloud_preflight.py`: خروجی صحیح `BLOCKED`، بدون افشای مقدار secret.

## چه چیزی هنوز کامل نشده است؟

این محیط Docker CLI/Compose ندارد و هیچ دامنه، IP سرور، حساب ارائه‌دهنده Cloud یا دسترسی DNS/Firewall در اختیار نیست. بنابراین Docker image ساخته/اجرا نشده، Compose runtime اعتبارسنجی نشده، DNS و TLS عمومی صادر نشده، backup روی دیسک ابری تمرین نشده و staging acceptance بیرونی اجرا نشده است. در این شرایط ادعای «سرور ابری آنلاین و کامل» نادرست خواهد بود.

## محدودیت معماری فعلی

- استقرار تک‌نمونه‌ای است؛ چند replica ممنوع است چون snapshot/scan state در حافظه و نشست‌ها در SQLite محلی هستند.
- snapshot و وضعیت فعال اسکن پس از restart از حافظه پاک می‌شوند؛ session database روی volume پایدار است.
- backup volume محلی روی همان میزبان است و باید به مقصد خارج از میزبان کپی شود.
- Provider keys فقط در secret manager میزبان مجازند؛ خالی بودن کلیدها یعنی داده زنده آماده نیست.
- این بسته backend را deploy نمی‌کند و اکانت ابری نمی‌سازد.

## خط قرمزها

`deployment_allowed=false`، `execution_enabled=false`، `orders_sent=0`. در نبود feed معتبر، نتیجه WAIT است. هیچ قابلیت ارسال سفارش اضافه نشده است.

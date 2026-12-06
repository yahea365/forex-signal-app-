# گزارش مراحل ۴۲۱۱ تا ۵۵۱۰ — سخت‌سازی API origin و سیاست CSP

## نسخه ورودی و خط مبنا
نسخه ورودی: `forex_project_hardening_3511-4210_2026-12-06.zip`.
پیش از تغییر، کل مجموعه آزمون اجرا شد: **۱۰۳۰ passed و ۶ subtests passed**.

## دو مانع واقعی شناسایی‌شده
۱. هدر CSP پاسخ‌های سرور `connect-src 'self'` داشت. در حالتی که یک کلاینت وب با `apiBaseUrl` به API origin مجاز دیگری وصل شود، CSP می‌توانست درخواست را پیش از رسیدن به API مسدود کند.
۲. `deployment_preflight` فقط originهای HTTPS را قبول می‌کرد، در حالی که Capacitor از origin محلی `capacitor://localhost` استفاده می‌کند. در نتیجه پیکربندی درست WebView بومی می‌توانست به‌اشتباه نامعتبر گزارش شود.

## تغییرات واقعی
### `app/api_server.py`
- تابع `_csp_connect_sources` اضافه شد.
- فقط originهای bare HTTPS از `FX_ALLOWED_ORIGINS` به‌عنوان CSP source پذیرفته می‌شوند.
- ورودی‌های دارای userinfo، path، query، fragment، scheme غیر HTTPS یا port نامعتبر نادیده گرفته می‌شوند.
- CSP همچنان `object-src 'none'`، `base-uri 'self'` و `frame-ancestors 'none'` را حفظ می‌کند.
- `connect-src` از `'self'` به‌علاوه originهای HTTPS معتبر ساخته می‌شود.

### `app/deployment_readiness.py`
- origin دقیق `capacitor://localhost` به‌عنوان origin معتبر WebView بومی پذیرفته می‌شود.
- originهای وب همچنان باید bare HTTPS باشند.
- path، userinfo، query، fragment و پورت نامعتبر رد می‌شوند.

## آزمون‌ها
- خط مبنا: ۱۰۳۰ passed و ۶ subtests passed.
- آزمون‌های جدید: ۹ passed.
- نتیجه نهایی: **۱۰۳۹ passed و ۶ subtests passed**.
- `python -m compileall -q .`: موفق.
- `node --check app/static/sw.js`: موفق.
- `node --check app/static/api-base.js`: موفق.
- بررسی syntax تمام scriptهای inline صفحه: موفق.

## نکته معماری و محدودیت
افزودن origin مجاز به CSP پاسخ‌های سرور، CSP سند HTML بسته‌بندی‌شده در اپ Native را به‌صورت خودکار تغییر نمی‌دهد. سیاست WebView و تنظیمات build بومی باید هنگام ایجاد پروژه Capacitor جداگانه ممیزی شوند. همچنین origin نهایی و دامنه HTTPS backend هنوز تعیین نشده‌اند.

## وضعیت نصب
Android SDK و Gradle در نسخه ورودی موجود نبودند؛ این بسته آن‌ها را نصب نکرده است. Capacitor فعال، پروژه Native، APK، نصب واقعی و Push واقعی هنوز تأیید نشده‌اند. دروازه انتشار باید WAIT بماند.

## گام بعد
۱. تعیین دامنه HTTPS واقعی backend و origin دقیق Capacitor.
۲. تنظیم کمینه `FX_ALLOWED_HOSTS` و `FX_ALLOWED_ORIGINS`.
۳. فراهم‌کردن Android SDK و Gradle در محیط build.
۴. افزودن Capacitor با نسخه pin شده و ایجاد پروژه Native.
۵. آزمون CSP/WebView/CORS روی دستگاه و ساخت Debug APK.
۶. نصب و آزمون ورود، دریافت داده، قطع و وصل شبکه و اعلان‌ها.

## خط قرمزها
`execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.
هیچ معامله خودکار یا credential بروکر به اپ اضافه نشده است.

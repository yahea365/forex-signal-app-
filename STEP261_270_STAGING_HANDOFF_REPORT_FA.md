# گزارش مراحل ۲۶۱ تا ۲۷۰ — آماده‌سازی پذیرش staging واقعی

## کار انجام‌شده
1. اسکریپت `scripts/staging_acceptance.py` اضافه شد تا جریان HTTPS واقعی را با TLS certificate verification، بدون دنبال‌کردن redirect، آزمایش کند.
2. اسکریپت ردشدن API خصوصی بدون ورود را بررسی می‌کند.
3. ورود مدیر، دریافت Bearer، تطبیق هویت، خواندن وضعیت providerها و گزارش release readiness بررسی می‌شود.
4. خروج سمت سرور و ردشدن فوری توکن باطل‌شده بررسی می‌شود.
5. خروجی اسکریپت هیچ رمز، توکن یا بدنه خام پاسخ را چاپ نمی‌کند؛ فقط PASS/FAIL، وضعیت کلی providerها و شناسه موانع انتشار را گزارش می‌دهد.
6. اسکریپت در حالت HTTPS اجباری است و redirect را نمی‌پذیرد.
7. تست‌های شبیه‌سازی‌شده برای مسیر موفق امنیتی و وضعیت release مسدود اضافه شدند؛ این تست‌ها اتصال واقعی staging را اثبات نمی‌کنند.
8. راهنمای staging با فرمان اجرا و نام دقیق متغیرهای محیطی providerها تکمیل شد.

## نتیجه آزمون
نتیجه آزمون کل suite پس از این مرحله در `STEP261_270_TEST_RESULTS.txt` ثبت شده است.

## محدودیت قطعی
در محیط ساخت، هیچ‌یک از متغیرهای زیر موجود نیستند: `FX_DEPLOYMENT_MODE`، `FX_PUBLIC_BASE_URL`، `FX_ALLOWED_HOSTS`، `FX_ALLOWED_ORIGINS`، `FX_TRUST_PROXY_TLS`، `FX_AUTH_SECRET`، `FX_ADMIN_USERNAME`، `FX_ADMIN_PASSWORD`، `TIINGO_API_TOKEN`، `REALMARKETAPI_KEY` و `FC_API_KEY`. بنابراین استقرار staging واقعی و اتصال زنده providerها در این مرحله اجرا نشدند. هیچ secret از کاربر در چت درخواست نشده است.

Docker CLI، دامنه staging و دستگاه Android در محیط ساخت در دسترس نیستند؛ build کانتینر، DNS/TLS عمومی، آزمون گوشی و APK نیز انجام نشده‌اند.

## ایمنی محصول
`deployment_allowed=false`، `execution_enabled=false` و `orders_sent=0` حفظ شده‌اند. داده ناقص/کهنه همچنان باید WAIT تولید کند. این مرحله هیچ سفارش معاملاتی اضافه نمی‌کند و هیچ ادعایی درباره سودآوری ندارد.

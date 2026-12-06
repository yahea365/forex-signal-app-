# گزارش مراحل ۳۵۱۱ تا ۴۲۱۰ — آماده‌سازی مبدأ API برای Android

## خط مبنا
- ورودی: `forex_project_hardening_3011-3510_2026-12-06.zip`.
- آزمون پایه اجراشده پیش از تغییر: ۱۰۲۱ passed و ۶ subtests passed.
- مانع مستند نسخه قبل: رابط کاربری فقط از مسیرهای نسبی `/api/...` استفاده می‌کرد؛ در WebView بومی با origin محلی، مقصد API قابل تنظیم نبود.

## تغییرات واقعی این بسته
- `app/static/runtime-config.js`: تنظیم عمومی و خالی `apiBaseUrl`؛ فقط تنظیمات عمومی مجاز است و هیچ credential نباید در آن قرار گیرد.
- `app/static/api-base.js`: resolver مستقل برای URLهای API؛ PWA می‌تواند از same-origin استفاده کند، ولی origin بومی `capacitor://` بدون HTTPS صریح fail-closed می‌شود.
- `app/static/index.html`: بارگذاری runtime config و resolver پیش از کد برنامه و ارسال تمام درخواست‌های API از مسیر resolver.
- `test_mobile_api_base_steps3511_4210.py`: آزمون‌های Node و FastAPI برای origin، HTTPS، مسیرهای مجاز، query string و تحویل asset.

## محدودیت‌های امنیتی و عملیاتی
- `apiBaseUrl` هنوز خالی است؛ مقصد واقعی staging/production از مالک سرویس دریافت نشده است.
- CORS و `FX_ALLOWED_ORIGINS` سمت سرور باید با origin واقعی Capacitor و دامنه HTTPS سرویس هماهنگ شوند؛ تا آن زمان ارتباط Native تأییدشده نیست.
- هیچ کلید API، رمز عبور یا credential بروکر در فایل runtime قرار داده نشده است.
- Android SDK و Gradle در محیط موجود نیستند؛ Capacitor dependency/config فعال و پروژه Native ساخته نشده؛ APK و نصب دستگاه نداریم.
- Push واقعی و اتصال زنده Providerها در این بسته آزمایش نشده‌اند.

## سازمان‌دهی شماره‌ها
۷۰۰ شماره (۳۵۱۱ تا ۴۲۱۰) به ۱۴ محور کاری ۵۰تایی تقسیم شده‌اند؛ این به معنی ۷۰۰ قابلیت مستقل یا ۷۰۰ آزمون مستقل نیست. تغییرات قابل‌اجرا و آزمون‌های واقعی در فایل‌های بالا مشخص شده‌اند.

## خط قرمزها
`execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.
هیچ معامله خودکار، ارسال سفارش یا ذخیره credential در اپ موبایل مجاز نیست.

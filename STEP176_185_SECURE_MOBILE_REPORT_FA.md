# گزارش مراحل ۱۷۶ تا ۱۸۵ — آماده‌سازی امن تحویل موبایل

## خروجی‌های پیاده‌سازی‌شده

۱۷۶. ماژول `app/auth_security.py`: توکن Bearer با HMAC-SHA256، زمان انقضای ۳۰ دقیقه، شناسه نشست تصادفی، بررسی امضا و زمان؛ اعتبارنامه مدیر فقط از environment خوانده می‌شود.
۱۷۷. endpoint ورود `POST /api/auth/login` و هویت `GET /api/auth/me`؛ ثبت‌نام عمومی و reset عمومی وجود ندارد.
۱۷۸. middleware production: endpointهای خصوصی به Bearer نیاز دارند؛ local mode همچنان loopback-only است.
۱۷۹. محدودسازی ورود: حداکثر ۸ تلاش در ۵ دقیقه برای peer؛ سقف درخواست login برابر ۸ KiB.
۱۸۰. کنترل Host و Origin با allowlist و CORS محدود؛ HTTPS الزامی است. X-Forwarded-Proto فقط با `FX_TRUST_PROXY_TLS=true` و reverse proxy خصوصی قابل اعتماد پذیرفته می‌شود.
۱۸۱. هدرهای امنیتی پایه، `no-store` برای API و عدم cache پاسخ‌های خصوصی.
۱۸۲. فرم ورود در PWA و نگهداری access token در sessionStorage؛ توکن ۳۰ دقیقه اعتبار دارد.
۱۸۳. قرارداد API موبایل، سیاست auth و endpointهای ورود به‌روزرسانی شد.
۱۸۴. Dockerfile با کاربر غیرریشه، healthcheck و مسیر volume؛ نمونه Caddy برای TLS/reverse proxy.
۱۸۵. راهنمای staging و آزمون پذیرش، شامل DNS/TLS/firewall/volume/device.

## مرزهای مهم

- استقرار واقعی staging انجام نشده؛ مالک پروژه باید دامنه، DNS، سرور، TLS، firewall و secret manager را provision کند.
- `deployment_allowed` عمداً false می‌ماند حتی اگر preflight تنظیمات را کامل ببیند؛ تأیید بیرونی لازم است.
- توکن‌ها stateless هستند؛ ابطال فوری و چند replica نیازمند session store مشترک است.
- این روش احراز هویت برای یک مدیر/اپراتور است، نه سیستم چندکاربره کامل یا OIDC.
- هیچ provider key در کلاینت قرار نگرفته؛ provider زنده هنوز تأیید نشده.
- APK بومی، FCM/Push پس‌زمینه و تست گوشی هنوز انجام نشده‌اند.
- `execution_enabled=false` و `orders_sent=0` بدون تغییر باقی می‌مانند.

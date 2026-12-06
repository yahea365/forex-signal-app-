# گزارش مراحل ۱۰۰۱۹ و ۱۰۰۲۰ — آماده‌سازی بدون سرور

## تصمیم مرحله ۱۰۰۱۹: شناسه آزمایشی Android
شناسه موقت `app.forex.signal.analyst` انتخاب و در نمونه پیکربندی Capacitor ثبت شد. این شناسه فقط برای build آزمایشی است و پیش از انتشار عمومی باید توسط مالک تأیید شود. هیچ نام دامنه یا مالکیت سازمانی فرض نشده است.

## تصمیم مرحله ۱۰۰۲۰: حالت Offline Shell
چون کاربر Backend/سرور شخصی ندارد، به‌جای قرار دادن URL جعلی، حالت آفلاین صریح اضافه شد:
- `FX_NATIVE_OFFLINE_SHELL=true`
- `apiBaseUrl` خالی می‌ماند.
- `offlineMode=true` و `backendStatus=not_configured` ثبت می‌شود.
- UI هشدار می‌دهد که سرور وجود ندارد.
- دکمه شروع تحلیل زنده غیرفعال می‌شود.
- API resolver هر درخواست را با پیام روشن رد می‌کند.
- ممیزی Bundle حالت آفلاین را فقط در صورت خالی بودن API origin می‌پذیرد.

## Bundle تولیدشده
مسیر: `build/native/www/`
پیکربندی: `build/native/capacitor.config.json`
شناسه: `app.forex.signal.analyst` (موقت)
ممیزی: موفق؛ ۸ فایل با manifest هش SHA-256.

## آزمون‌ها
`1075 passed, 6 subtests passed`.

## آنچه هنوز انجام نشده
این خروجی APK نیست. ساخت APK هنوز به Android SDK، platform-tools/ADB، Android Platform و Build Tools، Gradle، بسته‌های Capacitor نصب‌شده و پروژه Native نیاز دارد. برای فعال شدن تحلیل واقعی همچنین Backend پایدار با HTTPS و تنظیم امن Providerها لازم است.

## خط قرمز محصول
این نرم‌افزار فقط تحلیل و هشدار ارائه می‌دهد؛ هیچ سفارش معاملاتی ارسال نمی‌کند.
`execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

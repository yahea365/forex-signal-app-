# گزارش چهار مرحله اصلی ۱۰۰۲۱ تا ۱۰۰۲۴ — تحویل آفلاین اندروید

## خلاصه
در این نوبت، مسیر آماده‌سازی نسخه آفلاین Native اصلاح شد تا حتی در نبود Capacitor و Android SDK نیز Web Bundle قابل تولید و ممیزی باشد؛ اما ساخت APK همچنان fail-closed باقی می‌ماند.

## تغییرات

### ۱. ترتیب درست آماده‌سازی Native
` scripts/prepare_android_native_project.py ` اکنون ابتدا تنظیمات و Web Bundle را تولید و ممیزی می‌کند. سپس وجود Capacitor محلی را بررسی می‌کند. نتیجه واقعی: Bundle ساخته شد، ممیزی ۸ فایل موفق بود، اما ساخت Native به‌دلیل نبود Capacitor متوقف شد.

### ۲. پشتیبانی Build Orchestrator از Offline Shell
` scripts/run_android_debug_build.py ` در حالت `FX_NATIVE_OFFLINE_SHELL=true` دیگر URL جعلی Backend مطالبه نمی‌کند. همچنان شناسه برنامه و `capacitor://localhost` لازم است و اگر API URL ناخواسته تنظیم شود، اجرا متوقف می‌شود. نتیجه واقعی: Bundle ساخته و ممیزی شد؛ سپس به‌دلیل نبود Capacitor CLI با BLOCKED متوقف شد.

### ۳. رفتار WebView بومی
در `app/static/index.html`، پروتکل‌های `capacitor:` و `ionic:` به‌عنوان Native Shell شناسایی می‌شوند. در این حالت کنترل‌های نصب PWA پنهان و ثبت Service Worker مرورگر رد می‌شود. اعلان مرورگر نیز غیرفعال و وضعیت اعلان بومیِ هنوز پیکربندی‌نشده روشن اعلام می‌شود.

### ۴. آزمون رگرسیون
چهار آزمون جدید در `tests/test_android_offline_delivery_steps10021_10024.py` اضافه شد. یک آزمون قبلی نیز برای تأمین fixture وب به‌روزرسانی شد.

## نتیجه آزمون
- خط مبنا: ۱۰۷۵ passed و ۶ subtests passed.
- نتیجه جدید: **۱۰۷۹ passed و ۶ subtests passed**.
- `compileall` و بررسی syntax جاوااسکریپت اجرا و موفق شدند.
- ممیزی Web Bundle: ۸ فایل، بدون خطا.

## آنچه هنوز انجام نشده
- Capacitor نصب نشده و پروژه Native ساخته نشده است.
- Android SDK/ADB/Platform/Build Tools/Gradle در محیط موجود نیستند.
- APK ساخته یا ممیزی نشده و روی گوشی واقعی نصب نشده است.
- سرور Backend وجود ندارد؛ بنابراین تحلیل زنده و اتصال واقعی Providerها فعال نیست.
- اعلان بومی و Push/FCM پیاده‌سازی یا آزمایش نشده‌اند.

## گام‌های اصلی بعدی
۱. فراهم‌کردن Capacitor و ایجاد پروژه Native.
۲. فراهم‌کردن Android SDK و Gradle.
۳. ساخت و ممیزی APK آفلاین آزمایشی.
۴. نصب و اجرای واقعی روی گوشی.
۵. در مسیر جداگانه، راه‌اندازی Backend ابری HTTPS و سپس اتصال Providerها.
۶. پیاده‌سازی اعلان بومی/Push پس از فراهم‌شدن Backend و FCM.

## خط قرمز محصول
`execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.
نرم‌افزار فقط تحلیل و هشدار می‌دهد؛ معامله خودکار انجام نمی‌دهد.

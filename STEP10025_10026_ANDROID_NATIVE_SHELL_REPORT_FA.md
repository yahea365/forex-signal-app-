# گزارش مراحل اصلی ۱۰۰۲۵ و ۱۰۰۲۶ — پوسته Native و اعلان محلی

## ورودی و خط مبنا
- ورودی: نسخه مرجع `forex_project_android_offline_milestones_10021-10024_2026-12-06.zip`.
- آزمون کامل پیش از تغییر: **۱۰۷۹ passed و ۶ subtests passed**.
- محیط: Java 21 و Node 22 موجود؛ Gradle و Android SDK نصب نیستند؛ دسترسی npm registry نیز در این محیط با خطای DNS برقرار نشد. هیچ نصب‌کننده یا دانلود وابستگی اجرا نشد.

## هدف اصلی اول — پوسته Native مستقل Android WebView
- پروژه Gradle مستقل در `android-offline-shell/` اضافه شد.
- `MainActivity.java` صفحه بسته‌بندی‌شده را از `file:///android_asset/www/index.html` باز می‌کند.
- Bundle هشت‌فایلی از وب‌اپ ساخته و به assets اندروید کپی شد.
- مسیرهای `/static/...` و manifest در نسخه محلی به مسیرهای نسبی تبدیل شدند.
- WebView فقط navigation به assetهای محلی مجاز را می‌پذیرد؛ مسیرهای traversal پس از decode رد می‌شوند.
- file access از فایل‌های دیگر، universal file access، content access، پنجره‌های متعدد و Mixed Content غیرفعال‌اند.
- مجوز INTERNET عمداً در Manifest وجود ندارد؛ این پوسته پیش‌نمایش آفلاین است و هیچ تحلیل زنده‌ای ادعا نمی‌کند.
- شناسه `app.forex.signal.analyst` همچنان موقت است؛ build type آزمایشی پسوند `.debug` دارد.

## هدف اصلی دوم — پل اعلان محلی بومی
- کانال اعلان Android ساخته شد.
- مجوز `POST_NOTIFICATIONS` در Android 13+ فقط با اقدام کاربر درخواست می‌شود.
- پل محدود JavaScript با متدهای بررسی مجوز، درخواست مجوز و ارسال اعلان محلی اضافه شد.
- متن اعلان پاک‌سازی و محدود به طول مشخص است.
- دکمه «آزمایش اعلان بومی گوشی» فقط در پوسته Native نمایش داده می‌شود.
- این اعلان محلی آزمایشی است؛ FCM/Push، اعلان سیگنال و اجرای پس‌زمینه هنوز پیاده‌سازی نشده‌اند.

## ابزار ساخت و ممیزی
- `scripts/build_android_offline_shell.py` Bundle را تولید و ممیزی می‌کند، پیش‌نیازها را می‌سنجد و فقط در صورت آماده‌بودن کامل محیط `gradle --offline assembleDebug` را اجرا می‌کند.
- `scripts/audit_android_apk.py` اکنون مسیر assets مورد استفاده در این پوسته (`assets/www/index.html`) را نیز می‌پذیرد؛ مسیر Capacitor قبلی (`assets/public/index.html`) حفظ شده است.
- فرمان‌ها: `npm run android:offline-preflight` و `npm run android:offline-shell`.

## آزمون‌ها
- شش آزمون جدید افزوده شد؛ یک آزمون رگرسیون قبلی نیز با تشخیص Native از `file:` به‌روز شد.
- نتیجه کل: **۱۰۸۵ passed و ۶ subtests passed**.
- Python compileall موفق.
- پیش‌فهرست واقعی در `ANDROID_OFFLINE_SHELL_PREFLIGHT_2026-12-06.json` ثبت شد: Bundle موفق؛ Gradle 8.9+، SDK، Platform 35 و Build Tools مسدودکننده‌اند.
- XML Manifest و منابع Android با XML parser معتبر بودند.
- JavaScript inline با `node --check` معتبر بود.
- Bundle هشت‌فایلی تولید و ممیزی شد.

## نتیجه واقعی ساخت
- اجرای `scripts/build_android_offline_shell.py --preflight-only` Bundle را با موفقیت ساخت و ممیزی کرد.
- Preflight ساخت: `BLOCKED` به علت نبود Gradle 8.9+، Android SDK، Platform 35 و Build Tools.
- APK ساخته نشده؛ Java Android compile نشده؛ نصب روی گوشی واقعی انجام نشده؛ اعلان روی دستگاه آزمایش نشده است.
- هیچ نصب‌کننده شبکه‌ای یا وابستگی آنلاین اجرا نشده است.

## گام‌های بعد
۱. فراهم‌کردن Android SDK Platform 35 و Build Tools شامل aapt/aapt2/zipalign/apksigner.
۲. فراهم‌کردن Gradle 8.9+ و cache محلی Android Gradle Plugin 8.7.3.
۳. اجرای `npm run android:offline-preflight` و سپس `npm run android:offline-shell`.
۴. ممیزی APK، نصب روی گوشی و آزمایش مجوز و اعلان محلی.
۵. برای تحلیل زنده: راه‌اندازی Backend ابری HTTPS و Providerها؛ برای Push: تنظیم FCM و رضایت کاربر.

## خط قرمز محصول
`execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.
این محصول فقط تحلیل و هشدار ارائه می‌کند و هیچ معامله خودکاری انجام نمی‌دهد.

# پوسته آفلاین اندروید — راهنمای فارسی

این پروژه یک پوسته Android WebView مستقل برای اجرای پیش‌نمایش آفلاین رابط فعلی است. به سرور نیاز ندارد، اما به همین دلیل قیمت زنده، تحلیل زنده، ورود کاربر و سیگنال معتبر ارائه نمی‌کند.

## آماده‌سازی Bundle

از ریشه پروژه اجرا کنید:

```bash
npm run android:offline-shell
```

این دستور فایل‌های وب را به `android-offline-shell/app/src/main/assets/www/` کپی می‌کند، مسیرهای asset را برای اجرای محلی اصلاح می‌کند و runtime config را با `offlineMode=true` تولید می‌کند. هیچ کلید API یا URL سروری در برنامه قرار نمی‌گیرد.

## پیش‌نیاز ساخت APK

- JDK 17 یا جدیدتر
- Gradle 8.9 یا جدیدتر
- Android SDK Platform 35
- Android Build Tools و Platform Tools
- cache محلی Android Gradle Plugin نسخه 8.7.3

وضعیت را بررسی کنید:

```bash
npm run android:offline-preflight
```

اگر preflight موفق بود، از پوشه `android-offline-shell` اجرا کنید:

```bash
gradle --no-daemon --offline assembleDebug
```

## اعلان

دکمه «آزمایش اعلان بومی گوشی» مجوز اعلان را فقط پس از اقدام کاربر درخواست می‌کند و یک اعلان محلی آزمایشی می‌فرستد. این قابلیت Push نیست و به هیچ Provider یا سروری متصل نیست.

## امنیت و محدودیت

- پوسته مجوز INTERNET ندارد.
- WebView فقط assetهای داخل APK را باز می‌کند.
- Mixed Content و navigation خارجی مسدودند.
- شناسه `app.forex.signal.analyst` موقت است.
- APK هنوز در محیط توسعه ساخته یا روی گوشی واقعی آزمایش نشده است.

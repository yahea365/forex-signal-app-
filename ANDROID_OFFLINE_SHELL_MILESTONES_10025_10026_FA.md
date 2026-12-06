# دو هدف اصلی جدید — مراحل ۱۰۰۲۵ و ۱۰۰۲۶

## هدف ۱ — ساخت پوسته Native آفلاین اندروید

یک پروژه مستقل Android WebView در `android-offline-shell/` اضافه شد. این مسیر جایگزین مخفی یا حذف مسیر Capacitor قبلی نیست؛ یک پوسته سبک و آفلاین برای پیش‌نمایش و نصب آزمایشی آینده است.

موارد پیاده‌سازی‌شده:
- پروژه Gradle اندروید با `applicationId` موقت `app.forex.signal.analyst`.
- `MainActivity` مبتنی بر WebView و بارگذاری فقط از `file:///android_asset/www/`.
- بسته‌بندی محلی HTML، JavaScript، آیکون‌ها و runtime config.
- تبدیل مسیرهای ریشه‌ای وب به مسیرهای نسبی برای اجرای asset از حافظه داخلی APK.
- غیرفعال‌بودن مجوز INTERNET در این پوسته؛ هیچ API یا Backend فرضی وجود ندارد.
- محدودکردن navigation به assetهای محلی، بستن دسترسی محتوایی و دسترسی فایل از فایل‌های دیگر، و ممنوعیت Mixed Content.
- حالت آفلاین تحلیل زنده و سیگنال را مسدود نگه می‌دارد.

ابزار: `scripts/build_android_offline_shell.py`

## هدف ۲ — پل اعلان محلی بومی اندروید

در `MainActivity.java` یک پل JavaScript محدود برای اعلان محلی اضافه شد:
- ساخت Notification Channel.
- بررسی مجوز `POST_NOTIFICATIONS` در Android 13 به بعد.
- درخواست مجوز فقط پس از لمس دکمه آزمایش توسط کاربر.
- ارسال اعلان آزمایشی محلی با متن پاک‌سازی‌شده و طول محدود.
- عدم ادعای Push/FCM یا اعلان سیگنال واقعی.

در رابط فارسی، دکمه «آزمایش اعلان بومی گوشی» فقط در پوسته Native و در صورت وجود پل اندروید نمایش داده می‌شود.

## آزمون‌ها و شواهد

- خط مبنا قبل از تغییر: `1079 passed, 6 subtests passed`.
- آزمون‌های جدید: ۵ آزمون خودکار برای ساخت asset، حالت آفلاین، مجوزها، پل اعلان و fail-closed preflight.
- اسکریپت ساخت، Web Bundle را ساخت و ممیزی ۸ فایل را گذراند.
- اجرای preflight در این محیط `BLOCKED` است: Gradle، Android SDK، Platform 35 و Build Tools نصب نیستند.
- APK ساخته نشده؛ نصب روی دستگاه انجام نشده؛ اعلان محلی روی گوشی واقعی آزمایش نشده است.
- نصب‌کننده شبکه‌ای یا دانلود خودکار اجرا نشده است.

## دستورهای بعدی

```bash
npm run android:offline-preflight
npm run android:offline-shell
```

پس از نصب دستی Android SDK Platform 35، Android Build Tools، Gradle 8.9 و آماده‌شدن cache افزونه Android Gradle Plugin 8.7.3، ساخت آفلاین:

```bash
cd android-offline-shell
gradle --no-daemon --offline assembleDebug
```

خروجی مورد انتظار در صورت موفقیت: `android-offline-shell/app/build/outputs/apk/debug/app-debug.apk`. اسکریپت پس از ساخت، ساختار APK و امضای Debug را نیز ممیزی می‌کند.

## محدودیت و ادامه

این APK در صورت ساخت، فقط پوسته پیش‌نمایش آفلاین و اعلان محلی آزمایشی است. برای تحلیل بازار زنده باید Backend ابری HTTPS و Providerهای واقعی راه‌اندازی شوند. برای Push واقعی نیز FCM و تنظیمات پروژه Firebase لازم است. شناسه برنامه فعلی موقت است و پیش از انتشار باید مالک آن را تأیید کند.

خط قرمزها: `execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.

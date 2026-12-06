# گزارش مراحل ۲۴۱ تا ۲۵۰ — نصب و به‌روزرسانی PWA

## هدف
آماده‌سازی بهتر پوسته PWA برای نصب روی گوشی و مدیریت شفاف نسخه‌های جدید، بدون ادعای APK بومی یا Push پس‌زمینه.

## تغییرات پیاده‌سازی‌شده

1. تولید آیکون‌های PNG واقعی ۱۹۲×۱۹۲ و ۵۱۲×۵۱۲ از هویت بصری موجود؛ آیکون SVG نیز حفظ شد.
2. تکمیل `manifest.webmanifest` با آیکون‌های raster متداول برای نصب PWA و حفظ مشخصات فارسی/RTL و حالت standalone.
3. افزودن `apple-touch-icon` برای دستگاه‌های Apple.
4. افزودن کنترل «نصب روی گوشی» که فقط پس از رویداد استاندارد `beforeinstallprompt` ظاهر می‌شود؛ انتخاب نصب همچنان در اختیار کاربر است.
5. افزودن پیام وضعیت نصب و پشتیبانی‌نشدن قابلیت‌های PWA در مرورگر.
6. تغییر Service Worker به cache نسخه `v3` و precache آیکون‌های جدید.
7. تغییر رفتار به‌روزرسانی: نسخه تازه در حالت کنترل‌شده منتظر می‌ماند و فقط پس از فشردن دکمه به‌روزرسانی توسط کاربر فعال می‌شود.
8. پس از فعال‌شدن Service Worker جدید، صفحه یک‌بار reload می‌شود تا رابط و پوسته با نسخه تازه هماهنگ شوند.
9. مسیرهای `/api/` همچنان از cache شدن مستثنا هستند؛ اطلاعات بازار و نشست‌ها در cache آفلاین قرار نمی‌گیرند.
10. قرارداد API به `1.6.0` ارتقا یافت و قابلیت‌های نصب/به‌روزرسانی PWA به‌صورت صادقانه مستند شدند؛ APK و Push پس‌زمینه همچنان false هستند.

## آزمون‌ها

- آزمون وجود آیکون‌های PNG و ابعاد دقیق آن‌ها.
- آزمون ارائه هر دو آیکون از مسیرهای واقعی FastAPI.
- آزمون manifest، کنترل نصب، چرخه به‌روزرسانی Service Worker و عدم cache کردن API.
- آزمون قرارداد نسخه‌دار و حفظ وضعیت `native_apk_built=false` و `background_push_available=false`.
- کل مجموعه: **۵۳۷ passed و ۶ subtests passed**.
- `python -m compileall -q app tests`: موفق.
- `node --check` برای JavaScript درون PWA: موفق.
- `node --check` برای Service Worker: موفق.

## محدودیت‌های باقی‌مانده

- رویداد نصب و رفتار update هنوز روی مرورگر واقعی Android/iOS و HTTPS staging آزمایش نشده است.
- مرورگر Chromium در محیط ساخت قبلاً با `ERR_BLOCKED_BY_ADMINISTRATOR` مسدود شده بود؛ بنابراین آزمون DOM واقعی در این مرحله ادعا نمی‌شود.
- APK بومی، FCM/Push پس‌زمینه، feed زنده، staging عمومی و آزمون گوشی واقعی هنوز انجام نشده‌اند.
- داده ناقص/کهنه همچنان باید WAIT تولید کند؛ `execution_enabled=false` و `orders_sent=0` باقی می‌مانند.

## فایل‌های اصلی

- `app/static/index.html`
- `app/static/manifest.webmanifest`
- `app/static/sw.js`
- `app/static/icon-192.png`
- `app/static/icon-512.png`
- `app/product_contract.py`
- `tests/test_pwa_install_update_steps241_250.py`

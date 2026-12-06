# گزارش مراحل ۱۰۰۲۷ تا ۱۰۰۳۰ — ممیزی امنیت پوسته بومی Android
تاریخ: ۶ دسامبر ۲۰۲۶

## هدف
افزودن یک ممیزی ایستای مستقل و fail-closed برای پوسته WebView آفلاین Android و اتصال آن به پیش‌نیاز ساخت؛ بدون ادعای build یا نصب واقعی.

## تغییرات
- اسکریپت `scripts/audit_android_offline_shell.py` اضافه شد.
- ۱۶ کنترل ایستا برای Manifest، مجوزها، cleartext، backup، Activity صادرشده، محدودیت navigation، path traversal، دسترسی فایل WebView، Mixed Content، پنجره‌های جدید، مجوز اعلان و عدم وجود اسکریپت/iframe راه‌دور اضافه شد.
- خروجی ممیزی شامل PASS/FAIL، شمارش کنترل‌ها و SHA-256 فایل‌های Manifest، Java و HTML است.
- preflight ساخت اکنون ممیزی امنیتی را نیز الزام می‌کند؛ شکست ممیزی باید ساخت را متوقف کند.
- دستور `npm run android:offline-security-audit` اضافه شد.
- دو آزمون جدید: عبور ممیزی کامل و اثبات fail شدن در صورت اضافه‌شدن مجوز INTERNET.

## نتایج واقعی
- ممیزی پوسته: **۱۶ از ۱۶ PASS**.
- آزمون کامل پروژه: **۱۰۸۷ passed و ۶ subtests passed**.
- `python -m compileall -q .`: موفق.
- `node --check` برای service worker و api-base.js و بررسی تمام scriptهای inline: موفق.
- XML parse برای Manifest، styles و drawable: موفق.
- preflight ساخت: **BLOCKED**؛ ممیزی امنیتی PASS است اما ابزارهای ساخت Android در محیط موجود نیستند.

## موانع ساخت APK
- Gradle نسخه ۸.۹ یا بالاتر نصب نیست.
- Android SDK پیکربندی نشده است.
- Android SDK Platform 35 موجود نیست.
- Android Build Tools موجود نیستند.
- بنابراین Gradle build اجرا نشد، APK ساخته نشد و نصب روی گوشی واقعی انجام نشد.

## مرز اعتبار ممیزی
این ممیزی بررسی ایستای سورس و Manifest است؛ کامپایل Java، بررسی bytecode/APK، اجرای WebView روی Android و آزمون دستگاه را جایگزین نمی‌کند. اعلان فعلی محلی و آزمایشی است، نه Push/FCM. پوسته فعلی عمداً آفلاین است و قیمت زنده، ورود، backend یا سیگنال زنده ارائه نمی‌کند.

## خط قرمزها
`execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.

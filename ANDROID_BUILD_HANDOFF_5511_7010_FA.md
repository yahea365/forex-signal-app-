# گزارش مراحل ۵۵۱۱ تا ۷۰۱۰ — دروازه ساخت Android و پیکربندی Native

## نسخه ورودی و خط مبنا
- ورودی: `forex_project_hardening_4211-5510_2026-12-06.zip`.
- اجرای کامل آزمون‌ها پیش از تغییر: **۱۰۳۹ passed و ۶ subtests passed**.
- محیط بررسی‌شده: Java 21 و Node 22 موجود؛ Android SDK و Gradle در محیط پیدا نشدند.

## تغییرات واقعی این بسته

### ۱) ممیزی پیش‌نیاز ساخت Android
- `app/android_build_preflight.py` وضعیت Java 17+، Node 20+، npm، Android SDK، adb، platform، build-tools، Gradle، وابستگی‌های Capacitor و `capacitor.config.json` اختصاصی را بررسی می‌کند.
- گزارش هیچ مقدار محرمانه‌ای را چاپ نمی‌کند و هیچ نصب‌کننده یا درخواست شبکه‌ای اجرا نمی‌کند.
- تا وقتی حتی یک پیش‌نیاز ناقص باشد، وضعیت `BLOCKED` و `build_allowed=false` می‌ماند.
- فرمان: `python scripts/run_android_build_preflight.py` یا `npm run android:preflight`.

### ۲) تولید تنظیمات عمومی Native
- `scripts/generate_native_runtime_config.py` فقط با HTTPS bare origin، شناسه واقعی برنامه و وجود دقیق `capacitor://localhost` در `FX_ALLOWED_ORIGINS` اجرا می‌شود.
- خروجی در مسیر build (پیش‌فرض `build/native/`) شامل `runtime-config.js` و `capacitor.config.json` است.
- فقط origin عمومی API و app metadata نوشته می‌شوند؛ کلید Provider، رمز، Bearer token و secretها وارد خروجی نمی‌شوند.
- فایل `app/static/runtime-config.js` اصلی عمداً خالی باقی می‌ماند؛ مقصد واقعی Backend هنوز از مالک پروژه دریافت نشده است.
- فرمان: `python scripts/generate_native_runtime_config.py --output build/native/runtime-config.js`.

### ۳) آزمون یکپارچگی
- تست‌های منفی برای HTTP، path، query، fragment، userinfo، app ID نمونه و allowlist ناقص افزوده شدند.
- تست تولید خروجی و عدم افشای secret افزوده شد.
- تست Node بررسی می‌کند runtime config تولیدشده با `api-base.js` در origin محلی Capacitor، درخواست را به HTTPS API origin می‌فرستد.

## نتیجه آزمون
- آزمون پایه: ۱۰۳۹ passed و ۶ subtests passed.
- آزمون‌های جدید: ۷ passed.
- نتیجه نهایی: **۱۰۴۷ passed و ۶ subtests passed**.
- `python -m compileall -q .`: موفق.
- `node --check app/static/sw.js` و `node --check app/static/api-base.js`: موفق.
- `npm run android:preflight`: اجرا شد و به‌درستی به علت نبود SDK/Gradle/وابستگی‌های Capacitor/config واقعی BLOCKED گزارش داد.

## موانع واقعی و آنچه انجام نشده
- Android SDK و Gradle در محیط حاضر نیستند.
- Capacitor dependencyها در `package.json` نصب/اعلام نشده‌اند؛ نسخه‌ها تا زمان انتخاب سازگار و قابل نصب pin نشده‌اند.
- هنوز `capacitor.config.json` پروژه‌ای تولیدشده در ریشه وجود ندارد؛ generator آن را فقط در build workspace تولید می‌کند.
- دامنه HTTPS واقعی Backend و مقدار `FX_NATIVE_API_BASE_URL` از مالک پروژه دریافت نشده است.
- پروژه Native، APK، امضای APK، نصب روی گوشی، اعلان Push و اتصال زنده Provider در این بسته ساخته/آزمایش نشده‌اند.

## مرحله‌بندی ۱۵۰۰ شماره
این بسته شماره‌های ۵۵۱۱ تا ۷۰۱۰ را در ۳۰ محور ۵۰تایی برای مدیریت کار ثبت می‌کند. این شماره‌ها ۱۵۰۰ قابلیت مستقل یا ۱۵۰۰ تغییر کد نیستند؛ تغییرات واقعی فقط موارد بالا و آزمون‌های مستندشده‌اند.

## گام بعد
۱. دریافت دامنه HTTPS واقعی Backend و شناسه نهایی اپ از مالک پروژه.
۲. فراهم‌کردن Android SDK، platform، build-tools و Gradle در محیط build.
۳. انتخاب نسخه‌های سازگار Capacitor و ثبت lockfile.
۴. اجرای generator در build workspace و ایجاد پروژه Native با `npx cap add android`.
۵. ممیزی CSP داخل WebView، CORS و `capacitor://localhost`.
۶. ساخت Debug APK، محاسبه SHA-256 و نصب/آزمون روی دستگاه واقعی.
۷. بررسی اعلان محلی و Push پس‌زمینه جداگانه؛ Push نیازمند backend و FCM واقعی است.

## خط قرمزها
`execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.
هیچ معامله خودکار، رمز بروکر یا credential Provider به کلاینت اضافه نمی‌شود.

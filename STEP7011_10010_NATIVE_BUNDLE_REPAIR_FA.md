# گزارش ادامه پروژه — بازه کاری ۷۰۱۱ تا ۱۰۰۱۰

## هدف این دور
درخواست ادامه ۳۰۰۰ مرحله‌ای دریافت شد. به‌جای ثبت ۳۰۰۰ قابلیت ساختگی یا تکرار شماره‌ها، ممیزی متمرکز مسیر نصب Android انجام شد و یک اشکال واقعی در بسته‌بندی WebView اصلاح شد. شماره‌های این بازه صرفاً شناسه برنامه‌ریزی‌اند؛ تغییرات واقعی و آزمون‌ها در همین گزارش فهرست شده‌اند.

## نسخه ورودی و خط مبنا
- ورودی: `forex_project_hardening_5511-7010_2026-12-06.zip`.
- آزمون کامل پیش از تغییر: **۱۰۴۷ passed و ۶ subtests passed**.
- محیط: Java 21، Node 22 و npm موجود؛ Android SDK، Gradle، ADB و Capacitor نصب‌شده موجود نیستند.

## اشکال مهم کشف‌شده
Generator قبلی `runtime-config.js` را کنار `capacitor.config.json` می‌نوشت، درحالی‌که `webDir` به `app/static` اشاره می‌کرد. در عین حال `index.html` فایل را از مسیر `/static/runtime-config.js` بارگذاری می‌کند. در نتیجه فایل تولیدشده الزاماً وارد WebView bundle نمی‌شد و برنامه Native می‌توانست بدون API origin تنظیم‌شده بالا بیاید.

## اصلاحات واقعی
### ۱) اصلاح بسته‌بندی Native WebView
- `scripts/generate_native_runtime_config.py` اکنون یک web bundle مستقل در `build/native/www/` می‌سازد.
- `index.html` در ریشه `www/` قرار می‌گیرد.
- دارایی‌های وب در `www/static/` کپی می‌شوند تا مسیرهای فعلی `/static/...` حفظ شوند.
- `runtime-config.js` تولیدشده در `www/static/runtime-config.js` قرار می‌گیرد؛ یعنی دقیقاً در مسیری که HTML بارگذاری می‌کند.
- `capacitor.config.json` اکنون `webDir: "www"` دارد.
- خروجی تشخیصی قبلی نیز نگه داشته می‌شود، اما فایل داخل `www/static/` مرجع بسته‌بندی است.
- اگر منبع وب یا `index.html` وجود نداشته باشد، generator با خطا متوقف می‌شود.

### ۲) تقویت Android build preflight
- وجود ابزارهای واقعی Build Tools بررسی می‌شود، نه صرفاً وجود یک پوشه نسخه‌دار.
- Gradle سراسری یا Gradle Wrapper پروژه بررسی می‌شود.
- نصب بودن واقعی بسته‌های Capacitor در `node_modules` بررسی می‌شود، نه فقط درج نام آن‌ها در `package.json`.
- وجود پروژه Native Android بررسی می‌شود.
- وجود `www/index.html` و `www/static/runtime-config.js` بررسی می‌شود.
- فایل تنظیمات Capacitor در ریشه یا `build/native/` قابل شناسایی است.
- دروازه انتشار همچنان fail-closed است و `build_allowed=false` باقی می‌ماند.

### ۳) آزمون‌های افزوده
- آزمون مسیر واقعی runtime config داخل web bundle.
- آزمون عدم ساخت خروجی ناقص در نبود منبع وب.
- آزمون تشخیص Android Build Tools و اجزای نصب‌شده Capacitor.
- آزمون سناریوی ابزارهای کامل ساخت؛ حتی در این حالت preflight به‌تنهایی انتشار را مجاز نمی‌کند.

## نتایج آزمون
- خط مبنا: ۱۰۴۷ passed و ۶ subtests passed.
- آزمون‌های جدید: ۵.
- نتیجه نهایی: **۱۰۵۲ passed و ۶ subtests passed**.
- `python -m compileall -q .`: موفق.
- `node --check app/static/sw.js`: موفق.
- `node --check app/static/api-base.js`: موفق.
- Android preflight در این محیط با exit code 2 و وضعیت `BLOCKED` خاتمه یافت؛ این نتیجه درست است چون SDK، Gradle، Capacitor و پروژه Native وجود ندارند.

## وضعیت نصب — بدون بزرگ‌نمایی
- APK ساخته نشده است.
- پروژه Native Android هنوز ایجاد نشده است.
- نصب روی گوشی واقعی آزمایش نشده است.
- Push پس‌زمینه تأیید نشده است.
- دامنه HTTPS واقعی Backend و شناسه نهایی برنامه هنوز از مالک پروژه دریافت نشده‌اند.
- بنابراین این نسخه هنوز APK قابل نصب تحویل نمی‌دهد؛ اما یک اشکال واقعی در بسته‌بندی runtime config را برطرف می‌کند و پیش‌نیازهای ساخت را دقیق‌تر می‌سنجد.

## گام‌های مسدودکننده بعدی
۱. دریافت دامنه HTTPS واقعی Backend و شناسه نهایی اپلیکیشن.
۲. فراهم‌کردن Android SDK، platform، build-tools و ADB در محیط build.
۳. انتخاب نسخه سازگار Capacitor، نصب وابستگی‌ها و ثبت lockfile.
۴. اجرای generator و سپس `npx cap add android` و `npx cap sync android`.
۵. ممیزی CSP/CORS و API origin در WebView.
۶. ساخت Debug APK، بررسی امضا و SHA-256، سپس نصب و آزمون روی دستگاه واقعی.
۷. بررسی اعلان محلی و Push جداگانه؛ Push نیازمند Backend و Firebase Cloud Messaging واقعی است.

## خط قرمزهای محصول
`execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.
این محصول فقط تحلیل و سیگنال ارائه می‌کند؛ هیچ سفارش معاملاتی خودکار، کلید بروکر یا credential Provider به کلاینت اضافه نمی‌شود.

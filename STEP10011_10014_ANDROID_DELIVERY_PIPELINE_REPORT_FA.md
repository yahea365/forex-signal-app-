# گزارش چهار مرحله اصلی تحویل Android — مراحل کاری ۱۰۰۱۱ تا ۱۰۰۱۴

تاریخ اجرا: ۶ دسامبر ۲۰۲۶
نسخه ورودی: `forex_project_hardening_7011-10010_2026-12-06.zip`

## خط مبنای واقعی
- ابتدا کل مجموعه آزمون نسخه ورودی اجرا شد: **۱۰۵۲ passed و ۶ subtests passed**.
- وضعیت محیط: Java 21، Node 22 و npm موجود؛ Android SDK، adb، Android platform، build-tools، Gradle، Capacitor نصب‌شده و پروژه Native موجود نیستند.
- هدف محصول همچنان تحلیل و سیگنال است؛ هیچ معامله خودکاری مجاز نیست.

## چهار مرحله اصلی انجام‌شده

### ۱) ممیزی کامل Web Bundle بومی
فایل: `scripts/audit_native_bundle.py`
- بررسی وجود `index.html` و `static/runtime-config.js`.
- بررسی تمام ارجاع‌های محلی `src` و `href` و کشف فایل‌های گمشده یا مسیرهای خارج از webDir.
- رد منابع HTTP ناامن، symlinkها، فایل‌های بیش از ۲۰ مگابایت و الگوهای رایج credential/secret.
- اعتبارسنجی bare HTTPS origin در runtime config.
- تولید manifest پایدار شامل اندازه و SHA-256 تک‌تک فایل‌ها.

### ۲) ارکستراتور ساخت Debug APK با رفتار Fail-Closed
فایل: `scripts/run_android_debug_build.py`
- کنترل تنظیمات مالک پروژه: HTTPS API origin، شناسه برنامه و allowlist دقیق `capacitor://localhost`.
- تولید Web Bundle و اجرای ممیزی آن قبل از هر تلاش ساخت.
- کنترل پروژه Native و پیش‌نیازهای Android با preflight موجود.
- اجرای Capacitor sync و Gradle فقط وقتی ابزارهای محلی و پیش‌نیازها آماده باشند.
- جلوگیری از دانلود ضمنی Gradle Wrapper در صورت نبود توزیع محلی cacheشده.
- بررسی وجود یک خروجی Debug APK مشخص؛ این اسکریپت هیچ installer یا وابستگی شبکه‌ای را خودکار نصب نمی‌کند.

### ۳) ممیزی مستقل APK و اصالت خروجی
فایل: `scripts/audit_android_apk.py`
- بررسی ZIP/CRC و اجزای لازم APK از جمله Manifest، DEX و صفحه وب بسته‌بندی‌شده.
- استخراج و تطبیق applicationId با شناسه مورد انتظار از طریق `aapt`.
- بررسی امضای APK با `apksigner`.
- محاسبه SHA-256 و اندازه خروجی.
- این ممیزی به‌تنهایی نصب یا اجرای واقعی روی دستگاه را اثبات نمی‌کند.

### ۴) پذیرش نصب و اجرای واقعی روی دستگاه با ADB
فایل: `scripts/install_android_debug_apk.py`
- شناسایی دستگاه‌های ADB در وضعیت آماده.
- توقف امن در صورت نبود دستگاه یا اتصال بیش از یک دستگاه.
- عدم نصب پیش‌فرض؛ نصب فقط با گزینه صریح `--install` انجام می‌شود.
- پس از نصب، تلاش برای launch و ثبت جداگانه شواهد نصب و اجرا.
- آزمون‌های ابزار با ADB ساختگی انجام شده‌اند؛ دستگاه واقعی در این محیط متصل و آزمایش نشده است.

## آزمون‌ها و بررسی‌ها
- آزمون‌های جدید این بسته: **۱۲ passed**.
- کل مجموعه پس از تغییرات: **۱۰۶۴ passed و ۶ subtests passed**.
- `python -m compileall -q .`: موفق.
- `node --check app/static/sw.js`: موفق.
- `node --check app/static/api-base.js`: موفق.
- تولید آزمایشی bundle با دامنه نمونه و ممیزی آن: موفق؛ ۸ فایل، بدون خطا. از secret آزمایشی فقط برای اطمینان از عدم انتشار استفاده شد و در خروجی نوشته نشد.
- `python scripts/run_android_build_preflight.py`: به‌درستی `BLOCKED` با exit code 2؛ موانع شامل SDK، adb، platform، build-tools، Gradle، وابستگی‌ها و پروژه Native است.

## آنچه هنوز انجام نشده
- Android SDK و ابزارهای واقعی آن نصب/فراهم نشده‌اند.
- Capacitor packages نصب و lockfile سازگار برای آن‌ها تثبیت نشده است.
- پروژه Native در `android/` ساخته نشده است.
- آدرس واقعی HTTPS Backend و applicationId نهایی از مالک پروژه دریافت نشده‌اند.
- APK ساخته، امضا، نصب یا روی گوشی واقعی آزمایش نشده است.
- اعلان محلی Native و Push پس‌زمینه با FCM پیاده‌سازی/آزمایش نشده‌اند.
- Provider زنده و اتصال عملیاتی Backend در این مرحله آزمایش نشده‌اند.

## نتیجه صادقانه
چهار مرحله اصلی مهندسی تحویل پیاده‌سازی و با آزمون‌های خودکار پوشش داده شدند، اما **این بسته APK تولید نمی‌کند** چون پیش‌نیازهای واقعی Android و اطلاعات نهایی Backend/شناسه برنامه هنوز موجود نیستند. هیچ مرحله‌ای را به‌عنوان نصب موفق اعلام نمی‌کنیم.

## دستور ادامه
۱. دریافت دامنه HTTPS واقعی Backend و applicationId نهایی از مالک پروژه.
۲. فراهم‌کردن Android SDK، platform، build-tools و Gradle در محیط build.
۳. انتخاب نسخه‌های سازگار Capacitor، نصب dependencyها و ثبت lockfile.
۴. ساخت پروژه Native با Capacitor و اجرای preflight.
۵. اجرای `npm run android:debug-build`.
۶. ممیزی APK با `scripts/audit_android_apk.py` و نصب/اجرای آن روی گوشی با ADB.
۷. بررسی اعلان محلی و Push به‌صورت جداگانه؛ Push نیازمند backend و FCM واقعی است.

## خط قرمزها
`execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.
هیچ معامله خودکار و هیچ credential بروکر یا Provider داخل اپ قرار نگیرد.

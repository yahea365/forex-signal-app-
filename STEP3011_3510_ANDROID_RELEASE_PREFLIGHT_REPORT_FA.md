# گزارش مراحل ۳۰۱۱ تا ۳۵۱۰ — پیش‌نیازهای تحویل Android

تاریخ: ۶ دسامبر ۲۰۲۶  
نسخه ورودی: `forex_project_hardening_2611-3010_2026-12-06.zip`

## خط مبنای واقعی
- کل آزمون‌های نسخه ورودی پیش از تغییر: **۱۰۰۰ passed و ۶ subtests passed**.
- PWA در ممیزی ایستا: **۱۶/۱۶ PASS**.
- Native Android/Gradle و APK در نسخه ورودی وجود نداشتند.
- Java و Node موجود بودند؛ Gradle و Android SDK موجود نبودند.

## تغییرات واقعی این بسته
۱. فایل `android_release_preflight_steps3011_3510.py` افزوده شد:
   - بررسی اجزای واقعی Android SDK: `adb`، `sdkmanager`، `android.jar` و `aapt/zipalign/apksigner`.
   - بررسی ساختار فعال Capacitor، `appId`، `webDir`، وابستگی‌های Core/CLI/Android و Gradle wrapper.
   - رد URL ناامن HTTP و گزینه cleartext؛ کنترل مسیر `webDir` در محدوده پروژه.
   - دروازه fail-closed برای تفکیک وجود APK، شواهد build و نصب روی دستگاه.
   - وضعیت Push جدا از آماده‌بودن APK نگه داشته می‌شود.
۲. فایل نمونه `capacitor.config.json.example` افزوده شد؛ این فایل پیکربندی فعال نیست و به‌تنهایی پروژه Native نمی‌سازد.
۳. آزمون `test_android_release_preflight_steps3011_3510.py` با **۲۱ آزمون جدید** افزوده شد.

## محوربندی ۵۰۰ شماره مرحله
این بازه برای مدیریت کار در ۱۰ بسته ۵۰تایی تقسیم شده است؛ شماره‌گذاری به معنی ۵۰۰ قابلیت مستقل یا ۵۰۰ تغییر کد نیست.

| بازه | محور | وضعیت این بسته |
|---|---|---|
| ۳۰۱۱–۳۰۶۰ | ممیزی اجزای Android SDK و ابزارهای build | پیاده‌سازی و آزمون آفلاین |
| ۳۰۶۱–۳۱۱۰ | قرارداد Capacitor، شناسه اپ و webDir | ممیزی پیاده‌سازی شد؛ config فعال نشده |
| ۳۱۱۱–۳۱۶۰ | بسته‌بندی web assets و مرز API در اپ بومی | بررسی و طراحی؛ نیازمند تصمیم API base URL |
| ۳۱۶۱–۳۲۱۰ | TLS، CSP و سیاست cleartext | بخشی از سیاست‌ها ممیزی شد؛ staging واقعی موجود نیست |
| ۳۲۱۱–۳۲۶۰ | نشست و احراز هویت در چرخه موبایل | نیازمند آزمون یکپارچه روی Android واقعی |
| ۳۲۶۱–۳۳۱۰ | lifecycle، قطع شبکه و بازیابی | نیازمند wrapper فعال و آزمون دستگاه |
| ۳۳۱۱–۳۳۶۰ | معماری اعلان و رضایت کاربر | هنوز پیاده‌سازی نشده؛ Push برابر NOT_TESTED |
| ۳۳۶۱–۳۴۱۰ | signing، secrets و زنجیره تأمین | طراحی/چک‌لیست؛ هیچ کلید امضایی ساخته نشده |
| ۳۴۱۱–۳۴۶۰ | build، نصب، ارتقا و uninstall | مسدود تا فراهم‌شدن SDK/Gradle و دستگاه |
| ۳۴۶۱–۳۵۱۰ | ممیزی نهایی، آزمون‌ها و handoff | انجام شد در محدوده موجود |

## نتایج آزمون
- آزمون پایه: **۱۰۰۰ passed و ۶ subtests passed**.
- آزمون جدید: **۲۱ passed**.
- کل: **۱۰۲۱ passed و ۶ subtests passed**.
- `python -m compileall -q .`: موفق.
- `node --check app/static/sw.js`: موفق.
- اسکریپت inline صفحه با `node --check`: موفق.
- ممیزی PWA: **۱۶/۱۶ PASS**.

## وضعیت واقعی ابزارها و تحویل
- Java: موجود.
- Node: موجود.
- Gradle: مفقود.
- Android SDK: مفقود؛ متغیرهای `ANDROID_HOME` و `ANDROID_SDK_ROOT` تنظیم نشده‌اند.
- اجزای SDK شامل adb/sdkmanager/platform/build-tools: قابل تأیید نیستند و در محیط فعلی غایب محسوب می‌شوند.
- پیکربندی فعال Capacitor، وابستگی‌های آن و پوشه Android/Gradle: وجود ندارند.
- APK: وجود ندارد.
- نصب واقعی روی دستگاه: انجام نشده.
- Push واقعی: انجام نشده.
- دروازه تحویل: **WAIT**.

## مانع معماری مهم قبل از ساخت
رابط فعلی درخواست‌های API را به مسیر نسبی `/api/...` می‌فرستد و Backend در همان origin سرو می‌شود. در اپ بومی با assetهای محلی Capacitor، این مسیر به‌طور خودکار به سرور Backend اشاره نمی‌کند. پیش از build باید یک `API_BASE_URL` امن و قابل پیکربندی طراحی و پیاده‌سازی شود؛ فقط HTTPS، بدون قراردادن Provider secret در اپ، با کنترل CORS/Host و احراز هویت فعلی. تا آن زمان ساخت wrapper فعال و اتصال API را آماده اعلام نمی‌کنیم.

## گام بعدی ضروری
۱. فراهم‌کردن Android SDK و نصب platform-tools، command-line tools، platform و build-tools سازگار.  
۲. فراهم‌کردن Gradle wrapper/نسخه سازگار و Node dependencies رسمی Capacitor.  
۳. طراحی و آزمون API base URL و مرز شبکه موبایل قبل از `cap add android`.  
۴. ساخت Debug APK، بررسی package و امضا، سپس نصب روی گوشی واقعی.  
۵. Push فقط پس از backend امن، رضایت کاربر و آزمون جداگانه FCM.

## خط قرمزها
`execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.  
هیچ معامله خودکار، کلید بروکر در اپ، APK ساختگی یا Push آزمایش‌نشده اضافه/اعلام نشده است.

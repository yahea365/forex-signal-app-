# نقشه‌راه فارسی پروژه تحلیل و سیگنال فارکس
آخرین به‌روزرسانی: ۶ دسامبر ۲۰۲۶ — نسخه آماده‌سازی ساخت APK پس از مراحل ۱۰۰۵۶ تا ۱۰۰۶۰

## هدف محصول و معماری تثبیت‌شده
محصول نسخه اول یک برنامه اندرویدی/PWA برای تحلیل درخواستی بازار و ارسال هشدار است؛ ربات معامله‌گر نیست. کاربر تحلیل یا اسکن را فعال/متوقف می‌کند. هیچ سفارش خرید/فروش به بروکر ارسال نمی‌شود. سرویس backend داده و تحلیل را مدیریت می‌کند؛ کلیدهای provider فقط سمت سرور می‌مانند. در داده ناقص، کهنه، نامعتبر یا زمینه ناشناخته، خروجی باید WAIT باشد.

## وضعیت مرحله‌ها
- مراحل ۱ تا ۲۷۰: طبق گزارش‌ها و فایل‌های موجود در ZIP تکمیل/مستندسازی شده‌اند؛ آزمون‌ها و محدودیت هر بخش در گزارش‌های مرحله‌ای همان نسخه ثبت شده است.
- مراحل ۲۷۱ تا ۲۸۰: تکمیل شد؛ سه آزمون منفی برای نبود Bearer در ورود، عدم تطابق هویت اپراتور و افشای کلید API در پاسخ provider افزوده شد.
- آخرین اجرای کل آزمون‌ها: ۶۴۵ passed و ۶ subtests passed (پس از مراحل ۳۴۱ تا ۳۹۰).
- compileall و بررسی syntax سرویس‌ورکر: موفق.

## مرحله فعلی
پذیرش امن منبع داده مستقل واقعی و آماده‌سازی staging؛ نه انتشار عمومی و نه استفاده معاملاتی.

## تکمیل مراحل ۳۳۱ تا ۳۴۰\n- کنترل هزینه‌ها با رد مقادیر منفی/غیرمتناهی و الزام verified بودن مدل هزینه.\n- محاسبه هزینه رفت‌وبرگشت شامل اسپرد، لغزش دوطرفه، کمیسیون و سوآپ؛ فقط برای ارزیابی آفلاین.\n- کنترل جداسازی زمانی train/validation/test با UTC و جلوگیری از هم‌پوشانی/نشت.\n- دروازه حداقل نمونه و محاسبه معیارهای خالص پس از هزینه‌ها.\n- دفتر ثبت Forward-paper فقط برای مشاهده سیگنال تأییدشده؛ بدون سفارش و بدون ادعای اجرای واقعی.\n- این مرحله بک‌تست واقعی خارج از نمونه یا Forward-paper زنده را اجرا نکرده؛ داده مستقل و هزینه واقعی هنوز موجود نیست.\n\n## تکمیل مراحل ۲۸۱ تا ۲۹۰ و ۲۹۱ تا ۳۰۰
جزئیات مراحل ۲۸۱ تا ۲۹۰، ۲۹۱ تا ۳۰۰ و ۳۰۱ تا ۳۳۰ در گزارش‌های مربوط ثبت شده است. قراردادهای داده و دروازه‌های fail-closed اضافه شده‌اند؛ اتصال واقعی provider و restart روی staging هنوز انجام نشده است.

## مراحل بعدی پس از آن
- ۳۰۱ تا ۳۱۰: آماده‌سازی/اعتبارسنجی منبع قیمت زنده و قرارداد داده، فقط با کلیدهای واقعی در secret manager.
- ۳۰۱ تا ۳۱۰: آماده‌سازی/اعتبارسنجی منبع قیمت زنده و قرارداد داده، فقط با کلیدهای واقعی در secret manager.
- ۳۱۱ تا ۳۲۰: اعتبارسنجی DXY و تقویم اقتصادی و کنترل timestamp/تازگی/پوشش.
- ۳۲۱ تا ۳۳۰: تأمین M5 مستقل، Bid/Ask و هزینه‌های واقعی بروکر؛ بدون این‌ها اسکالپ مجاز به صدور سیگنال نیست.
- ۳۴۱ تا ۳۵۰: واردسازی داده مستقل Bid/Ask و اجرای walk-forward/out-of-sample واقعی؛ سپس forward-paper روی feed واقعی و ثبت نتایج.
- ۳۴۱ به بعد: نصب و آزمون PWA روی Android واقعی، سپس تصمیم جداگانه درباره FCM/Push پس‌زمینه و wrapper بومی Android/Gradle و APK.
- انتشار: فقط پس از عبور تمام دروازه‌های امنیتی، عملیاتی، داده‌ای و موبایل.

## پذیرش عملیاتیِ هنوز باقی‌مانده
قبل از staging باید supervisor متناسب با میزبان انتخاب و تنظیم شود، سپس restart کنترل‌شده، قطع/وصل شبکه، timeout و بازیابی واقعی، مشاهده log و readiness روی سرور واقعی ثبت شوند. ماژول مرحله ۲۹۱ تا ۳۰۰ به‌تنهایی این عملیات را انجام نمی‌دهد.

## محدودیت‌های محیطی قطعی فعلی
- دامنه و URL واقعی staging و اعتبارنامه اپراتور در اختیار محیط ساخت نیست.
- کلیدهای TIINGO_API_TOKEN، REALMARKETAPI_KEY و FC_API_KEY در محیط موجود نیستند؛ هرگز نباید در چت یا ZIP قرار گیرند.
- دستگاه Android واقعی، DNS/TLS عمومی و Docker CLI در محیط ساخت در دسترس نیستند.
- APK بومی و Push پس‌زمینه هنوز ساخته/آزمایش نشده‌اند؛ PWA موجود معادل APK نیست.
- نتایج آزمون نرم‌افزار به معنی صحت بازار یا سودآوری نیست.

## کنترل‌های غیرقابل مذاکره
- `deployment_allowed=false` تا پذیرش واقعی.
- `execution_enabled=false` و `orders_sent=0`.
- عدم افزودن قابلیت ارسال سفارش یا دریافت رمز بروکر.
- هر داده ناقص/کهنه/نامعتبر => WAIT.
- هیچ‌گاه secret، Bearer token یا کلید provider در گزارش/لاگ/کلاینت افشا نشود.

## دستور ادامه در چت جدید
ZIP آخرین نسخه را استخراج کن؛ ابتدا همین نقشه‌راه و گزارش مرحله آخر را بخوان؛ وضعیت واقعی کد و تست‌ها را بررسی کن؛ از مرحله ۳۴۱ ادامه بده؛ معماری و خط قرمزها را حفظ کن؛ پس از هر تغییر کل آزمون‌ها را اجرا کن؛ گزارش فارسی و همین نقشه‌راه را در ZIP جدید به‌روز نگه دار؛ فقط قابلیت‌هایی را تکمیل‌شده اعلام کن که واقعاً ساخته و آزمایش شده‌اند.


## تکمیل مراحل ۳۴۱ تا ۳۹۰
- ممیزی سخت‌گیرانه ردیف‌های Bid/Ask، timestamp، spread، duplicate، ترتیب و شکاف زمانی.
- manifest دارای SHA-256، اندازه فایل، نماد، تایم‌فریم و وضعیت provenance.
- تقسیم زمانی Train/Validation/Test بدون shuffle و با مرزهای غیرهم‌پوشان.
- دروازه پژوهش که provenance، هزینه بروکر و استقلال منبع را الزام می‌کند.
- رکورد مشاهده غیرفعال با هش شواهد؛ بدون سفارش.
- گزارش کامل: `STEP341_390_BATCH_REPORT_FA.md`.
- این مراحل داده واقعی را تأیید نکرده و walk-forward روی منبع مستقل را اجرا نکرده‌اند.

## مرحله بعدی
- ۳۹۱ تا ۴۰۰: اتصال آفلاین manifest به importerهای موجود و ساخت بسته ممیزی تکرارپذیر.
- ۴۰۱ تا ۴۱۰: طراحی قرارداد اتصال provider با secret manager و تست‌های mock؛ بدون درج credential.
- ۴۱۱ تا ۴۲۰: پذیرش staging فقط پس از فراهم‌شدن دامنه، TLS، secretها و دسترسی اپراتور.
- ۴۲۱ به بعد: اجرای walk-forward و forward-paper فقط با داده مستقلِ احراز‌شده؛ سپس آزمون موبایل واقعی.


## تکمیل مراحل ۳۹۱ تا ۴۵۰
- ساخت ممیزی دوباره manifest و بسته شواهد تکرارپذیر با بررسی SHA-256، اندازه، نام، نسخه، نماد، تایم‌فریم و provenance.
- تعریف قرارداد پاسخ provider با کنترل نماد/تایم‌فریم، تازگی timestamp، Bid/Ask و شناسه درخواست؛ فقط mock.
- تعریف سیاست timeout/retry محدود و پاک‌سازی خطا بدون افشای raw body یا credential.
- ساخت ممیزی هم‌ترازی دقیق M5/M15/H1 بدون interpolation و forward-fill.
- گزارش: `STEP391_450_BATCH_REPORT_FA.md`.
- آزمون کامل: ۷۰۶ passed و ۶ subtests passed.
- اتصال واقعی provider، احراز هویت، استقلال منبع، staging، walk-forward واقعی، forward-paper زنده و APK همچنان انجام نشده‌اند.

## مرحله بعدی
- ۴۵۱ تا ۴۶۰: اتصال قرارداد به لایه orchestration موجود با mock و کنترل lifecycle.
- ۴۶۱ تا ۴۷۰: سخت‌سازی cache، freshness و جلوگیری از replay.
- ۴۷۱ تا ۴۸۰: طراحی پذیرش secrets از secret manager در محیط staging، بدون ذخیره در ZIP.
- ۴۸۱ تا ۴۹۰: آزمون مشاهده‌پذیری و health/readiness در محیط محلی.
- ۴۹۱ تا ۵۰۰: تست‌های یکپارچه موبایل/PWA و آماده‌سازی آزمون دستگاه واقعی.


## تکمیل مراحل ۴۵۱ تا ۶۰۰ — ۶ دسامبر ۲۰۲۶
- لایه آفلاین کنترل چرخه عمر Provider، freshness/cache، ضد replay، secret readiness، health/readiness، دروازه انتشار موبایل، سیاست اسکن دستی، پاک‌سازی diagnostics و ممیزی snapshot افزوده شد.
- این ۱۵۰ شماره مرحله در ۱۵ بسته ده‌مرحله‌ای سازمان‌دهی شده‌اند؛ خروجی واقعی، دو فایل ماژول و آزمون است، نه ۱۵۰ قابلیت مستقل.
- فایل‌ها: `integration_release_gates_steps451_600.py` و `test_integration_release_gates_steps451_600.py`.
- آزمون پایه ۷۰۶ passed و ۶ subtests؛ پس از تغییر ۷۲۹ passed و ۶ subtests؛ ۲۳ آزمون جدید موفق؛ compileall موفق.
- اتصال end-to-end به API/Provider، اعتبارسنجی Token واقعی، TLS، staging، push، نصب Android و APK هنوز انجام نشده‌اند.
- همچنان `execution_enabled=false`، `deployment_allowed=false` و `orders_sent=0`.

## گام بعدی
- مراحل ۶۰۱ تا ۶۳۰: اتصال کنترل‌های readiness به API و lifecycle واقعی با mock و تست یکپارچه.
- مراحل ۶۳۱ تا ۶۶۰: اتصال cache و candle manager با آزمون freshness، gap و replay.
- مراحل ۶۶۱ تا ۶۹۰: آزمون امنیتی API، احراز هویت، rate limit و پاک‌سازی log در محیط محلی.
- مراحل ۶۹۱ تا ۷۲۰: تست PWA روی Android واقعی و آماده‌سازی Push؛ APK فقط پس از شواهد عملی.
- مراحل ۷۲۱ تا ۷۵۰: پذیرش staging و feed مستقل؛ تنها با دسترسی‌ها و secrets خارج از ZIP.


## تکمیل مراحل ۶۰۱ تا ۶۴۰ — ۶ دسامبر ۲۰۲۶
- `IntegrationRuntime` برای ingest snapshot، کنترل quote، cache/replay، وضعیت Provider و تجمیع readiness اضافه شد.
- endpoint فقط‌خواندنی `/api/integration/status` به FastAPI متصل شد.
- مسیر دریافت snapshot اکنون نتیجه پذیرش/رد quoteها را در پاسخ گزارش می‌کند؛ اسکن اصلی همچنان اعتبارسنجی مستقل خود را انجام می‌دهد.
- ۲۵ آزمون جدید؛ کل suite برابر ۷۵۴ passed و ۶ subtests passed.
- compileall و node --check موفق.
- هیچ اتصال زنده Provider، staging، Push، Android یا APK انجام نشده است.
- `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

## مرحله بعدی
- ۶۴۱ تا ۶۸۰: اتصال candle manager/cache به مسیر اسکن و آزمون gap/freshness/time alignment.
- ۶۸۱ تا ۷۲۰: سخت‌سازی API و آزمون‌های امنیتی end-to-end.
- ۷۲۱ تا ۷۶۰: آماده‌سازی آزمون واقعی PWA روی Android و ارزیابی Push؛ وابسته به دستگاه.
- ۷۶۱ تا ۸۰۰: staging و provider واقعی فقط با دامنه، TLS و secret manager.
- ۸۰۱ تا ۱۰۰۰: پذیرش داده مستقل، ارزیابی خارج‌ازنمونه/forward-paper، بسته‌بندی موبایل و ممیزی نهایی؛ هیچ‌کدام بدون شواهد محیط واقعی PASS نمی‌شوند.


## تکمیل مراحل ۶۴۱ تا ۶۸۰ — ۶ دسامبر ۲۰۲۶
- ماژول ممیزی مستقل کندل‌ها افزوده شد: `candle_integrity_bridge_steps641_680.py`.
- کنترل timestamp تکراری، ترتیب زمانی، فاصله زمانی مورد انتظار، OHLC، مقادیر غیرمتناهی، timestamp آینده و تازگی آخرین کندل پیاده‌سازی شد.
- ممیزی snapshot برای EURUSD و GBPUSD و الزام M5/M15/H1 اضافه شد؛ در نبود شواهد کامل نتیجه WAIT است.
- ممیزی هیچ کندلی را ترمیم، interpolate یا forward-fill نمی‌کند و هیچ داده‌ای را fetch نمی‌کند.
- ۱۶ آزمون جدید موفق؛ کل آزمون‌ها ۷۷۰ passed و ۶ subtests passed؛ compileall موفق.
- این بسته هنوز CandleManager را به اجرای اسکن متصل نکرده و feed زنده، استقلال منبع، staging، Android، Push و APK را تأیید نکرده است.
- خط قرمزها محفوظ: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

## برنامه ادامه تا مرحله ۱۱۰۰ (برنامه است، نه ادعای تکمیل)
- ۶۸۱ تا ۷۲۰: اتصال کنترل‌شده ممیزی کندل به API/اسکن و تست‌های fail-closed و مجوزها.
- ۷۲۱ تا ۷۶۰: تکمیل سخت‌سازی API، rate limit، احراز هویت و پاک‌سازی diagnostics.
- ۷۶۱ تا ۸۰۰: آماده‌سازی PWA/Android، تست manifest/service worker و Push؛ آزمون دستگاه واقعی وابسته به دستگاه.
- ۸۰۱ تا ۸۶۰: پذیرش Provider واقعی و staging فقط با دامنه، TLS، secret manager و دسترسی اپراتور.
- ۸۶۱ تا ۹۲۰: ممیزی استقلال داده، پوشش زمانی، کیفیت Bid/Ask و هزینه‌های واقعی.
- ۹۲۱ تا ۹۸۰: ارزیابی walk-forward و forward-paper فقط با داده مستقلِ احراز‌شده؛ بدون سفارش.
- ۹۸۱ تا ۱۰۴۰: بسته‌بندی و پذیرش موبایل، اعلان‌ها و بازیابی عملیاتی؛ APK/Push فقط با شواهد واقعی.
- ۱۰۴۱ تا ۱۱۰۰: ممیزی نهایی امنیت، کیفیت داده، قابلیت نگهداری، مستندات و دروازه انتشار.

## پیشرفت مراحل ۶۸۱ تا ۱۱۰۰ — نسخه کاری ۶ دسامبر ۲۰۲۶
این بخش، یک بسته پیاده‌سازی و اعتبارسنجی محلی است؛ شماره‌گذاری بازه‌ها به معنی ۴۲۰ قابلیت مستقل یا پذیرش خارجی نیست.

### ۶۸۱ تا ۷۲۰ — دروازه کندل در API
- ماژول `candle_scan_gate_steps681_720.py` نتیجه ممیزی کندل‌های snapshot موجود را به یک تصمیم صریح PASS/WAIT تبدیل می‌کند.
- endpoint فقط‌خواندنی `GET /api/candles/integrity` برای مشاهده نتیجه اضافه شد؛ در نبود snapshot معتبر WAIT می‌دهد.
- این endpoint جایگزین منطق تولید سیگنال نیست و اسکن موجود را بدون داده معتبر مجاز نمی‌کند.

### ۷۲۱ تا ۸۰۰ — ممیزی دارایی‌های PWA و پذیرش خارجی
- `release_evidence_audit_steps721_800.py` فایل‌های ضروری PWA را با اندازه و SHA-256 ممیزی می‌کند.
- وجود فایل‌ها به معنی نصب موفق روی Android یا Push واقعی نیست؛ هر دو همچنان false ثبت می‌شوند.
- دروازه staging/provider/Android/Push نیازمند شناسه شواهد و تأیید اپراتور است.

### ۸۰۱ تا ۹۲۰ — شواهد منبع مستقل و داده بازار
- `final_acceptance_gates_steps801_1100.py` صحت hash فایل‌های manifest، جلوگیری از path traversal و ساختار Bid/Ask و ترتیب زمانی را بررسی می‌کند.
- این ابزارها داده مستقل واقعی تولید یا دریافت نمی‌کنند؛ پذیرش منبع واقعی هنوز نیازمند شواهد بیرونی است.

### ۹۲۱ تا ۹۸۰ — پژوهش و ارزیابی خارج از نمونه
- دروازه‌های موجود پروژه برای تفکیک زمانی و ارزیابی پژوهش حفظ شده‌اند؛ این بسته هیچ نتیجه walk-forward یا سودآوری جدیدی ادعا نمی‌کند.
- تا زمان ورود دیتاست مستقل، دارای provenance و هزینه‌های واقعی، نتیجه پژوهش قابل پذیرش نهایی نیست.

### ۹۸۱ تا ۱۰۴۰ — موبایل و عملیات
- دارایی‌های PWA در سطح فایل ممیزی می‌شوند؛ نصب واقعی، چرخه عمر پس‌زمینه، Push و بازیابی شبکه روی دستگاه/زیرساخت واقعی اجرا نشده‌اند.
- APK بومی تولید یا تأیید نشده است.

### ۱۰۴۱ تا ۱۱۰۰ — دروازه نهایی
- دروازه نهایی به شواهد امنیت، feed مستقل، گزارش walk-forward، restart staging، پذیرش Android و Push نیاز دارد.
- حتی با تکمیل ارجاعات، خروجی فقط `READY_FOR_OWNER_REVIEW` است و به‌صورت خودکار انتشار را مجاز نمی‌کند.

### آزمون این نسخه
- نسخه ورودی مراحل ۶۴۱ تا ۶۸۰: ۷۷۰ passed و ۶ subtests passed.
- نسخه فعلی: ۷۷۷ passed و ۶ subtests passed؛ ۸ آزمون جدید افزوده شد.
- `compileall` و `node --check` پس از اجرا باید در گزارش بسته ثبت شوند.

### محدودیت‌ها و وضعیت نهایی
- اتصال زنده provider، secrets واقعی، TLS/staging، آزمون Android واقعی، Push واقعی، APK بومی و walk-forward با داده مستقل در این محیط انجام نشده‌اند.
- بنابراین مراحل ۸۰۱ تا ۱۱۰۰ از نظر کدنویسیِ دروازه‌ها و ابزارهای آفلاین پیشرفت کرده‌اند، اما پذیرش عملیاتی/انتشار آن‌ها تکمیل نشده است.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

## سخت‌سازی تکمیلی ۱۱۰۱ تا ۱۱۱۰ — ۶ دسامبر ۲۰۲۶
- مسیر واقعی اجرای اسکن (`scan/now` و چرخه دوره‌ای) اکنون پیش از فراخوانی موتور استراتژی از دروازه ممیزی کامل کندل عبور می‌کند.
- در صورت نبود snapshot، ناقص‌بودن EURUSD/GBPUSD یا نامعتبر بودن کندل‌ها، موتور استراتژی فراخوانی نمی‌شود و چهار خروجی WAIT ثبت می‌شود.
- در صورت PASS شدن دروازه، خروجی موتور نیز در مرز API با `execution_enabled=false` تثبیت می‌شود.
- timestamp کندل باید عدد صحیح میلی‌ثانیه‌ای باشد؛ bool و مقدار اعشاری پذیرفته نمی‌شود. قیمت‌های boolean نیز در ممیزی Bid/Ask رد می‌شوند.
- آزمون end-to-end مسیر API، عدم تغییر snapshot، جلوگیری از فراخوانی موتور هنگام WAIT و عبور موتور فقط پس از PASS افزوده شد.
- این تغییرات به معنی تأیید feed زنده، APK، Push، staging یا انتشار نیست.

## تکمیل مراحل ۱۱۱۱ تا ۱۲۶۰ — کنترل‌پلین Providerها — ۶ دسامبر ۲۰۲۶
- ماژول `provider_control_plane_steps1111_1260.py` اضافه شد: secret inventory بدون افشای مقدار، redaction تو‌در‌تو، ماشین حالت fail-closed، ثبت رخداد، circuit breaker، rate limit، اعتبارسنجی observation و readiness سخت‌گیرانه.
- endpoint فقط‌خواندنی `/api/provider/control-plane/status` به API افزوده شد؛ هیچ درخواست شبکه‌ای ارسال نمی‌کند.
- ۱۵۰ شماره مرحله در ۱۵ محور ده‌مرحله‌ای سازمان‌دهی شده‌اند؛ ۵۳ آزمون جدید افزوده شد.
- کل آزمون‌ها: ۸۳۷ passed و ۶ subtests passed؛ compileall و node --check موفق.
- credential presence به معنی اعتبار کلید یا احراز هویت نیست؛ وضعیت همه Providerها همچنان WAIT است. circuit نیمه‌باز و probe واقعی هنوز اجرا نمی‌شود.
- اتصال زنده، TLS/staging، داده مستقل، Push، Android و APK تأیید نشده‌اند.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

## مرحله بعدی
- ۱۲۶۱ تا ۱۳۱۰: قرارداد connector و transport mock/sandbox، timeout و retry محدود.
- ۱۳۱۱ تا ۱۳۶۰: provenance، clock-skew، source identity و reconciliation.
- ۱۳۶۱ تا ۱۴۱۰: تست contract و آمادگی اتصال واقعی فقط با محیط امن، بدون secret در ZIP/چت.

## تکمیل مراحل ۱۲۶۱ تا ۱۴۶۰ — قرارداد Transport و پذیرش چندمنبعی — ۶ دسامبر ۲۰۲۶
- ماژول `provider_transport_contract_steps1261_1460.py` و آزمون‌های `test_provider_transport_contract_steps1261_1460.py` اضافه شد.
- قرارداد transport تزریقی و بدون شبکه پیش‌فرض، allowlist مقصد HTTPS، GET-only، timeout و اندازه پاسخ محدود، retry محدود، clock-skew، provenance hash و تطبیق quote چندمنبعی افزوده شد.
- آزمون پایه ۸۳۷ passed و ۶ subtests؛ پس از تغییر ۸۸۸ passed و ۶ subtests؛ ۵۱ آزمون جدید.
- compileall موفق؛ هیچ اتصال زنده یا احراز هویت واقعی انجام نشده است. تطبیق عددی به معنی استقلال منبع نیست.
- APK، Push، staging و Android واقعی همچنان انجام نشده‌اند.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

## گام بعدی: مراحل ۱۴۶۱ تا ۱۶۶۰
- ۱۴۶۱ تا ۱۵۱۰: adapterهای اختصاصی provider با قراردادهای رسمی و تست‌های fixture؛ ابتدا فقط sandbox/mock.
- ۱۵۱۱ تا ۱۵۶۰: امضای provenance، ضد replay، clock discipline و سیاست freshness برای هر بازار.
- ۱۵۶۱ تا ۱۶۱۰: circuit half-open با probe کنترل‌شده و آزمون concurrency/chaos.
- ۱۶۱۱ تا ۱۶۶۰: پذیرش staging و integration end-to-end فقط پس از فراهم‌شدن secrets امن، میزبان رسمی، TLS و شواهد عملیاتی.

## تکمیل مراحل ۱۴۶۱ تا ۱۷۶۰ — سخت‌سازی پذیرش Providerها — ۶ دسامبر ۲۰۲۶
- ماژول `provider_acceptance_hardening_steps1461_1760.py` و آزمون‌های `test_provider_acceptance_hardening_steps1461_1760.py` افزوده شدند.
- ۱۴۶۱ تا ۱۵۱۰: امضای HMAC-SHA256 رکورد provenance و ReplayGuard محدود/thread-safe.
- ۱۵۱۱ تا ۱۵۶۰: سیاست freshness و رد داده قدیمی یا timestamp آینده.
- ۱۵۶۱ تا ۱۶۱۰: Circuit Breaker با تنها یک probe نیمه‌باز و کنترل هم‌زمانی.
- ۱۶۱۱ تا ۱۶۶۰: adapterهای fixture برای Tiingo/DXY و جداسازی اخبار از quote.
- ۱۶۶۱ تا ۱۷۱۰: چک‌لیست شواهد staging با رفتار fail-closed.
- ۱۷۱۱ تا ۱۷۶۰: metrics امن و readiness سخت‌گیرانه.
- ۳۰ آزمون جدید؛ کل آزمون‌ها ۹۱۸ passed و ۶ subtests passed؛ compileall و node checks موفق.
- هیچ درخواست شبکه، احراز هویت واقعی، staging، APK یا Push واقعی انجام نشده است.
- نکته معماری: HMAC بدون مدیریت امن کلید، اثبات هویت provider نیست؛ ReplayGuard فعلی حافظه‌ای و تک‌فرآیندی است.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

## گام بعدی پیشنهادی: مراحل ۱۷۶۱ تا ۱۹۶۰
- ۱۷۶۱ تا ۱۸۱۰: persistence امن و قرارداد ذخیره‌سازی replay/idempotency، ابتدا با backend آزمایشی.
- ۱۸۱۱ تا ۱۸۶۰: قرارداد distributed coordination و تست چندپردازه‌ای؛ بدون ادعای HA واقعی.
- ۱۸۶۱ تا ۱۹۱۰: fixtureهای نسخه‌بندی‌شده و سازگاری قرارداد Providerها.
- ۱۹۱۱ تا ۱۹۶۰: ممیزی نهایی شواهد، threat model، تست fail-closed و آماده‌سازی دستورالعمل staging.

## تکمیل مراحل ۱۷۶۱ تا ۱۸۶۰ — دفتر پایدار شواهد Provider — ۶ دسامبر ۲۰۲۶
- ماژول `provider_evidence_ledger_steps1761_1860.py` و آزمون‌های `test_provider_evidence_ledger_steps1761_1860.py` افزوده شدند.
- ۱۷۶۱ تا ۱۸۱۰: دفتر رویداد SQLite محلی، فهرست مجاز رویداد/فیلد، شناسه یکتا و idempotency با رد تعارض شناسه.
- ۱۸۱۱ تا ۱۸۶۰: زنجیره hash، بررسی تمامیت پس از restart و آزمون thread concurrency.
- کل آزمون‌ها پس از تغییر: ۹۳۲ passed و ۶ subtests passed؛ ۱۴ آزمون جدید.
- محدودیت: این دفتر محلی است و distributed coordination، رمزگذاری دیسک، backup امن یا anchor بیرونی ندارد؛ اتصال زنده Provider انجام نشده است.
- APK، Push واقعی و آزمایش Android انجام نشده‌اند.
- گزارش: `STEP1761_1860_PROVIDER_EVIDENCE_LEDGER_REPORT_FA.md`.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

## گام بعدی پیشنهادی: مراحل ۱۸۶۱ تا ۱۹۶۰
- نسخه‌بندی و قرارداد سازگاری fixtureها؛
- ممیزی threat model و تست‌های fault injection؛
- مستندسازی مسیر امن staging و چک‌لیست شواهد واقعی؛
- فقط پس از فراهم‌شدن میزبان رسمی، secret manager و مجوز اپراتور، برنامه‌ریزی اتصال زنده.

---

# افزوده مرجع وضعیت — مراحل ۱۸۶۱ تا ۲۱۶۰ (۶ دسامبر ۲۰۲۶)

این افزوده از گزارش‌های قدیمی‌تر همین فایل معتبرتر است و وضعیت آخرین ZIP را مشخص می‌کند.

- ورودی واقعی: `forex_project_hardening_1761-1860_2026-12-06.zip`؛ آزمون پایه پیش از تغییر: ۹۳۲ passed و ۶ subtests passed.
- ماژول جدید: `release_evidence_governance_steps1861_2160.py`.
- آزمون جدید: `test_release_evidence_governance_steps1861_2160.py`؛ ۲۸ آزمون جدید.
- ۱۸۶۱–۱۹۱۰: registry قرارداد fixture نسخه‌بندی‌شده و بررسی سازگاری.
- ۱۹۱۱–۱۹۶۰: manifest فایل‌های شواهد با SHA-256/size و رد path traversal، symlink و مسیرهای حساس.
- ۱۹۶۱–۲۰۱۰: SQLite online backup با بررسی ledger قبل و بعد و مقایسه head hash.
- ۲۰۱۱–۲۰۶۰: oracle ماتریس fault برای انتظار WAIT/FAIL_CLOSED؛ این کد به‌تنهایی اختلال واقعی ایجاد نمی‌کند.
- ۲۰۶۱–۲۱۱۰: دروازه کامل‌بودن ارجاعات شواهد؛ PASS این دروازه هرگز مجوز deployment نیست.
- ۲۱۱۱–۲۱۶۰: آزمون‌ها و مستندات batch.
- نتیجه کل: **۹۶۰ passed و ۶ subtests passed**.
- بازه ۳۰۰مرحله‌ای در شش محور کاری سازمان‌دهی شده و به معنی ۳۰۰ قابلیت مستقل نیست.
- این بسته APK نمی‌سازد. پروژه همچنان PWA است؛ APK بومی، Push واقعی، دستگاه Android، TLS/staging و Provider زنده تأیید نشده‌اند.
- محدودیت backup: محلی و best-effort؛ رمزگذاری دیسک، backup بیرونی و restore production انجام نشده‌اند.
- خط قرمزها بدون تغییر: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

## دستور بعدی
از مرحله ۲۱۶۱ ادامه بده. اولویت: ممیزی ساختار PWA و انتخاب مسیر wrapper Android (مانند Capacitor یا پروژه native) بر اساس فایل‌های موجود؛ بررسی وجود Android SDK/Gradle؛ ساخت فقط در صورت فراهم بودن ابزارها؛ سپس آزمون نصب روی دستگاه واقعی. در موازی‌کاری، اتصال Provider فقط با credentialهای امن در محیط سرور و بدون قراردادن secret در ZIP/چت مجاز است. APK یا Push را بدون build و device evidence موفق اعلام نکن.

# افزوده مرجع وضعیت — مراحل ۲۱۶۱ تا ۲۶۱۰ (۶ دسامبر ۲۰۲۶)

- ورودی واقعی: `forex_project_hardening_1861-2160_2026-12-06.zip`؛ آزمون پایه: ۹۶۰ passed و ۶ subtests passed.
- ماژول `android_delivery_preflight_steps2161_2610.py` و آزمون `test_android_delivery_preflight_steps2161_2610.py` افزوده شد.
- ممیزی آفلاین PWA شامل فایل‌های لازم، manifest، RTL، آیکون‌های PNG، لینک manifest، cache API و عدم cache درخواست غیر GET است.
- ممیزی محلی PWA: ۱۶/۱۶ PASS.
- ابزارهای محیط: Java و Node موجود؛ Gradle و Android SDK موجود نیستند؛ APK ساخته نشده است.
- دروازه Native با نبود پروژه Android، مدرک build و نصب واقعی WAIT می‌ماند؛ `apk_ready=false`.
- آزمون جدید: ۲۳ passed؛ کل: ۹۸۳ passed و ۶ subtests passed؛ compileall و node check اجرا شدند.
- گزارش: `STEP2161_2610_ANDROID_DELIVERY_REPORT_FA.md`.
- ۴۵۰ شماره در ۹ محور ۵۰تایی سازمان‌دهی شده‌اند؛ شماره‌گذاری به معنی ۴۵۰ قابلیت مستقل نیست.
- گام بعد: انتخاب wrapper، تأمین SDK/Gradle، ایجاد پروژه Native، ساخت debug APK و نصب روی دستگاه واقعی.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

---

# وضعیت معتبر و به‌روز در نسخه مراحل ۲۶۱۱ تا ۳۰۱۰ (۶ دسامبر ۲۰۲۶)

این بخش جدیدترین وضعیت پروژه را ثبت می‌کند و در صورت تعارض با یادداشت‌های قدیمی‌تر همین فایل، ملاک ادامه کار است.

## خط مبنای ورودی
- نسخه ورودی: `forex_project_hardening_2161-2610_2026-12-06.zip`.
- اجرای کامل آزمون‌ها پیش از تغییر: ۹۸۳ passed و ۶ subtests passed.
- PWA موجود است و ممیزی ایستای آن ۱۶/۱۶ PASS است.

## تکمیل مراحل ۲۶۱۱ تا ۳۰۱۰
- ماژول `android_native_readiness_steps2611_3010.py` برای ممیزی ساختار Native/Gradle، Manifest، مجوز شبکه، cleartext، debuggable، applicationId و نشانگرهای احتمالی secret افزوده شد.
- بررسی ساختاری APK شامل ZIP سالم، وجود AndroidManifest.xml، مسیر مجاز، اندازه و SHA-256 اضافه شد؛ این بررسی اثبات نصب یا اجرای واقعی نیست.
- دروازه پذیرش fail-closed به شواهد build، signing و نصب واقعی روی دستگاه نیاز دارد.
- ۱۸ آزمون جدید اضافه شد؛ کل suite: **۱۰۰۰ passed و ۶ subtests passed**.
- compileall، بررسی syntax سرویس‌ورکر و بررسی اسکریپت inline صفحه موفق.
- بازه ۴۰۰ شماره‌ای در ۸ محور ۵۰تایی سازمان‌دهی شده است؛ ۴۰۰ قابلیت مستقل ادعا نمی‌شود.

## وضعیت واقعی Android در این نسخه
- Java و Node موجودند؛ Gradle و Android SDK موجود نیستند.
- پروژه Native Android، APK، امضای release و Push واقعی وجود ندارند/آزمایش نشده‌اند.
- وضعیت دروازه تحویل APK: `WAIT`.
- گام بعد: تأمین SDK/Gradle، تصمیم wrapper (Capacitor گزینه پیشنهادی برای بررسی)، ایجاد پروژه Native، build آزمایشی و نصب واقعی روی گوشی.

## خط قرمزهای ثابت
`execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.
هیچ معامله خودکار یا credential بروکر به اپ اضافه نشود؛ Provider secret فقط در سمت سرور و secret manager.

گزارش جزئی: `STEP2611_3010_ANDROID_NATIVE_READINESS_REPORT_FA.md`.
دفتر مرحله‌ها: `STAGE_LEDGER_2611_3010_FA.txt`.
دستور شروع چت بعدی: `NEXT_CHAT_START_HERE_FA.txt`.

---

# افزوده مرجع وضعیت — مراحل ۳۰۱۱ تا ۳۵۱۰ (۶ دسامبر ۲۰۲۶)

- ورودی واقعی: `forex_project_hardening_2611-3010_2026-12-06.zip`؛ آزمون پایه ۱۰۰۰ passed و ۶ subtests passed.
- ماژول `android_release_preflight_steps3011_3510.py` افزوده شد: ممیزی اجزای SDK (adb/sdkmanager/platform/build-tools)، ممیزی Capacitor config/dependencies/webDir، سیاست HTTPS/cleartext و دروازه fail-closed تحویل.
- فایل `capacitor.config.json.example` فقط نمونه است؛ config فعال، dependencyهای Capacitor یا پروژه Native ساخته نشده‌اند.
- ۲۱ آزمون جدید؛ کل suite: **۱۰۲۱ passed و ۶ subtests passed**.
- compileall، node check سرویس‌ورکر و inline JS موفق؛ PWA audit برابر ۱۶/۱۶ PASS.
- محیط: Java و Node موجود؛ Gradle و Android SDK مفقود؛ APK و نصب دستگاه و Push واقعی وجود ندارند؛ دروازه تحویل WAIT.
- مانع مهم: رابط فعلی API را با مسیر نسبی `/api/...` فراخوانی می‌کند؛ برای Capacitor local assets باید پیش از ساخت wrapper، `API_BASE_URL` امن HTTPS طراحی/آزموده شود.
- ۵۰۰ شماره مرحله در ۱۰ محور ۵۰تایی سازمان‌دهی شده‌اند؛ ۵۰۰ قابلیت مستقل ادعا نمی‌شود.
- گزارش: `STEP3011_3510_ANDROID_RELEASE_PREFLIGHT_REPORT_FA.md`؛ دفتر: `STAGE_LEDGER_3011_3510_FA.txt`.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

# افزوده مرجع وضعیت — مراحل ۳۵۱۱ تا ۴۲۱۰ (۶ دسامبر ۲۰۲۶)

- ورودی واقعی: `forex_project_hardening_3011-3510_2026-12-06.zip`؛ آزمون پایه پیش از تغییر: ۱۰۲۱ passed و ۶ subtests passed.
- مانع API نسبی برای WebView بومی با resolver مستقل رفعِ کدنویسی شد: `app/static/api-base.js`.
- `app/static/runtime-config.js` فقط یک تنظیم عمومی خالی `apiBaseUrl` دارد؛ هیچ credential نباید در آن قرار گیرد.
- PWA روی HTTP/HTTPS از same-origin استفاده می‌کند؛ origin بومی مانند `capacitor://localhost` بدون مبدأ HTTPS صریح fail-closed می‌شود.
- همه فراخوانی‌های API رابط کاربری از resolver عبور می‌کنند؛ مسیر باید `/api/...` باشد و مقصد خارج از مبدأ مجاز رد می‌شود.
- آزمون جدید: ۹ passed؛ کل suite: **۱۰۳۰ passed و ۶ subtests passed**.
- `compileall`، `node --check` برای دو فایل JS و بررسی syntax اسکریپت inline موفق.
- ممیزی PWA: ۱۶/۱۶ PASS.
- وضعیت toolchain فعلی دوباره بررسی شد: Java و Node موجود؛ Gradle و Android SDK مفقود.
- دروازه Android همچنان WAIT است؛ پروژه Native، Capacitor فعال، APK، امضای release، نصب واقعی و Push واقعی وجود ندارند/آزمایش نشده‌اند.
- برای اتصال native باید مبدأ واقعی HTTPS در runtime config تعیین شود و `FX_ALLOWED_HOSTS` و `FX_ALLOWED_ORIGINS` سمت سرور با میزبان و origin واقعی هماهنگ شوند؛ هنوز مقصد staging از مالک پروژه دریافت نشده است.
- ۷۰۰ شماره در ۱۴ محور ۵۰تایی سازمان‌دهی شده‌اند؛ ۷۰۰ قابلیت مستقل ادعا نمی‌شود.
- گزارش: `STEP3511_4210_MOBILE_API_ORIGIN_REPORT_FA.md`؛ دفتر: `STAGE_LEDGER_3511_4210_FA.txt`.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

## دستور بعدی
۱) ابتدا این گزارش و دفتر را بخوان. ۲) مقصد HTTPS واقعی backend و origin مجاز Capacitor را از مالک پروژه دریافت کن؛ تا آن زمان runtime config را خالی نگه دار. ۳) در محیطی که Android SDK و Gradle قابل نصب‌اند، Capacitor را با نسخه‌های سازگار pin کن و پروژه Native بساز. ۴) CORS/FX_ALLOWED_ORIGINS را محدود به origin واقعی کن. ۵) Debug APK بساز، hash بگیر و روی دستگاه واقعی نصب و login/API/network lifecycle را آزمایش کن. ۶) Push را جداگانه و فقط با backend/FCM و رضایت کاربر بررسی کن. هیچ‌گاه APK یا Push را بدون شواهد واقعی تأییدشده اعلام نکن.

# افزوده مرجع وضعیت — مراحل ۴۲۱۱ تا ۵۵۱۰ (۶ دسامبر ۲۰۲۶)

- ورودی واقعی: `forex_project_hardening_3511-4210_2026-12-06.zip`؛ آزمون پایه پیش از تغییر: ۱۰۳۰ passed و ۶ subtests passed.
- دو مانع یکپارچگی شناسایی و اصلاح شد: CSP محدود به `'self'` برای کلاینت‌های وب با API origin مجاز مستقل، و preflight که origin محلی Capacitor را نمی‌پذیرفت.
- در `app/api_server.py`، تابع `_csp_connect_sources` فقط originهای bare HTTPS معتبر از `FX_ALLOWED_ORIGINS` را به `connect-src` می‌افزاید؛ ورودی‌های ناامن/دارای path یا credential رد می‌شوند.
- در `app/deployment_readiness.py`، `capacitor://localhost` به‌صورت دقیق به‌عنوان origin بومی مجاز شناخته می‌شود؛ originهای وب همچنان HTTPS سخت‌گیرانه هستند.
- ۹ آزمون جدید اضافه شد؛ کل suite: **۱۰۳۹ passed و ۶ subtests passed**.
- `compileall`، `node --check` برای service worker و api-base.js و بررسی syntax scriptهای inline موفق.
- این بسته ۱۳۰۰ شماره را در ۲۶ محور ۵۰تایی مدیریت می‌کند؛ ۱۳۰۰ قابلیت مستقل ادعا نمی‌شود.
- محدودیت: CSP سرور، CSP سند محلی Native را تنظیم نمی‌کند؛ سیاست WebView باید هنگام ساخت Capacitor جداگانه بررسی شود.
- Android SDK، Gradle، Capacitor فعال، پروژه Native، APK، نصب واقعی و Push واقعی همچنان موجود/تأیید نشده‌اند؛ دروازه انتشار WAIT است.
- گزارش: `STEP4211_5510_NATIVE_API_CSP_REPORT_FA.md`؛ دفتر: `STAGE_LEDGER_4211_5510_FA.txt`.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

---

# افزوده مرجع وضعیت — مراحل ۵۵۱۱ تا ۷۰۱۰ (۶ دسامبر ۲۰۲۶)

- ورودی واقعی: `forex_project_hardening_4211-5510_2026-12-06.zip`؛ آزمون پایه: ۱۰۳۹ passed و ۶ subtests passed.
- `app/android_build_preflight.py` و `scripts/run_android_build_preflight.py` افزوده شدند؛ پیش‌نیازهای Java، Node، npm، Android SDK، adb، platform، build-tools، Gradle، وابستگی‌های Capacitor و config پروژه را بررسی می‌کنند.
- `scripts/generate_native_runtime_config.py` تنظیمات عمومی Native را در build workspace تولید می‌کند؛ فقط HTTPS bare origin و `capacitor://localhost` در allowlist را می‌پذیرد؛ هیچ secretی وارد خروجی نمی‌کند.
- ۸ آزمون جدید؛ کل suite: **۱۰۴۷ passed و ۶ subtests passed**؛ compileall و node checks موفق.
- `npm run android:preflight` واقعاً اجرا شد و BLOCKED گزارش داد: Java 21، Node 22 و npm موجودند؛ Android SDK، adb، platform، build-tools، Gradle، Capacitor dependencies و config واقعی موجود نیستند.
- دامنه HTTPS واقعی Backend و شناسه نهایی اپ هنوز از مالک پروژه دریافت نشده‌اند؛ فایل runtime config اصلی خالی نگه داشته شده است.
- این بسته ۱۵۰۰ شماره را در ۳۰ محور ۵۰تایی سازمان‌دهی می‌کند؛ ۱۵۰۰ قابلیت مستقل ادعا نمی‌شود.
- هنوز پروژه Native، APK، نصب واقعی روی گوشی، Push واقعی و اتصال زنده Provider ساخته/تأیید نشده‌اند.
- گزارش: `ANDROID_BUILD_HANDOFF_5511_7010_FA.md`؛ دفتر: `STAGE_LEDGER_5511_7010_FA.txt`.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

## دستور ادامه
۱) ابتدا کل pytest را اجرا کن. ۲) دامنه HTTPS واقعی Backend و appId نهایی را از مالک دریافت کن. ۳) Android SDK و Gradle را در محیط build نصب/فراهم کن. ۴) نسخه‌های سازگار Capacitor را انتخاب، pin و lockfile ثبت کن. ۵) تنظیمات Native را در build workspace بساز. ۶) پروژه Native و Debug APK را ایجاد کن. ۷) hash بگیر و روی گوشی واقعی نصب و چرخه ورود/API/شبکه/اعلان را آزمایش کن. هیچ‌گاه APK یا Push را بدون شواهد واقعی تأییدشده اعلام نکن.

---

# افزوده مرجع وضعیت — چهار مرحله اصلی تحویل Android، مراحل کاری ۱۰۰۱۱ تا ۱۰۰۱۴ (۶ دسامبر ۲۰۲۶)

- ورودی واقعی: `forex_project_hardening_7011-10010_2026-12-06.zip`؛ آزمون خط مبنا: ۱۰۵۲ passed و ۶ subtests passed.
- چهار مرحله اصلی مهندسی اضافه شد: ممیزی Web Bundle با SHA-256؛ ارکستراتور fail-closed ساخت Debug APK؛ ممیزی APK از نظر ساختار/package/signature/hash؛ پذیرش دستگاه با ADB و نصب/launch فقط با opt-in.
- فایل‌های اجرایی: `scripts/audit_native_bundle.py`، `scripts/run_android_debug_build.py`، `scripts/audit_android_apk.py`، `scripts/install_android_debug_apk.py`.
- ۱۲ آزمون جدید؛ کل مجموعه: **۱۰۶۴ passed و ۶ subtests passed**.
- `compileall` و `node --check` برای service worker و api-base موفق.
- bundle آزمایشی با تنظیمات نمونه ساخته و ممیزی شد: ۸ فایل و بدون خطا؛ secret آزمایشی وارد خروجی نشد.
- Android preflight در محیط فعلی به‌درستی BLOCKED است: SDK/adb/platform/build-tools/Gradle/Capacitor و پروژه Native موجود نیستند.
- دامنه HTTPS واقعی Backend و applicationId نهایی دریافت نشده‌اند؛ APK ساخته نشده و نصب واقعی یا Push انجام نشده است. آزمون ADB با mock بوده و گوشی واقعی متصل نبوده است.
- گزارش: `STEP10011_10014_ANDROID_DELIVERY_PIPELINE_REPORT_FA.md`؛ دفتر: `STAGE_LEDGER_10011_10014_FA.txt`.
- گام بعد: دریافت Backend origin و appId، فراهم‌کردن toolchain اندروید، pin کردن Capacitor، ایجاد Native project، ساخت APK، audit و نصب روی گوشی واقعی.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

# افزوده وضعیت — مراحل اصلی ۱۰۰۲۱ تا ۱۰۰۲۴ (تحویل آفلاین Android)

- ورودی واقعی: `forex_project_hardening_10019-10020_2026-12-06.zip`؛ خط مبنا ۱۰۷۵ passed و ۶ subtests passed.
- `scripts/prepare_android_native_project.py` اکنون ابتدا Web Bundle آفلاین را تولید و ممیزی می‌کند و سپس نبود Capacitor را گزارش می‌دهد؛ بسته ۸ فایلی با موفقیت ممیزی شد.
- `scripts/run_android_debug_build.py` حالت `FX_NATIVE_OFFLINE_SHELL=true` را پشتیبانی می‌کند؛ در این حالت API origin باید خالی باشد، appId و `capacitor://localhost` لازم‌اند؛ Bundle ساخته و ممیزی می‌شود و در نبود Capacitor با BLOCKED متوقف می‌شود.
- در `app/static/index.html`، Native Shell با `capacitor:` و `ionic:` شناسایی می‌شود؛ ثبت Service Worker و UI نصب PWA فقط در وب اجرا می‌شود؛ اعلان مرورگر در Native غیرفعال است تا پیش از پیاده‌سازی Push ادعای نادرست نشود.
- ۴ آزمون جدید؛ کل suite: **۱۰۷۹ passed و ۶ subtests passed**.
- اجرای واقعی: Bundle آفلاین ۸ فایل و ممیزی موفق؛ ساخت Native/APK به‌علت نبود Capacitor CLI متوقف شد. هیچ دانلود یا نصب‌کننده شبکه‌ای اجرا نشد.
- Android SDK، ADB، Platform، Build Tools و Gradle همچنان موجود نیستند؛ APK ساخته نشده و نصب واقعی انجام نشده است.
- Backend HTTPS وجود ندارد؛ تحلیل زنده و اتصال Providerها فعال نیستند. اعلان بومی/Push نیز هنوز پیاده‌سازی نشده است.
- شناسه `app.forex.signal.analyst` موقت است و پیش از انتشار باید مالک آن را تأیید کند.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.


# افزوده مرجع وضعیت — مراحل اصلی ۱۰۰۲۵ و ۱۰۰۲۶ (۶ دسامبر ۲۰۲۶)

- ورودی واقعی: `forex_project_android_offline_milestones_10021-10024_2026-12-06.zip`؛ خط مبنا: ۱۰۷۹ passed و ۶ subtests passed.
- هدف ۱: پروژه مستقل Android WebView در `android-offline-shell/` ساخته شد؛ Bundle هشت‌فایلی به assets منتقل می‌شود و مسیرهای وب برای اجرای محلی بازنویسی می‌شوند. WebView فقط assetهای محلی را می‌پذیرد؛ traversal، content access، universal file access، Mixed Content و navigation خارجی مسدودند. Manifest مجوز INTERNET ندارد.
- هدف ۲: پل اعلان محلی Android با Notification Channel، درخواست کنترل‌شده مجوز `POST_NOTIFICATIONS` و دکمه آزمایش در رابط فارسی اضافه شد. این قابلیت local notification آزمایشی است، نه Push/FCM.
- ابزار `scripts/build_android_offline_shell.py` Bundle را تولید/ممیزی و پیش‌نیازهای Gradle/SDK را بررسی می‌کند؛ فقط در محیط آماده `gradle --offline assembleDebug` را اجرا می‌کند.
- `scripts/audit_android_apk.py` برای مسیر assetهای `assets/www/index.html` نیز سازگار شد؛ مسیر Capacitor قبلی حفظ شده است.
- شش آزمون جدید؛ یک آزمون رگرسیون قبلی به‌روزرسانی شد. کل suite: **۱۰۸۵ passed و ۶ subtests passed**. Python compileall، XML parse، JavaScript `node --check` و ممیزی Bundle موفق.
- preflight واقعی همچنان BLOCKED است: Gradle 8.9+، Android SDK، Platform 35 و Build Tools در محیط موجود نیستند. APK ساخته نشده، Java Android compile نشده و نصب/اعلان دستگاه واقعی آزمایش نشده است. هیچ نصب‌کننده یا دانلود آنلاین اجرا نشد.
- شناسه `app.forex.signal.analyst` موقت است؛ build آزمایشی پسوند `.debug` دارد. پوسته Native جدید صرفاً preview آفلاین است و تحلیل زنده، ورود و سیگنال ندارد.
- گام بعد: تأمین دستی toolchain، اجرای build آفلاین، ممیزی APK و نصب روی گوشی؛ در مسیر مستقل، Backend ابری HTTPS و سپس Provider/FCM راه‌اندازی شود.
- پیش‌فهرست واقعی: `ANDROID_OFFLINE_SHELL_PREFLIGHT_2026-12-06.json`. گزارش: `STEP10025_10026_ANDROID_NATIVE_SHELL_REPORT_FA.md`؛ راهنما: `ANDROID_OFFLINE_SHELL_README_FA.md`؛ دفتر: `STAGE_LEDGER_10025_10026_FA.txt`.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

# آخرین وضعیت مرجع — مراحل ۱۰۰۲۷ تا ۱۰۰۳۰ (۶ دسامبر ۲۰۲۶)

این بخش جدیدترین وضعیت معتبر است و بر یادداشت‌های قدیمی‌تر همین فایل اولویت دارد.

- ورودی: نسخه مراحل ۱۰۰۲۵ و ۱۰۰۲۶؛ آزمون پایه پیش از این تغییر: ۱۰۸۵ passed و ۶ subtests.
- اسکریپت ممیزی ایستای پوسته Android افزوده شد: `scripts/audit_android_offline_shell.py`.
- ۱۶ کنترل Manifest/permission، cleartext، backup، Activity export، navigation، path traversal، تنظیمات WebView، اعلان و asset آفلاین بررسی می‌شوند.
- preflight ساخت به ممیزی امنیتی متصل شد؛ شکست ممیزی دروازه ساخت را می‌بندد.
- دو آزمون جدید اضافه شد؛ نتیجه نهایی کل suite: **۱۰۸۷ passed و ۶ subtests passed**.
- ممیزی امنیتی: **۱۶/۱۶ PASS**؛ compileall، node checks، inline JS و XML parse موفق.
- گزارش: `STEP10027_10030_ANDROID_SHELL_SECURITY_REPORT_FA.md`؛ دفتر: `STAGE_LEDGER_10027_10030_FA.txt`.
- APK هنوز ساخته نشده: Gradle 8.9+، Android SDK، Platform 35 و Build Tools در محیط موجود نیستند. هیچ build یا نصب واقعی انجام نشد.
- پوسته Android فعلی صرفاً پیش‌نمایش آفلاین است؛ backend، Provider زنده، ورود و سیگنال زنده ندارد. اعلان فقط محلی است و FCM/Push نیست.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

## گام‌های اصلی باقی‌مانده و شرط تکمیل
۱. فراهم‌شدن Gradle 8.9+، Android SDK Platform 35، Build Tools و cache وابستگی Android Gradle Plugin؛ سپس ساخت Debug APK و ممیزی واقعی APK.
۲. نصب روی گوشی Android واقعی و آزمون lifecycle، اندازه صفحه، مجوز اعلان، back navigation و رفتار آفلاین.
۳. تعیین دامنه HTTPS backend واقعی و allowlist؛ سپس استقرار امن backend و نگهداری Provider token فقط در secret manager.
۴. اتصال و تطبیق feed واقعی مستقل EURUSD/GBPUSD، DXY و تقویم اقتصادی؛ داده ناقص/کهنه/نامعتبر همچنان WAIT.
۵. ارزیابی خارج‌ازنمونه و forward-paper با داده مستقل و هزینه واقعی؛ بدون سفارش.
۶. Push/FCM فقط پس از backend واقعی، تنظیمات Firebase، رضایت کاربر و آزمون روی دستگاه.
۷. پذیرش staging و release فقط پس از شواهد عملیاتی، امنیتی، داده‌ای و موبایل.

موارد بالا به علت نبود ابزار، دستگاه، دامنه و اعتبارنامه‌های امن در این محیط قابل تکمیل/تأیید نیستند؛ نباید به‌عنوان انجام‌شده گزارش شوند.

## بسته مراحل ۱۰۰۳۱ تا ۱۰۰۴۰ — آماده‌سازی استقرار سرور ابری (۶ دسامبر ۲۰۲۶)
- Compose دو سرویسه برای FastAPI و Caddy ساخته شد؛ برنامه فقط روی شبکه خصوصی است و فقط reverse proxy پورت‌های 80/443 را منتشر می‌کند.
- volume پایدار SQLite، backup و داده TLS/پیکربندی Caddy تعریف شد.
- hardening کانتینر: کاربر غیرریشه، root filesystem فقط‌خواندنی، حذف capabilityها، no-new-privileges، tmpfs محدود، healthcheck و log rotation.
- bootstrap محلی `.env` با secret و رمز تصادفی و مجوز 600، preflight امن بدون چاپ secrets، backup/verify SQLite و runbook فارسی اضافه شدند.
- پنج تست اختصاصی بسته ابری افزوده شد؛ کل آزمون‌ها ۱۰۹۲ passed و ۶ subtests passed.
- **وضعیت واقعی استقرار: BLOCKED**؛ Docker CLI/Compose نصب نیست و دامنه، IP/اکانت Cloud، DNS و firewall مالک ارائه نشده‌اند. Docker build/run، TLS عمومی، backup/restore روی میزبان واقعی و staging acceptance انجام نشده‌اند.
- معماری فعلی تک‌نمونه‌ای است؛ snapshot و state اسکن حافظه‌ای‌اند و پس از restart پاک می‌شوند. چند replica تا زمان مهاجرت state/session به storage اشتراکی ممنوع است.
- فایل‌های اصلی: `docker-compose.cloud.yml`، `deploy/cloud/Caddyfile`، `scripts/bootstrap_cloud_env.py`، `scripts/cloud_preflight.py`، `scripts/cloud_db_backup.py`، `CLOUD_SERVER_DEPLOYMENT_FA.md` و `CLOUD_SERVER_OWNER_RUNBOOK_FA.md`.
- خط قرمزها: `deployment_allowed=false`, `execution_enabled=false`, `orders_sent=0`.

## مراحل ۱۰۰۴۱ تا ۱۰۰۴۳ — سه مسیر نهایی سرور ابری
- ۱۰۰۴۱: اسکریپت میزبان Ubuntu 24.04 برای نصب Docker/Compose و UFW؛ پورت 8765 بسته می‌ماند و SSH policy دست‌کاری نمی‌شود.
- ۱۰۰۴۲: preflight خارجی DNS، IP، TCP 80/443، TLS معتبر، رد درخواست ناشناس API و HSTS؛ بدون credential.
- ۱۰۰۴۳: فرمان‌های عملیاتی برای host-prep/local preflight/external preflight/staging و runbook انتهابه‌انتها.
- سه آزمون اختصاصی اضافه شد؛ تست شبکه واقعی در این محیط انجام نشده است.
- VM، دامنه، DNS عمومی، TLS و Docker runtime هنوز نیازمند حساب/منابع مالک هستند؛ این‌ها از راه کدنویسی آفلاین قابل ایجاد نیستند.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

## تکمیل مراحل ۱۰۰۴۴ تا ۱۰۰۴۶ — عملیات ابری و شواهد پذیرش
- ۱۰۰۴۴: `scripts/cloud_ops_monitor.py` برای بررسی Docker Compose، دو سرویس تک‌نمونه، سلامت سرویس‌ها، مجوز `.env`، فضای دیسک، `/readyz` و رد درخواست ناشناس اضافه شد.
- ۱۰۰۴۵: `scripts/cloud_backup_retention.py` برای SQLite online backup، integrity check، نام‌گذاری اتمیک، مجوز 0600 و retention محافظه‌کارانه اضافه شد؛ حداقل دو backup حفظ می‌شود و فایل خراب/ناشناخته حذف نمی‌شود.
- ۱۰۰۴۶: `scripts/cloud_release_evidence_gate.py` شواهد monitor، preflight بیرونی، staging، backup و restore را با شرط تازگی ۲۴ ساعت و تأیید مالک جمع می‌کند؛ خروجی نهایی فقط `READY_FOR_OWNER_REVIEW` است.
- شش آزمون جدید افزوده شد؛ کل آزمون‌ها ۱۱۰۱ passed و ۶ subtests passed.
- تست‌های شبکه و شواهد در این محیط mock/محلی‌اند؛ VM، DNS، TLS عمومی، Docker روی میزبان، backup off-host و restore واقعی انجام نشده‌اند.
- خط قرمزها: `execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.

## مراحل ۱۰۰۴۷ تا ۱۰۰۴۹ — سخت‌سازی درخواست‌های سرور
- ۱۰۰۴۷: `app/request_throttle.py` با sliding-window thread-safe و سقف حافظه ۴۰۹۶ کلید اضافه شد؛ عملیات POST پرهزینه 429 و `Retry-After` دریافت می‌کنند.
- ۱۰۰۴۸: محدودیت‌های مجزا برای `/api/scan/now` (۳۰/دقیقه)، `/api/scan/start` (۶/دقیقه) و `/api/market-snapshot` (۶۰/دقیقه) اضافه شد. peer از ASGI client گرفته می‌شود و X-Forwarded-For خام مبنای تصمیم نیست.
- ۱۰۰۴۹: آزمون حد، انقضای پنجره، جداسازی مسیر/peer، سقف حافظه و سیاست نامعتبر اضافه شد.
- limiter process-local است و فقط با معماری تک‌نمونه‌ای فعلی تناسب دارد؛ چند replica نیازمند storage مشترک اتمیک است.
- نتیجه suite: **۱۱۰۸ passed و ۶ subtests passed**.
- VM، Docker runtime، DNS و TLS عمومی همچنان در این محیط آزمایش نشده‌اند.
- ثابت‌ها: `execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.

## مراحل ۱۰۰۵۰ تا ۱۰۰۵۲ — پایداری عملیات ابری
- ۱۰۰۵۰: limiter اتمیک SQLite در `app/durable_request_throttle.py` اضافه شد؛ در Compose روی volume پایدار قرار دارد و شناسه peer فقط به‌شکل SHA-256 ذخیره می‌شود. در سقف ظرفیت، رفتار fail-closed است.
- ۱۰۰۵۱: endpoint احراز هویت‌شده `/api/operations/rate-limit-metrics` شمارش‌های ۲۴ ساعته را بدون IP یا secrets ارائه می‌کند.
- ۱۰۰۵۲: `scripts/cloud_restore_drill.py` تمرین غیرمخرب backup و integrity/restore-validation موقت را اضافه کرد؛ دیتابیس مبدأ تغییر نمی‌کند.
- نتیجه suite: **۱۱۱۳ passed و ۶ subtests passed**؛ compileall، node checks و بررسی ساختاری Compose موفق.
- محدودیت: هنوز تک‌نمونه‌ای و local-volume است؛ برای چند replica به backend توزیع‌شده نیاز است. Docker/VM/DNS/TLS عمومی و restore off-host واقعی اجرا نشده‌اند.
- گزارش: `CLOUD_DURABLE_OPERATIONS_STEPS10050_10052_FA.md`.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.


## آخرین وضعیت — مراحل ۱۰۰۵۳ تا ۱۰۰۵۵ (۶ دسامبر ۲۰۲۶)
- ورودی: نسخه مراحل ۱۰۰۵۰ تا ۱۰۰۵۲؛ baseline آزمون‌ها ۱۱۱۳ passed و ۶ subtests passed.
- ۱۰۰۵۳: `scripts/cloud_restore_drill.py` اکنون restore واقعی به دیتابیس scratch جداگانه انجام می‌دهد؛ integrity، schema fingerprint، row counts و عدم تغییر منبع را بررسی می‌کند.
- ۱۰۰۵۴: `scripts/cloud_backup_manifest.py` مانیفست SHA-256 اتمیک با مجوز 0600 می‌سازد و دست‌کاری فایل، metadata mismatch و symlink را رد می‌کند.
- ۱۰۰۵۵: چرخه retention مانیفست را تولید می‌کند و فقط backup قدیمی دارای SQLite integrity و checksum معتبر را حذف می‌کند؛ فایل‌های legacy بدون مانیفست حفظ می‌شوند.
- پنج آزمون اختصاصی جدید اضافه شد؛ نتیجه نهایی پس از اجرای کامل suite در گزارش تحویل ثبت شده است.
- محدودیت: این‌ها آزمون‌های محلی هستند؛ off-host backup، restore روی VM staging و RPO/RTO واقعی هنوز اثبات نشده‌اند. سرور ابری واقعی همچنان نیازمند VM، دامنه و دسترسی مالک است.
- گزارش: `STEP10053_10055_CLOUD_RECOVERY_REPORT_FA.md`؛ راهنما: `CLOUD_BACKUP_INTEGRITY_AND_RESTORE_FA.md`.
- ثابت‌های ایمنی: `execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.

## آخرین وضعیت معتبر — مراحل ۱۰۰۵۶ تا ۱۰۰۶۰ (۶ دسامبر ۲۰۲۶)
- مراحل ۱۰۰۵۶ تا ۱۰۰۶۰ در `CLOUD_OFFSITE_DR_COMPLETION_STEPS10056_10060_FA.md` ثبت شده‌اند.
- ۱۰۰۵۶: Compose profile مجزای rclone و اسکریپت انتشار off-host با مقایسه دانلودی byte-for-byte و بررسی manifest.
- ۱۰۰۵۷: اسکریپت بازیابی از remote به مسیر قرنطینه؛ دیتابیس زنده تغییر نمی‌کند.
- ۱۰۰۵۸: systemd service/timer روزانه 02:17 UTC با Persistent و ثبت شکست در journal.
- ۱۰۰۵۹: رسیدهای کم‌اطلاعات و بسته شواهد hash-addressed.
- ۱۰۰۶۰: دروازه نهایی fail-closed که staging بیرونی، پایش/هشدار، تأیید مالک و شواهد offsite را لازم می‌داند؛ خروجی مثبت فقط READY_FOR_OWNER_REVIEW است.
- آزمون پایه ۱۱۱۸ passed و ۶ subtests؛ پس از تغییر ۱۱۲۶ passed و ۶ subtests؛ ۸ آزمون اختصاصی جدید.
- compileall، bash -n، YAML parse و تست ساختاری Compose موفق.
- هیچ remote واقعی، object storage، میزبان ابری، systemd timer فعال یا restore خارج از میزبان در محیط ساخت در دسترس نبود؛ بنابراین upload واقعی و DR بیرونی تأیید نشده‌اند.
- برای راه‌اندازی مالک: `CLOUD_OFFSITE_OWNER_SETUP_FA.md` و `CLOUD_OFFSITE_DR_COMPLETION_STEPS10056_10060_FA.md` را دنبال کنید.
- APK، feed واقعی Provider، DXY/اخبار، Bid/Ask مستقل، push و تست Android واقعی همچنان پذیرش جداگانه می‌خواهند.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.


## آماده‌سازی ساخت APK — ۶ دسامبر ۲۰۲۶
- گردش‌کار GitHub Actions در `.github/workflows/android-debug-apk.yml` اضافه شد: Java 17، Gradle 8.9، Android SDK 35، تولید asset آفلاین، assembleDebug، ممیزی APK و انتشار Artifact.
- آزمون کامل فعلی: ۱۱۲۶ passed و ۶ subtests passed. ممیزی ایستای Android: ۱۶/۱۶.
- پیش‌بررسی محلی همچنان BLOCKED است؛ Gradle 8.9، SDK Platform 35 و Build Tools در محیط موجود نیستند. هیچ APK ساخته یا روی گوشی نصب نشده است.
- workflow ابری هنوز در GitHub اجرا نشده؛ برای دریافت APK مالک باید پروژه را در مخزن GitHub بارگذاری و workflow را اجرا کند.
- APK مورد انتظار فقط پوسته آفلاین/پیش‌نمایش است، نه نسخه متصل به بازار.
- گزارش: `ANDROID_APK_DELIVERY_STATUS_FA.md` و راهنمای ساخت: `ANDROID_APK_CLOUD_BUILD_FA.md`.

## به‌روزرسانی 2026-12-08 — موتور اول و اعلان‌ها

- فقط موتور اول در فایل `app/elia_ai_engine_v3.py` اصلاح شد: اسکالپ با انعطاف بیشتر در وضعیت رنج تک‌تایم‌فریم، حفظ کنترل هزینه و حداقل نسبت سود به زیان 1.15؛ سوئینگ با H4 به‌عنوان جهت اصلی، H1 به‌عنوان ماشه ورود و D1 به‌عنوان زمینه/هشدار.
- اختلاف D1 به‌تنهایی سیگنال موتور اول را مسدود نمی‌کند؛ مخالفت واضح H1 با H4 و فیلترهای ایمنی/اشباع همچنان مانع ورود هستند.
- توابع `multi_day`، `reversal` و `predictive_brain` تغییر نکرده‌اند.
- آزمون‌های رگرسیون جدید برای موتور اول افزوده شده‌اند؛ نتیجه نهایی CI در انتظار تأیید است.
- پوسته APK به پل بومی اعلان زمان‌بندی‌شده اخبار مجهز شد؛ اعلان فوری سیگنال/خبر و آزمون زمان‌بندی یک‌دقیقه‌ای از دکمه آزمایش قابل بررسی است.
- تنظیمات اعلان با ادغام عمیق نمادها و حالت‌ها اصلاح شد تا تنظیمات ذخیره‌شده ناقص، اعلان یک نماد را بی‌صدا مسدود نکند.
- آزمون ساخت APK در مخزن پوسته موفق شده است؛ تحویل نهایی منوط به موفقیت CI بک‌اند و بررسی اتصال سرویس فعال است.
- آزمون واقعی اعلان روی گوشی فیزیکی از محیط GitHub قابل انجام نیست و پس از نصب باید با دکمه «آزمایش اعلان بومی گوشی» تأیید شود.


## به‌روزرسانی 2026-12-08 — رفع Timeout و نگهداری پیش‌بینی‌ها

### علت‌یابی واقعی
- لاگ Railway نشان داد درخواست `/api/forecast` گاهی حدود ۴٫۷ تا ۱۱٫۸ ثانیه طول می‌کشید و `/api/predictive-ai` در حدود ۱۱٫۹ ثانیه با قطع درخواست کلاینت (HTTP 499) متوقف می‌شد؛ بنابراین مسئله صرفاً اینترنت گوشی نبود و محاسبه سنگین در مسیر هم‌زمان HTTP انجام می‌شد.
- در یک اجرای قبلی تاریخچه هر دو جفت به حدود ۲۱۰۰ کندل M15 رسیده بود، اما بعد از راه‌اندازی مجدد فقط ۱۶۸ کندل پیوسته بازیابی شد. همچنین SQLite خطای `unable to open database file` داشت؛ مسیر volume و مالکیت پوشه نیاز به اصلاح داشت.

### اصلاحات انجام‌شده
- دو موتور آماری و هوش پیش‌بینی در worker پس‌زمینه محاسبه می‌شوند؛ API بلافاصله آخرین نتیجه معتبر را برمی‌گرداند یا وضعیت «در حال محاسبه» می‌دهد.
- نتیجه معتبر قبلی در cache سرور حفظ می‌شود و خروجی WAIT/خطای موقت آن را پاک نمی‌کند.
- رابط کاربری هنگام refresh محتوای پنل را پاک نمی‌کند؛ هر جفت فقط با پیش‌بینی معتبر جدید جایگزین می‌شود. در صورت محاسبه پس‌زمینه، صفحه خودکار دوباره بررسی می‌کند.
- هزینه محاسباتی Monte Carlo به ۱۰۰۰ مسیر و پنجره آموزش AI به ۹۰۰ کندل اخیر با ۱۸۰ تکرار کاهش یافت؛ این تغییر برای پاسخ‌گویی بهتر است و به‌معنای کالیبره‌شدن مدل نیست.
- مسیرهای پایگاه داده روی volume پایدار Railway تنظیم می‌شوند؛ در شروع سرویس پوشه و فایل‌های SQLite به کاربر غیرریشه `fxapp` واگذار می‌شوند و فرایند برنامه پس از آماده‌سازی با UID 10001 اجرا می‌شود.
- خطای ذخیره تاریخچه دیگر بی‌صدا نادیده گرفته نمی‌شود و تعداد کندل‌های بازیابی‌شده در لاگ ثبت می‌شود.
- هیچ معامله‌ای خودکار باز یا بسته نمی‌شود؛ خروجی‌ها همچنان پژوهشی و غیرکالیبره‌اند و تا کالیبراسیون walk-forward نباید به‌تنهایی مبنای ورود باشند.

### آزمون و نسخه
- آزمون‌های cache سرور و حفظ پنل‌ها به مجموعه تست افزوده شدند.
- نسخه Android از `0.3.1` به `0.3.2` و `versionCode` از ۴ به ۵ افزایش یافت.
- باید پس از deployment بررسی شود که تاریخچه M15 از volume بازیابی شده، خطای SQLite تکرار نشده و دو endpoint سریع پاسخ می‌دهند؛ سپس دریافت پیش‌بینی تازه روی گوشی آزمایش شود.

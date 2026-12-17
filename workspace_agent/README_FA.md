# ELIA FOREX RESEARCH AGENT — اجرای مستقل

این Worker سرویس جدا و قابل حذف است. چرخه پژوهش، دفتر SQLite و گزارش‌ها در Worker اجرا می‌شوند. برای نمایش سیگنال در ELIA QUANT، یک مسیر اختصاصی به API برنامه اضافه شده که فقط اسکن موتورهای موجود را اجرا می‌کند؛ منطق تولید سیگنال یا سفارش‌گذاری جدیدی در Worker ساخته نمی‌شود.

## اجرای ۲۴/۷
- Worker به‌صورت پیوسته اجرا می‌شود؛ فاصله پیش‌فرض چرخه‌ها ۳۰۰ ثانیه و حداقل ۶۰ ثانیه است.
- خطای یک چرخه (از جمله اختلال تلگرام یا منبع داده) نباید حلقه را متوقف کند؛ خطا ثبت و چرخه بعدی تکرار می‌شود.
- SQLite روی Volume پایدار `/data` ذخیره می‌شود.
- پایش مستقل پژوهشی از API فقط با GET و فقط برای `/api/market-candles` و `/api/market-context` انجام می‌شود.

## اتصال به موتور و دفتر سیگنال ELIA QUANT
- Worker فقط به `POST /api/research-agent/scan` با سربرگ اختصاصی `X-Elia-Research-Agent` دسترسی دارد.
- این endpoint موتورهای موجود ELIA QUANT را اجرا می‌کند و خروجی را از مسیر audit فعلی در تاریخچه سیگنال برنامه ثبت می‌کند.
- مجوز Worker به همین یک POST محدود است؛ دسترسی به حساب، تنظیمات، snapshot، scan عمومی، سفارش یا endpointهای دیگر ندارد.
- شناسه سیگنال در اسکن‌های متوالی پایدار است تا سیگنال بدون تغییر هر پنج دقیقه به‌عنوان رویداد تازه تکرار نشود.
- رابط برنامه، USD/JPY را در کارت‌های موتور و تاریخچه نمایش می‌دهد؛ اگر feed معتبر موجود نباشد، وضعیت WAIT/DATA_UNAVAILABLE می‌ماند.

## نمادها و محدودیت داده
- EURUSD و GBPUSD: کندل‌های معتبر از endpoint فقط‌خواندنی ELIA 98 دریافت و در Worker تحلیل پژوهشی می‌شوند.
- USDJPY: موتور ELIA QUANT کد تحلیل JPY و کنترل قیمت ۳ رقم اعشار / pip=0.01 را دارد، اما feed فعلی API پژوهشی Worker فقط EURUSD و GBPUSD را ارائه می‌کند. تا وقتی quote زنده منتسب به منبع و کندل‌های بسته معتبر USDJPY در برنامه تأیید نشوند، این نماد فقط با وضعیت DATA_UNAVAILABLE/WAIT ثبت می‌شود و هیچ سیگنال اجرایی برای آن ارسال نمی‌شود. ارزش پولی پیپ/قرارداد نیز برای معامله‌گری تأیید نشده است.
- هیچ قیمت یا کندل مصنوعی، منبع جایگزین تأییدنشده یا مقدار حدسی ساخته نمی‌شود.
- DXY و خبر فقط زمینه تحلیلی هستند؛ رأی مستقل یا veto سخت نیستند.

## موتورهای پژوهشی
- چهار slot تکنیکال: SCALP، SWING، MULTI_DAY و REVERSAL.
- مدل آماری AR(1) با جداسازی زمانی ۷۰/۳۰ و مقایسه با baseline بازده صفر.
- AI تا زمان وجود مدل نسخه‌دار و اعتبارسنجی مستقل غیرفعال است.
- DXY و NEWS/MACRO زمینه‌ای‌اند.
- خروجی این هشت slot در وضعیت RESEARCH_ONLY / OBSERVE_ONLY می‌ماند. این‌ها هشت مدل علمی تأییدشده یا تضمین نرخ برد نیستند.
- بک‌تست فقط وقتی اجرا می‌شود که هزینه رفت‌وبرگشت و سوآپ معتبر برای نماد فراهم شده باشد.

## ارسال تلگرام
- پیام تلگرام فقط برای رویداد سیگنال جدیدی که موتور موجود ELIA QUANT در دفتر برنامه ثبت کرده باشد ارسال می‌شود؛ گزارش تکراری یا WAIT پیام سیگنال تولید نمی‌کند.
- فاصله ارسال حداقل ۹۰۰ ثانیه است و گزارش‌های بدون تغییر deduplicate می‌شوند.
- خطای Telegram API به‌صورت خلاصه و بدون نمایش token ثبت می‌شود؛ خطای ارسال، چرخه پژوهش را از کار نمی‌اندازد.
- پیام شامل نماد، افق/موتور، جهت، ورود، حد ضرر، اهداف و توضیح اعتبار است. امتیاز فنی، احتمال برد کالیبره‌شده نیست.

## متغیرهای Railway

Worker:
- `ELIA_QUANT_READONLY_BASE_URL`: دامنه HTTPS سرویس ELIA 98 که داده پژوهشی EURUSD/GBPUSD را ارائه می‌کند.
- `ELIA_QUANT_READONLY_TOKEN`: secret فقط‌خواندنی برای endpointهای GET مجاز.
- `ELIA_AGENT_DB_PATH=/data/elia_research.sqlite3`
- `ELIA_AGENT_INTERVAL_SECONDS=300`
- `ELIA_AGENT_REPORT_MIN_INTERVAL_SECONDS=900`
- `ELIA_AGENT_SIGNAL_SINK_ENABLED=true`
- `ELIA_QUANT_SIGNAL_SINK_URL=https://elia-quant-1-3-7-staging-production.up.railway.app/api/research-agent/scan`
- `ELIA_QUANT_SIGNAL_SINK_TOKEN`: secret مستقل از token داده.
- `ELIA_AGENT_DRY_RUN=false` فقط پس از تکمیل آزمون‌های staging.
- `TELEGRAM_ENABLED=true`، `TELEGRAM_BOT_TOKEN` و `TELEGRAM_CHAT_ID` فقط در Railway Variables.

سرویس ELIA QUANT staging:
- `ELIA_RESEARCH_AGENT_TOKEN`: همان secret مستقل که در Worker با نام `ELIA_QUANT_SIGNAL_SINK_TOKEN` تنظیم می‌شود.
- token فقط برای POST مسیر `/api/research-agent/scan` معتبر است؛ برای همه مسیرها و روش‌های دیگر Bearer auth معمولی حفظ می‌شود.

هر دو secret را جداگانه بسازید؛ آن‌ها را در Git، APK، فایل نمونه یا چت قرار ندهید. در این گردش‌کار از ELIA QUANT Production استفاده نمی‌شود؛ مقصد اولیه فقط staging است.

## Railway Docker setup
- Service: `elia-forex-research-agent`
- Repository: `yahea365/forex-signal-app-`
- Root Directory: ریشه repository
- Builder: Dockerfile
- Dockerfile Path: `/workspace_agent/Dockerfile`
- Persistent Volume mount: `/data`
- Start: `python -m workspace_agent.cli run`

## اجرای دستی
```bash
python -m workspace_agent.cli once
python -m workspace_agent.cli status
python -m workspace_agent.cli run
```

## وضعیت علمی و مرزهای ایمنی
هیچ اتصال broker، MT4، VPS یا order placement وجود ندارد. اجرای خودکار معامله غیرفعال می‌ماند. عنوان METHOD-008 تا METHOD-012 حدس زده نمی‌شود و روش‌های نظری اثبات‌شده معرفی نمی‌شوند. پذیرش علمی هر روش به پنج gate ریاضی، آماری، OOS، زمانی و اقتصادی پس از spread/commission/slippage/swap و تأیید انسانی نیاز دارد.
